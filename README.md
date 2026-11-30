# CODA MCP Server

**CODA (Computational Optimization of DNA Activity)** - A comprehensive MCP (Model Context Protocol) server for DNA sequence analysis, optimization, and regulatory element design using Bayesian optimization frameworks.

## Quick Start with Docker

### Approach 1: Pull Pre-built Image from GitHub
```bash
docker pull ghcr.io/macromnex/coda_mcp:latest
claude mcp add coda -- docker run -i --rm --user `id -u`:`id -g` --gpus all --ipc=host -v `pwd`:`pwd` ghcr.io/macromnex/coda_mcp:latest
```

### Approach 2: Build Docker Image Locally
```bash
git clone https://github.com/MacromNex/coda_mcp.git
cd coda_mcp
docker build -t coda_mcp:latest .
claude mcp add coda -- docker run -i --rm --user `id -u`:`id -g` --gpus all --ipc=host -v `pwd`:`pwd` coda_mcp:latest
```

**Note:** Run from your project directory; `` `pwd` `` is mounted so the server can read your inputs and write outputs.
Use absolute paths under that directory for input and output files.
The pre-trained Malinois MPRA model is baked into the image at `/app/models/malinois_artifacts__20211113_021200__287348.tar.gz`; pass that path as `model_path`.

## Overview

CODA MCP provides AI assistants with powerful tools for:
- **DNA Activity Prediction**: Predict regulatory activity for DNA sequences across multiple cell types (K562, HepG2, SKNSH)
- **Sequence Generation**: Generate optimized DNA sequences using multiple algorithms (FastSeqProp, Simulated Annealing)
- **Model Training**: Train custom CODA models on MPRA (Massively Parallel Reporter Assay) datasets
- **Job Management**: Track and manage long-running computational tasks

## Quick Start

### 1. Quick Setup

The easiest way to set up the environment is using the provided setup script:

```bash
cd coda_mcp
bash quick_setup.sh
```

This will automatically create both environments and install all dependencies.

### Manual Installation (Alternative)

If you prefer manual installation:

```bash
# Pin the upstream CODA implementation used by this repository
git clone https://github.com/sjgosai/boda2.git repo/boda2
git -C repo/boda2 checkout d74deca7a754f98f5dfefc1fd3f4506fed764947

# Create conda/mamba environments
mamba create -p ./env python=3.10 -y
mamba create -p ./env_py3.7 python=3.7.12 -y

# Install MCP dependencies
./env/bin/pip install -r requirements-mcp.txt

# Install CODA dependencies (legacy environment)
./env_py3.7/bin/pip install torch==1.13.1 torchvision==0.14.1 torchaudio==0.13.1 --index-url https://download.pytorch.org/whl/cpu
./env_py3.7/bin/pip install -r repo/boda2/requirements.txt
./env_py3.7/bin/pip install -e repo/boda2
./env_py3.7/bin/pip install lightning-cloud==0.5.37 lightning-utilities==0.9.0
```

### 2. Quick Test

```bash
# Run the full MCP test suite in the modern environment
./env/bin/python -m pytest -q

# Run the standalone server smoke test in the modern environment
./env/bin/python test_server.py

# Start development server
./env/bin/python -m fastmcp dev src/server.py
```

### 3. Example Usage

```python
# Quick DNA activity prediction
result = predict_dna_activity(
    sequences=["ATCGATCGATCGTAGCTAG", "GGCCAATTCCGGTTAACC"],
    model_path="/data1024/macromnex/evidence/coda_mcp/artifacts/"
               "malinois_artifacts__20211113_021200__287348.tar.gz"
)

# Generate workflow-test sequences (explicit mock algorithm)
sequences = generate_dna_sequences(
    algorithm="MockGeneration",
    length=200,
    n_proposals=10,
    target_feature=0  # K562 cell type
)
```

## Architecture

### Dual Environment System

CODA MCP uses a dual environment architecture to handle Python version compatibility:

- **Main MCP Environment** (`./env`): Python 3.10+ for MCP server and modern frameworks
- **Legacy CODA Environment** (`./env_py3.7`): Python 3.7.12 for BODA library and PyTorch 1.13.1

```
coda_mcp/
├── env/                    # Main MCP environment (Python 3.10)
├── env_py3.7/             # Legacy CODA environment (Python 3.7)
├── src/
│   ├── server.py          # Main MCP server (13 tools)
│   └── jobs/manager.py    # Background job management
├── scripts/               # Clean Python scripts
│   ├── coda_model_inference.py
│   ├── coda_sequence_generation.py
│   ├── coda_model_training.py
│   └── lib/boda_utils.py  # Shared utilities
├── configs/               # JSON configuration files
├── examples/
│   ├── data/             # Demo datasets
│   └── scripts/          # Usage examples
└── tests/                # Test suites
```

### API Design Patterns

**Synchronous APIs** (fast operations < 10 minutes):
- Direct execution with immediate response
- Suitable for small datasets and interactive use
- Examples: `predict_dna_activity()`, `generate_dna_sequences()`

**Submit APIs** (long-running operations > 10 minutes):
- Background execution with job ID tracking
- Status monitoring and result retrieval
- Examples: `submit_dna_activity_prediction()`, `submit_coda_model_training()`

### Step 2: Package Manager Setup

The installation will automatically detect and use `mamba` if available, otherwise fall back to `conda`:

```bash
# Check available package managers
which mamba  # Preferred
which conda  # Fallback
```

### Step 3: Environment Creation

#### Main MCP Environment (Python 3.10)
```bash
mamba create -p ./env python=3.10 -y
```

#### Legacy CODA Environment (Python 3.7)
```bash
mamba create -p ./env_py3.7 python=3.7.12 -y
```

### Step 4: Install Dependencies

#### MCP Dependencies
```bash
./env/bin/pip install loguru click pandas numpy tqdm fastmcp
```

#### CODA Dependencies
```bash
# Install PyTorch 1.13.1 (CPU version)
./env_py3.7/bin/pip install torch==1.13.1 torchvision==0.14.1 torchaudio==0.13.1 --index-url https://download.pytorch.org/whl/cpu

# Install CODA requirements
./env_py3.7/bin/pip install -r repo/boda2/requirements.txt
```

#### GPU Support (Optional)
For CUDA support, replace the PyTorch installation with:
```bash
./env_py3.7/bin/pip install torch==1.13.1 torchvision==0.14.1 torchaudio==0.13.1 --index-url https://download.pytorch.org/whl/cu117
```

### Step 5: Verify Installation

```bash
# Test MCP environment
./env/bin/python -c "import fastmcp; print('MCP environment OK')"

# Test CODA environment
./env_py3.7/bin/python -c "import torch; print(f'PyTorch {torch.__version__} OK')"

# Verify the pinned upstream import
./env_py3.7/bin/python -c "import boda; print('BODA import OK')"
```

## Quick Start

### Running as MCP Server

```bash
# Start the FastMCP server
mamba run -p ./env python -m fastmcp run src/server.py

# Or for development
mamba run -p ./env python -m fastmcp dev src/server.py
```

### Running as Standalone Scripts

#### Model Training
```bash
./env_py3.7/bin/python scripts/coda_model_training.py \
    --data-file examples/data/training/minimal_train.tsv \
    --output-dir results/training \
    --training-mode real \
    --max-epochs 1
```

#### Model Inference
```bash
CODA_BODA_PYTHON=./env_py3.7/bin/python bash examples/run_gpu_with_env.sh \
    scripts/coda_model_inference.py \
    --model-path /data1024/macromnex/evidence/coda_mcp/artifacts/malinois_artifacts__20211113_021200__287348.tar.gz \
    --input examples/data/inference/sample_sequences.txt \
    --output results/predictions.csv
```

#### Sequence Generation
```bash
CODA_BODA_PYTHON=./env_py3.7/bin/python bash examples/run_gpu_with_env.sh \
    scripts/coda_sequence_generation.py \
    --model-path /data1024/macromnex/evidence/coda_mcp/artifacts/malinois_artifacts__20211113_021200__287348.tar.gz \
    --algorithm FastSeqProp \
    --length 200 \
    --n-proposals 2 \
    --output results/generated_sequences.csv
```

## Verified Examples

These examples have been tested and verified to work with the current setup:

### Environment Setup

First, ensure you're using the proper environment wrapper:

```bash
# Invoke through bash so the wrapper works regardless of checkout file mode.
bash examples/run_with_env.sh --version
```

### Example 1: Data Validation

```bash
# Validate training data format and content
bash examples/run_with_env.sh -c "
import pandas as pd
df = pd.read_csv('examples/data/training/minimal_train.tsv', sep='\t')
print(f'Loaded {len(df)} rows with columns: {list(df.columns)}')
print(df.head())
"
# Expected output: one schema-valid MPRA smoke row
```

### Example 2: Model Training (Standalone Script)

```bash
# Real training must use the exclusive GPU queue. This smoke run uses the
# schema-valid fixture and completes in one epoch.
CODA_BODA_PYTHON=./env_py3.7/bin/python bash examples/run_gpu_with_env.sh \
    scripts/coda_model_training.py \
    --data-file examples/data/training/minimal_train.tsv \
    --output-dir results/training \
    --training-mode real \
    --max-epochs 1 \
    --batch-size 2 \
    --accelerator gpu \
    --json
```

### Example 3: Model Inference (Standalone Script)

```bash
# Run real inference with the official Malinois artifact.
CODA_BODA_PYTHON=./env_py3.7/bin/python bash examples/run_gpu_with_env.sh \
    scripts/coda_model_inference.py \
    --model-path /data1024/macromnex/evidence/coda_mcp/artifacts/malinois_artifacts__20211113_021200__287348.tar.gz \
    --input examples/data/inference/sample_sequences.txt \
    --output results/predictions.csv \
    --json
```

### Example 4: Sequence Generation (Standalone Script)

```bash
# Run real FastSeqProp generation with the official Malinois artifact.
CODA_BODA_PYTHON=./env_py3.7/bin/python bash examples/run_gpu_with_env.sh \
    scripts/coda_sequence_generation.py \
    --model-path /data1024/macromnex/evidence/coda_mcp/artifacts/malinois_artifacts__20211113_021200__287348.tar.gz \
    --algorithm FastSeqProp \
    --target-feature 0 \
    --length 200 \
    --n-proposals 2 \
    --energy-threshold -0.3 \
    --output results/generated.csv \
    --json
```

### Troubleshooting

If you encounter issues:

1. **Library Path Errors**: The `examples/run_with_env.sh` wrapper should handle this automatically
2. **Missing FastMCP**: Scripts now work in standalone mode without FastMCP
3. **PyTorch Lightning Import**: Scripts handle both old and new import names
4. **Model Parameter Errors**: Use the pinned BODA commit and `bash quick_setup.sh`

## Usage Examples (MCP Server Mode)

The snippets below run inside an `async` function with an active
`await Client(...)` connection. Use `await client.call_tool(...)` and read
structured values from `result.data`.

### 1. Training a New Model

```python
import asyncio

# `client` is an MCP client connected to src/server.py
result = await client.call_tool("submit_coda_model_training", {
    "data_file": "examples/data/training/minimal_train.tsv",
    "output_dir": "results/my_model",
    "batch_size": 8,
    "max_epochs": 1,
})

print(f"Training submitted: {result.data['status']}, job={result.data['job_id']}")
```

### 2. Batch Sequence Prediction

```python
# Load sequences for prediction
sequences = [
    "CTGTCTGAACAATGTTAGTTTTCAAACATCCAAGATTCCCTCCT...",
    "TAGAACAGTGCCTGACTCAAGCACTCAGATATTCAATCAATGAA...",
    # ... more sequences
]

# Run inference
result = await client.call_tool("predict_dna_activity", {
    "model_path": "/data1024/macromnex/evidence/coda_mcp/artifacts/"
                  "malinois_artifacts__20211113_021200__287348.tar.gz",
    "sequences": sequences,
    "batch_size": 128,
    "use_reverse_complement": True
})

# Access predictions
for pred in result.data['predictions']:
    print(f"Sequence: {pred['sequence'][:50]}...")
    print(f"K562: {pred['K562_prediction']:.3f}")
    print(f"HepG2: {pred['HepG2_prediction']:.3f}")
    print(f"SKNSH: {pred['SKNSH_prediction']:.3f}")
```

### 3. Optimized Sequence Generation

```python
# Generate sequences optimized for K562 cells
result = await client.call_tool("generate_dna_sequences", {
    "algorithm": "FastSeqProp",
    "model_path": "/data1024/macromnex/evidence/coda_mcp/artifacts/"
                  "malinois_artifacts__20211113_021200__287348.tar.gz",
    "target_feature": 0,  # 0=K562, 1=HepG2, 2=SKNSH
    "length": 200,
    "n_proposals": 2,
    "energy_threshold": -0.3,
})

# Get best sequences
sequences = result.data['sequences'][:10]  # Top 10 sequences
for seq in sequences:
    print(f"Sequence: {seq['sequence']}")
    print(f"Energy: {seq['energy']:.3f}")
```

### 4. Background Jobs

```python
# Submit work, then poll and retrieve verified artifacts.
submitted = await client.call_tool("submit_dna_sequence_generation", {
    "algorithm": "MockGeneration",
    "target_feature": 0,
    "length": 200,
    "n_proposals": 2,
    "output_dir": "results/generation",
})
job_id = submitted.data["job_id"]
for _ in range(120):
    status = (await client.call_tool("get_job_status", {"job_id": job_id})).data
    if status["status"] in {"completed", "failed", "cancelled"}:
        break
    await asyncio.sleep(0.5)
else:
    raise TimeoutError(f"Job {job_id} did not finish within 60 seconds")
result = (await client.call_tool("get_job_result", {"job_id": job_id})).data
print(status, result)
```

## Available MCP Tools

### Model Training
- `submit_coda_model_training()` - Train a CNN model for regulatory prediction
- `get_job_status()`, `get_job_result()`, `get_job_log()`, `cancel_job()` - Track training jobs

### Model Inference
- `predict_dna_activity()` - Predict activity for provided sequences or an input file
- `submit_dna_activity_prediction()` - Run prediction as a background job
- `submit_batch_dna_prediction()` - Predict one or more input files

### Sequence Generation
- `generate_dna_sequences()` - Run MockGeneration, FastSeqProp, or SimulatedAnnealing synchronously
- `submit_dna_sequence_generation()` - Run generation as a background job
- `validate_dna_sequences()` - Validate DNA characters and lengths
- `get_coda_info()` - Describe available workflows and cell types

### Job Management
- `list_jobs()` - List persisted jobs, optionally filtered by lifecycle status

## Demo Data

The repository includes comprehensive demo datasets:

```
examples/data/
├── training/           # Training datasets
│   ├── minimal_train.tsv             # Schema-valid real-training smoke fixture
│   ├── example_SKNSH_sample.tsv      # Legacy sample; not full upstream schema
│   ├── dummy_train.tsv               # Synthetic training data
│   ├── dummy_val.tsv                 # Synthetic validation data
│   └── dummy_test.tsv                # Synthetic test data
├── inference/          # Test sequences for inference
│   └── sample_sequences.txt          # Batch inference examples
├── generation/         # Generation configuration
│   └── target_features.txt           # Cell type definitions
└── samples/            # Quick test samples
    └── quick_test_sequences.fasta    # FASTA format examples
```

### Data Format Requirements

#### Training Data (TSV)
```
sequence  chr   data_project  K562_log2FC  HepG2_log2FC  SKNSH_log2FC  K562_lfcSE  HepG2_lfcSE  SKNSH_lfcSE
ATCG...   chr1  UKBB          -0.25        0.45          1.23          0.10        0.10         0.10
```

#### Inference Data (Text/FASTA)
```
ATCGATCGATCGTAGCTAGCACTCTCTTTTGTATCAATCC
TAGAACAGTGCCTGACTCAAGCACTCAGATATTCAATC
```

## Configuration

### Environment Variables

```bash
# Package manager preference
export PKG_MGR=mamba  # or conda

# GPU support
export CUDA_VISIBLE_DEVICES=0  # Use first GPU

# Memory limits
export PYTORCH_CUDA_ALLOC_CONF=max_split_size_mb:512
```

### Performance Tuning

#### Training Configuration
```python
{
    "batch_size": 1024,        # Larger for GPU, smaller for CPU
    "max_epochs": 200,         # Adjust based on dataset size
    "accelerator": "gpu",      # "cpu" if no GPU available
    "precision": "16",         # "32" for CPU or older GPUs
    "devices": 1              # Number of GPUs to use
}
```

#### Generation Parameters
```python
{
    "n_proposals": 1000,       # Number of sequences to generate
    "batch_size": 256,         # GPU memory dependent
    "energy_threshold": -0.5,   # Lower = more stringent
    "max_attempts": 40         # Convergence attempts
}
```

## Troubleshooting

### Common Issues

#### Import Errors
```
ImportError: No module named 'boda'
```
**Solution**: Verify CODA environment installation:
```bash
./env_py3.7/bin/pip install -r repo/boda2/requirements.txt
```

#### CUDA Errors
```
RuntimeError: CUDA out of memory
```
**Solutions**:
- Reduce batch size: `batch_size=64`
- Use CPU: `accelerator="cpu"`
- Enable memory management: `export PYTORCH_CUDA_ALLOC_CONF=max_split_size_mb:512`

#### Environment Activation Issues
```
CommandNotFoundError: Your shell has not been properly configured
```
**Solution**: Use direct execution instead of activation:
```bash
./env/bin/python script.py  # Instead of conda activate
```

### Performance Issues

#### Slow Training
- **Increase batch size** if you have sufficient GPU memory
- **Use GPU acceleration** with `accelerator="gpu"`
- **Enable mixed precision** with `precision="16"`

#### Slow Generation
- **Adjust convergence criteria** with `energy_threshold`
- **Reduce search space** with smaller `n_proposals`
- **Use GPU** for energy function evaluation

### Memory Management

#### For Large Datasets
```python
# Reduce memory usage
config = {
    "batch_size": 64,           # Smaller batches
    "num_workers": 2,           # Fewer data loading workers
    "pin_memory": False,        # Disable memory pinning
}
```

#### For Large Models
```python
# Enable gradient checkpointing
model_config = {
    "use_batch_norm": False,    # Reduce memory overhead
    "linear_dropout_p": 0.2,    # Higher dropout
    "branched_dropout_p": 0.5
}
```

## Development

### Project Structure

```
coda_mcp/
├── README.md                 # This file
├── .pkg_mgr_config          # Package manager configuration
├── env/                     # MCP environment (Python 3.10)
├── env_py3.7/              # CODA environment (Python 3.7)
├── examples/
│   ├── scripts/            # MCP tool implementations
│   │   ├── model_training.py
│   │   ├── model_inference.py
│   │   └── sequence_generation.py
│   └── data/              # Demo datasets
├── repo/
│   └── boda2/             # CODA source code
├── step3_environment.md    # Environment setup report
└── step3_use_cases.md     # Use cases analysis
```

### Adding New Tools

1. Create new script in `examples/scripts/`
2. Import required CODA modules with error handling
3. Use FastMCP decorators for tool functions
4. Add comprehensive docstrings and type hints
5. Include error handling and validation
6. Test with demo data

### Testing

```bash
# Test the maintained MCP tools
./env/bin/python -m pytest -q

# Run a real one-epoch training smoke test through the GPU queue
CODA_BODA_PYTHON=./env_py3.7/bin/python bash examples/run_gpu_with_env.sh \
    scripts/coda_model_training.py \
    --data-file examples/data/training/minimal_train.tsv \
    --output-dir results/training-smoke \
    --training-mode real \
    --max-epochs 1 \
    --batch-size 2 \
    --accelerator gpu \
    --json
```

## Contributing

### Guidelines

1. **Follow dual environment pattern** for any CODA dependencies
2. **Include comprehensive error handling** for all edge cases
3. **Add type hints and docstrings** for all functions
4. **Provide demo data** for new functionality
5. **Test on both CPU and GPU** configurations

### Code Style

- Use FastMCP decorators for all MCP tools
- Return structured JSON responses with status/message/data
- Handle file I/O gracefully with optional parameters
- Include progress reporting for long-running operations

## License

This project integrates with CODA (boda2) which is licensed under the GNU license. Please refer to the original repository for licensing terms.

## Citation

If you use this MCP server in your research, please cite the original CODA paper:

```bibtex
@article{coda2023,
  title={Computational Optimization of DNA Activity},
  author={Authors},
  journal={Journal},
  year={2023}
}
```

## Support

For issues related to:
- **MCP Integration**: Open an issue in this repository
- **CODA Functionality**: Refer to the original [boda2 repository](http://github.com/sjgosai/boda2)
- **Installation Problems**: Check the troubleshooting section above

## Changelog

### v1.0.0
- Initial release with dual environment architecture
- Complete model training, inference, and generation workflows
- Comprehensive demo data and documentation
- FastMCP integration with error handling
- GPU/CPU compatibility and performance optimization
