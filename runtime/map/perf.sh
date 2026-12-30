#!/bin/bash
set -euo pipefail
umask 077
mods=$(cd "$(dirname "$0")/../payload/map" && pwd)
cd "$1"
test -x input2/bin/wine
test ! -e render23
test ! -L render23
dir=$(mktemp -d .perf-stage-XXXXXX)
cp -a --reflink=auto input2/. "$dir/"
install -m755 "$mods/winex11-perf.so" "$dir/lib/wine/x86_64-unix/winex11.so"
test -e "$dir/lib/wine/i386-windows/kernel32.dll"
test -e "$dir/share/wine/wine.inf"
mv -T "$dir" render23
