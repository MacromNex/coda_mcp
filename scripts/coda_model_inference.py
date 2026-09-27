#!/usr/bin/env python3
"""
Script: coda_model_inference.py
Description: Clean implementation of CODA model inference for DNA sequence activity prediction

Original Use Case: examples/scripts/model_inference.py
Dependencies Removed: FastMCP optional import, simplified BODA dependency loading
Dependencies Inlined: None (core BODA functions required for model loading)

Usage:
    python scripts/coda_model_inference.py --model-path <model_file> --input <input_file> --output <output_file>

Example:
    python scripts/coda_model_inference.py --model-path model.tar.gz --input examples/data/inference/sample_sequences.txt --output results/predictions.csv
"""

# ==============================================================================
# Minimal Imports (only essential packages)
# ==============================================================================
import argparse
import os
import sys
from pathlib import Path
from typing import Union, Optional, Dict, Any, List
import json

# Essential scientific packages
import numpy as np
import pandas as pd
import torch

# ==============================================================================
# Configuration (extracted from use case)
# ==============================================================================
DEFAULT_CONFIG = {
    "batch_size": 128,
    "use_flanks": True,
    "use_reverse_complement": True,
    "target_length": 600,
    "output_format": "csv",
    "prediction_columns": ["K562_prediction", "HepG2_prediction", "SKNSH_prediction"]
}

# ==============================================================================
# Path Configuration
# ==============================================================================
SCRIPT_DIR = Path(__file__).parent
MCP_ROOT = SCRIPT_DIR.parent

# BODA library path configuration - lazily loaded
BODA_PATHS = {
    "env_py37": MCP_ROOT / "env_py3.7" / "lib" / "python3.7" / "site-packages",
    "repo": MCP_ROOT / "repo" / "boda2"
}

# ==============================================================================
# Lazy BODA Import Functions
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
# Core Function (main logic extracted from use case)
# ==============================================================================
def run_coda_inference(
    model_path: Union[str, Path],
    sequences: Optional[Union[List[str], str]] = None,
    input_file: Optional[Union[str, Path]] = None,
    output_file: Optional[Union[str, Path]] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Run CODA model inference on DNA sequences for activity prediction.

    Args:
        model_path: Path to pre-trained CODA model file (.tar.gz or .pt)
        sequences: List of DNA sequences or single sequence string
        input_file: Path to file with sequences (one per line)
        output_file: Path to save predictions as CSV (optional)
        config: Configuration dict (uses DEFAULT_CONFIG if not provided)
        **kwargs: Override specific config parameters

    Returns:
        Dict containing:
            - status: "success" or "error"
            - predictions: List of prediction records
            - statistics: Summary statistics
            - output_file: Path to output file (if saved)
            - metadata: Execution metadata

    Example:
        >>> result = run_coda_inference("model.tar.gz", sequences=["ATCG"*50])
        >>> print(result['predictions'])
    """
    # Setup
    model_path = Path(model_path)
    config = {**DEFAULT_CONFIG, **(config or {}), **kwargs}

    if not model_path.exists():
        return {
            "status": "error",
            "message": f"Model file not found: {model_path}",
            "metadata": {"config": config}
        }

    try:
        # Setup BODA environment
        boda_env = setup_boda_environment()
        if not boda_env["available"]:
            return {
                "status": "error",
                "message": f"BODA libraries not available: {boda_env['error']}",
                "metadata": {"config": config}
            }

        load_model = boda_env["load_model"]
        dna2tensor = boda_env["dna2tensor"]
        FlankBuilder = boda_env["FlankBuilder"]

        # Load model
        model_info = load_model(str(model_path))
        model = model_info["model"]
        model.eval()

        # Prepare sequences
        if input_file:
            input_file = Path(input_file)
            if not input_file.exists():
                return {
                    "status": "error",
                    "message": f"Input file not found: {input_file}",
                    "metadata": {"config": config}
                }
            with open(input_file, 'r') as f:
                sequences = [line.strip() for line in f if line.strip()]
        elif isinstance(sequences, str):
            sequences = [sequences]
        elif sequences is None:
            return {
                "status": "error",
                "message": "No sequences provided. Provide either 'sequences' or 'input_file'",
                "metadata": {"config": config}
            }

        if not sequences:
            return {
                "status": "error",
                "message": "No valid sequences found in input",
                "metadata": {"config": config}
            }

        # Convert sequences to tensors
        sequence_tensors = []
        skipped_sequences = []

        for i, seq in enumerate(sequences):
            try:
                seq_clean = seq.upper().strip()
                # Basic DNA validation
                if not all(c in 'ATCGN' for c in seq_clean):
                    skipped_sequences.append(f"Sequence {i}: invalid characters")
                    continue

                tensor = dna2tensor(seq_clean)
                sequence_tensors.append(tensor)
            except Exception as e:
                skipped_sequences.append(f"Sequence {i}: {str(e)}")

        if not sequence_tensors:
            return {
                "status": "error",
                "message": f"No valid sequences could be processed. Errors: {skipped_sequences}",
                "metadata": {"config": config}
            }

        # Handle sequence padding if needed
        target_length = config["target_length"]
        use_flanks = config["use_flanks"]

        if use_flanks and sequence_tensors[0].shape[1] < target_length:
            # Calculate required padding
            current_length = sequence_tensors[0].shape[1]
            flank_length = (target_length - current_length) // 2

            if flank_length > 0:
                # Create random flanking sequences for padding
                left_flank = torch.randn(4, flank_length).softmax(dim=0)
                right_flank = torch.randn(4, flank_length).softmax(dim=0)

                flank_builder = FlankBuilder(left_flank=left_flank, right_flank=right_flank)

                # Pad sequences
                padded_tensors = []
                for tensor in sequence_tensors:
                    # Ensure correct shape for FlankBuilder
                    if tensor.dim() == 2:
                        tensor = tensor.unsqueeze(0)  # Add batch dimension
                    padded = flank_builder(tensor)
                    padded_tensors.append(padded.squeeze(0))  # Remove batch dimension

                sequence_tensors = padded_tensors

        # Stack into batch tensor
        batch_tensor = torch.stack(sequence_tensors)

        # Run inference
        predictions = []
        batch_size = config["batch_size"]
        use_reverse_complement = config["use_reverse_complement"]

        with torch.no_grad():
            for i in range(0, len(batch_tensor), batch_size):
                batch = batch_tensor[i:i+batch_size]

                if use_reverse_complement:
                    # Forward prediction
                    pred_forward = model(batch)

                    # Reverse complement prediction
                    batch_rc = torch.flip(batch, dims=[1, 2])  # Reverse complement
                    pred_rc = model(batch_rc)

                    # Average predictions
                    batch_pred = (pred_forward + pred_rc) / 2
                else:
                    batch_pred = model(batch)

                predictions.append(batch_pred.cpu().numpy())

        # Concatenate all predictions
        all_predictions = np.concatenate(predictions, axis=0)

        # Create results dataframe
        valid_sequences = sequences[:len(all_predictions)]
        results_df = pd.DataFrame({
            'sequence': valid_sequences
        })

        # Add prediction columns
        prediction_columns = config["prediction_columns"]
        if all_predictions.shape[1] == len(prediction_columns):
            # Use configured column names
            for i, col_name in enumerate(prediction_columns):
                results_df[col_name] = all_predictions[:, i]
        else:
            # Generic output columns
            for i in range(all_predictions.shape[1]):
                results_df[f'prediction_{i}'] = all_predictions[:, i]

        # Save output if requested
        output_path = None
        if output_file:
            output_path = Path(output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            results_df.to_csv(output_path, index=False)

        # Calculate summary statistics
        stats = {
            "total_input_sequences": len(sequences),
            "successful_predictions": len(all_predictions),
            "skipped_sequences": len(skipped_sequences),
            "prediction_shape": list(all_predictions.shape),
            "prediction_stats": {
                "mean": np.mean(all_predictions, axis=0).tolist(),
                "std": np.std(all_predictions, axis=0).tolist(),
                "min": np.min(all_predictions, axis=0).tolist(),
                "max": np.max(all_predictions, axis=0).tolist()
            },
            "skipped_details": skipped_sequences[:10]  # Limit to first 10 errors
        }

        return {
            "status": "success",
            "message": f"Successfully predicted activity for {len(all_predictions)} sequences",
            "predictions": results_df.to_dict('records'),
            "statistics": stats,
            "output_file": str(output_path) if output_path else None,
            "metadata": {
                "model_path": str(model_path),
                "config": config,
                "model_info": {
                    "type": str(type(model)),
                    "parameters": sum(p.numel() for p in model.parameters()),
                    "device": str(next(model.parameters()).device)
                }
            }
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Inference failed: {str(e)}",
            "metadata": {
                "model_path": str(model_path),
                "config": config
            }
        }

# ==============================================================================
# Utility Functions
# ==============================================================================
def validate_sequences(sequences: List[str]) -> Dict[str, Any]:
    """
    Validate DNA sequences for inference.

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
# CLI Interface
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--model-path', '-m', required=True,
                       help='Path to pre-trained CODA model (.tar.gz or .pt)')
    parser.add_argument('--input', '-i',
                       help='Input file with DNA sequences')
    parser.add_argument('--sequences', '-s',
                       help='Comma-separated DNA sequences')
    parser.add_argument('--output', '-o',
                       help='Output CSV file path')
    parser.add_argument('--config', '-c',
                       help='Config file (JSON)')
    parser.add_argument('--batch-size', type=int, default=128,
                       help='Batch size for inference')
    parser.add_argument('--no-reverse-complement', action='store_true',
                       help='Disable reverse complement averaging')
    parser.add_argument('--validate-only', action='store_true',
                       help='Only validate sequences without running inference')

    args = parser.parse_args()

    # Validate inputs
    if not args.input and not args.sequences:
        parser.error("Must provide either --input or --sequences")

    # Load config if provided
    config = {}
    if args.config:
        with open(args.config) as f:
            config = json.load(f)

    # Override config with CLI args
    if args.batch_size:
        config['batch_size'] = args.batch_size
    if args.no_reverse_complement:
        config['use_reverse_complement'] = False

    # Prepare sequences
    sequences = None
    if args.input:
        try:
            sequences = load_sequences_from_file(args.input)
        except Exception as e:
            print(f"❌ Error loading sequences from {args.input}: {e}")
            return 1
    elif args.sequences:
        sequences = [s.strip() for s in args.sequences.split(',')]

    # Validate sequences
    validation = validate_sequences(sequences)
    print(f"📊 Validation: {validation['valid_sequences']}/{validation['total_sequences']} sequences valid")

    if validation['invalid_sequences']:
        print(f"⚠️  Invalid sequences found: {len(validation['invalid_sequences'])}")
        for invalid in validation['invalid_sequences'][:5]:  # Show first 5
            print(f"   - {invalid['issue']}")

    if args.validate_only:
        print("✅ Validation complete")
        return 0

    if validation['valid_sequences'] == 0:
        print("❌ No valid sequences to process")
        return 1

    # Run inference
    print(f"🧬 Running inference on {validation['valid_sequences']} sequences...")
    result = run_coda_inference(
        model_path=args.model_path,
        sequences=sequences,
        output_file=args.output,
        config=config
    )

    if result['status'] == 'success':
        stats = result['statistics']
        print(f"✅ Success: {stats['successful_predictions']} predictions generated")
        print(f"📈 Prediction stats:")
        print(f"   - Shape: {stats['prediction_shape']}")
        print(f"   - Mean: {[f'{x:.3f}' for x in stats['prediction_stats']['mean']]}")

        if result.get('output_file'):
            print(f"💾 Results saved to: {result['output_file']}")

        return 0
    else:
        print(f"❌ Error: {result['message']}")
        return 1

if __name__ == '__main__':
    exit(main())