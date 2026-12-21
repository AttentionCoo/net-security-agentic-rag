#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
python="$root/model/.venv/bin/python"
if [ ! -x "$python" ]; then
    python=python3.12
fi
exec "$python" "$root/run.py" "$@"
