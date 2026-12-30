#!/bin/bash
# Smoke test of a new install. Never reuse the player's Wine prefix or X socket.
set -euo pipefail
export PROJECT="$(cd "$(dirname "$0")/.." && pwd)" SOURCES="$(realpath "${1:?pass the folder with BYOND, VC and sing-box files}")"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp/Player 1" XDG_DATA_HOME="$tmp/Данные" XDG_RUNTIME_DIR="$tmp/run"
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY DBUS_SESSION_BUS_ADDRESS WINEPREFIX WINELOADER WINESERVER PYTHONPATH XDG_CONFIG_HOME XDG_CACHE_HOME
mkdir -m700 "$HOME" "$XDG_RUNTIME_DIR"
unshare --map-current-user --net --pid --mount --fork --mount-proc --kill-child --keep-caps bash -ec '
ip link set lo up
exec setpriv --no-new-privs --inh-caps=-all --ambient-caps=-all --bounding-set=-all xvfb-run -a bash -se
' <<'TEST'
"$PROJECT/install.sh" --offline --sources "$SOURCES"
desktop-file-validate "$XDG_DATA_HOME/applications/byonix.desktop"
cd "$XDG_DATA_HOME/byonix/app"
python3 -B - <<'PY'
import engine,launch,connection,main,native_session,byonix24
assert native_session.ready()
assert byonix24.valid(engine.BASE/'vulkan/d3d9.dll',byonix24.BUILT)
assert main.ICON.is_file() and (main.ASSETS/'tick.svg').is_file()
assert (engine.BASE/'licenses/NOTICE.md').is_file()
assert not (engine.BASE/'map').exists()
assert not (engine.BASE/'native/chromium.cpp').exists()
for mode in (1,2):
    checks=launch.status(mode)['checks']
    assert all(v for k,v in checks.items() if k != connection.LABEL and not k.startswith('Локальный сервер'))
assert connection.direct()
assert 'sing-box' not in launch.status(1)['checks']
(engine.DATA/connection.FILE).unlink()
try:launch.start(1,"byond://station.example:1234")
except RuntimeError as err:assert "SOCKS5" in str(err)
else:raise AssertionError
PY
"$HOME/.local/bin/byonix" &
ui=$!
for i in {1..100}; do test ! -S "$XDG_RUNTIME_DIR/byonix.sock" || break; sleep .1; done
test -S "$XDG_RUNTIME_DIR/byonix.sock"
kill "$ui"
wait "$ui" || true
TEST
