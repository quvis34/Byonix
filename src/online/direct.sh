#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
# Share the host network, but keep the private Wine mounts and PID namespace.
"$1" -B "$PWD/../byonix24.py" online
if [[ ${BYONIX_ONLINE_VIEW:-} == chromium ]]; then
    "$1" -B "$PWD/../native_session.py" mount-online
fi
setpriv --no-new-privs --inh-caps=-all --ambient-caps=-all --bounding-set=-all "$@"
