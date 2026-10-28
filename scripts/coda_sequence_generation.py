#!/usr/bin/env python3
"""Generate DNA sequences with CODA MockGeneration or real BODA optimizers."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Union

import numpy as np
import pandas as pd
import torch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.lib.boda_runtime import (
    load_model_safely,
    model_device,
    setup_boda_environment as setup_boda_runtime,
)
from scripts.lib.path_utils import validate_output_file
from scripts.lib.boda_utils import nested_config


DEFAULT_CONFIG: Dict[str, Any] = {
    "algorithm": "MockGeneration",
    "target_feature": 0,
    "length": 200,
    "n_proposals": 100,
    "batch_size": 64,
    "max_attempts": 10,
    "energy_threshold": -0.5,
    "output_format": "csv",
}

ALGORITHM_CONFIGS: Dict[str, Dict[str, Any]] = {
    "FastSeqProp": {
        "n_steps": 200,
        "learning_rate": 0.5,
        "n_samples": 10,
        "bending_factor": 1.0,
        "a_min": -2.0,
        "a_max": 6.0,
    },
    "SimulatedAnnealing": {
        "n_steps": 2000,
        "n_positions": 5,
        "gamma": 0.501,
        "bending_factor": 0.0,
        "a_min": -2.0,
        "a_max": 6.0,
    },
    "MockGeneration": {
        "random_seed": 42,
        "min_gc_content": 0.3,
        "max_gc_content": 0.7,
    },
}

REAL_GENERATION_LENGTH = 200

_TORCH_ARANGE_LOCK = threading.Lock()


def setup_boda_environment() -> Dict[str, Any]:
    return setup_boda_runtime(include_generators=True)


@contextlib.contextmanager
def _device_aware_arange(device):
    """Patch the pinned upstream CPU/CUDA index mismatch for one call."""
    if torch.device(device).type != "cuda":
        yield
        return
    with _TORCH_ARANGE_LOCK:
        original = torch.arange

        def arange(*args, **kwargs):
            kwargs.setdefault("device", device)
            return original(*args, **kwargs)

        torch.arange = arange
        try:
            yield
        finally:
            torch.arange = original


def calculate_gc_content(sequence: str) -> float:
    if not sequence:
        return 0.0
    return (sequence.upper().count("G") + sequence.upper().count("C")) / len(
        sequence
    )


def mock_sequence_generation(
    length: int,
    n_proposals: int,
    target_feature: int = 0,
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    config = config or {}
    target_gc = {0: 0.45, 1: 0.55, 2: 0.50}.get(target_feature, 0.50)
    rng = np.random.default_rng(int(config.get("random_seed", 42)))
    sequences = []
    energies = []
    for _ in range(n_proposals):
        gc = float(np.clip(rng.normal(target_gc, 0.1), 0.2, 0.8))
        probabilities = [(1 - gc) / 2, gc / 2, gc / 2, (1 - gc) / 2]
        sequence = "".join(
            rng.choice(list("ACGT"), size=length, p=probabilities)
        )
        sequences.append(sequence)
        energies.append(
            float(rng.normal(-1.0, 0.5) + abs(calculate_gc_content(sequence) - target_gc) * 2.0)
        )
    return {
        "sequences": sequences,
        "energies": energies,
        "algorithm": "MockGeneration",
    }


def _real_generation_setup(
    model_path: Union[str, Path],
    env: Dict[str, Any],
    target_feature: int,
    length: int,
    config: Dict[str, Any],
):
    model = load_model_safely(env, model_path)
    device = model_device(model)
    model = model.to(device)
    model.eval()
    constants = env["constants"]
    utils = env["utils"]
    batch_size = int(config.get("batch_size", 16))
    data = torch.distributions.OneHotCategorical(
        logits=torch.randn(batch_size, length, 4, device=device)
    ).sample().permute(0, 2, 1)
    left = utils.dna2tensor(constants.MPRA_UPSTREAM[-200:]).unsqueeze(0)
    right = utils.dna2tensor(constants.MPRA_DOWNSTREAM[:200]).unsqueeze(0)
    energy = env["MinGapEnergy"](
        model=model,
        target_feature=target_feature,
        bending_factor=config.get("bending_factor", 0.0),
        a_min=config.get("a_min", float("-inf")),
        a_max=config.get("a_max", float("inf")),
    )
    return model, device, data, left, right, energy


def _proposals_to_records(
    proposals,
    energies,
    constants,
) -> tuple[list[str], list[float]]:
    indices = torch.argmax(proposals.detach().cpu(), dim=1)
    sequences = [
        "".join(constants.STANDARD_NT[index] for index in row)
        for row in indices.tolist()
    ]
    return sequences, [float(value) for value in energies.detach().cpu().tolist()]


def run_fast_seqprop_generation(
    model_path,
    boda_env,
    target_feature,
    length,
    n_proposals,
    config,
) -> Dict[str, Any]:
    _, device, data, left, right, energy = _real_generation_setup(
        model_path, boda_env, target_feature, length, config
    )
    params = boda_env["StraightThroughParameters"](
        data=data,
        n_samples=int(config.get("n_samples", 10)),
        use_norm=True,
        use_affine=False,
        left_flank=left.expand(data.shape[0], -1, -1),
        right_flank=right.expand(data.shape[0], -1, -1),
    ).to(device)
    generator = boda_env["FastSeqProp"](energy_fn=energy, params=params)
    with _device_aware_arange(device):
        payload = generator.generate(
            n_proposals=n_proposals,
            energy_threshold=float(config.get("energy_threshold", float("inf"))),
            max_attempts=int(config.get("max_attempts", 100)),
            n_steps=int(config.get("n_steps", 200)),
            learning_rate=float(config.get("learning_rate", 0.5)),
            create_plot=False,
        )
    sequences, energies = _proposals_to_records(
        payload["proposals"], payload["energies"], boda_env["constants"]
    )
    return {
        "sequences": sequences,
        "energies": energies,
        "algorithm": "FastSeqProp",
        "device": str(device),
    }


def run_simulated_annealing_generation(
    model_path,
    boda_env,
    target_feature,
    length,
    n_proposals,
    config,
) -> Dict[str, Any]:
    _, device, data, left, right, energy = _real_generation_setup(
        model_path, boda_env, target_feature, length, config
    )
    params = boda_env["BasicParameters"](
        data=data,
        left_flank=left.expand(data.shape[0], -1, -1),
        right_flank=right.expand(data.shape[0], -1, -1),
    ).to(device)
    generator = boda_env["SimulatedAnnealing"](
        params=params,
        energy_fn=energy,
        n_positions=int(config.get("n_positions", 5)),
        a=float(config.get("a", 1.0)),
        b=float(config.get("b", 1.0)),
        gamma=float(config.get("gamma", 0.501)),
    )
    with _device_aware_arange(device):
        payload = generator.generate(
            n_proposals=n_proposals,
            energy_threshold=float(config.get("energy_threshold", float("inf"))),
            max_attempts=int(config.get("max_attempts", 100)),
            n_steps=int(config.get("n_steps", 2000)),
        )
    sequences, energies = _proposals_to_records(
        payload["proposals"], payload["energies"], boda_env["constants"]
    )
    return {
        "sequences": sequences,
        "energies": energies,
        "algorithm": "SimulatedAnnealing",
        "device": str(device),
    }


def run_coda_generation(
    model_path: Optional[Union[str, Path]] = None,
    algorithm: Optional[str] = None,
    target_feature: Optional[int] = None,
    length: Optional[int] = None,
    n_proposals: Optional[int] = None,
    output_file: Optional[Union[str, Path]] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    config_sections = nested_config(config, "generation", "output")
    config_sections.update(kwargs)
    merged = {**DEFAULT_CONFIG, **config_sections}
    algorithm = algorithm or merged.get("default_algorithm") or "MockGeneration"
    target_feature = int(
        target_feature if target_feature is not None else merged["target_feature"]
    )
    length = int(length if length is not None else merged["length"])
    n_proposals = int(
        n_proposals if n_proposals is not None else merged["n_proposals"]
    )
    merged.update(
        {
            "algorithm": algorithm,
            "target_feature": target_feature,
            "length": length,
            "n_proposals": n_proposals,
        }
    )
    if algorithm not in ALGORITHM_CONFIGS:
        return {
            "status": "error",
            "message": f"Unknown algorithm: {algorithm}",
            "metadata": {"algorithm": algorithm},
        }
    if length <= 0 or n_proposals <= 0:
        return {"status": "error", "message": "length and n_proposals must be positive"}
    if algorithm != "MockGeneration" and length != REAL_GENERATION_LENGTH:
        return {
            "status": "error",
            "message": (
                f"{algorithm} requires length={REAL_GENERATION_LENGTH} "
                "with the pinned Malinois model"
            ),
            "metadata": {"algorithm": algorithm},
        }

    configured_algorithms = (config or {}).get("algorithms", {})
    algorithm_overrides = (
        configured_algorithms.get(algorithm, {})
        if isinstance(configured_algorithms, dict)
        else {}
    )
    algorithm_config = {
        **ALGORITHM_CONFIGS[algorithm],
        **(algorithm_overrides if isinstance(algorithm_overrides, dict) else {}),
        "energy_threshold": merged["energy_threshold"],
        "max_attempts": merged["max_attempts"],
        "batch_size": merged["batch_size"],
    }
    try:
        if algorithm == "MockGeneration":
            payload = mock_sequence_generation(
                length, n_proposals, target_feature, algorithm_config
            )
            device = "cpu"
        else:
            if not model_path or not Path(model_path).is_file():
                return {
                    "status": "error",
                    "message": f"Model file required for {algorithm}",
                    "metadata": {"algorithm": algorithm},
                }
            env = setup_boda_environment()
            if not env.get("available") or not env.get("generators_available"):
                return {
                    "status": "error",
                    "message": f"BODA generators unavailable: {env.get('error')}",
                    "metadata": {"algorithm": algorithm},
                }
            runner = (
                run_fast_seqprop_generation
                if algorithm == "FastSeqProp"
                else run_simulated_annealing_generation
            )
            payload = runner(
                model_path,
                env,
                target_feature,
                length,
                n_proposals,
                algorithm_config,
            )
            device = payload["device"]
    except Exception as exc:
        return {
            "status": "error",
            "message": f"Generation failed: {exc}",
            "metadata": {"algorithm": algorithm},
        }

    frame = pd.DataFrame(
        {
            "sequence": payload["sequences"],
            "energy": payload["energies"],
        }
    )
    frame["length"] = frame["sequence"].str.len()
    frame["gc_content"] = frame["sequence"].map(calculate_gc_content)
    frame = frame.sort_values("energy").reset_index(drop=True)

    threshold = float(merged["energy_threshold"])
    filtered = frame[frame["energy"] <= threshold]
    if filtered.empty:
        return {
            "status": "error",
            "message": f"No proposals met energy threshold {threshold}",
            "statistics": {
                "total_generated": len(frame),
                "after_filtering": 0,
            },
            "metadata": {"algorithm": algorithm},
        }
    frame = filtered

    output_path = None
    if output_file:
        try:
            output_path = validate_output_file(output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            frame.to_csv(output_path, index=False)
        except (OSError, ValueError) as exc:
            return {"status": "error", "message": f"Output failed: {exc}"}

    energies = frame["energy"].to_numpy()
    return {
        "status": "success",
        "message": f"Generated {len(frame)} sequences using {algorithm}",
        "sequences": frame.to_dict("records"),
        "statistics": {
            "total_generated": len(payload["sequences"]),
            "after_filtering": len(frame),
            "success_rate": len(frame) / n_proposals,
            "energy_stats": {
                "mean": float(np.mean(energies)),
                "std": float(np.std(energies)),
                "min": float(np.min(energies)),
                "max": float(np.max(energies)),
                "threshold": threshold,
            },
            "sequence_stats": {
                "length_mean": float(frame["length"].mean()),
                "gc_content_mean": float(frame["gc_content"].mean()),
                "gc_content_std": float(frame["gc_content"].std(ddof=0)),
            },
        },
        "output_file": str(output_path) if output_path else None,
        "metadata": {
            "algorithm": algorithm,
            "target_feature": target_feature,
            "device": device,
            "energy_threshold": threshold,
            "config": merged,
            "model_path": str(model_path) if model_path else None,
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
    parser.add_argument(
        "--algorithm",
        "-a",
        default=None,
        choices=sorted(ALGORITHM_CONFIGS),
    )
    parser.add_argument("--target-feature", "-t", type=int)
    parser.add_argument("--length", "-l", type=int)
    parser.add_argument("--n-proposals", "-n", type=int)
    parser.add_argument("--output", "-o")
    parser.add_argument("--config", "-c")
    parser.add_argument("--energy-threshold", type=float)
    parser.add_argument("--result-json")
    parser.add_argument("--json", action="store_true")
    arguments = parser.parse_args()

    config: Dict[str, Any] = {}
    if arguments.config:
        config = json.loads(Path(arguments.config).read_text())
    if arguments.energy_threshold is not None:
        config["energy_threshold"] = arguments.energy_threshold
    result = run_coda_generation(
        model_path=arguments.model_path,
        algorithm=arguments.algorithm,
        target_feature=arguments.target_feature,
        length=arguments.length,
        n_proposals=arguments.n_proposals,
        output_file=arguments.output,
        config=config,
    )
    if not arguments.json:
        print(
            f"{result['status']}: {result.get('message', '')}",
            file=sys.stderr,
        )
    _emit(result, arguments.result_json, arguments.json)
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
