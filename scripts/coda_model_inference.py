#!/usr/bin/env python3
"""Run CODA Malinois inference on DNA sequences."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import numpy as np
import pandas as pd
import torch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.lib.boda_runtime import (
    load_model_safely,
    model_device,
    pad_sequence,
    reverse_complement,
    setup_boda_environment as setup_boda_runtime,
)
from scripts.lib.path_utils import validate_output_file
from scripts.lib.boda_utils import nested_config


DEFAULT_CONFIG: Dict[str, Any] = {
    "batch_size": 128,
    "use_flanks": True,
    "use_reverse_complement": True,
    "target_length": 600,
    "output_format": "csv",
    "prediction_columns": [
        "K562_prediction",
        "HepG2_prediction",
        "SKNSH_prediction",
    ],
}


def setup_boda_environment() -> Dict[str, Any]:
    return setup_boda_runtime(include_generators=False)


def validate_sequences(sequences: List[str]) -> Dict[str, Any]:
    results: Dict[str, Any] = {
        "status": "success",
        "total_sequences": len(sequences),
        "valid_sequences": 0,
        "invalid_sequences": [],
        "sequence_lengths": {"min": 0, "max": 0, "mean": 0.0},
        "issues": [],
    }
    if not sequences:
        results.update({"status": "error", "message": "No sequences provided"})
        return results

    lengths = []
    for index, raw in enumerate(sequences):
        sequence = raw.upper().strip()
        invalid = set(sequence) - set("ATCGN")
        if invalid:
            results["invalid_sequences"].append(
                {
                    "index": index,
                    "sequence": raw[:50] + "..." if len(raw) > 50 else raw,
                    "issue": f"Invalid characters: {sorted(invalid)}",
                }
            )
            continue
        if len(sequence) < 10:
            results["issues"].append(
                f"Sequence {index}: very short ({len(sequence)}bp)"
            )
        lengths.append(len(sequence))

    results.update(
        {
            "valid_sequences": len(lengths),
            "sequence_lengths": {
                "min": min(lengths) if lengths else 0,
                "max": max(lengths) if lengths else 0,
                "mean": sum(lengths) / len(lengths) if lengths else 0.0,
            },
        }
    )
    return results


def load_sequences_from_file(file_path: Union[str, Path]) -> List[str]:
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    if path.suffix.lower() in {".fasta", ".fa", ".fas"}:
        sequences = []
        current = ""
        for line in path.read_text().splitlines():
            line = line.strip()
            if line.startswith(">"):
                if current:
                    sequences.append(current)
                    current = ""
            else:
                current += line
        if current:
            sequences.append(current)
        return sequences
    return [line.strip() for line in path.read_text().splitlines() if line.strip()]


def run_coda_inference(
    model_path: Optional[Union[str, Path]],
    sequences: Optional[Union[List[str], str]] = None,
    input_file: Optional[Union[str, Path]] = None,
    output_file: Optional[Union[str, Path]] = None,
    validate_only: bool = False,
    config: Optional[Dict[str, Any]] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    config_sections = nested_config(config, "inference", "output")
    config_sections.update(kwargs)
    merged = {**DEFAULT_CONFIG, **config_sections}
    if isinstance(config_sections.get("prediction_columns"), list):
        merged["prediction_columns"] = config_sections["prediction_columns"]

    if isinstance(sequences, str):
        sequences = [sequences]
    if input_file:
        try:
            sequences = load_sequences_from_file(input_file)
        except OSError as exc:
            return {"status": "error", "message": str(exc)}
    if sequences is None:
        return {
            "status": "error",
            "message": "No sequences provided. Provide 'sequences' or 'input_file'.",
        }

    validation = validate_sequences(sequences)
    if validate_only:
        return {
            "status": "success" if validation["valid_sequences"] else "error",
            "message": "Validation complete",
            "validation": validation,
            "metadata": {"validate_only": True},
        }
    if not model_path:
        return {
            "status": "error",
            "message": "model_path is required unless validate_only=True",
        }
    model_file = Path(model_path)
    if not model_file.is_file():
        return {"status": "error", "message": f"Model file not found: {model_file}"}

    env = setup_boda_environment()
    if not env.get("available"):
        return {
            "status": "error",
            "message": f"BODA libraries not available: {env.get('error')}",
        }

    valid_sequences: list[str] = []
    tensors = []
    skipped: list[dict[str, Any]] = []
    target_length = int(merged["target_length"])
    for index, raw in enumerate(sequences):
        sequence = raw.upper().strip()
        if set(sequence) - set("ATCGN"):
            skipped.append({"index": index, "issue": "invalid characters"})
            continue
        try:
            padded = (
                pad_sequence(sequence, target_length, env)
                if merged["use_flanks"]
                else sequence
            )
            if len(padded) != target_length:
                raise ValueError(
                    f"expected {target_length} bases, got {len(padded)}"
                )
            valid_sequences.append(sequence)
            dna2tensor = env.get("dna2tensor") or env["utils"].dna2tensor
            tensors.append(dna2tensor(padded))
        except Exception as exc:
            skipped.append({"index": index, "issue": str(exc)})

    if not tensors:
        return {
            "status": "error",
            "message": "No valid sequences could be processed",
            "skipped": skipped,
        }

    try:
        model = load_model_safely(env, model_file)
        model = model.to(model_device(model))
        model.eval()
        device = model_device(model)
        batch = torch.stack(tensors).to(device)
        predictions = []
        batch_size = int(merged["batch_size"])
        with torch.no_grad():
            for start in range(0, len(batch), batch_size):
                chunk = batch[start : start + batch_size]
                forward = model(chunk)
                if merged["use_reverse_complement"]:
                    reverse = model(reverse_complement(chunk, env))
                    prediction = (forward + reverse) / 2
                else:
                    prediction = forward
                predictions.append(prediction.detach().cpu().numpy())
        array = np.concatenate(predictions, axis=0)
    except Exception as exc:
        return {"status": "error", "message": f"Inference failed: {exc}"}

    columns = merged["prediction_columns"]
    if array.shape[1] != len(columns):
        return {
            "status": "error",
            "message": f"Model returned {array.shape[1]} outputs; expected 3",
        }
    frame = pd.DataFrame({"sequence": valid_sequences})
    for index, column in enumerate(columns):
        frame[column] = array[:, index]

    output_path = None
    if output_file:
        try:
            output_path = validate_output_file(output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            frame.to_csv(output_path, index=False)
        except (OSError, ValueError) as exc:
            return {"status": "error", "message": f"Output failed: {exc}"}

    return {
        "status": "success",
        "message": f"Predicted activity for {len(array)} sequences",
        "predictions": frame.to_dict("records"),
        "statistics": {
            "total_input_sequences": len(sequences),
            "successful_predictions": len(array),
            "skipped_sequences": len(skipped),
            "prediction_shape": list(array.shape),
            "prediction_stats": {
                "mean": np.mean(array, axis=0).tolist(),
                "std": np.std(array, axis=0).tolist(),
                "min": np.min(array, axis=0).tolist(),
                "max": np.max(array, axis=0).tolist(),
            },
            "skipped_details": skipped,
        },
        "output_file": str(output_path) if output_path else None,
        "metadata": {
            "model_path": str(model_file),
            "device": str(device),
            "config": merged,
        },
    }


def _emit(result: Dict[str, Any], result_json: Optional[str], json_stdout: bool) -> None:
    if result_json:
        target = Path(result_json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2, default=str) + "\n")
    if json_stdout:
        print(json.dumps(result, default=str))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-path", "-m")
    parser.add_argument("--input", "-i")
    parser.add_argument("--sequences", "-s")
    parser.add_argument("--output", "-o")
    parser.add_argument("--config", "-c")
    parser.add_argument("--batch-size", type=int)
    parser.add_argument("--no-reverse-complement", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--result-json")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if not args.input and not args.sequences:
        parser.error("Must provide --input or --sequences")
    config = {}
    if args.config:
        config = json.loads(Path(args.config).read_text())
    if args.batch_size is not None:
        config["batch_size"] = args.batch_size
    if args.no_reverse_complement:
        config["use_reverse_complement"] = False

    sequences = (
        [item.strip() for item in args.sequences.split(",")]
        if args.sequences
        else None
    )
    result = run_coda_inference(
        model_path=args.model_path,
        sequences=sequences,
        input_file=args.input,
        output_file=args.output,
        validate_only=args.validate_only,
        config=config,
    )
    if not args.json:
        print(
            f"{result['status']}: {result.get('message', result.get('error', ''))}",
            file=sys.stderr,
        )
    _emit(result, args.result_json, args.json)
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
