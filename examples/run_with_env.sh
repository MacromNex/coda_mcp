#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PYTHON="${CODA_BODA_PYTHON:-$PROJECT_ROOT/env_py3.7/bin/python}"

if [[ ! -x "$PYTHON" ]]; then
    echo "BODA Python not found at $PYTHON. Run bash quick_setup.sh first." >&2
    exit 1
fi

export LD_LIBRARY_PATH="$PROJECT_ROOT/env_py3.7/lib:${LD_LIBRARY_PATH:-}"
exec "$PYTHON" "$@"
