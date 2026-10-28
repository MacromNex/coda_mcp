"""Regression tests for BUG-CODA-017 through BUG-CODA-020."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest


PROJECT = Path(__file__).resolve().parents[1]
MAIN_PYTHON = Path(sys.executable)

sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "src"))
sys.path.insert(0, str(PROJECT / "scripts"))


def test_nested_inference_config_changes_runtime_batch_size(tmp_path, monkeypatch):
    import torch

    from scripts import coda_model_inference

    batch_sizes = []

    class FakeModel:
        def eval(self):
            return self

        def to(self, device):
            return self

        def parameters(self):
            return iter([torch.zeros(1, requires_grad=True)])

        def __call__(self, batch):
            batch_sizes.append(batch.shape[0])
            return torch.zeros((batch.shape[0], 3))

    model_file = tmp_path / "model.tar.gz"
    model_file.write_bytes(b"fixture")
    monkeypatch.setattr(
        coda_model_inference,
        "setup_boda_environment",
        lambda: {
            "available": True,
            "dna2tensor": lambda sequence: torch.ones(4, len(sequence)),
            "utils": None,
            "constants": None,
        },
    )
    monkeypatch.setattr(
        coda_model_inference,
        "load_model_safely",
        lambda env, path: FakeModel(),
    )
    monkeypatch.setattr(
        coda_model_inference,
        "pad_sequence",
        lambda sequence, length, env=None: sequence.ljust(length, "A"),
    )
    monkeypatch.setattr(
        coda_model_inference,
        "reverse_complement",
        lambda batch, env=None: batch,
    )

    result = coda_model_inference.run_coda_inference(
        model_path=model_file,
        sequences=["A" * 600] * 8,
        config={"inference": {"batch_size": 7}},
    )

    assert result["status"] == "success"
    assert batch_sizes[:2] == [7, 7]
    assert batch_sizes[2:] == [1, 1]


def test_nested_generation_config_supplies_runtime_defaults():
    from scripts import coda_sequence_generation

    result = coda_sequence_generation.run_coda_generation(
        config={
            "generation": {
                "default_algorithm": "MockGeneration",
                "length": 20,
                "n_proposals": 2,
                "energy_threshold": 10.0,
            },
            "output": {"format": "csv"},
        }
    )

    assert result["status"] == "success"
    assert len(result["sequences"]) == 2
    assert {len(item["sequence"]) for item in result["sequences"]} == {20}


def test_nested_generation_algorithm_config_reaches_real_runner(
    tmp_path, monkeypatch
):
    from scripts import coda_sequence_generation

    captured = {}
    model_file = tmp_path / "model.tar.gz"
    model_file.write_bytes(b"fixture")
    monkeypatch.setattr(
        coda_sequence_generation,
        "setup_boda_environment",
        lambda: {"available": True, "generators_available": True},
    )

    def fake_runner(model_path, env, target_feature, length, n_proposals, config):
        captured.update(config)
        return {
            "sequences": ["A" * length],
            "energies": [-1.0],
            "algorithm": "FastSeqProp",
            "device": "cpu",
        }

    monkeypatch.setattr(
        coda_sequence_generation,
        "run_fast_seqprop_generation",
        fake_runner,
    )
    result = coda_sequence_generation.run_coda_generation(
        model_path=model_file,
        algorithm="FastSeqProp",
        length=200,
        n_proposals=1,
        config={
            "generation": {"energy_threshold": -0.25},
            "algorithms": {"FastSeqProp": {"n_steps": 77}},
        },
    )

    assert result["status"] == "success"
    assert captured["n_steps"] == 77
    assert captured["energy_threshold"] == -0.25


def test_nested_training_config_supplies_runtime_defaults(tmp_path):
    from scripts import coda_model_training

    data = tmp_path / "train.tsv"
    data.write_text(
        "sequence\tactivity\n" + ("ACGT" * 50) + "\t0.2\n",
    )
    result = coda_model_training.run_coda_training(
        data_file=data,
        output_dir=tmp_path / "out",
        training_mode="mock",
        config={"training": {"max_epochs": 1}},
    )

    assert result["status"] == "success"
    assert result["metrics"]["epochs_completed"] == 1


def test_nested_training_model_input_length_is_applied(tmp_path):
    from scripts import coda_model_training

    data = tmp_path / "train.tsv"
    data.write_text(
        "sequence\tactivity\n" + ("ACGT" * 50) + "\t0.2\n",
    )
    result = coda_model_training.run_coda_training(
        data_file=data,
        output_dir=tmp_path / "out",
        training_mode="mock",
        config={"model": {"input_length": 320}},
    )

    assert result["status"] == "success"
    assert result["metadata"]["config"]["padded_seq_len"] == 320


def test_job_manager_reconciles_jobs_left_running_by_restart(tmp_path):
    from src.jobs.manager import JobManager

    jobs = tmp_path / "jobs"
    job_dir = jobs / "deadbeef"
    job_dir.mkdir(parents=True)
    (job_dir / "metadata.json").write_text(
        json.dumps(
            {
                "job_id": "deadbeef",
                "job_name": "interrupted",
                "script": "script.py",
                "args": {},
                "status": "running",
                "submitted_at": "2026-10-28T00:00:00",
                "started_at": "2026-10-28T00:00:01",
                "completed_at": None,
                "error": None,
                "expected_outputs": [],
            }
        )
    )

    manager = JobManager(jobs, interpreter=str(MAIN_PYTHON))
    status = manager.get_job_status("deadbeef")
    cancelled = manager.cancel_job("deadbeef")

    assert status["status"] == "failed"
    assert "restart" in status["error"].lower()
    assert status["completed_at"]
    assert cancelled["status"] == "success"


def test_async_generation_forwards_energy_threshold(tmp_path, monkeypatch):
    import src.server as server

    captured = {}
    model_file = tmp_path / "model.tar.gz"
    model_file.write_bytes(b"fixture")

    def fake_submit(**kwargs):
        captured.update(kwargs)
        return {"status": "submitted", "job_id": "deadbeef"}

    monkeypatch.setattr(server.job_manager, "submit_job", fake_submit)
    result = server.submit_dna_sequence_generation.fn(
        algorithm="MockGeneration",
        length=20,
        n_proposals=2,
        model_path=str(model_file),
        output_dir=str(tmp_path / "out"),
        energy_threshold=1.25,
    )

    assert result["status"] == "submitted"
    assert captured["args"]["energy-threshold"] == 1.25


def test_async_generation_metadata_records_energy_threshold(
    tmp_path, monkeypatch
):
    import src.server as server

    captured = {}
    model_file = tmp_path / "model.tar.gz"
    model_file.write_bytes(b"fixture")

    def fake_submit(**kwargs):
        captured.update(kwargs)
        return {"status": "submitted", "job_id": "deadbeef"}

    monkeypatch.setattr(server.job_manager, "submit_job", fake_submit)
    server.submit_dna_sequence_generation.fn(
        algorithm="MockGeneration",
        length=20,
        n_proposals=2,
        model_path=str(model_file),
        output_dir=str(tmp_path / "out"),
        energy_threshold=1.25,
    )

    assert captured["metadata"]["energy_threshold"] == 1.25


def test_second_manager_reconciles_stale_metadata_at_startup(tmp_path):
    from src.jobs.manager import JobManager

    jobs = tmp_path / "jobs"
    job_dir = jobs / "deadbeef"
    job_dir.mkdir(parents=True)
    metadata_path = job_dir / "metadata.json"
    metadata_path.write_text(
        json.dumps(
            {
                "job_id": "deadbeef",
                "job_name": "stale",
                "script": "script.py",
                "args": {},
                "status": "running",
                "submitted_at": "2026-10-28T00:00:00",
                "started_at": "2026-10-28T00:00:01",
                "completed_at": None,
                "error": None,
                "expected_outputs": [],
            }
        )
    )
    first = JobManager(jobs, interpreter=str(MAIN_PYTHON))
    assert first.get_job_status("deadbeef")["status"] == "failed"
    metadata_path.write_text(
        metadata_path.read_text()
        .replace('"failed"', '"running"')
        .replace('"Interrupted by server restart before job completion"', "null")
        .replace('"completed_at": "', '"completed_at": null, "ignored_at": "')
    )

    second = JobManager(jobs, interpreter=str(MAIN_PYTHON))
    status = second.get_job_status("deadbeef")

    assert status["status"] == "failed"
    assert "restart" in status["error"].lower()


def test_cancel_pending_job_before_process_registration(tmp_path, monkeypatch):
    from src.jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs", interpreter=str(MAIN_PYTHON))
    monkeypatch.setattr(manager, "_start_job", lambda *args, **kwargs: None)
    submitted = manager.submit_job(
        str(tmp_path / "script.py"),
        {},
        expected_outputs=[],
        interpreter=str(MAIN_PYTHON),
    )

    cancelled = manager.cancel_job(submitted["job_id"])
    status = manager.get_job_status(submitted["job_id"])

    assert cancelled["status"] == "success"
    assert status["status"] == "cancelled"


def test_readme_tool_names_match_registry():
    from src.server import mcp

    registry = set(mcp._tool_manager._tools)
    readme = (PROJECT / "README.md").read_text()
    documented = set(re.findall(r"`([a-z][a-z0-9_]+)\(\)`", readme))

    assert documented == registry


def test_default_jobs_root_is_outside_checkout(tmp_path, monkeypatch):
    from src.jobs.manager import JobManager

    monkeypatch.delenv("CODA_JOBS_DIR", raising=False)
    monkeypatch.delenv("CODA_RUNTIME_ROOT", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    manager = JobManager(interpreter=str(MAIN_PYTHON))
    jobs_dir = manager.jobs_dir.resolve()

    assert PROJECT.resolve() not in jobs_dir.parents
    assert jobs_dir != PROJECT.resolve()
