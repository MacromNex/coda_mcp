#!/bin/bash
# Wrapper script to run CODA examples with proper environment setup

# Set library path to include conda environment libraries
export LD_LIBRARY_PATH="$(pwd)/env_py3.7/lib:$LD_LIBRARY_PATH"

# Run the command with Python from env_py3.7
./env_py3.7/bin/python "$@"