#!/bin/sh
# One-shot RAM-only kexec into the JODU51642 (REL_23) mainline OpenWrt image.
# Run this ON THE STOCK JODU51642 shell (no persistent changes; a power-cycle
# returns to stock). The payload must be staged in $P (default /tmp/fin2) on
# tmpfs:
#   zImage        from payload/jodu51642/zImage
#   dtb           from payload/jodu51642/dtb  (JODU51642 BCH4 DTB)
#   kexec_odu.ko  from payload/jodu51642/kexec_odu.ko
#
# Model parameters (JODU51642/REL_23): image_size=0x2800000, dtb_dst_req=0x84000000,
# and the patched kexec_odu.ko whose trampoline loads the DTB at 0x84000000.
# The DTB must be the BCH4 JODU51642 DTB (nand-ecc-strength = <4>).
# /dev/ttyMSM0 is kept open at 115200 across the handoff because the trampoline
# polls the UART TX-ready bit.
#
# Usage on stock:
#   sh /tmp/fin2/kexec_from_stock_jodu51642.sh
# Optional env: P=/tmp/fin2
P=${P:-/tmp/fin2}
Z="$P/zImage"; DT="$P/dtb"; KO="$P/kexec_odu.ko"

for f in "$Z" "$DT" "$KO"; do
	[ -s "$f" ] || { echo "ERROR: missing $f"; exit 1; }
done
ZS=$(stat -c %s "$Z"); DS=$(stat -c %s "$DT")
echo "payload: zImage=$ZS dtb=$DS kexec_odu.ko=$(stat -c %s "$KO")"

exec 3<>/dev/ttyMSM0 2>/dev/null || echo "WARN: /dev/ttyMSM0 not available"
stty -F /dev/ttyMSM0 115200 cs8 -cstopb -parenb -echo 2>/dev/null || true

insmod "$KO" soft_restart_addr=0xb010a898 soft_restart_l2=0xb010a808 \
	zimage_size=$ZS dtb_size=$DS image_size=0x2800000 dtb_dst_req=0x84000000 || exit 1
cat "$Z" "$DT" > /proc/kexec_odu || { echo "ERROR: payload write failed"; exit 1; }
want=$((ZS+DS))
i=0; ok=0
while [ $i -lt 30 ]; do
	out=$(cat /proc/kexec_odu 2>/dev/null)
	w=$(echo "$out" | sed -n 's/.*written=\([0-9][0-9]*\).*/\1/p')
	if [ -n "$w" ] && [ "$w" -ge "$want" ] 2>/dev/null; then ok=1; break; fi
	sleep 1
	i=$((i+1))
done
[ "$ok" = 1 ] || { echo "ERROR: payload write incomplete (written=${w:-none}, want=$want)"; exit 1; }
echo "payload written (written=$w); triggering kexec"
sleep 1
echo 1 > /sys/module/kexec_odu/parameters/trigger
