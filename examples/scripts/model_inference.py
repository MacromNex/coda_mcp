#!/usr/bin/env python3
"""
CODA Model Inference Script
Converts batch inference workflow from load_malinois_model.ipynb to standalone script.
"""

import os
import sys
import argparse
import torch
import numpy as np
import pandas as pd
from typing import List, Union, Dict

# Add the CODA library to the path
sys.path.append(os.path.join(os.path.dirname(__file__), '../../env_py3.7/lib/python3.7/site-packages'))
sys.path.append(os.path.join(os.path.dirname(__file__), '../../repo/boda2'))

try:
    import boda
    from boda.common.utils import load_model, dna2tensor, FlankBuilder
except ImportError as e:
    print(f"Warning: BODA libraries not available: {e}")
    print("This script requires the CODA environment to be properly installed.")

# Try to import FastMCP for MCP server functionality (optional)
try:
    from fastmcp import FastMCP
    mcp = FastMCP("CODA Model Inference")
    HAS_FASTMCP = True
except ImportError:
    HAS_FASTMCP = False
    # Create a dummy decorator for standalone mode
    def mcp_tool():
        def decorator(func):
            return func
        return decorator

    class DummyMCP:
        def tool(self):
            return mcp_tool()
        def run(self):
            pass

    mcp = DummyMCP()

@mcp.tool()
def load_coda_model(model_path: str) -> dict:
    """
    Load a pre-trained CODA model from artifact path.

    Args:
        model_path: Path to model artifact (.tar.gz or .pt file)

    Returns:
        Dictionary with model loading status and metadata
    """
    try:
        # Load model using BODA utilities
        model_info = load_model(model_path)

        return {
            "status": "success",
            "message": "Model loaded successfully",
            "model_type": str(type(model_info["model"])),
            "model_parameters": sum(p.numel() for p in model_info["model"].parameters()),
            "device": str(next(model_info["model"].parameters()).device),
            "metadata": model_info.get("metadata", {})
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Failed to load model: {str(e)}"
        }

@mcp.tool()
def predict_sequences(
    model_path: str,
    sequences: Union[List[str], str],
    input_file: str = None,
    output_file: str = None,
    batch_size: int = 128,
    use_flanks: bool = True,
    use_reverse_complement: bool = True,
    target_length: int = 600
) -> dict:
    """
    Run batch inference on DNA sequences using pre-trained CODA model.

    Args:
        model_path: Path to pre-trained model artifact
        sequences: List of DNA sequences or single sequence string
        input_file: Optional path to file with sequences (one per line)
        output_file: Optional path to save predictions as CSV
        batch_size: Batch size for inference
        use_flanks: Whether to add flanking sequences for padding
        use_reverse_complement: Whether to average forward and reverse complement predictions
        target_length: Target sequence length after padding

    Returns:
        Dictionary with predictions and statistics
    """
    try:
        # Load model
        model_info = load_model(model_path)
        model = model_info["model"]
        model.eval()

        # Prepare sequences
        if input_file:
            with open(input_file, 'r') as f:
                sequences = [line.strip() for line in f if line.strip()]
        elif isinstance(sequences, str):
            sequences = [sequences]

        if not sequences:
            return {
                "status": "error",
                "message": "No sequences provided"
            }

        # Convert sequences to tensors
        sequence_tensors = []
        for seq in sequences:
            try:
                tensor = dna2tensor(seq.upper())
                sequence_tensors.append(tensor)
            except Exception as e:
                print(f"Warning: Skipping invalid sequence: {seq[:50]}... ({str(e)})")

        if not sequence_tensors:
            return {
                "status": "error",
                "message": "No valid sequences found"
            }

        # Handle sequence padding if needed
        if use_flanks and target_length > sequence_tensors[0].shape[1]:
            # Create default flanks (using random sequence for demo)
            flank_length = (target_length - sequence_tensors[0].shape[1]) // 2
            left_flank = torch.randn(4, flank_length)
            right_flank = torch.randn(4, flank_length)

            flank_builder = FlankBuilder(left_flank=left_flank, right_flank=right_flank)

            # Pad sequences
            padded_tensors = []
            for tensor in sequence_tensors:
                # Reshape for FlankBuilder input
                if tensor.dim() == 2:
                    tensor = tensor.unsqueeze(0)  # Add batch dimension
                padded = flank_builder(tensor)
                padded_tensors.append(padded.squeeze(0))  # Remove batch dimension
            sequence_tensors = padded_tensors

        # Stack into batch tensor
        batch_tensor = torch.stack(sequence_tensors)

        # Run inference
        predictions = []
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
        results_df = pd.DataFrame({
            'sequence': sequences[:len(all_predictions)]
        })

        # Add prediction columns
        if all_predictions.shape[1] == 3:
            # Standard Malinois output (K562, HepG2, SKNSH)
            results_df['K562_prediction'] = all_predictions[:, 0]
            results_df['HepG2_prediction'] = all_predictions[:, 1]
            results_df['SKNSH_prediction'] = all_predictions[:, 2]
        else:
            # Generic output columns
            for i in range(all_predictions.shape[1]):
                results_df[f'prediction_{i}'] = all_predictions[:, i]

        # Save to file if requested
        if output_file:
            results_df.to_csv(output_file, index=False)

        # Calculate summary statistics
        stats = {
            "total_sequences": len(sequences),
            "successful_predictions": len(all_predictions),
            "prediction_shape": all_predictions.shape,
            "prediction_stats": {
                "mean": np.mean(all_predictions, axis=0).tolist(),
                "std": np.std(all_predictions, axis=0).tolist(),
                "min": np.min(all_predictions, axis=0).tolist(),
                "max": np.max(all_predictions, axis=0).tolist()
            }
        }

        return {
            "status": "success",
            "message": f"Successfully predicted {len(all_predictions)} sequences",
            "predictions": results_df.to_dict('records'),
            "statistics": stats,
            "output_file": output_file
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Prediction failed: {str(e)}"
        }

@mcp.tool()
def evaluate_predictions(
    predictions_file: str,
    reference_file: str = None,
    activity_columns: List[str] = None
) -> dict:
    """
    Evaluate prediction quality against reference data.

    Args:
        predictions_file: Path to CSV file with predictions
        reference_file: Path to CSV file with reference activity data
        activity_columns: List of activity column names to compare

    Returns:
        Dictionary with evaluation metrics
    """
    try:
        # Load predictions
        pred_df = pd.read_csv(predictions_file)

        if reference_file is None:
            return {
                "status": "success",
                "message": "No reference data provided - showing prediction summary only",
                "prediction_summary": {
                    "total_predictions": len(pred_df),
                    "prediction_columns": [col for col in pred_df.columns if 'prediction' in col.lower()],
                    "statistics": pred_df.describe().to_dict()
                }
            }

        # Load reference data
        ref_df = pd.read_csv(reference_file)

        # Default activity columns
        if activity_columns is None:
            activity_columns = ["K562_log2FC", "HepG2_log2FC", "SKNSH_log2FC"]

        # Find prediction columns
        pred_columns = [col for col in pred_df.columns if 'prediction' in col.lower()]

        # Merge data
        merged_df = pd.merge(pred_df, ref_df, on='sequence', how='inner')

        if len(merged_df) == 0:
            return {
                "status": "error",
                "message": "No matching sequences found between predictions and reference data"
            }

        # Calculate correlations
        correlations = {}
        for i, (pred_col, act_col) in enumerate(zip(pred_columns, activity_columns)):
            if pred_col in merged_df.columns and act_col in merged_df.columns:
                pred_vals = merged_df[pred_col].dropna()
                act_vals = merged_df[act_col].dropna()

                if len(pred_vals) > 0 and len(act_vals) > 0:
                    # Align values
                    common_idx = pred_vals.index.intersection(act_vals.index)
                    if len(common_idx) > 0:
                        pred_aligned = pred_vals[common_idx]
                        act_aligned = act_vals[common_idx]

                        pearson_r = np.corrcoef(pred_aligned, act_aligned)[0, 1]
                        spearman_rho = pd.Series(pred_aligned).corr(pd.Series(act_aligned), method='spearman')

                        correlations[f"{pred_col}_vs_{act_col}"] = {
                            "pearson_r": float(pearson_r) if not np.isnan(pearson_r) else None,
                            "spearman_rho": float(spearman_rho) if not np.isnan(spearman_rho) else None,
                            "n_samples": len(common_idx)
                        }

        return {
            "status": "success",
            "message": f"Evaluated {len(merged_df)} sequences",
            "correlations": correlations,
            "data_summary": {
                "total_predictions": len(pred_df),
                "total_reference": len(ref_df),
                "matched_sequences": len(merged_df),
                "prediction_columns": pred_columns,
                "activity_columns": activity_columns
            }
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Evaluation failed: {str(e)}"
        }

if __name__ == "__main__":
    # Run as standalone script
    parser = argparse.ArgumentParser(description="Run CODA model inference")
    parser.add_argument("--model-path", required=True, help="Path to model artifact")
    parser.add_argument("--sequences", help="Comma-separated sequences")
    parser.add_argument("--input-file", help="File with sequences (one per line)")
    parser.add_argument("--output-file", help="Output CSV file")
    parser.add_argument("--batch-size", type=int, default=128, help="Batch size")

    args = parser.parse_args()

    if args.sequences:
        sequences = args.sequences.split(',')
    else:
        sequences = None

    result = predict_sequences(
        model_path=args.model_path,
        sequences=sequences,
        input_file=args.input_file,
        output_file=args.output_file,
        batch_size=args.batch_size
    )

    print(f"Inference result: {result}")
else:
    # Run as MCP server if FastMCP is available
    if HAS_FASTMCP:
        mcp.run()
    else:
        print("FastMCP not available. Script can only run in standalone mode.")