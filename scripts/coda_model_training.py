#!/usr/bin/env python3
"""Train CODA models on MPRA data.

Real mode uses the pinned upstream BODA implementation. Mock mode is explicit
only and never substitutes for a failed real-training request.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tarfile
from pathlib import Path
from typing import Any, Dict, Optional, Union

import numpy as np
import pandas as pd
import torch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.lib.boda_runtime import (
    ensure_gpu_scheduler_context,
    load_model_safely,
    setup_boda_environment as setup_boda_runtime,
)
from scripts.lib.path_utils import (
    validate_input_file,
    validate_output_directory,
)
from scripts.lib.boda_utils import nested_config


DEFAULT_CONFIG: Dict[str, Any] = {
    "training_mode": "real",
    "sequence_column": "sequence",
    "chr_column": "chr",
    "project_column": "data_project",
    "activity_columns": ["K562_log2FC", "HepG2_log2FC", "SKNSH_log2FC"],
    "stderr_columns": ["K562_lfcSE", "HepG2_lfcSE", "SKNSH_lfcSE"],
    "stderr_threshold": 1.0,
    "batch_size": 64,
    "padded_seq_len": 600,
    "n_outputs": 3,
    "max_epochs": 5,
    "min_epochs": 1,
    "lr": 0.001,
    "precision": 32,
    "accelerator": "cpu",
    "devices": 1,
    "early_stopping_patience": 5,
    "val_chrs": ["chr19", "chr21"],
    "test_chrs": ["chr7", "chr13"],
}

MODEL_CONFIG: Dict[str, Any] = {
    "conv1_channels": 300,
    "conv1_kernel_size": 19,
    "conv2_channels": 200,
    "conv2_kernel_size": 11,
    "conv3_channels": 200,
    "conv3_kernel_size": 7,
    "linear_activation": "ReLU",
    "linear_channels": 1000,
    "linear_dropout_p": 0.11625,
    "branched_activation": "ReLU",
    "branched_channels": 140,
    "branched_dropout_p": 0.5757,
    "n_linear_layers": 1,
    "n_branched_layers": 3,
    "use_batch_norm": True,
    "use_weight_norm": False,
    "loss_criterion": "L1KLmixed",
}


def setup_boda_environment() -> Dict[str, Any]:
    env = setup_boda_runtime(include_generators=False)
    if not env.get("available"):
        return env
    try:
        from boda.data import MPRA_DataModule
        from boda.graph import CNNBasicTraining
        from boda.model import BassetBranched
        import lightning.pytorch as pl
    except ImportError as exc:
        return {"available": False, "error": str(exc)}
    env.update(
        {
            "MPRA_DataModule": MPRA_DataModule,
            "CNNBasicTraining": CNNBasicTraining,
            "BassetBranched": BassetBranched,
            "pl": pl,
            "available": True,
        }
    )
    return env


def _required_columns(config: Dict[str, Any]) -> list[str]:
    return [
        config["sequence_column"],
        config["chr_column"],
        config["project_column"],
        *config["activity_columns"],
        *config["stderr_columns"],
    ]


def validate_training_data(
    data_file: Union[str, Path],
    sequence_column: str = "sequence",
    activity_columns: Optional[list[str]] = None,
    stderr_columns: Optional[list[str]] = None,
    chr_column: str = "chr",
    project_column: str = "data_project",
    require_schema: bool = False,
) -> Dict[str, Any]:
    data_file = Path(data_file)
    if not data_file.is_file():
        return {"status": "error", "message": f"File not found: {data_file}"}

    try:
        separator = "\t" if data_file.suffix.lower() in {".tsv", ".txt"} else ","
        frame = pd.read_csv(data_file, sep=separator, low_memory=False)
    except Exception as exc:
        return {"status": "error", "message": f"Validation failed: {exc}"}

    activities = activity_columns or DEFAULT_CONFIG["activity_columns"]
    stderrs = stderr_columns or DEFAULT_CONFIG["stderr_columns"]
    required = [
        sequence_column,
        chr_column,
        project_column,
        *activities,
        *stderrs,
    ]
    missing = [column for column in required if column not in frame.columns]

    result: Dict[str, Any] = {
        "status": "success",
        "file_path": str(data_file),
        "total_rows": len(frame),
        "columns": list(frame.columns),
        "has_sequence_column": sequence_column in frame.columns,
        "missing_values": frame.isnull().sum().to_dict(),
        "required_columns": required,
        "missing_required_columns": missing,
        "valid_sequences": 0,
        "invalid_sequence_count": 0,
        "sequence_lengths": {"min": 0, "max": 0, "mean": 0.0},
    }

    if sequence_column in frame.columns:
        sequences = frame[sequence_column].dropna().astype(str).str.upper().str.strip()
        valid_mask = sequences.str.fullmatch(r"[ATCGN]+", na=False)
        valid = sequences[valid_mask]
        result["valid_sequences"] = int(len(valid))
        result["invalid_sequence_count"] = int(len(sequences) - len(valid))
        if len(valid):
            lengths = valid.str.len()
            result["sequence_lengths"] = {
                "min": int(lengths.min()),
                "max": int(lengths.max()),
                "mean": float(lengths.mean()),
            }

    if require_schema and missing:
        result.update(
            {
                "status": "error",
                "message": "Missing required columns: " + ", ".join(missing),
            }
        )
    elif require_schema and result["valid_sequences"] == 0:
        result.update({"status": "error", "message": "No valid DNA sequences"})
    return result


def mock_model_training(
    data_file: Union[str, Path],
    output_dir: Union[str, Path],
    config: Dict[str, Any],
) -> Dict[str, Any]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    validation = validate_training_data(
        data_file,
        sequence_column=config["sequence_column"],
        require_schema=False,
    )
    if validation["status"] != "success":
        return validation

    epochs = int(config["max_epochs"])
    metrics = {
        "epoch": list(range(1, epochs + 1)),
        "train_loss": [1.0 - index * 0.1 for index in range(epochs)],
        "val_loss": [1.2 - index * 0.08 for index in range(epochs)],
        "spearman_correlation": [0.1 + index * 0.15 for index in range(epochs)],
    }
    metrics_file = output_dir / "training_metrics.csv"
    pd.DataFrame(metrics).to_csv(metrics_file, index=False)
    model_file = output_dir / "mock_model.pt"
    torch.save({"model_state": "mock", "config": config}, model_file)
    return {
        "status": "success",
        "message": f"Mock training completed ({epochs} epochs)",
        "training_mode": "mock",
        "artifact_kind": "mock",
        "metrics": {
            "best_spearman": max(metrics["spearman_correlation"]),
            "final_train_loss": metrics["train_loss"][-1],
            "final_val_loss": metrics["val_loss"][-1],
            "epochs_completed": epochs,
        },
        "files": {
            "model_file": str(model_file),
            "metrics_file": str(metrics_file),
        },
        "data_validation": validation,
        "output_directory": str(output_dir),
        "metadata": {"config": config, "artifact_kind": "mock"},
    }


def run_coda_training(
    data_file: Union[str, Path],
    output_dir: Union[str, Path],
    training_mode: str = "real",
    config: Optional[Dict[str, Any]] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    config_sections = nested_config(
        config, "training", "model", "data", "performance"
    )
    config_sections.update(kwargs)
    merged = {**DEFAULT_CONFIG, **config_sections}
    if "learning_rate" in config_sections and "lr" not in config_sections:
        merged["lr"] = config_sections["learning_rate"]
    if "input_length" in config_sections and "padded_seq_len" not in config_sections:
        merged["padded_seq_len"] = config_sections["input_length"]
    try:
        data_path = validate_input_file(data_file)
        output_path = validate_output_directory(output_dir)
    except ValueError as exc:
        return {"status": "error", "message": str(exc)}

    if training_mode == "mock":
        return mock_model_training(data_path, output_path, merged)
    if training_mode != "real":
        return {
            "status": "error",
            "message": f"Unknown training mode: {training_mode}",
        }

    validation = validate_training_data(
        data_path,
        sequence_column=merged["sequence_column"],
        activity_columns=merged["activity_columns"],
        stderr_columns=merged["stderr_columns"],
        chr_column=merged["chr_column"],
        project_column=merged["project_column"],
        require_schema=True,
    )
    if validation["status"] != "success":
        return {
            "status": "error",
            "message": f"Data validation failed: {validation['message']}",
            "data_validation": validation,
        }

    env = setup_boda_environment()
    if not env.get("available"):
        return {
            "status": "error",
            "message": f"BODA libraries not available: {env.get('error')}",
            "training_mode": "real",
            "metadata": {"config": merged},
        }
    return run_real_boda_training(data_path, output_path, merged, env)


def _write_artifact(
    output_dir: Path,
    model: torch.nn.Module,
    config: Dict[str, Any],
) -> Path:
    artifact_dir = output_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = {
        "data_module": "MPRA_DataModule",
        "data_hparams": {"padded_seq_len": config["padded_seq_len"]},
        "model_module": "BassetBranched",
        "model_hparams": argparse.Namespace(
            input_len=config["padded_seq_len"],
            n_outputs=config["n_outputs"],
            **MODEL_CONFIG,
        ),
        "graph_module": "CNNBasicTraining",
        "graph_hparams": {},
        "model_state_dict": model.state_dict(),
        "timestamp": "runtime",
        "random_tag": 1,
    }
    torch.save(checkpoint, artifact_dir / "torch_checkpoint.pt")
    artifact = output_dir / "model_artifacts.tar.gz"
    with tarfile.open(artifact, "w:gz") as handle:
        handle.add(artifact_dir, arcname="artifacts")
    return artifact


def run_real_boda_training(
    data_file: Path,
    output_dir: Path,
    config: Dict[str, Any],
    boda_env: Dict[str, Any],
) -> Dict[str, Any]:
    try:
        ensure_gpu_scheduler_context()
        data_module = boda_env["MPRA_DataModule"](
            datafile_path=str(data_file),
            sep="\t",
            sequence_column=config["sequence_column"],
            project_column=config["project_column"],
            activity_columns=config["activity_columns"],
            stderr_columns=config["stderr_columns"],
            stderr_threshold=config["stderr_threshold"],
            batch_size=config["batch_size"],
            duplication_cutoff=0.5,
            std_multiple_cut=6.0,
            val_chrs=config["val_chrs"],
            test_chrs=config["test_chrs"],
            synth_val_pct=0.0,
            synth_test_pct=0.0,
            padded_seq_len=config["padded_seq_len"],
            use_reverse_complements=True,
            num_workers=0,
            normalize=False,
        )
        model = boda_env["BassetBranched"](
            input_len=config["padded_seq_len"],
            n_outputs=config["n_outputs"],
            **MODEL_CONFIG,
        )
        graph = boda_env["CNNBasicTraining"](
            model=model,
            optimizer="Adam",
            optimizer_args={
                "lr": config["lr"],
                "amsgrad": True,
                "eps": 1e-8,
                "weight_decay": 0.0003438,
                "betas": (0.8661, 0.8792),
            },
        )
        pl = boda_env["pl"]
        checkpoint_dir = output_dir / "checkpoints"
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        trainer = pl.Trainer(
            accelerator=config["accelerator"],
            devices=config["devices"],
            min_epochs=config["min_epochs"],
            max_epochs=config["max_epochs"],
            precision=config["precision"],
            logger=False,
            enable_progress_bar=False,
            default_root_dir=str(output_dir),
            callbacks=[
                pl.callbacks.ModelCheckpoint(
                    monitor="entropy_spearman",
                    mode="max",
                    save_top_k=1,
                    filename="best_model",
                    dirpath=str(checkpoint_dir),
                ),
                pl.callbacks.EarlyStopping(
                    monitor="entropy_spearman",
                    mode="max",
                    patience=config["early_stopping_patience"],
                ),
            ],
        )
        trainer.fit(graph, data_module)
        artifact = _write_artifact(output_dir, model, config)
        reloaded = load_model_safely(boda_env, artifact)
        device = next(reloaded.parameters()).device
        with torch.no_grad():
            probe = reloaded(torch.zeros((2, 4, config["padded_seq_len"]), device=device))
        if list(probe.shape) != [2, config["n_outputs"]]:
            raise RuntimeError(
                f"Reloaded model produced shape {list(probe.shape)}"
            )
        if not torch.isfinite(probe).all().item():
            raise RuntimeError("Reloaded model produced non-finite output")
        metrics = {
            key: float(value)
            for key, value in trainer.callback_metrics.items()
            if hasattr(value, "item")
        }
        metrics.update(
            {
                "optimizer_steps": int(trainer.global_step),
                "epochs_completed": max(1, int(trainer.current_epoch)),
            }
        )
        return {
            "status": "success",
            "message": "Real BODA training completed",
            "training_mode": "real",
            "artifact_kind": "model",
            "metrics": metrics,
            "files": {"model_artifact": str(artifact)},
            "output_directory": str(output_dir),
            "metadata": {
                "config": config,
                "artifact_sha256": _sha256(artifact),
                "reload_verified": True,
                "reload_output_shape": list(probe.shape),
            },
        }
    except Exception as exc:
        return {
            "status": "error",
            "message": f"Real training failed: {exc}",
            "training_mode": "real",
            "output_directory": str(output_dir),
            "metadata": {"config": config},
        }


def _sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _emit(result: Dict[str, Any], result_json: Optional[str], json_stdout: bool) -> None:
    if result_json:
        target = Path(result_json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2, default=str) + "\n")
    if json_stdout:
        print(json.dumps(result, default=str))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-file", "-d", required=True)
    parser.add_argument("--output-dir", "-o", required=True)
    parser.add_argument(
        "--training-mode",
        "-m",
        default="real",
        choices=["real", "mock"],
    )
    parser.add_argument("--config", "-c")
    parser.add_argument("--max-epochs", type=int)
    parser.add_argument("--batch-size", type=int)
    parser.add_argument("--lr", type=float)
    parser.add_argument("--accelerator", choices=["cpu", "gpu"], default="cpu")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--result-json")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    config = {}
    if args.config:
        config = json.loads(Path(args.config).read_text())
    for key in ("max_epochs", "batch_size", "lr", "accelerator"):
        value = getattr(args, key)
        if value is not None:
            config[key] = value

    validation = validate_training_data(
        args.data_file,
        sequence_column=config.get(
            "sequence_column", DEFAULT_CONFIG["sequence_column"]
        ),
        require_schema=args.training_mode == "real",
    )
    if args.validate_only:
        print(json.dumps(validation, default=str))
        return 0 if validation["status"] == "success" else 1

    result = run_coda_training(
        data_file=args.data_file,
        output_dir=args.output_dir,
        training_mode=args.training_mode,
        config=config,
    )
    _emit(result, args.result_json, args.json)
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
