#!/bin/sh
set -eu
cd "$(dirname "$0")"
backend=mlx
if [ "${1:-}" = torch ]; then backend=torch; shift; fi
exec uv run --no-project --python 3.12 --with-requirements "$backend.txt" python speak.py "$backend" "$@"
