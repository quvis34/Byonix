#!/bin/bash
# Needs meson, ninja, glslangValidator, Python Mako and i686-w64-mingw32-g++.
# No automatic download. Supply a clean, recursive v3.1.1 checkout and a new build path.
set -euo pipefail
here=$(dirname "$(realpath "$0")")
source=$(realpath "${1:?DXVK checkout missing}")
out=$(realpath -m "${2:?new build directory missing}")
test "$(git -C "$source" rev-parse HEAD)" = b1a1c99ab52b687cf950d62c88bc2fa316b41663
# Archive reads pinned objects, never the working tree.
test -z "$(git -C "$source" submodule status --recursive | grep -v '^ ' || :)"
mkdir "$out"
mkdir "$out/src"
git -C "$source" archive HEAD | tar -xf - -C "$out/src"
for dir in include/native/directx include/spirv include/vulkan subprojects/dxbc-spirv subprojects/dxbc-spirv/submodules/spirv_headers subprojects/libdisplay-info; do
    git -C "$source/$dir" archive HEAD | tar -xf - -C "$out/src/$dir"
done
(cd "$out/src"; patch -p1 < "$here/../patches/dxvk-byonix.patch")
meson setup --cross-file "$out/src/build-win32.txt" --buildtype=release -Denable_d3d10=false -Denable_d3d11=false -Denable_d3d8=false -Denable_dxgi=false -Dstrip=true "$out/bin" "$out/src"
ninja -C "$out/bin" -j"${JOBS:-3}" src/d3d9/d3d9.dll
i686-w64-mingw32-strip --strip-unneeded -o "$out/d3d9.dll" "$out/bin/src/d3d9/d3d9.dll"
sha256sum "$out/d3d9.dll"
