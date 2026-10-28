"""CODA MCP server with synchronous and asynchronous tool entrypoints."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from loguru import logger


SCRIPT_DIR = Path(__file__).parent.resolve()
MCP_ROOT = SCRIPT_DIR.parent
SCRIPTS_DIR = MCP_ROOT / "scripts"
for path in (MCP_ROOT, SCRIPT_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fastmcp import FastMCP
from jobs.manager import job_manager
from scripts.lib.path_utils import (
    validate_input_file,
    validate_output_directory,
    validate_output_file,
)


mcp = FastMCP("coda")


def _result_error(message: str) -> Dict[str, Any]:
    return {"status": "error", "error": message}


def _run_script(
    script_name: str,
    args: Dict[str, Any],
    *,
    gpu: bool,
    timeout: float = 1800,
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    del metadata
    return _run_script_impl(script_name, args, gpu=gpu, timeout=timeout)


def _run_script_impl(
    script_name: str,
    args: Dict[str, Any],
    *,
    gpu: bool,
    timeout: float = 1800,
) -> Dict[str, Any]:
    script_path = SCRIPTS_DIR / script_name
    command = job_manager._build_command(
        script_path=str(script_path),
        args={**args, "json": True},
        gpu=gpu,
        interpreter=job_manager.interpreter,
        timeout_seconds=timeout,
    )
    env = os.environ.copy()
    env.setdefault("TMPDIR", "/data1024/macromnex/tmp/coda_mcp")
    if gpu:
        env["CODA_USE_GPU"] = "1"
        env["CODA_GPU_SCHEDULER_ACTIVE"] = "1"
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(MCP_ROOT),
        env=env,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
        return _result_error(f"{script_name} timed out after {timeout:.0f}s")
    if process.returncode != 0:
        return _result_error(
            stderr.strip()
            or stdout.strip()
            or f"{script_name} exited {process.returncode}"
        )
    try:
        payload = json.loads(stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        return _result_error(f"Invalid structured output from {script_name}: {exc}")
    return payload


def _unique_run_dir(base: Path) -> Path:
    destination = validate_output_directory(base)
    run_dir = destination / f"run-{uuid.uuid4().hex[:8]}"
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


@mcp.tool()
def get_job_status(job_id: str) -> dict:
    """Return a job's current lifecycle status."""
    return job_manager.get_job_status(job_id)


@mcp.tool()
def get_job_result(job_id: str) -> dict:
    """Return a completed job's verified artifacts and result payload."""
    return job_manager.get_job_result(job_id)


@mcp.tool()
def get_job_log(job_id: str, tail: int = 50) -> dict:
    """Return the tail of a job log; tail=0 returns all lines."""
    return job_manager.get_job_log(job_id, tail)


@mcp.tool()
def cancel_job(job_id: str) -> dict:
    """Cancel a running job process group."""
    return job_manager.cancel_job(job_id)


@mcp.tool()
def list_jobs(status: Optional[str] = None) -> dict:
    """List persisted jobs, optionally filtered by lifecycle status."""
    return job_manager.list_jobs(status)


@mcp.tool()
def predict_dna_activity(
    sequences: Union[str, List[str]],
    model_path: Optional[str] = None,
    input_file: Optional[str] = None,
    output_file: Optional[str] = None,
    batch_size: int = 128,
    use_reverse_complement: bool = True,
    validate_only: bool = False,
) -> dict:
    """Predict K562, HepG2 and SKNSH activity using a CODA model."""
    if isinstance(sequences, str):
        sequences = [sequences]
    sequences = [str(sequence).strip() for sequence in sequences or [] if str(sequence).strip()]

    if validate_only:
        from scripts.lib.boda_utils import validate_sequences

        validation = validate_sequences(sequences)
        return {
            "status": validation["status"],
            "sequences": sequences,
            "validation": validation,
        }

    if not sequences and not input_file:
        return _result_error("Provide sequences or input_file")
    if not model_path:
        return _result_error("model_path is required")
    try:
        validate_input_file(model_path)
        if input_file:
            validate_input_file(input_file)
        if output_file:
            validate_output_file(output_file)
    except ValueError as exc:
        return _result_error(str(exc))

    args: Dict[str, Any] = {
        "model-path": model_path,
        "batch-size": batch_size,
        "no-reverse-complement": not use_reverse_complement,
    }
    if input_file:
        args["input"] = input_file
    else:
        args["sequences"] = ",".join(sequences)
    if output_file:
        args["output"] = output_file
    return _run_script("coda_model_inference.py", args, gpu=True)


@mcp.tool()
def generate_dna_sequences(
    algorithm: str = "MockGeneration",
    length: int = 200,
    n_proposals: int = 10,
    target_feature: int = 0,
    model_path: Optional[str] = None,
    output_file: Optional[str] = None,
    energy_threshold: float = -0.5,
) -> dict:
    """Generate DNA sequences with MockGeneration or a real BODA optimizer."""
    if algorithm not in {"MockGeneration", "FastSeqProp", "SimulatedAnnealing"}:
        return _result_error(f"Unsupported algorithm: {algorithm}")
    if length <= 0 or n_proposals <= 0:
        return _result_error("length and n_proposals must be positive")
    if algorithm != "MockGeneration":
        if not model_path:
            return _result_error(f"model_path is required for {algorithm}")
        try:
            validate_input_file(model_path)
        except ValueError as exc:
            return _result_error(str(exc))
    if output_file:
        try:
            validate_output_file(output_file)
        except ValueError as exc:
            return _result_error(str(exc))

    args: Dict[str, Any] = {
        "algorithm": algorithm,
        "length": length,
        "n-proposals": n_proposals,
        "target-feature": target_feature,
        "energy-threshold": energy_threshold,
    }
    if model_path:
        args["model-path"] = model_path
    if output_file:
        args["output"] = output_file
    return _run_script(
        "coda_sequence_generation.py",
        args,
        gpu=algorithm != "MockGeneration",
        metadata={"energy_threshold": energy_threshold},
    )


@mcp.tool()
def submit_dna_activity_prediction(
    input_file: str,
    model_path: str,
    output_dir: Optional[str] = None,
    batch_size: int = 128,
    use_reverse_complement: bool = True,
    job_name: Optional[str] = None,
) -> dict:
    """Submit background DNA activity prediction."""
    try:
        validate_input_file(input_file)
        validate_input_file(model_path)
        base = validate_output_directory(
            output_dir or "/data1024/macromnex/tmp/coda_mcp/jobs-output"
        )
        run_dir = _unique_run_dir(base)
    except ValueError as exc:
        return _result_error(str(exc))
    csv_path = run_dir / "predictions.csv"
    result_path = run_dir / "result.json"
    metadata = {
        "batch_size": batch_size,
        "use_reverse_complement": use_reverse_complement,
        "input_file": input_file,
        "model_path": model_path,
    }
    return job_manager.submit_job(
        script_path=str(SCRIPTS_DIR / "coda_model_inference.py"),
        args={
            "model-path": model_path,
            "input": input_file,
            "output": str(csv_path),
            "batch-size": batch_size,
            "no-reverse-complement": not use_reverse_complement,
            "result-json": str(result_path),
        },
        job_name=job_name or f"dna_prediction_{Path(input_file).stem}",
        expected_outputs=[str(csv_path), str(result_path)],
        gpu=True,
        metadata=metadata,
    )


@mcp.tool()
def submit_dna_sequence_generation(
    algorithm: str,
    length: int = 200,
    n_proposals: int = 100,
    target_feature: int = 0,
    model_path: Optional[str] = None,
    output_dir: Optional[str] = None,
    energy_threshold: float = -0.5,
    job_name: Optional[str] = None,
) -> dict:
    """Submit background DNA sequence generation."""
    if algorithm not in {"MockGeneration", "FastSeqProp", "SimulatedAnnealing"}:
        return _result_error(f"Unsupported algorithm: {algorithm}")
    if algorithm != "MockGeneration":
        if not model_path:
            return _result_error(f"model_path is required for {algorithm}")
        try:
            validate_input_file(model_path)
        except ValueError as exc:
            return _result_error(str(exc))
    try:
        base = validate_output_directory(
            output_dir or "/data1024/macromnex/tmp/coda_mcp/jobs-output"
        )
        run_dir = _unique_run_dir(base)
    except ValueError as exc:
        return _result_error(str(exc))
    csv_path = run_dir / "generated_sequences.csv"
    result_path = run_dir / "result.json"
    metadata = {
        "algorithm": algorithm,
        "length": length,
        "n_proposals": n_proposals,
        "target_feature": target_feature,
        "model_path": model_path,
        "energy_threshold": energy_threshold,
    }
    return job_manager.submit_job(
        script_path=str(SCRIPTS_DIR / "coda_sequence_generation.py"),
        args={
            "algorithm": algorithm,
            "length": length,
            "n-proposals": n_proposals,
            "target-feature": target_feature,
            "model-path": model_path,
            "output": str(csv_path),
            "energy-threshold": energy_threshold,
            "result-json": str(result_path),
        },
        job_name=job_name or f"dna_generation_{algorithm}_{n_proposals}",
        expected_outputs=[str(csv_path), str(result_path)],
        gpu=algorithm != "MockGeneration",
        metadata=metadata,
    )


@mcp.tool()
def submit_coda_model_training(
    data_file: str,
    output_dir: str,
    training_mode: str = "real",
    max_epochs: int = 5,
    batch_size: int = 64,
    lr: float = 0.001,
    job_name: Optional[str] = None,
) -> dict:
    """Submit CODA model training; real mode never falls back to mock."""
    if training_mode not in {"real", "mock"}:
        return _result_error(f"Unsupported training_mode: {training_mode}")
    try:
        validate_input_file(data_file)
        base = validate_output_directory(output_dir)
        run_dir = _unique_run_dir(base)
    except ValueError as exc:
        return _result_error(str(exc))
    result_path = run_dir / "result.json"
    model_path = (
        run_dir / "model_artifacts.tar.gz"
        if training_mode == "real"
        else run_dir / "mock_model.pt"
    )
    args = {
        "data-file": data_file,
        "output-dir": str(run_dir),
        "training-mode": training_mode,
        "max-epochs": max_epochs,
        "batch-size": batch_size,
        "lr": lr,
        "result-json": str(result_path),
    }
    if training_mode == "real":
        args["accelerator"] = "gpu"
    metadata = {
        "training_mode": training_mode,
        "max_epochs": max_epochs,
        "batch_size": batch_size,
        "lr": lr,
        "data_file": data_file,
    }
    return job_manager.submit_job(
        script_path=str(SCRIPTS_DIR / "coda_model_training.py"),
        args=args,
        job_name=job_name or f"coda_training_{Path(data_file).stem}",
        expected_outputs=[str(model_path), str(result_path)],
        gpu=training_mode == "real",
        metadata=metadata,
    )


@mcp.tool()
def submit_batch_dna_prediction(
    input_files: List[str],
    model_path: str,
    output_dir: Optional[str] = None,
    batch_size: int = 128,
    job_name: Optional[str] = None,
) -> dict:
    """Submit one verified prediction artifact per input file."""
    if not input_files:
        return _result_error("input_files must not be empty")
    try:
        validate_input_file(model_path)
        for value in input_files:
            validate_input_file(value)
        base = validate_output_directory(
            output_dir or "/data1024/macromnex/tmp/coda_mcp/jobs-output"
        )
        run_dir = _unique_run_dir(base)
    except ValueError as exc:
        return _result_error(str(exc))
    result_path = run_dir / "result.json"
    expected = [
        str(run_dir / f"{index:03d}-{Path(value).stem}-predictions.csv")
        for index, value in enumerate(input_files)
    ]
    expected.append(str(result_path))
    metadata = {
        "batch_size": batch_size,
        "input_files": input_files,
        "model_path": model_path,
    }
    return job_manager.submit_job(
        script_path=str(SCRIPTS_DIR / "coda_batch_prediction.py"),
        args={
            "input-files-json": json.dumps(input_files),
            "model-path": model_path,
            "output-dir": str(run_dir),
            "batch-size": batch_size,
            "result-json": str(result_path),
        },
        job_name=job_name or f"batch_prediction_{len(input_files)}_files",
        expected_outputs=expected,
        gpu=True,
        metadata=metadata,
    )


@mcp.tool()
def validate_dna_sequences(sequences: Union[str, List[str]]) -> dict:
    """Validate DNA sequence characters and lengths."""
    from scripts.lib.boda_utils import validate_sequences

    if isinstance(sequences, str):
        sequences = [sequences]
    validation = validate_sequences(sequences or [])
    details = validation.get("invalid_sequences", [])
    return {
        **validation,
        "invalid_sequences": len(details),
        "validation_details": {
            "invalid": details,
            "issues": validation.get("issues", []),
        },
    }


@mcp.tool()
def get_coda_info() -> dict:
    """Describe CODA capabilities and supported workflows."""
    return {
        "status": "success",
        "coda_info": {
            "description": "CODA DNA activity prediction and sequence design",
            "cell_types": {"0": "K562", "1": "HepG2", "2": "SKNSH"},
            "algorithms": [
                "MockGeneration",
                "FastSeqProp",
                "SimulatedAnnealing",
            ],
            "sync_tools": [
                "predict_dna_activity",
                "generate_dna_sequences",
                "validate_dna_sequences",
            ],
            "submit_tools": [
                "submit_dna_activity_prediction",
                "submit_dna_sequence_generation",
                "submit_coda_model_training",
                "submit_batch_dna_prediction",
            ],
        },
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
