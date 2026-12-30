#!/bin/bash
# New tree only. Never replace a mapped Wine library underneath a live process.
set -euo pipefail
umask 077
mods=$(cd "$(dirname "$0")/../payload/map" && pwd)
cd "$1"
test -x render/bin/wine
test ! -e tiled
test ! -L tiled
dir=$(mktemp -d .cache-stage-XXXXXX)
cp -a --reflink=auto render/. "$dir/"
module=lib/wine/x86_64-unix/winex11.so
install -m755 "$mods/winex11-cache.so" "$dir/$module"
test -f "$dir/lib/wine/x86_64-unix/ntdll.so"
test -e "$dir/lib/wine/i386-windows/kernel32.dll"
test -e "$dir/share/wine/wine.inf"
mv -T "$dir" tiled
