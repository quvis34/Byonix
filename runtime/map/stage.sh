#!/bin/bash
# Keep the signed build's Windows libraries in the existing compressed bundle.
set -euo pipefail
umask 077
mods=$(cd "$(dirname "$0")/../payload/map" && pwd)
base=$1
cd "$base"
test -x runtime/bin/wine
test ! -e render
work=$(mktemp -d .stage-XXXXXX)
mkdir -p "$work/lib/wine/x86_64-unix"
cp -pR runtime/bin "$work/"
for x in runtime/lib/wine/x86_64-unix/*; do
    name=$(basename "$x")
    case "$name" in
      *.a) continue ;;
      winex11.so|win32u.so) cp -p "$mods/$name" "$work/lib/wine/x86_64-unix/" ;;
      ntdll.so|wine|wine-preloader) cp -p "$x" "$work/lib/wine/x86_64-unix/" ;;
      *) ln -s "../../../../$x" "$work/lib/wine/x86_64-unix/$name";;
    esac
done
ln -s ../runtime/share "$work/share"
for a in x86_64-windows i386-windows; do ln -s "../../../runtime/lib/wine/$a" "$work/lib/wine/$a"; done
test -e "$work/lib/wine/i386-windows/kernel32.dll"
test -e "$work/lib/wine/x86_64-unix/winepulse.so"
mv -T "$work" render
