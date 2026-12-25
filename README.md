# JODU51740 / JODU51741 (SDX65 ODU) — install mainline OpenWrt 6.18 from stock

**Targets:** Qualcomm SDX65 / SDXLEMUR single Cortex-A7 ODU, stock firmware QTI Linux `5.4.242-perf`.
Two hardware/firmware variants are supported with **separate payloads** (do not mix them):

| | **JODU51740** | **JODU51741** |
|---|---|---|
| Stock firmware variant | 37_S | 48_S |
| NAND ECC / DTB layout | BCH4 (`nand-ecc-strength = <4>`) | BCH8 (`nand-ecc-strength = <8>`) + `/chosen/rng-seed` |
| LAN NIC | RTL8125B (stock loads `r8125`) | RTL8168h (stock loads `r8168`; mainline uses `r8169`) |
| Payload directory | `payload/` | `payload/jodu51741/` |
| zImage | 9,190,464 B, md5 `b41e539de0207904688c2b87b4c6c297` | 15,210,736 B, md5 `92742174111cf2ac967c0d9f44f70530` |
| DTB | 17,099 B, md5 `5515fae8fc78c4955cab2fa621591f60` | 17,148 B, md5 `bba8fb1bc0461ca20b23f27535abcf78` |
| `kexec_odu.ko` | 134,388 B, md5 `85cdb382d9939c388d1e4bee38553b6c` (DTB ptr `0x83000000`) | 134,388 B, md5 `341b476ee63a01bc674bad11e33e3d9f` (DTB ptr `0x84000000`) |
| kexec params | `image_size=0x2400000 dtb_dst_req=0x83000000` | `image_size=0x2800000 dtb_dst_req=0x84000000` |
| Model string | `Jio JODU51740 (Qualcomm SDX65) ODU` | `JODU51741 (Qualcomm SDX65) ODU` |
| 5G WAN | IPv6 on `rmnet_data0`; IPv4 via built-in `464xlat` CLAT interface | Vendor CLAT IPv4 `192.0.0.2/27` via `192.0.0.1` (MTU 1372) + IPv6 on `rmnet_data0`; LuCI protocol `5G CLAT (jodu)` |
| Modem handoff | Stock-side auto-kexec shuts the modem down with `qmiraw` (SSCTL 0x21) before kexec | Stock-side auto-kexec leaves the stock-booted modem running (`ipa.stop_modem=0`); no `qmiraw` step |

**Method:** stock boots normally; a persistent hook in `/data/rjiledc/scripts/start_app.sh` runs a stock-side auto-kexec script (all payload local) that kexecs the mainline OpenWrt 6.18.68 initramfs image. JODU51741 also supports a **RAM-only ephemeral kexec** from the stock shell (no persistent install; useful when stock flash space is tight).

**Tested on:** JODU51740 hardware (auto-kexec to mainline, 5G IPv6 + 464xlat, health marker, disable/re-enable flows) and JODU51741 hardware (48_S; RAM-only and auto-kexec payload paths, 5G IPv6 + vendor CLAT IPv4, LAN NAT, LuCI Overview/Protocol/Model, `akmark` misc marker).

> Installation writes only:
> - the stock rootfs (new directory `/usr/lib/jodu_autokexec/` with the zImage or zImage parts),
> - `/data/jodu_autokexec/` (small payload + state files; on JODU51741 may also hold a zImage part),
> - one hook line in `/data/rjiledc/scripts/start_app.sh` (original saved as `start_app.sh.orig`).
>
> Nothing in the bootloader or boot/modem/misc partitions is written during installation.
> At runtime a healthy mainline boot writes `AKOK` to block 6 of the unused last erase block of the misc MTD (mtd33; verified on both models); the next stock boot reads and erases it to reset the attempt counter.

---

## 1. What gets installed

- **Mainline OpenWrt snapshot / Linux `6.18.68`** initramfs image for `qualcommmdm/sdx65`, running as a standalone router:
  - SSH/LuCI on 22/80/443; LAN `br-lan 192.168.1.1/24` + `192.168.1.9/24`, management VLAN `eth0.1999 = 192.168.0.9/24`.
  - 5G WAN via netifd protocol `jodu` (baked vendor modem/QMI stack: qrtfpd, netmgrd, DSI, WDS helper):
    - **JODU51740 (`jodu10`):** WAN IPv6 on `rmnet_data0`; IPv4 via the built-in `464xlat` CLAT interface.
    - **JODU51741 (`jodu61`):** WAN IPv6 on `rmnet_data0` plus vendor CLAT IPv4 `192.0.0.2/27` with default route via `192.0.0.1` (MTU 1372), kept alive by the persistent `/tmp/jclat` WDS client (profile 1, family 4) and DSI. Firewall `wan` zone covers `wan`/`wwan`/`clat` with `masq`+`masq6`; LAN NAT verified. DNS via local dnsmasq (upstream `2405:200:800::11`).
  - `/usr/sbin/akmark` runs at boot and writes the health marker into the misc MTD once the boot is healthy (data call up, or 900 s uptime with no modem crash). Verified on JODU51741: `/tmp/akmark.log` = `akmark: healthy: data call up; misc marker written to /dev/mtd33`.
- **Sanitized images:** no hardcoded device serial number (the USB gadget serial string is the generic `JODU51740` in both images) and no baked SSH authorized keys (`/etc/dropbear/authorized_keys` is empty).
- **Release identity:**
  - JODU51740: `zImage-6.18-jodu10`, kernel command line `pd_ignore_unused clk_ignore_unused panic=60 ipa.stop_modem=0`, DTB model `Jio JODU51740 (Qualcomm SDX65) ODU`, compatible `jio,jodu51740`, `qcom,sdx65-mtp`, `qcom,sdx65`.
  - JODU51741: `zImage-6.18-jodu61` (15,210,736 B), same command line, DTB model `JODU51741 (Qualcomm SDX65) ODU`, compatible `jio,jodu51740`, `qcom,sdx65-mtp`, `qcom,sdx65`, `nand-ecc-strength = <8>` + 32-byte `/chosen/rng-seed`. Includes LuCI Overview IPv4 Upstream reporting, protocol label `5G CLAT (jodu)`, and the corrected model string. The image bakes the ~6.3 MB vendor library bundle (fallback used because 48_S `/foxusr` does not ship `jodu_vendor.tar.gz`), which is why it is larger than the JODU51740 image.
- **Default login:** `root` on SSH/LuCI. The image has an empty root password in `/etc/shadow`; password `x` (or empty) works with the default dropbear config. Change it at runtime with `passwd` if desired — mainline runs from RAM, so runtime password changes reset on reboot.
- **5G data caveat:** the OS and WAN protocol are installed regardless of SIM state, but a data call needs a usable SIM on the modem's active UIM slot. If the active slot has no app (e.g. active eUICC slot empty while a physical SIM sits in an inactive slot), `network.interface.wan` stays `pending` until the SIM/slot is usable. With a working SIM, the call typically comes up ~1–3 minutes after mainline boot.

## 2. Folder contents

```
README.md                     this guide
md5sums.txt / SHA256SUMS      checksums for all payload and install files
payload/                      JODU51740 payload (stock 37_S)
  zImage                      mainline OpenWrt 6.18.68 image (9,190,464 B)
  dtb                         kexec init device tree (17,099 B)
  kexec_odu.ko                stock 5.4.242 kexec loader module (134,388 B, DTB 0x83000000)
  qmiraw                      static ARM raw-QMI helper (SSCTL lookup + modem shutdown)
  autokexec.sh                stock-side auto-kexec + failsafe script (modem shutdown via qmiraw)
  enabled  max  attempts      initial state files (empty, 3, 0)
  jodu51741/                  JODU51741 payload (stock 48_S)
    zImage                    mainline OpenWrt 6.18.68 image (15,210,736 B)
    dtb                       kexec init device tree (17,148 B, JODU51741, BCH8 + rng-seed)
    kexec_odu.ko              stock 5.4.242 kexec loader module (DTB 0x84000000)
    autokexec.sh              stock-side auto-kexec + failsafe script (51741 params, no qmiraw)
install/
  install_on_stock.py         host script: discover stock telnet over IPv6 LL, upload payload,
                              add hook, enable; --model jodu51740 (default) | jodu51741
  verify_mainline.sh          host script: verify mainline boot/akmark/WAN/model state
  disable_from_stock.py       host script: catch early stock boot and disable auto-kexec
  kexec_from_stock_jodu51741.sh
                              on-stock one-shot RAM-only kexec helper for JODU51741
docs/
  luci-status-jodu51741.png   LuCI Status page screenshot (JODU51741 mainline)
```

### Screenshot

JODU51741 running mainline OpenWrt 6.18.68 — LuCI Status page:

![JODU51741 LuCI status page](docs/luci-status-jodu51741.png)

### Payload checksums

**JODU51740 (`payload/`)**

| File | Size (B) | md5 |
|---|---:|---|
| `payload/zImage` | 9,190,464 | `b41e539de0207904688c2b87b4c6c297` |
| `payload/dtb` | 17,099 | `5515fae8fc78c4955cab2fa621591f60` |
| `payload/kexec_odu.ko` | 134,388 | `85cdb382d9939c388d1e4bee38553b6c` |
| `payload/qmiraw` | 492,464 | `7a9e93036f6194b67412937c9df4cc88` |
| `payload/autokexec.sh` | 5,144 | `bc8649efa8121462d86a938b0302518c` |

**JODU51741 (`payload/jodu51741/`)**

| File | Size (B) | md5 |
|---|---:|---|
| `payload/jodu51741/zImage` | 15,210,736 | `92742174111cf2ac967c0d9f44f70530` |
| `payload/jodu51741/dtb` | 17,148 | `bba8fb1bc0461ca20b23f27535abcf78` |
| `payload/jodu51741/kexec_odu.ko` | 134,388 | `341b476ee63a01bc674bad11e33e3d9f` |
| `payload/jodu51741/autokexec.sh` | 5,470 | `2015c912e32aba4280653d7de5466ac6` |

See `SHA256SUMS` for SHA-256 of every file.

> **Do not mix payloads.** The JODU51740 DTB uses BCH4 and its `kexec_odu.ko` loads the DTB at `0x83000000`; JODU51741 needs the BCH8 DTB and the `kexec_odu.ko` patched for `0x84000000`, with `image_size=0x2800000`. Using the wrong DTB on 48_S causes UBI ECC errors; using the wrong `kexec_odu.ko` silently hangs the handoff.

## 3. Prerequisites

- Linux host on the same L2 as the stock router's Ethernet (`eth0`) with:
  - `python3`, `ip`, `ping`, and `sshpass` (for `verify_mainline.sh`).
  - an **IPv6 link-local address** on the host interface you pass as `--iface`.
    If missing, add one:
    `sudo ip -6 addr add fe80::1/64 dev <host-eth> scope link`
- Stock router booted normally:
  - stock telnet root shell on `:23` over the bridge0 IPv6 link-local (no password); the address is random per boot and is discovered automatically by the installer.
  - stock kernel `5.4.242-perf`, rootfs `ubi0:rootfs` (validated by the script).
- The bench UART is not needed (the JODU board's `ttyMSM0` console output is dead). Mainline can also be reached over the IPv6 link-local on the LAN.

> **JODU51741 stock access note:** the 48_S stock rootfs may not ship sshd/dropbear by default; the installer expects the same stock telnet-on-:23 access as JODU51740. If your JODU51741 boot has shell access only through another channel (serial, injected SSH, etc.), use the RAM-only flow in §4.3 — it only needs a stock shell.

## 4. Install (automated)

From this folder on the Linux host (replace `<host-eth>` with your Ethernet interface, e.g. `eth0` or `enx...`):

```sh
cd install

# JODU51740 (default model): discover stock telnet over IPv6 LL, upload payload,
# install hook, enable, reboot
python3 -I install_on_stock.py --iface <host-eth> --model jodu51740 --reboot

# JODU51741 (48_S): same flow with the 51741 payload and model-specific kexec params
python3 -I install_on_stock.py --iface <host-eth> --model jodu51741 --reboot

# optional: only accept a specific stock serial
python3 -I install_on_stock.py --iface <host-eth> --model jodu51740 --serial <stock-serial> --reboot

# or if the stock's IPv6 link-local address is known
STOCK_LL=fe80::... python3 -I install_on_stock.py --iface <host-eth> --model jodu51741 --reboot
```

(`--model jodu51740` is the default; omitting it preserves the original JODU51740 behavior.)

What the script does:

1. Discovers the stock telnet shell by pinging `ff02::1` on `--iface`, scanning fe80 neighbors, connecting to port 23, and verifying `uname` (`5.4.242`) and `/proc/cmdline` (`root=ubi0:rootfs`).
2. Uploads the small artifacts over telnet (base64) to `/data/jodu_autokexec/`: `dtb`, `kexec_odu.ko`, `autokexec.sh` (plus `qmiraw` for JODU51740).
3. Installs the zImage (see below).
4. Inserts the hook line immediately after the shebang in `/data/rjiledc/scripts/start_app.sh` (idempotent; original saved once to `/data/jodu_autokexec/start_app.sh.orig`):
   `[ -x /data/jodu_autokexec/autokexec.sh ] && ( /bin/sh /data/jodu_autokexec/autokexec.sh >>/data/jodu_autokexec/last.log 2>&1 & )`
5. Writes `attempts=0`, `max=3`, verifies all md5 sums on the router, then creates `enabled` and syncs.
6. With `--reboot`, sends `sync; reboot`.

**zImage placement:**
- **JODU51740 (`rootfs` layout, unchanged):** uploads `zImage` to `/tmp/zImage.upload` (tmpfs), remounts the stock rootfs rw, copies it to `/usr/lib/jodu_autokexec/zImage`, verifies md5, syncs, remounts ro. (The stock rootfs has ~12.5 MB free; the base64 staging file stays on `/tmp` so it cannot fill the rootfs.)
- **JODU51741 (`auto` layout):** the 15.2 MB image usually does not fit either stock volume alone. The installer measures free space with `df -Pk` and:
  - stores the whole zImage in rootfs `/usr/lib/jodu_autokexec/zImage` if it fits there, else
  - stores it in `/data/jodu_autokexec/zImage` if it fits there, else
  - splits it across `/data` and rootfs (1 MiB-aligned `dd` parts: `/data/jodu_autokexec/zImage.p0` + `/usr/lib/jodu_autokexec/zImage.p1`, or the reverse), verifies the md5 of the concatenated parts, and writes the part list to `/data/jodu_autokexec/zimage.list` (read by the 51741 `autokexec.sh`; `cat $ZFILES dtb > /proc/kexec_odu`).
  If there is not enough combined free space (it keeps a 256 KiB margin per volume), the script aborts **before** adding the hook or enabling auto-kexec.

> **Tip:** the stock unit's IPv6 link-local address changes once more as the stock network finishes
> coming up (~20–40 s after boot). If an install is started during that transition and the telnet
> connection drops mid-transfer, just re-run `install_on_stock.py` after a few seconds — it is
> idempotent.

### 4.2 Manual install alternative (persistent auto-kexec)

Destination layout on the stock router:

JODU51740 (`payload/`):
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

JODU51741 (`payload/jodu51741/`):
```
/usr/lib/jodu_autokexec/zImage[.p*]  and/or  /data/jodu_autokexec/zImage[.p*]
     total = payload/jodu51741/zImage          md5 92742174111cf2ac967c0d9f44f70530
/data/jodu_autokexec/zimage.list                part paths, whitespace-separated
                                               (default if absent: /usr/lib/jodu_autokexec/zImage)
/data/jodu_autokexec/dtb                       md5 bba8fb1bc0461ca20b23f27535abcf78
/data/jodu_autokexec/kexec_odu.ko               md5 341b476ee63a01bc674bad11e33e3d9f
/data/jodu_autokexec/autokexec.sh               md5 2015c912e32aba4280653d7de5466ac6   (mode 755)
/data/jodu_autokexec/attempts                   "0\n"
/data/jodu_autokexec/max                        "3\n"
/data/jodu_autokexec/enabled                    empty, created last
```

Back up `/data/rjiledc/scripts/start_app.sh` and add the hook line after line 1, then `sync; reboot`.

### 4.3 RAM-only ephemeral kexec (JODU51741; no persistent install)

If you already have a stock shell (telnet, SSH, or serial) and do not want to write the zImage to stock flash, boot mainline from RAM in one shot. **A power-cycle always returns to stock** (nothing is persisted). This is the procedure used during JODU51741 bring-up.

On the stock unit, stage the three payload files in `/tmp/fin2` (tmpfs):
```
/tmp/fin2/zImage        payload/jodu51741/zImage   (15,210,736 B)
/tmp/fin2/dtb           payload/jodu51741/dtb      (17,148 B)
/tmp/fin2/kexec_odu.ko  payload/jodu51741/kexec_odu.ko (134,388 B)
/tmp/fin2/kexec_from_stock_jodu51741.sh  install/kexec_from_stock_jodu51741.sh
```
Then run on stock:
```sh
sh /tmp/fin2/kexec_from_stock_jodu51741.sh
```
The script (see `install/kexec_from_stock_jodu51741.sh`) opens `/dev/ttyMSM0` at 115200 (the trampoline polls UART TX-ready; the port must not be suspended), loads `kexec_odu.ko` with
`soft_restart_addr=0xb010a898 soft_restart_l2=0xb010a808 image_size=0x2800000 dtb_dst_req=0x84000000`,
streams `zImage + dtb` into `/proc/kexec_odu`, checks `written`, and writes `1` to `/sys/module/kexec_odu/parameters/trigger`.
Mainline SSH is up ~15 s after the trigger; WAN comes up ~1.5–2.5 minutes after boot.

## 5. First boot — what to expect

1. **Stock boots first** (`SBL1 → XBL → UEFI → Linux 5.4.242-perf`). Stock telnet is up early (~7–15 s).
2. When the stock DC service starts `/data/rjiledc/scripts/start_app.sh`, the hook launches `autokexec.sh` in the background. `autokexec.sh`:
   - checks `enabled`; reads block 6 of the misc MTD (mtd33) for `AKOK` (healthy previous mainline boot → resets `attempts=0`) and erases it;
   - increments `attempts` (if `> max` → moves `enabled` to `disabled.<timestamp>`, stays stock);
   - **JODU51740:** waits for uptime ≥ 52 s and the stock SSCTL QMI service (`qmiraw -l 0x2b`), then sends SSCTL msg `0x21` to shut the modem down cleanly; loads `kexec_odu.ko` (`image_size=0x2400000 dtb_dst_req=0x83000000`); streams `zImage + dtb` into `/proc/kexec_odu`; unloads `r8125_ioss`/`r8125`/`ioss` and triggers.
   - **JODU51741:** waits for uptime ≥ 52 s; opens `/dev/ttyMSM0` at 115200; loads `kexec_odu.ko` (`image_size=0x2800000 dtb_dst_req=0x84000000`); streams all zImage parts (from `zimage.list`, or `/usr/lib/jodu_autokexec/zImage`) + `dtb` into `/proc/kexec_odu`; waits for complete write; triggers. No `qmiraw`/modem shutdown (the 51741 image is validated with the stock-booted modem left running and `ipa.stop_modem=0`).
3. Mainline boots (~15–25 s after trigger): `br-lan 192.168.1.9` / `192.168.1.1`, `eth0.1999 192.168.0.9`, dropbear + LuCI, `/usr/sbin/akmark` running.
4. Modem autostart runs (`init.d/jodu`): mounts the NAND `/foxusr` bundle, starts qrtfpd and the modem, runs the `jodu` proto. First WAN up typically ~1–3 minutes after mainline boot (JODU51741 bring-up observed rmnet bring-up ~100–140 s after boot: IPv4 `192.0.0.2/27` via `192.0.0.1` MTU 1372 + IPv6 global on `rmnet_data0`).
5. When healthy (data call up with `2409:` on `rmnet_data0` and, on JODU51741, CLAT IPv4 `192.0.0.2/27`; or 900 s uptime with no modem crash), `akmark` writes `AKOK` to misc block 6 and logs to `/tmp/akmark.log` (verified on JODU51741: `healthy: data call up; misc marker written to /dev/mtd33`).

Verify from the host:

```sh
cd install
./verify_mainline.sh
```

Expected:
- `Linux OpenWrt 6.18.68 ... armv7l`
- `/tmp/akmark.log`: `healthy: data call up; misc marker written to /dev/mtd33` (or empty while waiting for the 900 s / 5G condition)
- `ubus call network.interface.wan status` → `up: true`, `rmnet_data0`
  - JODU51740: `2409:...` IPv6 address on `rmnet_data0` (when SIM is usable); IPv4 via the built-in `464xlat` CLAT interface.
  - JODU51741: `ipv4-address` `192.0.0.2/27` with route `0.0.0.0/0 via 192.0.0.1`, plus a `2409:...` IPv6 address; `ip -4 route` shows `default via 192.0.0.1 dev rmnet_data0 mtu 1372`; and `/www/luci-static/resources/protocol/jodu.js` exists (LuCI protocol label `5G CLAT (jodu)`).
- `cat /proc/device-tree/model`: `Jio JODU51740 (Qualcomm SDX65) ODU` (JODU51740) or `JODU51741 (Qualcomm SDX65) ODU` (JODU51741).
- `grep '"misc"' /proc/mtd` → `mtd33 ... "misc"`.

### Access

- SSH: `ssh root@192.168.1.9` (password `x` or empty; see §1)
- LuCI: `http://192.168.1.9/` or `http://192.168.1.1/` (login `root` / `x`); JODU51741 Overview shows an IPv4 Upstream box and protocol `5G CLAT (jodu)`.
- IPv6 LL: derived from the unit's eth0 MAC — find it on mainline with `ip -6 addr show dev eth0 scope link`.
- Change the root password on mainline with `passwd` if exposing it beyond a lab network (RAM-only image: resets on reboot).

## 6. Failsafe, disable and revert to stock

`autokexec.sh` failsafe (both models):
- `enabled` absent → does nothing; stock stays.
- `attempts > max` (default 3) → moves `enabled` to `disabled.<timestamp>`, stays on stock until re-enabled.
- Missing/empty payload (including a missing zImage part listed in `zimage.list`) → logs to `/data/jodu_autokexec/last.log` and stays stock.
- Mainline crash/panic/hang → SoC resets to stock; next stock boot increments `attempts`; after 3 unmarked attempts it disables itself.
- Mainline healthy → `akmark` writes `AKOK` into misc block 6; next stock boot resets `attempts=0`, erases the marker, then starts a fresh attempt (normal reboots keep booting mainline).
- Manual disable is honoured even if the stock hook is already waiting: the script re-checks `enabled` before triggering kexec.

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
3. Remove `/data/jodu_autokexec` (optional; on JODU51741 this also removes any zImage part and `zimage.list` stored there).
4. To reclaim the rootfs space: remount rootfs rw, `rm -rf /usr/lib/jodu_autokexec` (removes the zImage and any rootfs zImage part), sync, remount ro.
5. `sync; reboot` — stock comes up as before; the bootloader/modem partitions were never changed.

**If the unit stays on stock and never kexecs:** check `/data/jodu_autokexec/last.log`, `attempts`, `max`, and `disabled.*`. Reset with:
`echo 0 > /data/jodu_autokexec/attempts; touch /data/jodu_autokexec/enabled; reboot`

## 7. Known caveats

- **RAM-only mainline rootfs:** mainline runs from the initramfs embedded in `zImage`; runtime `/etc` changes are volatile. The image itself persists in the stock rootfs (JODU51740) or rootfs+/data (JODU51741).
- **Storage is tight on stock:** on the JODU51740 bench unit rootfs free drops from ~12.5 MB to ~2.8 MB after installing the 9.2 MB zImage; `/data` free drops by ~0.65 MB for the small artifacts. On JODU51741 the 15.2 MB zImage may need split placement (handled by the installer) or the RAM-only flow. A factory reset of stock `/data` removes the hook and payload (unit boots stock; re-run the installer). A stock firmware update removes the rootfs files (re-run the installer after updating stock).
- **Model/DTB/kexec matching:** never use the JODU51740 `dtb`/`kexec_odu.ko`/params on JODU51741 (48_S), or vice versa. JODU51740 is BCH4; JODU51741 is BCH8 (`nand-ecc-strength = <8>`) and needs `image_size=0x2800000` + `dtb_dst_req=0x84000000`. A future image rebuild from the JODU51741 DTS source must preserve `nand-ecc-strength = <8>` + `/chosen/rng-seed` in the DTB.
- **JODU51741 is newer/less battle-tested:** during 48_S bring-up on the bench unit, earlier builds occasionally hard-hung after a few minutes of uptime (no watchdog reset; power-cycle required), and the exact trigger was still under investigation. The auto-kexec failsafe (`max=3` + misc `AKOK`) prevents an unbounded boot loop; monitor a newly installed JODU51741 unit before relying on it. The JODU51741 payload was validated for boot, 5G WAN (CLAT IPv4 + IPv6), LAN NAT, LuCI, and `akmark`; stability beyond ~30 minutes was not yet proven.
- **No serial console:** the JODU board's UART capture is dead; use SSH/LuCI/network. Stock boot is observed over telnet on IPv6 link-local. Mainline needs `/dev/ttyMSM0` held open at 115200 across the kexec handoff (both `autokexec.sh` and the 51741 RAM-only helper do this).
- **Modem handoff differs by model:** JODU51740's stock-side auto-kexec shuts the modem down (`qmiraw` SSCTL 0x21) before kexec; JODU51741's leaves the stock-booted modem running (`ipa.stop_modem=0`) and has no `qmiraw` step. Avoid power-cutting either unit while the 5G modem is active.
- **SIM/UIM:** if the active UIM slot (e.g. eUICC slot 2) has no profile while a physical SIM sits in inactive slot 1, the system still boots and is reachable but `network.interface.wan` stays `pending` (`dsi_apn6 start rc=-1`). Check with `qmicli -d qrtr://3 --uim-get-slot-status` on mainline; make the SIM's slot active or use a profile on the active slot.
- **NAND wedge fix (6.18, inherited by both images):** the intermittent `UBIFS error ... do_readpage ... error -110` / `remoteproc0: request_firmware failed: -12` and modem `Flash: bam transfer failed` crashes were a shared QPIC NAND/BAM ownership collision between the APSS and modem firmware. This release adds BAM pipe lock-group support (`qcom,lock-groups = <0 0 1>` on `&qpic_bam`, `qcom,bam-pipe-lock` on `&qpic_nand`, kernel patches 136/137) and removes the QRTR trace workaround. Verified with the modem up and data call active under heavy uncached NAND reads.
- **Credentials:** both images have an empty root password and no baked SSH keys. Restrict access to a trusted LAN or set/change credentials for deployments.

---

## Changelog

- **2026-12-24:** initial JODU51740 (37_S) release kit (auto-kexec, BAM lock fix, akmark).
- **2026-12-25:** added **JODU51741 (48_S)** payload (`payload/jodu51741/`: zImage `jodu61`, BCH8 DTB `JODU51741`, `kexec_odu.ko` with DTB at `0x84000000`, model-specific `autokexec.sh`), model-aware `install_on_stock.py --model`, updated `verify_mainline.sh`, added `install/kexec_from_stock_jodu51741.sh` (RAM-only ephemeral kexec), and updated this guide.

---

## Safety & Disclaimer

- **Non-destructive boot chain, but not zero-write:** This kit uses stock-boot + kexec. It does **not** write the bootloader, boot, modem, or other boot partitions, and mainline runs from RAM (a reboot returns to stock unless re-enabled). However, installation **does** add files to the stock rootfs (`/usr/lib/jodu_autokexec/`) and `/data` (`/data/jodu_autokexec/`), adds a one-line hook to `/data/rjiledc/scripts/start_app.sh`, and a healthy mainline boot writes an `AKOK` marker to the unused last erase block of the misc MTD. Review `README.md` before installing and keep a recovery path (stock telnet / local power control).
- **Experimental — not for production or remote devices:** Mainline OpenWrt support for this hardware is experimental. Some boots may hit known hardware/firmware quirks (SIM/UIM slot state, carrier provisioning, or mainline experimental features) and leave cellular data unavailable until rebooted; SIM/UIM slot state and carrier provisioning also affect connectivity. JODU51741 support in particular is new and has shown intermittent long-run stability issues during bring-up. Do not install on production, emergency, or remotely managed units without a tested rollback plan. You assume all risk of data loss, device inaccessibility, NAND/radio wear, or hardware damage.
- **Regulatory & carrier compliance:** Modifying boot chains, RF/modem configuration, bands, or transmit behavior may affect radio certification and local regulations and may violate carrier terms of service. You are responsible for complying with applicable laws and only modifying hardware you own or are authorized to modify.
- **Educational / interoperability use:** This repository is provided for educational, interoperability, and hardware-recovery research. It is not affiliated with, endorsed by, or supported by the device manufacturer, carrier, Qualcomm, or OpenWrt. All trademarks, firmware, and vendor components remain the property of their respective owners.
- **No warranty:** The software, images, scripts, and documentation are provided “as is”, without warranty of any kind, express or implied, including merchantability, fitness for a particular purpose, and non-infringement. The authors are not liable for any claim, damage, bricked device, lost data, lost service, or other liability arising from use of this repository.
- **License:** Original scripts, tooling, and documentation in this repository are released under the **MIT License** (see `LICENSE`). Vendor firmware, hardware blobs, and third-party components remain under their original licenses/copyrights and are not covered by the MIT License.
