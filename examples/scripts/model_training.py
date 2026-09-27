#!/usr/bin/env python3
"""
CODA Model Training Script
Converts model training workflow from construct_new_model.ipynb to standalone script.
"""

import os
import sys
import argparse
import torch
import pandas as pd
from pathlib import Path

# Add the CODA library to the path
sys.path.append(os.path.join(os.path.dirname(__file__), '../../env_py3.7/lib/python3.7/site-packages'))
sys.path.append(os.path.join(os.path.dirname(__file__), '../../repo/boda2'))

try:
    import boda
    from boda.data import MPRA_DataModule
    from boda.model import BassetBranched
    from boda.graph import CNNBasicTraining
    try:
        import pytorch_lightning as pl
    except ImportError:
        import lightning as pl
except ImportError as e:
    print(f"Warning: BODA libraries not available: {e}")
    print("This script requires the CODA environment to be properly installed.")

# Try to import FastMCP for MCP server functionality (optional)
try:
    from fastmcp import FastMCP
    mcp = FastMCP("CODA Model Training")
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
def train_coda_model(
    data_file: str,
    output_dir: str,
    sequence_column: str = "sequence",
    activity_columns: list = None,
    stderr_columns: list = None,
    batch_size: int = 1024,
    padded_seq_len: int = 600,
    val_chrs: list = None,
    test_chrs: list = None,
    n_outputs: int = 3,
    conv1_channels: int = 300,
    conv1_kernel_size: int = 19,
    conv2_channels: int = 200,
    conv2_kernel_size: int = 11,
    conv3_channels: int = 200,
    conv3_kernel_size: int = 7,
    linear_channels: int = 1000,
    linear_dropout_p: float = 0.11625,
    branched_channels: int = 140,
    branched_dropout_p: float = 0.5757,
    n_linear_layers: int = 1,
    n_branched_layers: int = 3,
    use_batch_norm: bool = True,
    loss_criterion: str = "L1KLmixed",
    beta: float = 5.0,
    lr: float = 0.0033,
    min_epochs: int = 2,
    max_epochs: int = 200,
    accelerator: str = "gpu",
    devices: int = 1,
    precision: str = "16"
) -> dict:
    """
    Train a CODA model for DNA activity prediction.

    Args:
        data_file: Path to MPRA dataset (TSV format)
        output_dir: Directory to save trained model and results
        sequence_column: Column name containing DNA sequences
        activity_columns: List of activity measurement columns
        stderr_columns: List of standard error columns
        batch_size: Training batch size
        padded_seq_len: Sequence length after padding
        val_chrs: Chromosomes to use for validation
        test_chrs: Chromosomes to use for testing
        n_outputs: Number of output predictions (cell types)
        conv1_channels: First conv layer channels
        conv1_kernel_size: First conv layer kernel size
        conv2_channels: Second conv layer channels
        conv2_kernel_size: Second conv layer kernel size
        conv3_channels: Third conv layer channels
        conv3_kernel_size: Third conv layer kernel size
        linear_channels: Linear layer channels
        linear_dropout_p: Linear layer dropout probability
        branched_channels: Branched layer channels
        branched_dropout_p: Branched layer dropout probability
        n_linear_layers: Number of linear layers
        n_branched_layers: Number of branched layers
        use_batch_norm: Whether to use batch normalization
        loss_criterion: Loss function name
        beta: Beta parameter for loss function
        lr: Learning rate
        min_epochs: Minimum training epochs
        max_epochs: Maximum training epochs
        accelerator: Training accelerator type
        devices: Number of devices to use
        precision: Training precision

    Returns:
        Dictionary with training results and model path
    """
    try:
        # Set default parameters if not provided
        if activity_columns is None:
            activity_columns = ["K562_log2FC", "HepG2_log2FC", "SKNSH_log2FC"]
        if stderr_columns is None:
            stderr_columns = ["K562_lfcSE", "HepG2_lfcSE", "SKNSH_lfcSE"]
        if val_chrs is None:
            val_chrs = [7, 13]
        if test_chrs is None:
            test_chrs = [9, 21, "X"]

        # Create output directory
        os.makedirs(output_dir, exist_ok=True)

        # Initialize data module
        data_module = MPRA_DataModule(
            datafile_path=data_file,
            sep="tab",
            sequence_column=sequence_column,
            activity_columns=activity_columns,
            stderr_columns=stderr_columns,
            stderr_threshold=1.0,
            batch_size=batch_size,
            duplication_cutoff=0.5,
            std_multiple_cut=6.0,
            val_chrs=val_chrs,
            test_chrs=test_chrs,
            synth_val_pct=0.0,
            synth_test_pct=99.98,
            padded_seq_len=padded_seq_len,
            use_reverse_complements=True,
            num_workers=8
        )

        # Initialize model
        model_module = BassetBranched(
            input_len=padded_seq_len,
            conv1_channels=conv1_channels,
            conv1_kernel_size=conv1_kernel_size,
            conv2_channels=conv2_channels,
            conv2_kernel_size=conv2_kernel_size,
            conv3_channels=conv3_channels,
            conv3_kernel_size=conv3_kernel_size,
            linear_activation="ReLU",
            linear_channels=linear_channels,
            linear_dropout_p=linear_dropout_p,
            branched_activation="ReLU",
            branched_channels=branched_channels,
            branched_dropout_p=branched_dropout_p,
            n_outputs=n_outputs,
            n_linear_layers=n_linear_layers,
            n_branched_layers=n_branched_layers,
            use_batch_norm=use_batch_norm,
            use_weight_norm=False,
            loss_criterion=loss_criterion,
            beta=beta,
            reduction="mean"
        )

        # Initialize training graph
        graph_module = CNNBasicTraining(
            model_module=model_module,
            optimizer="Adam",
            amsgrad=True,
            lr=lr,
            eps=1e-08,
            weight_decay=0.0003438,
            beta1=0.8661,
            beta2=0.8792,
            scheduler="CosineAnnealingWarmRestarts",
            scheduler_interval="step",
            T_0=4096,
            T_mult=1,
            eta_min=0.0,
            last_epoch=-1,
            checkpoint_monitor="entropy_spearman",
            stopping_mode="max",
            stopping_patience=30,
            accelerator=accelerator,
            devices=devices,
            min_epochs=min_epochs,
            max_epochs=max_epochs,
            precision=precision,
            default_root_dir=output_dir
        )

        # Setup trainer callbacks
        callbacks = [
            pl.callbacks.ModelCheckpoint(
                monitor="entropy_spearman",
                mode="max",
                save_top_k=1,
                filename="best_model"
            ),
            pl.callbacks.EarlyStopping(
                monitor="entropy_spearman",
                mode="max",
                patience=30
            )
        ]

        # Initialize trainer
        trainer = pl.Trainer(
            callbacks=callbacks,
            accelerator=accelerator,
            devices=devices,
            min_epochs=min_epochs,
            max_epochs=max_epochs,
            precision=precision,
            default_root_dir=output_dir
        )

        # Fit model
        trainer.fit(graph_module, data_module)

        # Save final model
        model_path = os.path.join(output_dir, "final_model.pt")
        torch.save(model_module.state_dict(), model_path)

        # Get training metrics
        metrics = {
            "best_spearman": float(trainer.callback_metrics.get("entropy_spearman", 0.0)),
            "final_epoch": trainer.current_epoch,
            "model_path": model_path,
            "checkpoint_path": trainer.checkpoint_callback.best_model_path
        }

        return {
            "status": "success",
            "message": f"Model training completed successfully",
            "metrics": metrics,
            "output_directory": output_dir
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Training failed: {str(e)}",
            "output_directory": output_dir
        }

@mcp.tool()
def validate_training_data(data_file: str, sequence_column: str = "sequence") -> dict:
    """
    Validate MPRA training data format and contents.

    Args:
        data_file: Path to MPRA dataset file
        sequence_column: Column name containing DNA sequences

    Returns:
        Dictionary with validation results
    """
    try:
        # Check file exists
        if not os.path.exists(data_file):
            return {
                "status": "error",
                "message": f"File not found: {data_file}"
            }

        # Load data
        if data_file.endswith('.txt') or data_file.endswith('.tsv'):
            df = pd.read_csv(data_file, sep='\t')
        else:
            df = pd.read_csv(data_file)

        # Basic validation
        results = {
            "status": "success",
            "total_sequences": len(df),
            "columns": list(df.columns),
            "has_sequence_column": sequence_column in df.columns,
            "missing_values": df.isnull().sum().to_dict()
        }

        if sequence_column in df.columns:
            sequences = df[sequence_column].dropna()
            results.update({
                "valid_sequences": len(sequences),
                "sequence_lengths": {
                    "min": int(sequences.str.len().min()),
                    "max": int(sequences.str.len().max()),
                    "mean": float(sequences.str.len().mean())
                }
            })

            # Check for valid DNA sequences
            invalid_chars = sequences.str.contains('[^ATCG]', na=False).sum()
            results["sequences_with_invalid_chars"] = int(invalid_chars)

        return results

    except Exception as e:
        return {
            "status": "error",
            "message": f"Validation failed: {str(e)}"
        }

if __name__ == "__main__":
    # Run as standalone script
    parser = argparse.ArgumentParser(description="Train CODA model")
    parser.add_argument("--data-file", required=True, help="Path to MPRA dataset")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--batch-size", type=int, default=1024, help="Batch size")
    parser.add_argument("--max-epochs", type=int, default=200, help="Maximum epochs")

    args = parser.parse_args()

    result = train_coda_model(
        data_file=args.data_file,
        output_dir=args.output_dir,
        batch_size=args.batch_size,
        max_epochs=args.max_epochs
    )

    print(f"Training result: {result}")
else:
    # Run as MCP server if FastMCP is available
    if HAS_FASTMCP:
        mcp.run()
    else:
        print("FastMCP not available. Script can only run in standalone mode.")