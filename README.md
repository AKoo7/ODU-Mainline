# JODU51740 (SDX65 ODU) — install mainline OpenWrt 6.18 from stock

**Target:** **JODU51740** (Qualcomm SDX65 / SDXLEMUR, single Cortex-A7), stock firmware QTI Linux `5.4.242-perf`
**Method:** stock boots normally; a persistent hook in `/data/rjiledc/scripts/start_app.sh` runs a stock-side auto-kexec script (all payload local) that cleanly shuts down the modem and kexecs the mainline OpenWrt 6.18.68 initramfs image.
**Tested on:** JODU51740 hardware — auto-kexec to mainline OpenWrt 6.18.68, 5G data call (`rmnet_data0` with `2409:...` IPv6), health marker, disable and re-enable flows.

> Installation writes only:
> - the stock rootfs (new directory `/usr/lib/jodu_autokexec/` with the 9.2 MB zImage),
> - `/data/jodu_autokexec/` (small payload + state files),
> - one hook line in `/data/rjiledc/scripts/start_app.sh` (original saved as `start_app.sh.orig`).
>
> Nothing in the bootloader or boot/modem/misc partitions is written during installation.
> At runtime a healthy mainline boot writes `AKOK` to block 6 of the unused last erase block of the misc MTD (mtd33); the next stock boot reads and erases it to reset the attempt counter.

---

## 1. What gets installed

- **Mainline OpenWrt snapshot / Linux `6.18.68`** initramfs image for `qualcommmdm/sdx65` (JODU51740), running as a standalone IPv6 router:
  - SSH/LuCI on 22/80/443; LAN `br-lan 192.168.1.1/24` + `192.168.1.9/24`, management VLAN `eth0.1999 = 192.168.0.9/24`, IPv6 link-local `fe80::4e82:a9ff:fe54:cef8`.
  - 5G WAN via netifd protocol `jodu` (baked vendor modem/QMI stack: qrtfpd, netmgrd, dsi_apn6, jstart), carrier APN (preconfigured in the image); WAN IPv6 on `rmnet_data0`. IPv4 uses the built-in `464xlat` CLAT interface.
  - `/usr/sbin/akmark` runs at boot and writes the health marker into the misc MTD once the boot is healthy (data call up, or 900 s uptime with no modem crash).
- **This shared image is sanitized:** it contains **no hardcoded device serial number** (USB gadget serial is generic `JODU51740`) and **no baked SSH authorized keys** (`/etc/dropbear/authorized_keys` is empty).
- **Release identity:** kernel 6.18.68 image built from the `6.18-rebase` tree (image `zImage-6.18-jodu10`, release kernel command line `pd_ignore_unused clk_ignore_unused panic=60 ipa.stop_modem=0` — debug `loglevel=8 initcall_debug` removed). DTB model `Jio JODU51740 (Qualcomm SDX65) ODU`; compatible `jio,jodu51740`, `qcom,sdx65-mtp`, `qcom,sdx65`.
- **Default login:** `root` on SSH/LuCI. The image has an empty root password in `/etc/shadow`; password `x` (or empty) works with the default dropbear config. Change it at runtime with `passwd` if desired — note mainline runs from RAM, so runtime password changes reset on reboot.
- **5G data caveat:** the OS and WAN protocol are installed regardless of SIM state, but a data call needs a usable SIM on the modem's active UIM slot. If the active slot has no app (e.g. active eUICC slot empty while a physical SIM sits in an inactive slot), `network.interface.wan` stays `pending` until the SIM/slot is usable. With a working SIM, the call typically comes up ~1–3 minutes after mainline boot.

## 2. Folder contents

```
README.md                     this guide
md5sums.txt / SHA256SUMS      checksums for all payload and install files
payload/
  zImage                      mainline OpenWrt 6.18.68 image (9,190,464 B)
  dtb                         kexec init device tree (17,099 B)
  kexec_odu.ko                stock 5.4.242 kexec loader module (134,388 B)
  qmiraw                      static ARM raw-QMI helper (SSCTL lookup + modem shutdown)
  autokexec.sh                stock-side auto-kexec + failsafe script
  enabled  max  attempts      initial state files (empty, 3, 0)
install/
  install_on_stock.py         host script: discover stock telnet over IPv6 LL, upload payload, add hook, enable
  verify_mainline.sh          host script: verify mainline boot/akmark/WAN state
  disable_from_stock.py       host script: catch early stock boot and disable auto-kexec (stays stock)
```

### Payload checksums

| File | Size (B) | md5 |
|---|---:|---|
| `payload/zImage` | 9,190,464 | `b41e539de0207904688c2b87b4c6c297` |
| `payload/dtb` | 17,099 | `5515fae8fc78c4955cab2fa621591f60` |
| `payload/kexec_odu.ko` | 134,388 | `85cdb382d9939c388d1e4bee38553b6c` |
| `payload/qmiraw` | 492,464 | `7a9e93036f6194b67412937c9df4cc88` |
| `payload/autokexec.sh` | 5,144 | `bc8649efa8121462d86a938b0302518c` |

See `SHA256SUMS` for SHA-256 of every file.

## 3. Prerequisites

- Linux host on the same L2 as the stock router's Ethernet (`eth0`) with:
  - `python3`, `ip`, `ping`, and `sshpass` (for `verify_mainline.sh`).
  - an **IPv6 link-local address** on the host interface you pass as `--iface`.
    If missing, add one:
    `sudo ip -6 addr add fe80::1/64 dev <host-eth> scope link`
- Stock router booted normally:
  - stock telnet root shell on `:23` over the bridge0 IPv6 link-local (no password); the address is random per boot and is discovered automatically by the installer.
  - stock kernel `5.4.242-perf`, rootfs `ubi0:rootfs` (validated by the script).
- The bench UART is not needed (the JODU board's `ttyMSM0` console output is dead).

## 4. Install (automated)

From this folder on the Linux host (replace `<host-eth>` with your Ethernet interface, e.g. `eth0` or `enx...`):

```sh
cd install

# discover stock telnet over IPv6 LL, upload payload, install hook, enable, reboot
python3 -I install_on_stock.py --iface <host-eth> --reboot

# optional: only accept a specific stock serial
python3 -I install_on_stock.py --iface <host-eth> --serial <stock-serial> --reboot

# or if the stock's IPv6 link-local address is known
STOCK_LL=fe80::... python3 -I install_on_stock.py --iface <host-eth> --reboot
```

What the script does:

1. Discovers the stock telnet shell by pinging `ff02::1` on `--iface`, scanning fe80 neighbors, connecting to port 23, and verifying `uname` (`5.4.242`) and `/proc/cmdline` (`root=ubi0:rootfs`).
2. Uploads the small artifacts over telnet (base64) to `/data/jodu_autokexec/`: `dtb`, `kexec_odu.ko`, `qmiraw`, `autokexec.sh`.
3. Uploads `zImage` to `/tmp/zImage.upload` (tmpfs), remounts the stock rootfs rw, copies it to `/usr/lib/jodu_autokexec/zImage`, verifies md5, syncs, and remounts the rootfs ro. (The stock rootfs has ~12.5 MB free; the base64 staging file stays on /tmp so it cannot fill the rootfs.)
4. Inserts the hook line immediately after the shebang in `/data/rjiledc/scripts/start_app.sh` (idempotent; original saved once to `/data/jodu_autokexec/start_app.sh.orig`):
   `[ -x /data/jodu_autokexec/autokexec.sh ] && ( /bin/sh /data/jodu_autokexec/autokexec.sh >>/data/jodu_autokexec/last.log 2>&1 & )`
5. Writes `attempts=0`, `max=3`, verifies all md5 sums on the router, then creates `enabled` and syncs.
6. With `--reboot`, sends `sync; reboot`.

> **Tip:** the stock unit's IPv6 link-local address changes once more as the stock network finishes
> coming up (~20–40 s after boot). If an install is started during that transition and the telnet
> connection drops mid-transfer, just re-run `install_on_stock.py` after a few seconds — it is
> idempotent.

### Manual install alternative

Destination layout on the stock router:

```
/usr/lib/jodu_autokexec/zImage                 md5 b41e539de0207904688c2b87b4c6c297
/data/jodu_autokexec/dtb                       md5 5515fae8fc78c4955cab2fa621591f60
/data/jodu_autokexec/kexec_odu.ko               md5 85cdb382d9939c388d1e4bee38553b6c
/data/jodu_autokexec/qmiraw                     md5 7a9e93036f6194b67412937c9df4cc88
/data/jodu_autokexec/autokexec.sh               md5 bc8649efa8121462d86a938b0302518c   (mode 755)
/data/jodu_autokexec/attempts                   "0\n"
/data/jodu_autokexec/max                        "3\n"
/data/jodu_autokexec/enabled                    empty, created last
```

Back up `/data/rjiledc/scripts/start_app.sh` and add the hook line after line 1, then `sync; reboot`.

## 5. First boot — what to expect

1. **Stock boots first** (`SBL1 → XBL → UEFI → Linux 5.4.242-perf`). Stock telnet is up early (~7–15 s).
2. When the stock DC service starts `/data/rjiledc/scripts/start_app.sh`, the hook launches `autokexec.sh` in the background. `autokexec.sh`:
   - checks `enabled`; reads block 6 of the misc MTD (mtd33) for `AKOK` (healthy previous mainline boot → resets `attempts=0`) and erases it;
   - increments `attempts` (if `> max` → moves `enabled` to `disabled.<timestamp>`, stays stock);
   - waits for uptime ≥ 52 s and the stock SSCTL QMI service (`qmiraw -l 0x2b`), then sends SSCTL msg `0x21` to shut the modem down cleanly;
   - loads `kexec_odu.ko` (`soft_restart_addr=0xb010a898 soft_restart_l2=0xb010a808 image_size=0x2400000 dtb_dst_req=0x83000000`);
   - streams `zImage + dtb` into `/proc/kexec_odu`, waits for complete write, then unloads `r8125_ioss`/`r8125`/`ioss` and writes `1` to `/sys/module/kexec_odu/parameters/trigger`.
3. Mainline boots (~15–25 s after trigger): `br-lan 192.168.1.9` / `192.168.1.1`, `eth0.1999 192.168.0.9`, dropbear + LuCI, `/usr/sbin/akmark` running.
4. Modem autostart runs (`init.d/jodu`): mounts the NAND `/foxusr` bundle, starts qrtfpd and the modem, runs the `jodu` proto. First WAN up typically ~1–3 minutes after mainline boot.
5. When healthy (data call up with `2409:` on `rmnet_data0`, or 900 s uptime with no modem crash), `akmark` writes `AKOK` to misc block 6 and logs to `/tmp/akmark.log`.

Verify from the host:

```sh
cd install
./verify_mainline.sh
```

Expected:
- `Linux OpenWrt 6.18.68 ... armv7l`
- `/tmp/akmark.log`: `healthy: data call up; misc marker written to /dev/mtd33` (or empty while waiting for the 900 s / 5G condition)
- `ubus call network.interface.wan status` → `up: true`, `rmnet_data0` with a `2409:...` IPv6 address (when SIM is usable)
- `grep '"misc"' /proc/mtd` → `mtd33 ... "misc"`

### Access

- SSH: `ssh root@192.168.1.9` (password `x` or empty; see §1)
- LuCI: `http://192.168.1.9/` or `http://192.168.1.1/` (login `root` / `x`)
- IPv6 LL: `fe80::4e82:a9ff:fe54:cef8` (eth0 MAC `4c:82:a9:54:ce:f8`)
- Change the root password on mainline with `passwd` if exposing it beyond a lab network (RAM-only image: resets on reboot).

## 6. Failsafe, disable and revert to stock

`autokexec.sh` failsafe:
- `enabled` absent → does nothing; stock stays.
- `attempts > max` (default 3) → moves `enabled` to `disabled.<timestamp>`, stays on stock until re-enabled.
- Missing/empty payload or errors → logs to `/data/jodu_autokexec/last.log` and stays stock.
- Mainline crash/panic/hang → SoC resets to stock; next stock boot increments `attempts`; after 3 unmarked attempts it disables itself.
- Mainline healthy → `akmark` writes `AKOK` into misc block 6; next stock boot resets `attempts=0`, erases the marker, then starts a fresh attempt (normal reboots keep booting mainline).
- Manual disable is honoured even if the stock hook is already waiting: the script re-checks `enabled` before shutting down the modem and before triggering kexec.

**Disable from a running mainline system:**
```sh
ssh root@192.168.1.9 reboot
python3 -I install/disable_from_stock.py --iface <host-eth>
```
This catches the early stock telnet window, waits for `/data` to be mounted, removes
`/data/jodu_autokexec/enabled`, kills a hook that may already have started, and leaves the unit on stock.

**Disable from stock shell (if you already have the stock prompt):**
```sh
rm -f /data/jodu_autokexec/enabled
sync
```

**Re-enable auto-kexec from stock:**
```sh
echo 0 > /data/jodu_autokexec/attempts
touch /data/jodu_autokexec/enabled
sync
reboot
```

**Full removal back to untouched stock:**
1. Disable as above.
2. Restore the original start script:
   `cp /data/jodu_autokexec/start_app.sh.orig /data/rjiledc/scripts/start_app.sh; chmod 775 /data/rjiledc/scripts/start_app.sh`
3. Remove `/data/jodu_autokexec` (optional).
4. To reclaim the rootfs space: remount rootfs rw, `rm -rf /usr/lib/jodu_autokexec`, sync, remount ro.
5. `sync; reboot` — stock comes up as before; the bootloader/modem partitions were never changed.

**If the unit stays on stock and never kexecs:** check `/data/jodu_autokexec/last.log`, `attempts`, `max`, and `disabled.*`. Reset with:
`echo 0 > /data/jodu_autokexec/attempts; touch /data/jodu_autokexec/enabled; reboot`

## 7. Known caveats

- **RAM-only mainline rootfs:** mainline runs from the initramfs embedded in `zImage`; runtime `/etc` changes are volatile. The image itself persists in the stock rootfs `/usr/lib/jodu_autokexec/zImage`.
- **Storage is tight on stock:** rootfs free drops from ~12.5 MB to ~2.8 MB after installing zImage; `/data` free drops by ~0.65 MB for the small artifacts. A factory reset of stock `/data` removes the hook and payload (unit boots stock; re-run the installer). A stock firmware update removes the rootfs zImage (re-run the installer after updating stock).
- **No serial console:** the JODU board's UART capture is dead; use SSH/LuCI/network. Stock boot is observed over telnet on IPv6 link-local.
- **Clean modem shutdown is part of the kexec path** (`qmiraw` → SSCTL 0x21); avoid power-cutting the unit while the 5G modem is active.
- **SIM/UIM:** if the active UIM slot (e.g. eUICC slot 2) has no profile while a physical SIM sits in inactive slot 1, the system still boots and is reachable but `network.interface.wan` stays `pending` (`dsi_apn6 start rc=-1`). Check with `qmicli -d qrtr://3 --uim-get-slot-status` on mainline; make the SIM's slot active or use a profile on the active slot.
- **NAND wedge fix (6.18):** the intermittent `UBIFS error ... do_readpage ... error -110` / `remoteproc0: request_firmware failed: -12` and modem `Flash: bam transfer failed` crashes were a shared QPIC NAND/BAM ownership collision between the APSS and modem firmware. This release adds BAM pipe lock-group support (`qcom,lock-groups = <0 0 1>` on `&qpic_bam`, `qcom,bam-pipe-lock` on `&qpic_nand`, kernel patches 136/137) and removes the QRTR trace workaround. Verified with the modem up and data call active under heavy uncached NAND reads.
- **Credentials:** this image has an empty root password and no baked SSH keys. Restrict access to a trusted LAN or set/change credentials for deployments.

---

## Safety & Disclaimer

- **Non-destructive boot chain, but not zero-write:** This kit uses stock-boot + kexec. It does **not** write the bootloader, boot, modem, or other boot partitions, and mainline runs from RAM (a reboot returns to stock unless re-enabled). However, installation **does** add files to the stock rootfs (`/usr/lib/jodu_autokexec/`) and `/data` (`/data/jodu_autokexec/`), adds a one-line hook to `/data/rjiledc/scripts/start_app.sh`, and a healthy mainline boot writes an `AKOK` marker to the unused last erase block of the misc MTD. Review `README.md` before installing and keep a recovery path (stock telnet / local power control).
- **Experimental — not for production or remote devices:** Mainline OpenWrt support for this hardware is experimental. Some boots may hit known hardware/firmware quirks (SIM/UIM slot state, carrier provisioning, or mainline experimental features) and leave cellular data unavailable until rebooted; SIM/UIM slot state and carrier provisioning also affect connectivity. Do not install on production, emergency, or remotely managed units without a tested rollback plan. You assume all risk of data loss, device inaccessibility, NAND/radio wear, or hardware damage.
- **Regulatory & carrier compliance:** Modifying boot chains, RF/modem configuration, bands, or transmit behavior may affect radio certification and local regulations and may violate carrier terms of service. You are responsible for complying with applicable laws and only modifying hardware you own or are authorized to modify.
- **Educational / interoperability use:** This repository is provided for educational, interoperability, and hardware-recovery research. It is not affiliated with, endorsed by, or supported by the device manufacturer, carrier, Qualcomm, or OpenWrt. All trademarks, firmware, and vendor components remain the property of their respective owners.
- **No warranty:** The software, images, scripts, and documentation are provided “as is”, without warranty of any kind, express or implied, including merchantability, fitness for a particular purpose, and non-infringement. The authors are not liable for any claim, damage, bricked device, lost data, lost service, or other liability arising from use of this repository.
- **License:** Original scripts, tooling, and documentation in this repository are released under the **MIT License** (see `LICENSE`). Vendor firmware, hardware blobs, and third-party components remain under their original licenses/copyrights and are not covered by the MIT License.
