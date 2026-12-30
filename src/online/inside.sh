#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mount --bind "$PWD/resolv.conf" "$(readlink -f /etc/resolv.conf)"
mount --bind "$PWD/nsswitch.conf" /etc/nsswitch.conf
# Keep Wine's lookup of the local hostname inside this private namespace.
hosts=$(mktemp "${XDG_RUNTIME_DIR:-/tmp}/byonix-hosts.XXXXXXXX")
trap 'unlink "$hosts"' EXIT
node=$(cat /proc/sys/kernel/hostname)
[[ "$node" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]{0,252}$ ]] || node=localhost
printf '127.0.0.1 localhost %s\n::1 localhost ip6-localhost\n' "$node" >"$hosts"
mount --bind "$hosts" /etc/hosts
unlink "$hosts"
trap - EXIT
"${BYONIX_SING_BOX:?missing sing-box}" run -c "${BYONIX_TUNNEL_CONFIG:-$PWD/tunnel.json}" &
tunnel=$!
for i in {1..600}; do
    if ! kill -0 "$tunnel" 2>/dev/null; then break; fi
    if ip link show ss13tun &>/dev/null && ss -Hln "sport = :${BYONIX_RELAY_PORT:?}" | grep -q 127.0.0.1; then break; fi
    sleep .05
done
kill -0 "$tunnel"
ip route replace default dev ss13tun
"${BYONIX_PYTHON:?}" -B "$PWD/../byonix24.py" online
if [[ ${BYONIX_ONLINE_VIEW:-} == chromium ]]; then
    "${BYONIX_PYTHON:?}" -B "$PWD/../native_session.py" mount-online
fi
setpriv --no-new-privs --inh-caps=-all --ambient-caps=-all --bounding-set=-all "$@"
