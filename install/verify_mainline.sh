#!/bin/bash
# Verify that the JODU51740 came up in mainline OpenWrt after the auto-kexec.
# Run from the bench host.
#   ./verify_mainline.sh
#   MAIN_HOST=fe80::4e82:a9ff:fe54:cef8%enx7cc2c63bb0cf ./verify_mainline.sh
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
echo "== interfaces"
ip -br addr
echo "== mainline marker helper"
ls -la /usr/sbin/akmark /tmp/akmark.log 2>&1
cat /tmp/akmark.log 2>&1 || true
ps w | grep -v grep | grep akmark || echo "(akmark not running)"
echo "== misc MTD and marker"
grep -w "\"misc\"" /proc/mtd
echo "== wan proto"
ubus call network.interface.wan status 2>&1 | head -25
echo "== data call"
ip -br addr show rmnet_data0 2>&1 || true
echo "== reachable checks"
echo "OK if uname says OpenWrt 6.12.113 and /tmp/akmark.log has no error"
'
