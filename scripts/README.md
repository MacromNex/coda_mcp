# CODA MCP Scripts

Clean, self-contained scripts extracted from CODA use cases for MCP integration.

## Overview

This directory contains three standalone scripts that provide CODA (Chromatin Occupancy from DNA Activity) functionality for DNA sequence analysis and design. Each script is designed to work independently with minimal dependencies and comprehensive error handling.

## Scripts

### 1. coda_model_inference.py
**Purpose:** Predict DNA sequence activity using pre-trained CODA models

**Features:**
- Load pre-trained CODA models (.tar.gz format)
- Predict activity for K562, HepG2, SKNSH cell types
- Support for batch processing and reverse complement averaging
- Handle multiple input formats (FASTA, text files)

**Usage:**
```bash
# Basic inference (uses the exclusive GPU queue)
CODA_BODA_PYTHON=./env_py3.7/bin/python bash examples/run_gpu_with_env.sh \
    scripts/coda_model_inference.py \
    --model-path models/coda_model.tar.gz \
    --input sequences.txt \
    --output predictions.csv

# Validate sequences only
CODA_BODA_PYTHON=./env_py3.7/bin/python bash examples/run_gpu_with_env.sh \
    scripts/coda_model_inference.py \
    --model-path dummy.model \
    --sequences "ATCGATCGATCG" \
    --validate-only
```

### 2. coda_sequence_generation.py
**Purpose:** Generate optimized DNA sequences targeting specific cell types

**Features:**
- Multiple generation algorithms (FastSeqProp, SimulatedAnnealing, MockGeneration)
- Target specific cell types (K562, HepG2, SKNSH)
- Energy-based sequence filtering
- GC content optimization

**Usage:**
```bash
# Generate sequences with mock algorithm
./env_py3.7/bin/python scripts/coda_sequence_generation.py \
    --algorithm MockGeneration \
    --length 200 \
    --n-proposals 100 \
    --target-feature 0

# Use real algorithms (requires BODA; length is 200 for the pinned model)
CODA_BODA_PYTHON=./env_py3.7/bin/python bash examples/run_gpu_with_env.sh \
    scripts/coda_sequence_generation.py \
    --model-path models/coda_model.tar.gz \
    --algorithm FastSeqProp \
    --length 200 \
    --output generated_sequences.csv
```

### 3. coda_model_training.py
**Purpose:** Train CODA models on MPRA datasets

**Features:**
- Train BassetBranched models on MPRA data
- Mock training mode for testing
- Early stopping and model checkpointing
- Comprehensive data validation

**Usage:**
```bash
# Real training (requires BODA and training data)
./env_py3.7/bin/python scripts/coda_model_training.py \
    --data-file examples/data/training/minimal_train.tsv \
    --output-dir models/new_model \
    --training-mode real

# Mock training for testing
./env_py3.7/bin/python scripts/coda_model_training.py \
    --data-file dummy_data.tsv \
    --output-dir test_output \
    --training-mode mock
```

## Configuration

Each script can be configured using JSON files in the `configs/` directory:

- `configs/coda_inference_config.json` - Inference parameters
- `configs/coda_generation_config.json` - Generation algorithms and parameters
- `configs/coda_training_config.json` - Training hyperparameters

**Example with config file:**
```bash
./env_py3.7/bin/python scripts/coda_model_inference.py \
    --config configs/coda_inference_config.json \
    --model-path model.tar.gz \
    --input sequences.txt
```

## Dependencies

### Core Requirements (always needed)
```
numpy
pandas
torch
```

### Optional Requirements (for full functionality)
```
boda2              # For real BODA model operations
pytorch-lightning  # For training functionality
```

### Dependency Handling
- **Lazy Loading:** BODA libraries are only imported when needed
- **Fail Closed:** Real algorithms return a clear error when BODA is unavailable
- **Explicit Mock Mode:** Mock generation/training only runs when requested by name

## Shared Library

The `lib/` directory contains shared utilities to eliminate code duplication:

- `lib/boda_utils.py` - Common BODA environment setup and validation functions

## Installation and Setup

1. **Basic Setup (for testing):**
   ```bash
   pip install numpy pandas torch
   ```

2. **Full Setup (for production):**
   ```bash
   # Install BODA dependencies (if available)
   pip install pytorch-lightning

   # Set up BODA environment
   # (Depends on your BODA installation)
   ```

3. **Verify Installation:**
   ```bash
   ./env/bin/python scripts/coda_sequence_generation.py --algorithm MockGeneration --length 50
   ```

## Error Handling

All scripts provide comprehensive error handling:

- **Missing Files:** Clear messages for missing models or data files
- **Invalid Sequences:** Validation with detailed error reporting
- **Dependency Issues:** Explicit errors for unavailable real BODA components
- **Configuration Errors:** Informative messages about parameter issues

## Testing

### Quick Tests
```bash
# Test all scripts can run
./env_py3.7/bin/python scripts/coda_model_inference.py --help
./env_py3.7/bin/python scripts/coda_sequence_generation.py --help
./env_py3.7/bin/python scripts/coda_model_training.py --help

# Test mock functionality
./env_py3.7/bin/python scripts/coda_sequence_generation.py --algorithm MockGeneration --length 100
./env_py3.7/bin/python scripts/coda_model_inference.py --sequences "ATCG" --validate-only
```

### Validation Mode
All scripts support `--validate-only` mode for testing without full execution:

```bash
./env_py3.7/bin/python scripts/coda_model_training.py --data-file test.tsv --output-dir tmp --validate-only
```

## Integration Notes

These scripts are designed to be easily integrated into MCP servers:

1. **Function Mapping:** Each script maps to a specific MCP function
2. **Parameter Conversion:** CLI arguments easily convert to function parameters
3. **Return Values:** Structured outputs suitable for JSON responses
4. **Error Handling:** Consistent error formats for MCP error responses

## Troubleshooting

### Common Issues

1. **"BODA libraries not available"**
   - Use the explicitly named `MockGeneration` algorithm only for workflow tests
   - Use validation mode: `--validate-only` for testing

2. **"Model file not found"**
   - Check model path exists
   - For testing, use dummy path with `--validate-only`

3. **"Invalid sequence characters"**
   - Ensure sequences contain only A, T, C, G, N
   - Check for proper file formatting

### Getting Help

Each script provides detailed help:
```bash
./env_py3.7/bin/python scripts/[script_name].py --help
```

For detailed documentation, see `reports/step5_scripts.md`.

## Development

### Adding New Features

1. Update the appropriate script in `scripts/`
2. Add new parameters to corresponding config file in `configs/`
3. Update this README with usage examples
4. Add tests to verify functionality

### Code Organization

- **Main Functions:** Core logic for each operation
- **Utility Functions:** Helper functions for validation and processing
- **CLI Interface:** Command-line argument parsing and execution
- **Configuration:** JSON-based parameter management

### Best Practices

- Keep functions focused and modular
- Provide comprehensive error handling
- Include docstrings for all functions
- Test with both mock and real data
- Update configuration files for new parameters
