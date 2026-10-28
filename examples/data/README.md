# CODA MCP Demo Data

This directory contains demo datasets for testing and demonstrating the CODA MCP tools.

## Directory Structure

```
examples/data/
├── training/           # Training data for model development
├── inference/          # Test sequences for model inference
├── generation/         # Configuration files for sequence generation
├── samples/           # Quick test samples for demos
└── README.md          # This file
```

## File Descriptions

### Training Data (`training/`)

- **`minimal_train.tsv`** - Schema-valid upstream MPRA smoke fixture
  - Format: sequence, chr, data_project, three log2FC and three lfcSE columns
  - Source: Derived from the official MPRA dataset for regression tests
  - Use: One-epoch real-training smoke tests only, not scientific evaluation

- **`example_SKNSH_sample.tsv`** - Legacy single-activity sample (1000 sequences)
  - Format: sequence, activity (log2FC values)
  - Source: Real MPRA data from CODA repository
  - Use: Exploratory inspection; not accepted by the pinned real-training schema

- **`dummy_train.tsv`** - Synthetic training data
  - Format: Sequence, Random/Fake Score
  - Source: CODA repository dummy data
  - Use: Testing training workflows

- **`dummy_val.tsv`** - Synthetic validation data
  - Format: Sequence, Random/Fake Score
  - Source: CODA repository dummy data
  - Use: Model validation during training

- **`dummy_test.tsv`** - Synthetic test data
  - Format: Sequence, Random/Fake Score
  - Source: CODA repository dummy data
  - Use: Final model evaluation

### Inference Data (`inference/`)

- **`sample_sequences.txt`** - Test sequences for batch inference
  - Format: One DNA sequence per line
  - Length: ~200bp regulatory sequences
  - Use: Testing model inference tools

### Generation Data (`generation/`)

- **`target_features.txt`** - Cell type targets for sequence generation
  - Format: feature_index:description
  - Features: K562, HepG2, SKNSH cell lines
  - Use: Configuring generation algorithms

### Sample Data (`samples/`)

- **`quick_test_sequences.fasta`** - Quick test sequences in FASTA format
  - Format: Standard FASTA with activity annotations
  - Sequences: 3 sequences with different activity levels
  - Use: Quick testing of all tools

## Data Sources

All data derived from the CODA (Computational Optimization of DNA Activity) repository:
- **Real Data**: SKNSH example data from published MPRA experiments
- **Synthetic Data**: Dummy sequences for testing workflows
- **Annotations**: Activity values represent log2 fold-change in reporter assays

## Usage Examples

### Training a Model
```bash
bash examples/run_with_env.sh examples/scripts/model_training.py \
    --data-file examples/data/training/minimal_train.tsv \
    --output-dir results/training \
    --max-epochs 1
```

### Running Inference
```bash
bash examples/run_with_env.sh examples/scripts/model_inference.py \
    --model-path path/to/trained/model.pt \
    --input-file examples/data/inference/sample_sequences.txt \
    --output-file results/predictions.csv
```

### Generating Sequences
```bash
bash examples/run_with_env.sh examples/scripts/sequence_generation.py \
    --model-path path/to/trained/model.pt \
    --algorithm FastSeqProp \
    --target-feature 0 \
    --output-file results/generated_sequences.csv
```

## Data Format Requirements

### Training Data
- **Required columns**: `sequence`, `chr`, `data_project`,
  `K562_log2FC`, `HepG2_log2FC`, `SKNSH_log2FC`,
  `K562_lfcSE`, `HepG2_lfcSE`, `SKNSH_lfcSE`
- **Sequence format**: DNA sequences (A, T, C, G)
- **Activity format**: Numerical values (log2 fold-change recommended)

### Inference Data
- **Format**: Text file with one sequence per line, or FASTA format
- **Sequence requirements**: Valid DNA sequences
- **Length**: Recommended 150-600 bp for best model performance

### Generation Configuration
- **Target features**: Integer indices (0=K562, 1=HepG2, 2=SKNSH)
- **Sequence length**: Configurable (default 200bp)
- **Output format**: CSV with sequences and energy scores

## Notes

- All sequences should contain only valid DNA nucleotides (A, T, C, G)
- Activity values in training data represent experimental measurements
- Dummy data is provided for testing workflows without real experimental data
- File sizes are kept reasonable for quick testing and demonstration purposes
