#!/bin/bash
set -euo pipefail
umask 077
mods=$(cd "$(dirname "$0")/../payload/map" && pwd)
cd "$1"
test -x responsive/bin/wine
test ! -e input2
test ! -L input2
dir=$(mktemp -d .input-stage-XXXXXX)
cp -a --reflink=auto responsive/. "$dir/"
install -m755 "$mods/winex11-input.so" "$dir/lib/wine/x86_64-unix/winex11.so"
test -e "$dir/lib/wine/i386-windows/kernel32.dll"
test -e "$dir/share/wine/wine.inf"
mv -T "$dir" input2
