#!/bin/sh
set -eu

script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if [ -n "${PYTHON:-}" ]; then
    interpreter=$PYTHON
elif command -v python3 >/dev/null 2>&1; then
    interpreter=python3
elif command -v python >/dev/null 2>&1; then
    interpreter=python
else
    printf '%s\n' 'CPython was not found. Set PYTHON to the interpreter used for your SDK.' >&2
    exit 1
fi

export PYTHONPATH="${script_dir}/..${PYTHONPATH:+:${PYTHONPATH}}"
exec "$interpreter" "$script_dir/download_revo3_fingertip_sdk.py" "$@"
