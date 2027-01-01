#!/bin/bash
# Build the bundled Wine compatibility shim that hides /dev/ntsync.
set -euo pipefail
cd "$(dirname "$0")/.."
out=${1:-runtime/payload/libbyonix-nosync.so}
mkdir -p "$(dirname "$out")"
gcc -shared -fPIC -O2 -Wall -Wextra -Werror -Wl,-z,relro,-z,now \
    src/native/no_ntsync.c -o "$out"
chmod 755 "$out"
sha256sum "$out"
