#!/usr/bin/env python3
"""
Shared BODA utilities for CODA MCP scripts.

This module provides common functionality for BODA environment setup,
validation, and utility functions used across all CODA scripts.
"""

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

# ==============================================================================
# Path Configuration
# ==============================================================================
SCRIPT_DIR = Path(__file__).parent.parent
MCP_ROOT = SCRIPT_DIR.parent

# BODA library path configuration - consistent across scripts
BODA_PATHS = {
    "env_py37": MCP_ROOT / "env_py3.7" / "lib" / "python3.7" / "site-packages",
    "repo": MCP_ROOT / "repo" / "boda2"
}

# ==============================================================================
# BODA Environment Setup
# ==============================================================================
def setup_boda_environment():
    """Set up BODA library path and import core functions."""
    for path_name, path in BODA_PATHS.items():
        if path.exists():
            sys.path.insert(0, str(path))

    try:
        import boda
        from boda.common.utils import load_model, dna2tensor, FlankBuilder
        return {
            "boda": boda,
            "load_model": load_model,
            "dna2tensor": dna2tensor,
            "FlankBuilder": FlankBuilder,
            "available": True
        }
    except ImportError as e:
        return {
            "error": str(e),
            "available": False
        }

# ==============================================================================
# Sequence Validation
# ==============================================================================
def validate_sequences(sequences: List[str]) -> Dict[str, Any]:
    """
    Validate DNA sequences for processing.

    Args:
        sequences: List of DNA sequence strings

    Returns:
        Dictionary with validation results
    """
    results = {
        "status": "success",
        "total_sequences": len(sequences),
        "valid_sequences": 0,
        "invalid_sequences": [],
        "sequence_lengths": {"min": 0, "max": 0, "mean": 0.0},
        "issues": []
    }

    if not sequences:
        results.update({
            "status": "error",
            "message": "No sequences provided"
        })
        return results

    valid_seqs = []
    lengths = []

    for i, seq in enumerate(sequences):
        seq_clean = seq.upper().strip()

        if not seq_clean:
            results["invalid_sequences"].append(
                {
                    "index": i,
                    "sequence": "",
                    "issue": "Empty sequence",
                }
            )
            continue

        # Check for valid DNA characters
        invalid_chars = set(seq_clean) - set('ATCGN')
        if invalid_chars:
            results["invalid_sequences"].append({
                "index": i,
                "sequence": seq[:50] + "..." if len(seq) > 50 else seq,
                "issue": f"Invalid characters: {invalid_chars}"
            })
            continue

        # Check minimum length
        if len(seq_clean) < 10:
            results["issues"].append(f"Sequence {i}: very short ({len(seq_clean)}bp)")

        valid_seqs.append(seq_clean)
        lengths.append(len(seq_clean))

    results.update({
        "valid_sequences": len(valid_seqs),
        "sequence_lengths": {
            "min": min(lengths) if lengths else 0,
            "max": max(lengths) if lengths else 0,
            "mean": sum(lengths) / len(lengths) if lengths else 0.0
        }
    })

    return results

def load_sequences_from_file(file_path: Union[str, Path]) -> List[str]:
    """
    Load DNA sequences from various file formats.

    Args:
        file_path: Path to input file

    Returns:
        List of DNA sequences
    """
    file_path = Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    sequences = []

    # Handle FASTA format
    if file_path.suffix.lower() in ['.fasta', '.fa', '.fas']:
        current_seq = ""
        with open(file_path, 'r') as f:
            for line in f:
                line = line.strip()
                if line.startswith('>'):
                    if current_seq:
                        sequences.append(current_seq)
                        current_seq = ""
                else:
                    current_seq += line
            if current_seq:
                sequences.append(current_seq)
    else:
        # Handle text format (one sequence per line)
        with open(file_path, 'r') as f:
            sequences = [line.strip() for line in f if line.strip()]

    return sequences

# ==============================================================================
# Training Data Validation
# ==============================================================================
def validate_training_data(data_file: Union[str, Path], sequence_column: str = "sequence") -> Dict[str, Any]:
    """
    Validate MPRA training dataset format and content.

    Args:
        data_file: Path to training data file
        sequence_column: Name of sequence column (default: "sequence")

    Returns:
        Dictionary with validation results
    """
    import pandas as pd

    data_file = Path(data_file)

    if not data_file.exists():
        return {
            "status": "error",
            "message": f"Data file not found: {data_file}",
            "details": {}
        }

    try:
        # Try to read the file
        if data_file.suffix.lower() == '.csv':
            df = pd.read_csv(data_file)
        else:
            df = pd.read_csv(data_file, sep='\t')

        # Basic structure validation
        results = {
            "status": "success",
            "message": f"Data file loaded successfully: {len(df)} rows, {len(df.columns)} columns",
            "details": {
                "shape": df.shape,
                "columns": df.columns.tolist(),
                "has_sequence_column": sequence_column in df.columns,
                "sequence_stats": {},
                "target_stats": {}
            }
        }

        # Validate sequence column if present
        if sequence_column in df.columns:
            sequences = df[sequence_column].dropna()
            seq_validation = validate_sequences(sequences.tolist())
            results["details"]["sequence_stats"] = seq_validation
        else:
            results["details"]["sequence_stats"] = {
                "status": "warning",
                "message": f"No '{sequence_column}' column found"
            }

        # Check for target columns (typical MPRA format)
        target_columns = [col for col in df.columns if col not in [sequence_column, 'id', 'name']]
        if target_columns:
            results["details"]["target_stats"] = {
                "columns": target_columns,
                "numeric_columns": df[target_columns].select_dtypes(include=[int, float]).columns.tolist(),
                "value_ranges": {}
            }

            # Calculate value ranges for numeric columns
            for col in target_columns:
                if df[col].dtype in ['int64', 'float64']:
                    results["details"]["target_stats"]["value_ranges"][col] = {
                        "min": float(df[col].min()),
                        "max": float(df[col].max()),
                        "mean": float(df[col].mean()),
                        "null_count": int(df[col].isnull().sum())
                    }

        return results

    except Exception as e:
        return {
            "status": "error",
            "message": f"Failed to validate data file: {str(e)}",
            "details": {}
        }

# ==============================================================================
# Common Configuration Loading
# ==============================================================================
def load_config(config_file: Union[str, Path], default_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Load configuration from JSON file with default fallback.

    Args:
        config_file: Path to configuration file
        default_config: Default configuration dictionary

    Returns:
        Merged configuration dictionary
    """
    import json

    config = default_config.copy()

    if config_file:
        config_path = Path(config_file)
        if config_path.exists():
            try:
                with open(config_path) as f:
                    user_config = json.load(f)
                config.update(user_config)
            except Exception as e:
                print(f"Warning: Failed to load config file {config_path}: {e}")
                print("Using default configuration")

    return config


def nested_config(
    config: Optional[Dict[str, Any]],
    *sections: str,
) -> Dict[str, Any]:
    """Flatten documented config sections without mutating the input."""
    if not config:
        return {}

    flattened: Dict[str, Any] = {}
    for section in sections:
        value = config.get(section)
        if isinstance(value, dict):
            flattened.update(value)
    for key, value in config.items():
        if key not in sections and not key.startswith("_"):
            flattened[key] = value
    return flattened
