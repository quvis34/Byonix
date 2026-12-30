#!/bin/bash
set -euo pipefail
umask 077
mods=$(cd "$(dirname "$0")/../payload/map" && pwd)
cd "$1"
test -x render23/bin/wine
test ! -e render26
test ! -L render26
dir=$(mktemp -d .controls-stage-XXXXXX)
cp -a --reflink=auto render23/. "$dir/"
install -m755 "$mods/winex11-controls.so" "$dir/lib/wine/x86_64-unix/winex11.so"
test -e "$dir/lib/wine/i386-windows/kernel32.dll"
test -e "$dir/share/wine/wine.inf"
mv -T "$dir" render26
