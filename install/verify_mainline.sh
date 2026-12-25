#!/bin/bash
# Verify that the JODU51740 / JODU51741 / JODU51642 came up in mainline OpenWrt after the
# auto-kexec. Run from the bench host.
#   ./verify_mainline.sh
#   MAIN_HOST=fe80::...%eth0 ./verify_mainline.sh
set -euo pipefail

MAIN=${MAIN_HOST:-192.168.1.9}
MAIN_USER=${MAIN_USER:-root}
MAIN_PASS=${MAIN_PASS:-x}
SSH_OPTS=(-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null
          -o ConnectTimeout=8 -o ServerAliveInterval=5
          -o PreferredAuthentications=password -o PubkeyAuthentication=no)

if [ -n "${MAIN_KEY:-}" ]; then
	SSH=(ssh -i "$MAIN_KEY" "${SSH_OPTS[@]}")
else
	export SSHPASS="$MAIN_PASS"
	SSH=(sshpass -e ssh "${SSH_OPTS[@]}")
fi

"${SSH[@]}" "$MAIN_USER@$MAIN" '
echo "== system"
uname -a; uptime; cat /proc/cmdline
echo "== model"
tr "\0" " " < /proc/device-tree/model; echo
echo "== interfaces"
ip -br addr
echo "== mainline marker helper"
ls -la /usr/sbin/akmark /tmp/akmark.log 2>&1
cat /tmp/akmark.log 2>&1 || true
ps w | grep -v grep | grep akmark || echo "(akmark not running)"
echo "== misc MTD and marker"
grep -w "\"misc\"" /proc/mtd
echo "== wan proto"
ubus call network.interface.wan status 2>&1 | head -40
echo "== data call"
ip -br addr show rmnet_data0 2>&1 || true
echo "== wan ipv4/route"
ip -4 addr show rmnet_data0 2>&1 || true
ip -4 route 2>&1 | head -5
echo "== wan ipv6"
ip -6 addr show rmnet_data0 2>&1 | grep -E "inet6 .*global" || true
echo "== luci protocol label"
ls -l /www/luci-static/resources/protocol/jodu.js 2>&1 || true
echo "== reachable checks"
echo "OK if uname says OpenWrt 6.18.68 and /tmp/akmark.log has no error"
echo "JODU51740: expect model Jio JODU51740 ..., WAN IPv6 + 464xlat CLAT IPv4"
echo "JODU51741: expect model JODU51741 ..., WAN IPv4 192.0.0.2/27 via 192.0.0.1 + IPv6"
echo "JODU51642: expect model JODU51642 ..., WAN IPv6 on rmnet_data0 + CLAT IPv4 192.0.0.2/27 via 192.0.0.1 (eSIM; IPv4 traffic experimental)"
'
