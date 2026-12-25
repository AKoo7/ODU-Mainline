#!/bin/sh
# Stock-side auto-kexec for JODU51642 (REL_23) mainline OpenWrt.
# Runs from /data/rjiledc/scripts/start_app.sh at every stock boot. If
# enabled and attempts remain, it reads the local payload, kexecs the
# mainline image, and boots into OpenWrt.
#
# Layout:
#   /data/jodu_autokexec/{enabled,attempts,max,dtb,kexec_odu.ko,autokexec.sh,last.log}
#   /data/jodu_autokexec/zimage.list   optional: whitespace-separated zImage parts
#   /usr/lib/jodu_autokexec/zImage | /data/jodu_autokexec/zImage[.p*]
#                                     15.2 MB image; install_on_stock.py places
#                                     it in rootfs, /data, or split across both
#                                     and records the part paths in zimage.list
# Failsafe:
#   - attempts > max            -> move `enabled` to `disabled.<ts>`, stay stock
#   - missing/bad payload       -> log and stay stock (counter already bumped)
#   - mainline crash/panic      -> SoC resets, stock boots, counter bumped again
#   - mainline healthy          -> mainline /usr/sbin/akmark writes `AKOK` into
#                                  block 6 of the misc MTD; next stock boot reads
#                                  it, resets attempts=0 and erases the marker
#   - manual disable            -> rm /data/jodu_autokexec/enabled
#   - re-enable                 -> touch .../enabled; echo 0 > .../attempts
#
# Model notes (JODU51642 / REL_23):
#   - JODU51642 needs image_size=0x2800000 and dtb_dst_req=0x84000000, and the
#     kexec_odu.ko patched with the DTB pointer at 0x84000000.
#   - JODU51642 NAND uses BCH4 ECC: the payload dtb is the JODU51642 BCH4 DTB
#     (model "JODU51642 (Qualcomm SDX65) ODU", reserved-memory resized to the
#     51642 layout, nand-ecc-strength = <4>). Do not use the 51741 BCH8 DTB.
#   - Unlike the JODU51740 flow this script does not shut the modem down via
#     qmiraw: the mainline JODU51642 image (jodu66) runs with ipa.stop_modem=0
#     and was validated leaving the stock-booted modem running across kexec.
#     The image also brings the modem online (DMS Set Operating Mode) and
#     enables CLAT on WDS profile 1 for the eSIM-only 51642 unit.
#   - /dev/ttyMSM0 is opened at 115200 before kexec: the trampoline polls the
#     UART TX-ready bit, and the port must not be runtime-suspended.
D=/data/jodu_autokexec
A=$D
DT=$D/dtb
KO=$D/kexec_odu.ko
ZL=$D/zimage.list
LOG=$D/last.log
PATH=/usr/sbin:/usr/bin:/sbin:/bin:$PATH
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') autokexec: $*" >> "$LOG"; }

[ -e "$A/enabled" ] || exit 0
# one attempt per stock boot
[ -e /tmp/.jodu_autokexec_done ] && exit 0
: > /tmp/.jodu_autokexec_done
log "hook fired"

# Resolve the misc MTD by name (number varies by model: 51642 mtd21, 51741 mtd33).
mtd=""; M=""; i=0
while [ $i -lt 30 ]; do
	mtd=$(grep -w '"misc"' /proc/mtd 2>/dev/null | sed -n 's/^\(mtd[0-9]*\):.*/\1/p' | head -n 1)
	M=/dev/${mtd:-none}
	[ -n "$mtd" ] && [ -c "$M" ] && break
	i=$((i+1)); sleep 1
done
FE=$(command -v flash_erase 2>/dev/null)
[ -n "$FE" ] || FE=/usr/sbin/flash_erase
if [ -c "$M" ]; then
	mk=$(dd if="$M" bs=262144 skip=6 count=1 2>/dev/null | head -c 4)
	if [ "$mk" = "AKOK" ]; then
		log "previous mainline healthy (misc marker); resetting attempts"
		echo 0 > "$A/attempts"; sync
	fi
	"$FE" "$M" 0x180000 1 >/dev/null 2>&1
else
	log "misc MTD not found ($M); continuing without marker check"
fi

n=0
[ -f "$A/attempts" ] && n=$(cat "$A/attempts" 2>/dev/null)
case "$n" in ''|*[!0-9]*) n=0;; esac
n=$((n+1))
echo "$n" > "$A/attempts"; sync
MAX=3
[ -f "$A/max" ] && MAX=$(cat "$A/max" 2>/dev/null)
case "$MAX" in ''|*[!0-9]*) MAX=3;; esac
if [ "$n" -gt "$MAX" ]; then
	log "attempt $n > max $MAX: disabling auto-kexec, staying on stock"
	mv "$A/enabled" "$A/disabled.$(date +%s)" 2>/dev/null
	exit 0
fi
log "attempt $n/$MAX starting"

# zImage may be a single file or parts listed in zimage.list (space-separated).
if [ -s "$ZL" ]; then
	ZFILES=$(tr '\n' ' ' < "$ZL")
else
	ZFILES="/usr/lib/jodu_autokexec/zImage"
fi
ZS=0
for f in $ZFILES; do
	[ -s "$f" ] || { log "missing or empty zImage part $f"; exit 1; }
	sz=$(stat -c %s "$f" 2>/dev/null)
	case "$sz" in ''|*[!0-9]*) log "bad size for $f"; exit 1;; esac
	ZS=$((ZS + sz))
done
[ -s "$DT" ] || { log "missing or empty $DT"; exit 1; }
[ -s "$KO" ] || { log "missing or empty $KO"; exit 1; }
DS=$(stat -c %s "$DT")

# Wait for the stock boot to settle (validated threshold: uptime >= 52 s).
tries=0
while [ $tries -lt 60 ]; do
	up=$(cut -d. -f1 /proc/uptime 2>/dev/null)
	if [ "${up:-0}" -ge 52 ]; then break; fi
	sleep 2
	tries=$((tries+1))
done
[ -e "$A/enabled" ] || { log "enabled removed during boot; aborting before kexec"; exit 0; }
log "uptime=${up:-?}s; loading kexec_odu ($ZS + $DS bytes, image_size=0x2800000 dtb_dst=0x84000000)"

# Keep the serial port open and configured across the handoff.
exec 3<>/dev/ttyMSM0 2>/dev/null || true
stty -F /dev/ttyMSM0 115200 cs8 -cstopb -parenb -echo 2>/dev/null || true

insmod "$KO" soft_restart_addr=0xb010a898 soft_restart_l2=0xb010a808 \
	zimage_size=$ZS dtb_size=$DS image_size=0x2800000 dtb_dst_req=0x84000000 \
	>> "$LOG" 2>&1
rc=$?
[ $rc -eq 0 ] || { log "insmod failed rc=$rc"; exit 1; }

cat $ZFILES "$DT" > /proc/kexec_odu 2>> "$LOG" || { log "payload write failed"; exit 1; }
want=$((ZS+DS))
i=0; ok=0
while [ $i -lt 60 ]; do
	out=$(cat /proc/kexec_odu 2>/dev/null)
	w=$(echo "$out" | sed -n 's/.*written=\([0-9][0-9]*\).*/\1/p')
	if [ -n "$w" ] && [ "$w" -ge "$want" ] 2>/dev/null; then ok=1; break; fi
	sleep 1
	i=$((i+1))
done
if [ "$ok" != 1 ]; then
	log "payload write incomplete (written=${w:-none}, want=$want); NOT triggering"
	exit 1
fi

[ -e "$A/enabled" ] || { log "enabled removed during boot; aborting before trigger"; exit 0; }
log "payload written (written=$w); triggering kexec"
sync
sleep 1
echo 1 > /sys/module/kexec_odu/parameters/trigger
