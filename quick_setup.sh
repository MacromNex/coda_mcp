#!/bin/bash
# Reproducible local setup for CODA MCP. Run with: bash quick_setup.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

CODA_UPSTREAM_URL="${CODA_UPSTREAM_URL:-https://github.com/sjgosai/boda2.git}"
CODA_UPSTREAM_COMMIT="${CODA_UPSTREAM_COMMIT:-d74deca7a754f98f5dfefc1fd3f4506fed764947}"
CODA_TORCH_INDEX_URL="${CODA_TORCH_INDEX_URL:-https://download.pytorch.org/whl/cu117}"
PKG_MGR="${PKG_MGR:-}"

if [[ -z "$PKG_MGR" ]]; then
    if command -v mamba >/dev/null 2>&1; then
        PKG_MGR=mamba
    elif command -v conda >/dev/null 2>&1; then
        PKG_MGR=conda
    fi
fi

create_env() {
    local prefix="$1" python_version="$2"
    if [[ -x "$prefix/bin/python" ]]; then
        return
    fi
    if [[ -n "$PKG_MGR" ]]; then
        "$PKG_MGR" create -y -p "$prefix" "python=$python_version"
    elif [[ "$python_version" == "3.10" ]]; then
        python3 -m venv "$prefix"
    else
        echo "Python $python_version environment requires mamba, conda, or python$python_version." >&2
        exit 1
    fi
}

create_env "$SCRIPT_DIR/env" "3.10"
create_env "$SCRIPT_DIR/env_py3.7" "3.7.12"

./env/bin/python -m pip install --upgrade pip
./env/bin/python -m pip install -r requirements-mcp.txt

./env_py3.7/bin/python -m pip install --upgrade pip==21.3.1
./env_py3.7/bin/python -m pip install \
    torch==1.13.1+cu117 torchvision==0.14.1+cu117 torchaudio==0.13.1+cu117 \
    --index-url "$CODA_TORCH_INDEX_URL"

if [[ ! -d repo/boda2/.git ]]; then
    mkdir -p repo
    git clone "$CODA_UPSTREAM_URL" repo/boda2
fi
git -C repo/boda2 fetch --all --tags
git -C repo/boda2 checkout --detach "$CODA_UPSTREAM_COMMIT"
test "$(git -C repo/boda2 rev-parse HEAD)" = "$CODA_UPSTREAM_COMMIT"

./env_py3.7/bin/python -m pip install --no-cache-dir -r repo/boda2/requirements.txt
./env_py3.7/bin/python -m pip install -e repo/boda2
./env_py3.7/bin/python -m pip install \
    lightning-cloud==0.5.37 lightning-utilities==0.9.0

./env/bin/python -c "import fastmcp; print('MCP environment OK')"
./env_py3.7/bin/python -c "import boda, torch; print('CODA environment OK', torch.__version__)"
echo "Setup complete. Run: ./env/bin/python src/server.py"
