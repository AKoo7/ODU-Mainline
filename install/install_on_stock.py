#!/usr/bin/env python3
"""Install a mainline OpenWrt 6.18 image onto a stock JODU51740, JODU51741 or JODU51642.

The stock firmware (QTI Linux 5.4.242-perf) exposes root telnet on port 23 over
an IPv6 link-local address on bridge0 (no password). This script:
  1. discovers the stock unit on the bench link (or uses STOCK_LL),
  2. uploads the payload over that telnet shell (base64, no network changes),
  3. stores zImage in the stock rootfs (/usr/lib/jodu_autokexec/zImage) and the
     small artifacts in /data/jodu_autokexec/,
     (JODU51741/JODU51642: the 15.2 MB zImage is placed in rootfs, /data, or
     split across both depending on free space, with
     /data/jodu_autokexec/zimage.list)
  4. adds a one-line hook to /data/rjiledc/scripts/start_app.sh,
  5. enables auto-kexec (attempts=0, max=3).

Nothing in the bootloader or in boot/modem/misc partitions is written when
installing. The only flash writes are /data (usrfs), a new directory in the
stock rootfs, and the /data hook file. Reboot (or pass --reboot) to boot mainline.

Usage:
  ./install_on_stock.py --iface eth0 --reboot                       # JODU51740
  ./install_on_stock.py --iface eth0 --model jodu51741 --reboot     # JODU51741
  ./install_on_stock.py --iface eth0 --model jodu51642 --reboot     # JODU51642
  STOCK_LL=fe80::... ./install_on_stock.py --iface eth0 --reboot
"""
import argparse
import base64
import hashlib
import os
import re
import select
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
P = os.path.join(ROOT, "payload")

HOOK_LINE = ("[ -x /data/jodu_autokexec/autokexec.sh ] && "
             "( /bin/sh /data/jodu_autokexec/autokexec.sh "
             ">>/data/jodu_autokexec/last.log 2>&1 &)")

# Per-model payload layout and stock-flash placement policy.
MODELS = {
    "jodu51740": {
        "payload": P,
        "small_files": [("dtb", "dtb", "644"),
                        ("kexec_odu.ko", "kexec_odu.ko", "644"),
                        ("qmiraw", "qmiraw", "755"),
                        ("autokexec.sh", "autokexec.sh", "755")],
        "zimage": "zImage",
        "zimage_layout": "rootfs",   # proven JODU51740 layout
    },
    "jodu51741": {
        "payload": os.path.join(P, "jodu51741"),
        "small_files": [("dtb", "dtb", "644"),
                        ("kexec_odu.ko", "kexec_odu.ko", "644"),
                        ("autokexec.sh", "autokexec.sh", "755")],
        "zimage": "zImage",
        # 15.2 MB zImage: rootfs if it fits, else /data, else split across both
        "zimage_layout": "auto",
    },
    "jodu51642": {
        "payload": os.path.join(P, "jodu51642"),
        "small_files": [("dtb", "dtb", "644"),
                        ("kexec_odu.ko", "kexec_odu.ko", "644"),
                        ("autokexec.sh", "autokexec.sh", "755")],
        "zimage": "zImage",
        # 15.2 MB zImage: same auto placement/split layout as JODU51741
        "zimage_layout": "auto",
    },
}


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


class Telnet:
    def __init__(self, sock):
        self.s = sock
        self.echo_off = False
        self.counter = 0

    def pump(self, t):
        r, _, _ = select.select([self.s], [], [], t)
        if not r:
            return b""
        try:
            return self.s.recv(65536)
        except Exception:
            return b""

    def read(self, maxt=3.0, until=b"# "):
        buf = b""
        end = time.time() + maxt
        while time.time() < end:
            d = self.pump(0.15)
            if d:
                buf += d
                if until and buf.endswith(until):
                    break
        return buf

    def read_marker(self, tag, maxt=10.0):
        if isinstance(tag, str):
            tag = tag.encode()
        buf = b""
        end = time.time() + maxt
        while time.time() < end:
            d = self.pump(0.15)
            if d:
                buf += d
                if tag in buf:
                    break
        return buf

    def sh(self, cmd, wait=2.0, until=b"# "):
        if not self.echo_off:
            self.s.sendall((cmd + "\n").encode())
            return self.read(wait, until)
        self.counter += 1
        tag = "ZQ%04d" % self.counter
        self.s.sendall((cmd + "\necho " + tag + "\n").encode())
        out = self.read_marker(tag.encode(), wait)
        self.pump(0.05)
        return out

    def text(self, cmd, wait=2.0):
        out = self.sh(cmd, wait)
        return out.decode("utf-8", "replace")

    def disable_echo(self):
        # Echo is on while we interact with the stock prompt.  Turn it off
        # and wait until the echoed command + prompt have drained.
        self.s.sendall(b"stty -echo 2>/dev/null\n")
        time.sleep(0.3)
        self.pump(1.0)
        self.echo_off = True

    def transfer(self, local, remote, mode="644", chunk=4000):
        data = open(local, "rb").read()
        b64 = base64.b64encode(data).decode()
        self.s.settimeout(45)
        if not self.echo_off:
            self.disable_echo()
        self.sh("rm -f %s.b64" % remote, 3)
        nchunks = (len(b64) + chunk - 1) // chunk
        t0 = time.time()
        for i in range(0, len(b64), chunk):
            self.s.sendall(("printf '%%s' '%s' >> %s.b64\n" %
                            (b64[i:i + chunk], remote)).encode())
            self.pump(0.002)
            if (i // chunk) % 200 == 0:
                self.pump(0.01)
        out = self.sh("base64 -d %s.b64 > %s; rm -f %s.b64; chmod %s %s; "
                      "stat -c %%s %s; md5sum %s" %
                      (remote, remote, remote, mode, remote, remote, remote),
                      30)
        text = out.decode("utf-8", "replace")
        need = md5(local)
        line = ""
        for ln in text.splitlines():
            if need in ln:
                line = ln.strip()
                break
        if not line:
            raise SystemExit("upload verify FAILED for %s (want md5 %s):\n%s"
                             % (remote, need, text[-400:]))
        print("  uploaded %-14s %8d B  md5 %s  (%.1fs, %d chunks)" %
              (os.path.basename(local), len(data), need,
               time.time() - t0, nchunks))


def ll_neighbors(iface):
    r = run(["ip", "-6", "neigh", "show", "dev", iface])
    out = []
    for line in r.stdout.splitlines():
        p = line.split()
        if not p or not p[0].startswith("fe80"):
            continue
        if "FAILED" in line or "INCOMPLETE" in line:
            continue
        out.append(p[0])
    return out


def connect_ll(addr, ifindex, port=23, t=2.5):
    s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    s.settimeout(t)
    try:
        s.connect((addr, port, 0, ifindex))
        return s
    except Exception:
        s.close()
        return None


def try_stock(addr, ifindex, serial_filter=None):
    s = connect_ll(addr, ifindex)
    if not s:
        return None
    t = Telnet(s)
    time.sleep(0.3)
    t.pump(0.5)
    t.s.sendall(b"\n")
    out = t.read(2.0)
    if b"#" not in out and b"$" not in out:
        # stock telnetd can take a moment to present its shell
        time.sleep(0.5)
        t.s.sendall(b"\n")
        out = t.read(2.0)
    if b"#" not in out and b"/ #" not in out:
        s.close()
        return None
    txt = t.text("echo ZMARK; uname -a; cat /proc/cmdline; echo ZEND", 3.0)
    if "5.4.242" not in txt or "root=ubi0:rootfs" not in txt:
        s.close()
        return None
    m = re.search(r"androidboot\.serialno=(\w+)", txt)
    serial = m.group(1) if m else "?"
    if serial_filter and serial != serial_filter:
        s.close()
        return None
    return t, serial


def find_stock(args):
    if args.ll:
        cands = [args.ll]
    else:
        # Populate the neighbor cache; retry a few times (stock may still be
        # finishing IPv6 setup right after boot).
        cands = []
        for _ in range(4):
            run(["ping", "-6", "-c", "2", "-W", "1", "-I", args.iface, "ff02::1"])
            time.sleep(0.5)
            cands = ll_neighbors(args.iface)
            if cands:
                break
        # Also try the last address found by jodu_ctl.py, if any.
        try:
            prev = open("/tmp/jodu_stock_ll").read().strip()
            if prev and prev not in cands:
                cands.append(prev)
        except Exception:
            pass
    ifindex = socket.if_nametoindex(args.iface)
    for addr in cands:
        r = try_stock(addr, ifindex, args.serial)
        if r:
            return addr, r[0], r[1]
    raise SystemExit(
        "ERROR: no stock JODU telnet shell found on %s.\n"
        "  Candidates tried: %s\n"
        "  Requirements: stock is booted, IPv6 link-local enabled on %s\n"
        "  (e.g. sudo ip -6 addr add fe80::1/64 dev %s scope link), and the\n"
        "  router is on that L2.  Or pass STOCK_LL=fe80::... explicitly."
        % (args.iface, cands, args.iface, args.iface))


def parse_disk_free(t):
    """Return (rootfs_avail_kib, data_avail_kib) from df -Pk on the stock."""
    root_k = data_k = None
    for cmd in ("df -Pk / /data 2>/dev/null", "df -Pk /data 2>/dev/null"):
        out = t.text(cmd, 3.0)
        for ln in out.splitlines():
            p = ln.split()
            if len(p) < 6 or p[0] == "Filesystem":
                continue
            try:
                avail = int(p[3])
            except ValueError:
                continue
            mnt = p[-1]
            if mnt == "/" and root_k is None:
                root_k = avail
            elif mnt == "/data" and data_k is None:
                data_k = avail
        if root_k is not None and data_k is not None:
            break
    if root_k is None:
        out = t.text("df -Pk /usr 2>/dev/null", 3.0)
        for ln in out.splitlines():
            p = ln.split()
            if len(p) >= 6 and p[0] != "Filesystem":
                try:
                    root_k = int(p[3])
                except ValueError:
                    pass
                break
    return (root_k or 0), (data_k or 0)


def install_zimage_rootfs(t, local, remote="/usr/lib/jodu_autokexec/zImage"):
    """JODU51740 proven layout: stage in /tmp then copy into the stock rootfs."""
    t.transfer(local, "/tmp/zImage.upload", "644")
    t.sh("mount -o remount,rw /", 2.0)
    try:
        t.sh("mkdir -p /usr/lib/jodu_autokexec", 1.0)
        t.sh("rm -f /usr/lib/jodu_autokexec/zImage; sync", 3.0)
        t.sh("cp -f /tmp/zImage.upload %s && rm -f /tmp/zImage.upload" % remote, 10.0)
        out = t.text("md5sum %s" % remote, 4.0)
        if md5(local) not in out:
            raise SystemExit("ERROR: zImage md5 mismatch after copy to rootfs")
        t.sh("sync", 3.0)
    finally:
        t.sh("mount -o remount,ro /", 2.0)
        print("  rootfs ro check:",
              t.text("grep ' / ' /proc/mounts | head -1", 2.0).strip())


def install_zimage_auto(t, local, exp_md5):
    """JODU51741/JODU51642: 15.2 MB zImage may not fit the stock rootfs alone.

    Pick rootfs, /data, or split across both (1 MiB-aligned dd split) based on
    free space, verify the result md5, and record part paths in
    /data/jodu_autokexec/zimage.list (read by the model's autokexec.sh).
    """
    size = os.path.getsize(local)
    t.transfer(local, "/tmp/zImage.upload", "644")
    root_k, data_k = parse_disk_free(t)
    need_k = (size + 1023) // 1024
    print("  free space: rootfs=%d KiB, /data=%d KiB, zImage=%d KiB"
          % (root_k, data_k, need_k))
    margin = 256 * 1024                      # safety margin on each volume
    avail_root = max(0, root_k * 1024 - margin)
    avail_data = max(0, data_k * 1024 - margin)
    MIB = 1024 * 1024
    plan = None
    if avail_root >= size:
        plan = ("rootfs", None)
    elif avail_data >= size:
        plan = ("data", None)
    elif avail_root + avail_data >= size:
        # prefer putting the first 1 MiB-aligned part in /data
        p_data = (avail_data // MIB) * MIB
        if p_data >= MIB and size - p_data <= avail_root:
            plan = ("split_data_first", p_data)
        else:
            p_root = (avail_root // MIB) * MIB
            if p_root >= MIB and size - p_root <= avail_data:
                plan = ("split_root_first", p_root)
    if plan is None:
        raise SystemExit(
            "ERROR: not enough free space on the stock JODU flash for the "
            "%d KiB zImage (rootfs available ~%d KiB, /data ~%d KiB).\n"
            "       Free space first (e.g. remove unneeded files in /data) or "
            "use the RAM-only kexec flow in the guide "
            "(install/kexec_from_stock_jodu51741.sh or "
            "install/kexec_from_stock_jodu51642.sh)." %
            (need_k, root_k, data_k))

    t.sh("mount -o remount,rw /", 2.0)
    try:
        t.sh("mkdir -p /usr/lib/jodu_autokexec /data/jodu_autokexec", 1.5)
        t.sh("rm -f /data/jodu_autokexec/zImage /data/jodu_autokexec/zImage.p* "
             "/data/jodu_autokexec/zimage.list /usr/lib/jodu_autokexec/zImage "
             "/usr/lib/jodu_autokexec/zImage.p*", 2.0)
        mode, part = plan
        if mode == "rootfs":
            dst = "/usr/lib/jodu_autokexec/zImage"
            t.sh("cp -f /tmp/zImage.upload %s" % dst, 10.0)
            out = t.text("md5sum %s" % dst, 5.0)
            if exp_md5 not in out:
                raise SystemExit("ERROR: zImage md5 mismatch after copy to %s" % dst)
            print("  zImage -> %s (rootfs)" % dst)
        elif mode == "data":
            dst = "/data/jodu_autokexec/zImage"
            t.sh("cp -f /tmp/zImage.upload %s" % dst, 10.0)
            out = t.text("md5sum %s" % dst, 5.0)
            if exp_md5 not in out:
                raise SystemExit("ERROR: zImage md5 mismatch after copy to %s" % dst)
            t.sh("printf '%%s\\n' %s > /data/jodu_autokexec/zimage.list" % dst, 1.5)
            print("  zImage -> %s (/data)" % dst)
        elif mode == "split_data_first":
            mb = part // MIB
            p0 = "/data/jodu_autokexec/zImage.p0"
            p1 = "/usr/lib/jodu_autokexec/zImage.p1"
            t.sh("dd if=/tmp/zImage.upload of=%s bs=1048576 count=%d 2>/dev/null"
                 % (p0, mb), 15.0)
            t.sh("dd if=/tmp/zImage.upload of=%s bs=1048576 skip=%d 2>/dev/null"
                 % (p1, mb), 15.0)
            t.sh("printf '%%s\\n' %s %s > /data/jodu_autokexec/zimage.list" % (p0, p1), 1.5)
            out = t.text("cat %s %s | md5sum" % (p0, p1), 8.0)
            if exp_md5 not in out:
                raise SystemExit("ERROR: split zImage md5 mismatch (%s + %s)" % (p0, p1))
            print("  zImage split -> %s (%d MiB) + %s (%d B)"
                  % (p0, mb, p1, size - part))
        else:  # split_root_first
            mb = part // MIB
            p0 = "/usr/lib/jodu_autokexec/zImage.p0"
            p1 = "/data/jodu_autokexec/zImage.p1"
            t.sh("dd if=/tmp/zImage.upload of=%s bs=1048576 count=%d 2>/dev/null"
                 % (p0, mb), 15.0)
            t.sh("dd if=/tmp/zImage.upload of=%s bs=1048576 skip=%d 2>/dev/null"
                 % (p1, mb), 15.0)
            t.sh("printf '%%s\\n' %s %s > /data/jodu_autokexec/zimage.list" % (p0, p1), 1.5)
            out = t.text("cat %s %s | md5sum" % (p0, p1), 8.0)
            if exp_md5 not in out:
                raise SystemExit("ERROR: split zImage md5 mismatch (%s + %s)" % (p0, p1))
            print("  zImage split -> %s (%d MiB) + %s (%d B)"
                  % (p0, mb, p1, size - part))
        t.sh("rm -f /tmp/zImage.upload; sync", 3.0)
    finally:
        t.sh("mount -o remount,ro /", 2.0)
        print("  rootfs ro check:",
              t.text("grep ' / ' /proc/mounts | head -1", 2.0).strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", default=os.environ.get("IFACE", ""),
                    help="host Ethernet interface on the router L2 (required; or set IFACE)")
    ap.add_argument("--ll", default=os.environ.get("STOCK_LL", ""))
    ap.add_argument("--serial", default=os.environ.get("STOCK_SERIAL", ""),
                    help="optional stock serial filter (default: any JODU)")
    ap.add_argument("--model", default="jodu51740", choices=sorted(MODELS),
                    help="target model/payload set (default: jodu51740)")
    ap.add_argument("--reboot", action="store_true",
                    help="reboot the stock router after installing")
    args = ap.parse_args()
    if not args.iface:
        raise SystemExit("ERROR: pass --iface <host-eth> (or set IFACE=<host-eth>)")

    if not os.path.exists("/sys/class/net/" + args.iface):
        raise SystemExit("ERROR: interface %s not found (use --iface)" % args.iface)
    r = run(["ip", "-6", "addr", "show", "dev", args.iface, "scope", "link"])
    if "inet6" not in r.stdout:
        raise SystemExit(
            "ERROR: %s has no IPv6 link-local address.\n"
            "Add one first, e.g.:\n"
            "  sudo ip -6 addr add fe80::1/64 dev %s scope link"
            % (args.iface, args.iface))

    model = MODELS[args.model]
    pay = model["payload"]
    small = model["small_files"]
    zpath = os.path.join(pay, model["zimage"])

    print("== 1. Discovering stock %s via IPv6 link-local telnet" % args.model)
    addr, t, serial = find_stock(args)
    print("  stock shell: [%s]:23  serial=%s" % (addr, serial))

    print("== 2. Checking stock payload state and free space")
    print(t.text("echo STOCK_SSH_OK; uname -a; df -Pk / /data 2>/dev/null | "
                 "grep -E 'Filesystem|ubi|/data'; test -d /data && echo DATA_OK; "
                 "ls -la /data/rjiledc/scripts/start_app.sh", 4).strip())

    expected = {}
    for name, _, _ in small:
        expected[name] = md5(os.path.join(pay, name))
    expected["zImage"] = md5(zpath)

    print("== 3. Uploading small artifacts to /data/jodu_autokexec")
    t.sh("mkdir -p /data/jodu_autokexec && chmod 755 /data/jodu_autokexec", 1.5)
    for name, remote, mode in small:
        t.sh("rm -f /data/jodu_autokexec/%s" % remote, 1.0)
        t.transfer(os.path.join(pay, name), "/data/jodu_autokexec/" + remote, mode)

    print("== 4. Installing zImage (%s layout)" % model["zimage_layout"])
    if model["zimage_layout"] == "rootfs":
        # Stage in /tmp (tmpfs, ~90 MB): the rootfs has only ~12 MB free, so the
        # base64 transfer (~14 MB) cannot live on the rootfs while decoding.
        install_zimage_rootfs(t, zpath)
    else:
        install_zimage_auto(t, zpath, expected["zImage"])

    print("== 5. Adding persistent hook to /data/rjiledc/scripts/start_app.sh")
    # Fetch original as base64 to avoid shell quoting issues.
    t.s.sendall(b"base64 /data/rjiledc/scripts/start_app.sh; echo ZFILEEND\n")
    raw = b""
    end = time.time() + 6
    while time.time() < end:
        d = t.pump(0.2)
        if d:
            raw += d
        if b"ZFILEEND" in raw:
            break
    txt = raw.decode("utf-8", "replace")
    # Strip echoed command line, if present
    if txt.startswith("base64 "):
        txt = txt.split("\n", 1)[-1]
    b64part = []
    for line in txt.splitlines():
        line = line.strip()
        if line == "ZFILEEND" or line.startswith("/ #"):
            break
        if re.fullmatch(r"[A-Za-z0-9+/=]+", line):
            b64part.append(line)
    if not b64part:
        raise SystemExit("ERROR: could not read /data/rjiledc/scripts/start_app.sh")
    orig = base64.b64decode("".join(b64part))

    if b"jodu_autokexec/autokexec.sh" in orig:
        print("  hook already present in start_app.sh; leaving unchanged")
    else:
        lines = orig.split(b"\n")
        if lines and lines[0].startswith(b"#!"):
            new = b"\n".join([lines[0], HOOK_LINE.encode()] + lines[1:])
        else:
            new = HOOK_LINE.encode() + b"\n" + orig
        # Backup original once, then write replacement via base64.
        t.sh("test -e /data/jodu_autokexec/start_app.sh.orig || "
             "cp -p /data/rjiledc/scripts/start_app.sh "
             "/data/jodu_autokexec/start_app.sh.orig", 1.5)
        nb64 = base64.b64encode(new).decode()
        t.sh("printf '%%s' '%s' | base64 -d > /data/rjiledc/scripts/start_app.sh"
             % nb64, 2.0)
        t.sh("chmod 775 /data/rjiledc/scripts/start_app.sh", 1.0)
        chk = t.text("grep -c jodu_autokexec /data/rjiledc/scripts/start_app.sh", 2.0)
        if "1" not in chk and "2" not in chk:
            raise SystemExit("ERROR: hook line not present after update")
        print("  hook installed (original backed up to "
              "/data/jodu_autokexec/start_app.sh.orig)")

    print("== 6. Writing state files and verifying")
    t.sh("printf '0\\n' > /data/jodu_autokexec/attempts; "
         "printf '3\\n' > /data/jodu_autokexec/max; "
         "chmod 644 /data/jodu_autokexec/attempts /data/jodu_autokexec/max", 1.5)
    check_paths = ["/data/jodu_autokexec/" + remote for _, remote, _ in small]
    if model["zimage_layout"] == "rootfs":
        check_paths.append("/usr/lib/jodu_autokexec/zImage")
    out = t.text("md5sum " + " ".join(check_paths), 5.0)
    print(out.strip())
    for name, want in expected.items():
        if name == "zImage" and model["zimage_layout"] != "rootfs":
            continue        # already verified by install_zimage_auto
        if want not in out:
            raise SystemExit("ERROR: final md5 verification failed for %s" % name)
    t.sh(": > /data/jodu_autokexec/enabled; chmod 644 /data/jodu_autokexec/enabled; "
         "sync; echo ENABLED_OK", 2.0)
    print("== Installed and enabled (%s)." % args.model)

    if args.reboot:
        print("== 7. Rebooting stock router; it should auto-kexec ~55-75 s into boot.")
        try:
            t.s.sendall(b"sync; reboot\n")
            time.sleep(1)
        except Exception:
            pass
    else:
        print("== Reboot the stock router now (sync; reboot) to boot mainline.")
    t.s.close()


if __name__ == "__main__":
    main()
