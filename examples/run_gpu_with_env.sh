#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PYTHON="${CODA_BODA_PYTHON:-$PROJECT_ROOT/env_py3.7/bin/python}"
SCHEDULER="${CODA_GPU_SCHEDULER:-/data1024/macromnex/runtime/gpu/with_gpu.py}"
SCHEDULER_PYTHON="${CODA_SCHEDULER_PYTHON:-python3}"
PROFILE="${CODA_GPU_PROFILE:-coda_mcp}"

if [[ ! -x "$PYTHON" ]]; then
    echo "BODA Python not found at $PYTHON. Run bash quick_setup.sh first." >&2
    exit 1
fi
if [[ ! -f "$SCHEDULER" ]]; then
    echo "GPU scheduler not found at $SCHEDULER." >&2
    exit 1
fi
if [[ $# -eq 0 ]]; then
    echo "Usage: $0 <script.py> [args...]" >&2
    exit 2
fi

export CODA_USE_GPU=1
export CODA_GPU_SCHEDULER_ACTIVE=1
exec "$SCHEDULER_PYTHON" "$SCHEDULER" run \
    --project coda_mcp \
    --profile "$PROFILE" \
    --priority P0 \
    --timeout "${CODA_GPU_TIMEOUT:-1800}" \
    -- "$PYTHON" "$@"
