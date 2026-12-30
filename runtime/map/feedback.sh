#!/bin/bash
# Keep the previous cached renderer usable during an upgrade.
set -euo pipefail
umask 077
mods=$(cd "$(dirname "$0")/../payload/map" && pwd)
cd "$1"
test -x tiled/bin/wine
test ! -e responsive
test ! -L responsive
dir=$(mktemp -d .feedback-stage-XXXXXX)
cp -a --reflink=auto tiled/. "$dir/"
install -m755 "$mods/win32u-feedback.so" "$dir/lib/wine/x86_64-unix/win32u.so"
test -f "$dir/lib/wine/x86_64-unix/ntdll.so"
test -e "$dir/lib/wine/i386-windows/kernel32.dll"
test -e "$dir/share/wine/wine.inf"
mv -T "$dir" responsive
