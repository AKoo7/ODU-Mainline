# ODU-Mainline — JODU51740 mainline OpenWrt 6.12 install kit

Install mainline OpenWrt 25.12 / Linux **6.12.113** on a **JODU51740** (Qualcomm SDX65 / SDXLEMUR) ODU that is still running the vendor stock `5.4.242-perf` firmware.

Stock boots normally; a persistent hook in `/data/rjiledc/scripts/start_app.sh` runs a local auto-kexec script that cleanly shuts down the modem and boots the mainline initramfs image. Nothing in the bootloader, boot, or modem partitions is written.

> Full details, caveats and manual instructions: **[GUIDE.md](GUIDE.md)**.

## Contents

| Path | Description |
|---|---|
| `GUIDE.md` | Complete install, verify, disable and troubleshooting guide |
| `payload/zImage` | Mainline OpenWrt 6.12.113 initramfs image (10,406,896 B) |
| `payload/dtb` | kexec init device tree (16,887 B) |
| `payload/kexec_odu.ko` | Stock `5.4.242` kexec loader module |
| `payload/qmiraw` | Static ARM raw-QMI helper (SSCTL lookup + modem shutdown) |
| `payload/autokexec.sh` | Stock-side auto-kexec + failsafe script |
| `payload/enabled`, `max`, `attempts` | Initial auto-kexec state (`max=3`, `attempts=0`) |
| `install/install_on_stock.py` | Host installer: discovers stock telnet over IPv6 LL, uploads payload, adds hook, enables and reboots |
| `install/verify_mainline.sh` | Host verification: kernel, health marker, interfaces, WAN state |
| `install/disable_from_stock.py` | Early stock-boot catch to remove `enabled` and stay on stock |
| `md5sums.txt`, `SHA256SUMS` | Checksums for all files |

## Requirements

- Linux host on the same L2 as the ODU's Ethernet port, with `python3`, `ip`, `ping`, and `sshpass` (only for `verify_mainline.sh`).
- An IPv6 link-local address on the host interface used for `--iface`:
  ```sh
  sudo ip -6 addr add fe80::1/64 dev <host-eth> scope link   # only if missing
  ```
- Stock ODU booted normally (stock kernel `5.4.242-perf`). Stock exposes an unauthenticated root telnet shell on port 23 over IPv6 link-local; the installer finds it automatically.

## Install

```sh
cd install

# upload payload, add persistent auto-kexec hook, enable, reboot
python3 -I install_on_stock.py --iface <host-eth> --reboot

# optional: restrict discovery to one stock serial
python3 -I install_on_stock.py --iface <host-eth> --serial <stock-serial> --reboot
```

If the stock unit's IPv6 link-local address changes mid-boot (~20–40 s after boot) and the telnet connection drops during transfer, simply re-run `install_on_stock.py` — it is idempotent.

### What happens next

1. Stock boots, the hook in `/data/rjiledc/scripts/start_app.sh` runs `autokexec.sh`.
2. It waits for stock uptime ≥ 52 s and the SSCTL service, shuts down the modem cleanly, loads `kexec_odu.ko`, writes `zImage + dtb`, and triggers kexec (~55–95 s after reboot).
3. Mainline OpenWrt boots:
   - SSH: `ssh root@192.168.1.9` — default password `x` (the image has an empty root password)
   - LuCI: `http://192.168.1.9/` or `http://192.168.1.1/` (login `root` / `x`)
   - LAN: `br-lan 192.168.1.1/24` and `192.168.1.9/24`; management VLAN `eth0.1999 = 192.168.0.9/24`
   - IPv6 LL: `fe80::4e82:a9ff:fe54:cef8`
4. Modem autostart runs; 5G WAN normally comes up within ~1–3 minutes (`network.interface.wan` `up: true`, `rmnet_data0` with a `2409:.../64` address) when a usable SIM is on the modem's active UIM slot.
5. `akmark` writes `AKOK` to the misc MTD once the boot is healthy (`/tmp/akmark.log`).

### Verify

```sh
cd install
./verify_mainline.sh
```

Expected: `Linux OpenWrt 6.12.113 ... armv7l`, `/tmp/akmark.log` healthy or still waiting, WAN `up: true` with `rmnet_data0` IPv6, and `mtd33 ... "misc"`.

## Disable / revert to stock

Mainline is RAM-only: any reboot returns to stock, and the hook re-kexecs mainline unless disabled.

```sh
# from the host, while mainline is running:
ssh root@192.168.1.9 reboot
python3 -I install/disable_from_stock.py --iface <host-eth>
```

This catches the early stock telnet window, removes `/data/jodu_autokexec/enabled`, and kills a hook that already started. Re-enable later from stock with:

```sh
echo 0 > /data/jodu_autokexec/attempts
touch /data/jodu_autokexec/enabled
sync; reboot
```

After 3 unmarked mainline attempts the script disables itself automatically (`enabled` → `disabled.<timestamp>`). To fully restore stock, also copy `/data/jodu_autokexec/start_app.sh.orig` back to `/data/rjiledc/scripts/start_app.sh` and remove `/data/jodu_autokexec` and `/usr/lib/jodu_autokexec` (see GUIDE §6).

## Notes

- **Sanitized image:** no baked SSH authorized keys (`/etc/dropbear/authorized_keys` is empty) and the USB gadget serial is the generic `JODU51740`. Default root login has an empty password (`x` accepted); change it with `passwd` if exposing the device beyond a lab network (RAM-only, resets on reboot).
- **Storage:** the stock rootfs is left with ~2.8 MB free after installing the 10.4 MB zImage; `/data` holds the small artifacts (~0.65 MB). A stock factory reset of `/data` removes the payload and hook (unit boots stock).
- **Known hardware quirk:** an occasional boot hits a NAND read wedge on the modem volume (`UBIFS error ... error -110` / `request_firmware failed: -12`), leaving WAN pending; rebooting retries and `akmark` does not mark that boot healthy.
- Verify checksums before flashing anything: `sha256sum -c SHA256SUMS` or `md5sum -c md5sums.txt`.

## Safety & Disclaimer

- **Non-destructive boot chain, but not zero-write:** This kit uses stock-boot + kexec. It does **not** write the bootloader, boot, modem, or other boot partitions, and mainline runs from RAM (a reboot returns to stock unless re-enabled). However, installation **does** add files to the stock rootfs (`/usr/lib/jodu_autokexec/`) and `/data` (`/data/jodu_autokexec/`), adds a one-line hook to `/data/rjiledc/scripts/start_app.sh`, and a healthy mainline boot writes an `AKOK` marker to the unused last erase block of the misc MTD. Review `GUIDE.md` before installing and keep a recovery path (stock telnet / local power control).
- **Experimental — not for production or remote devices:** Mainline OpenWrt support for this hardware is experimental. Some boots may hit known hardware/firmware quirks (e.g., intermittent NAND read timeouts on the modem volume) and leave cellular data unavailable until rebooted; SIM/UIM slot state and carrier provisioning also affect connectivity. Do not install on production, emergency, or remotely managed units without a tested rollback plan. You assume all risk of data loss, device inaccessibility, NAND/radio wear, or hardware damage.
- **Regulatory & carrier compliance:** Modifying boot chains, RF/modem configuration, bands, or transmit behavior may affect radio certification and local regulations and may violate carrier terms of service. You are responsible for complying with applicable laws and only modifying hardware you own or are authorized to modify.
- **Educational / interoperability use:** This repository is provided for educational, interoperability, and hardware-recovery research. It is not affiliated with, endorsed by, or supported by the device manufacturer, carrier, Qualcomm, or OpenWrt. All trademarks, firmware, and vendor components remain the property of their respective owners.
- **No warranty:** The software, images, scripts, and documentation are provided “as is”, without warranty of any kind, express or implied, including merchantability, fitness for a particular purpose, and non-infringement. The authors are not liable for any claim, damage, bricked device, lost data, lost service, or other liability arising from use of this repository.
- **License:** Original scripts, tooling, and documentation in this repository are released under the **MIT License** (see `LICENSE`). Vendor firmware, hardware blobs, and third-party components remain under their original licenses/copyrights and are not covered by the MIT License.
