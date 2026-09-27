#!/bin/bash
# Quick setup script for CODA MCP (boda2)
# Computational Optimization of DNA Activity - comprehensive MCP for DNA design

set -e
cd "$(dirname "$0")"

echo "Setting up CODA MCP..."

# Create main conda/mamba environment with Python 3.10
(command -v mamba >/dev/null 2>&1 && mamba create -p ./env python=3.10 -y) || \
(command -v conda >/dev/null 2>&1 && conda create -p ./env python=3.10 -y) || \
(echo "Warning: Neither mamba nor conda found, creating venv instead" && python3 -m venv ./env)

# Create secondary Python 3.7 environment for boda2 compatibility
(command -v mamba >/dev/null 2>&1 && mamba create -p ./env_py3.7 python=3.7.12 -y) || \
(command -v conda >/dev/null 2>&1 && conda create -p ./env_py3.7 python=3.7.12 -y) || \
(echo "Warning: Neither mamba nor conda found, creating venv_py3.7 instead" && python3.7 -m venv ./env_py3.7 || python3 -m venv ./env_py3.7)

# Install MCP dependencies in main environment
./env/bin/pip install --ignore-installed fastmcp loguru click pandas numpy tqdm

# Install PyTorch in Python 3.7 environment
./env_py3.7/bin/pip install torch==1.13.1 torchvision==0.14.1 torchaudio==0.13.1 --index-url https://download.pytorch.org/whl/cpu

# Install boda2 requirements
if [ -f repo/boda2/requirements.txt ]; then
    ./env_py3.7/bin/pip install -r repo/boda2/requirements.txt
fi

echo "Setup complete for CODA MCP!"
echo "To activate main env: conda activate ./env"
echo "To activate boda2 env: conda activate ./env_py3.7"
