#!/usr/bin/env python3
"""Disable JODU51740/JODU51741/JODU51642 stock auto-kexec and stay on stock.

Reboot the mainline system, then run this script immediately. It catches the
stock telnet shell during the early boot window (~7-15 s uptime), removes
/data/jodu_autokexec/enabled, kills a hook that may already have started, and
reconnects if the stock network reconfigures mid-boot.  The stock boot then
stays on stock.  Works for all supported models (JODU51740, JODU51741, JODU51642; the state
files and hook are shared).

Usage:
  # on the bench host
  ssh root@192.168.1.9 reboot
  ./disable_from_stock.py --iface eth0
"""
import argparse
import os
import select
import socket
import subprocess
import sys
import time


def neighbors(iface):
    out = subprocess.run(["ip", "-6", "neigh", "show", "dev", iface],
                         capture_output=True, text=True).stdout
    res = []
    for line in out.splitlines():
        p = line.split()
        if not p or not p[0].startswith("fe80"):
            continue
        if "FAILED" in line or "INCOMPLETE" in line:
            continue
        res.append(p[0])
    return res


def connect_stock(iface, ifindex):
    subprocess.run(["ping", "-6", "-c", "1", "-W", "1", "-I", iface,
                    "ff02::1"], capture_output=True)
    for ll in neighbors(iface):
        s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        s.settimeout(1.0)
        try:
            s.connect((ll, 23, 0, ifindex))
            s.sendall(b"\n")
            time.sleep(0.15)
            s.recv(4096)
            s.sendall(b"stty -echo 2>/dev/null\n")
            time.sleep(0.15)
            while True:
                r, _, _ = select.select([s], [], [], 0.1)
                if not r:
                    break
                if not s.recv(4096):
                    raise EOFError
            return s, ll
        except Exception:
            s.close()
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", default=os.environ.get("IFACE", ""),
                    help="host Ethernet interface on the router L2 (required; or set IFACE)")
    ap.add_argument("--wait", type=float, default=75.0)
    args = ap.parse_args()
    if not args.iface:
        raise SystemExit("ERROR: pass --iface <host-eth> (or set IFACE=<host-eth>)")
    ifindex = socket.if_nametoindex(args.iface)
    t0 = time.time()

    s = None
    while time.time() - t0 < args.wait:
        if s is None:
            s, ll = connect_stock(args.iface, ifindex)
            if s is not None:
                print("stock shell [%s]:23 at t=%.1fs" % (ll, time.time() - t0),
                      flush=True)
        if s is None:
            time.sleep(0.4)
            continue
        try:
            cmd = ("rm -f /data/jodu_autokexec/enabled; "
                   "pkill -f jodu_autokexec/autokexec.sh 2>/dev/null; "
                   "sync; "
                   "if ! grep -q ' /data ' /proc/mounts; then echo RES_NOMNT; "
                   "elif [ -e /data/jodu_autokexec/enabled ]; then echo RES_STILL; "
                   "else echo RES_DISABLED_OK; fi\n")
            s.sendall(cmd.encode())
            buf = b""
            end = time.time() + 1.5
            while time.time() < end:
                r, _, _ = select.select([s], [], [], 0.1)
                if r:
                    d = s.recv(4096)
                    if not d:
                        raise EOFError
                    buf += d
                    if b"RES_" in buf:
                        break
            txt = buf.decode("utf-8", "replace")
            if "RES_DISABLED_OK" in txt:
                print("enabled removed and /data mounted -> auto-kexec disabled.")
                s.close()
                return 0
            if "RES_STILL" in txt:
                print("still present; retrying...", flush=True)
            elif "RES_NOMNT" in txt:
                print("/data not mounted yet; retrying...", flush=True)
        except Exception:
            try:
                s.close()
            except Exception:
                pass
            s = None
            print("stock connection changed; rediscovering...", flush=True)
        time.sleep(0.3)

    raise SystemExit("ERROR: could not disable auto-kexec within %.0fs"
                     % args.wait)


if __name__ == "__main__":
    raise SystemExit(main())
