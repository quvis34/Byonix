#!/bin/bash
# Rebuild from the previously downloaded and signed upstream Wine source.
set -euo pipefail
cd "$(dirname "$0")/.."
base=$PWD
cd "${BYONIX_WINE_SOURCE:-$base/vendor}"
echo 'b3eeee8837383b3eefb65e5b95851a2568d1dc54702cb100207dd0082b1a227f  wine/wine-11.23.tar.xz' | sha256sum -c
mkdir -p build
work=$(mktemp -d "$PWD/build/byonix.XXXXXX")
gpg --dearmor --output "$work/public.gpg" wine/winekey.asc
gpgv --keyring "$work/public.gpg" --status-fd=1 wine/wine-11.23.tar.xz.sign wine/wine-11.23.tar.xz |
    grep -F 'VALIDSIG DA23579A74D4AD9AF9D3F945CEFAC8EAAF17519D '
tar -C "$work" -xf wine/wine-11.23.tar.xz
for p in visible dpi monitor ratio; do patch -d "$work/wine-11.23" -p1 < "$base/patches/wine/$p.patch"; done
mkdir "$work/out"
cd "$work/out"
../wine-11.23/configure --prefix=/usr --libdir=/usr/lib --disable-tests --enable-archs=x86_64,i386 --enable-build-id CFLAGS='-O2 -g0'
nice -n 10 make -j3 server/wineserver dlls/win32u/win32u.so
i686-w64-mingw32-gcc -Os -s -Wall "$base/src/native/desktop.c" -o byonix-desktop.exe -luser32
i686-w64-mingw32-gcc -Os -s -Wall "$base/src/native/panels.c" -o byonix-panels.exe -luser32
cp dlls/win32u/win32u.so base-win32u.so
patch -d "$work/wine-11.23" -p1 < "$base/patches/map/render.patch"
nice -n 10 make -j2 dlls/win32u/win32u.so dlls/winex11.drv/winex11.so
echo "Build directory $PWD"
sha256sum server/wineserver base-win32u.so dlls/winex11.drv/winex11.so dlls/win32u/win32u.so byonix-*.exe
cp dlls/winex11.drv/winex11.so winex11-direct.so
patch -d "$work/wine-11.23" -p1 < "$base/patches/map/cache.patch"
nice -n 10 make -j2 dlls/winex11.drv/winex11.so
cp dlls/winex11.drv/winex11.so winex11-cache.so
sha256sum winex11-direct.so winex11-cache.so
patch -d "$work/wine-11.23" -p1 < "$base/patches/map/feedback.patch"
nice -n 10 make -j3 dlls/win32u/win32u.so
cp dlls/win32u/win32u.so win32u-feedback.so
sha256sum win32u-feedback.so
patch -d "$work/wine-11.23" -p1 < "$base/patches/map/input.patch"
nice -n 10 make -j3 dlls/winex11.drv/winex11.so
cp dlls/winex11.drv/winex11.so winex11-input.so
sha256sum winex11-input.so
patch -d "$work/wine-11.23" -p1 < "$base/patches/map/perf.patch"
nice -n 10 make -j3 dlls/winex11.drv/winex11.so
cp dlls/winex11.drv/winex11.so winex11-perf.so
sha256sum winex11-perf.so
patch -d "$work/wine-11.23" -p1 < "$base/patches/map/controls.patch"
nice -n 10 make -j3 dlls/winex11.drv/winex11.so
cp dlls/winex11.drv/winex11.so winex11-controls.so
sha256sum winex11-controls.so
