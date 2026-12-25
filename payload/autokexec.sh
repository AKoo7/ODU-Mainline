#!/bin/sh
# Stock-side auto-kexec (JODU51740 mainline OpenWrt).
# Runs from /data/rjiledc/scripts/start_app.sh at every stock boot. If
# enabled and attempts remain, it fetches nothing (all payload is local),
# waits for the stock modem/SSCTL service, cleanly shuts the modem down,
# kexecs the mainline image, and reboots into OpenWrt.
#
# Layout:
#   /data/jodu_autokexec/{enabled,attempts,max,dtb,kexec_odu.ko,qmiraw,last.log}
#   /usr/lib/jodu_autokexec/zImage           (stock rootfs is tiny: only the
#                                             10.4 MB zImage lives there; the
#                                             small artifacts live in /data)
# Failsafe:
#   - attempts > max            -> move `enabled` to `disabled.<ts>`, stay stock
#   - missing/bad payload       -> log and stay stock (counter already bumped)
#   - mainline crash/panic      -> SoC resets, stock boots, counter bumped again
#   - mainline healthy          -> mainline /usr/sbin/akmark writes `AKOK` into
#                                  block 6 of the misc MTD; next stock boot reads
#                                  it, resets attempts=0 and erases the marker
#   - manual disable            -> rm /data/jodu_autokexec/enabled
#   - re-enable                 -> touch .../enabled; echo 0 > .../attempts
D=/data/jodu_autokexec
A=$D
Z=/usr/lib/jodu_autokexec/zImage
DT=$D/dtb
KO=$D/kexec_odu.ko
QR=$D/qmiraw
LOG=$D/last.log
PATH=/usr/sbin:/usr/bin:/sbin:/bin:$PATH
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') autokexec: $*" >> "$LOG"; }

[ -e "$A/enabled" ] || exit 0
# one attempt per stock boot
[ -e /tmp/.jodu_autokexec_done ] && exit 0
: > /tmp/.jodu_autokexec_done
log "hook fired"

# Resolve the misc MTD by name (JODU51740: mtd33; 7 x 0x40000 blocks).
# The device node can appear a little later than this hook on a stock boot;
# wait for it before touching the health marker.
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
	log "misc MTD not found ($M, uptime=${up:-?}); continuing without marker check"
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

for f in "$Z" "$DT" "$KO" "$QR"; do
	[ -s "$f" ] || { log "missing or empty $f"; exit 1; }
done
ZS=$(stat -c %s "$Z"); DS=$(stat -c %s "$DT")

cp -f "$QR" /tmp/qmiraw 2>/dev/null
chmod +x /tmp/qmiraw 2>/dev/null

# Wait for the stock modem stack / SSCTL QMI service (proven timing: wait
# until uptime >= 52 s, then look up service 0x2b and shut the modem down
# with SSCTL msg 0x21 before unloading the network drivers).
node=""; port=""; tries=0
while [ $tries -lt 60 ]; do
	up=$(cut -d. -f1 /proc/uptime 2>/dev/null)
	if [ "${up:-0}" -ge 52 ]; then
		line=$(/tmp/qmiraw -l 0x2b 2>&1 | grep '^server 0x2b:' | head -n 1)
		if [ -n "$line" ]; then
			np=$(echo "$line" | sed -n 's/.*@\([0-9][0-9]*\):\([0-9][0-9]*\).*/\1 \2/p')
			node=${np%% *}
			port=${np##* }
			[ -n "$node" ] && [ -n "$port" ] && break
		fi
	fi
	sleep 2
	tries=$((tries+1))
done
if [ -z "$node" ] || [ -z "$port" ]; then
	log "SSCTL lookup failed (uptime=${up:-?}); staying on stock"
	exit 1
fi
[ -e "$A/enabled" ] || { log "enabled removed during boot; aborting before modem shutdown"; exit 0; }
log "SSCTL at ${node}:${port}; shutting modem down"
/tmp/qmiraw "$node" "$port" 0x21 >> "$LOG" 2>&1
sleep 1

insmod "$KO" soft_restart_addr=0xb010a898 soft_restart_l2=0xb010a808 \
	zimage_size=$ZS dtb_size=$DS image_size=0x2400000 dtb_dst_req=0x83000000 \
	>> "$LOG" 2>&1
rc=$?
[ $rc -eq 0 ] || { log "insmod failed rc=$rc"; exit 1; }

cat "$Z" "$DT" > /proc/kexec_odu 2>> "$LOG" || { log "payload write failed"; exit 1; }
i=0; ok=0
while [ $i -lt 60 ]; do
	out=$(cat /proc/kexec_odu 2>/dev/null)
	w=$(echo "$out" | sed -n 's/.*written=\([0-9][0-9]*\).*/\1/p')
	if [ -n "$w" ] && [ "$w" -ge $((ZS+DS)) ] 2>/dev/null; then ok=1; break; fi
	sleep 1
	i=$((i+1))
done
if [ "$ok" != 1 ]; then
	log "payload write incomplete (written=${w:-none}); NOT triggering"
	exit 1
fi

[ -e "$A/enabled" ] || { log "enabled removed during boot; aborting before trigger"; exit 0; }
log "payload written (written=$w); triggering kexec"
sync
nohup setsid sh -c "rmmod r8125_ioss 2>/dev/null; rmmod r8125 2>/dev/null; rmmod ioss 2>/dev/null; sleep 1; echo 1 > /sys/module/kexec_odu/parameters/trigger" >/dev/null 2>&1 &
exit 0
