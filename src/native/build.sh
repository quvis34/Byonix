#!/bin/bash
# SDK header is a build dependency only. Never copy a loader into the BYOND installation.
set -euo pipefail
umask 077
sdk=$(realpath "$1")
cd "$(dirname "$0")"
echo "a570cb0767db31c525040c4f889aa32cedbd71ff92d5fc2e0e98b85f9530d44b  $sdk" | sha256sum -c
out=$(mktemp -d)
unzip -p "$sdk" build/native/include/WebView2.h > "$out/WebView2.h"
echo '#include <eventtoken.h>' > "$out/EventToken.h"
python3 interfaces.py "$out/WebView2.h" > "$out/base.inc"
i686-w64-mingw32-g++ -std=c++17 -O2 -s -I"$out" -static -shared adapter.cpp adapter.def \
  -luser32 -lole32 -luuid -Wl,--kill-at,--enable-stdcall-fixup,--no-insert-timestamp -o "$out/ByonixView.dll"
g++ -std=c++20 -O2 -fPIC -Wall chromium.cpp $(pkg-config --libs --cflags Qt6WebEngineWidgets xcb) -o "$out/ByonixChromium"
sha256sum "$out/ByonixChromium" "$out/ByonixView.dll"
