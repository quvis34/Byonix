#!/bin/sh
set -eu

exec "${BYONIX_PYTHON:-python3}" -B "$(dirname "$0")/runtime/setup_byonix.py" "$@"
