"""End-to-end lifecycle tests for the asynchronous job API."""

from __future__ import annotations

import time


def _wait_for_terminal(manager, job_id: str, timeout: float = 30):
    deadline = time.monotonic() + timeout
    status = None
    while time.monotonic() < deadline:
        status = manager.get_job_status(job_id)
        if status.get("status") in {
            "completed",
            "failed",
            "cancelled",
            "timeout",
        }:
            return status
        time.sleep(0.1)
    return status


def test_submit_job_lifecycle(monkeypatch, tmp_path):
    import src.server as server
    from src.jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs")
    monkeypatch.setattr(server, "job_manager", manager)

    submitted = server.submit_dna_sequence_generation.fn(
        algorithm="MockGeneration",
        length=50,
        n_proposals=2,
        energy_threshold=100.0,
        output_dir=str(tmp_path / "output"),
    )
    assert submitted["status"] == "submitted"
    job_id = submitted["job_id"]

    status = _wait_for_terminal(manager, job_id)
    assert status["status"] == "completed"

    result = manager.get_job_result(job_id)
    assert result["status"] == "success"
    assert result["result"]["status"] == "success"
    assert len(result["result"]["sequences"]) == 2

    log = manager.get_job_log(job_id, tail=20)
    assert log["status"] == "success"
    assert log["total_lines"] >= 0


def test_job_manager_direct_access(tmp_path):
    from src.jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs")
    result = manager.list_jobs()

    assert result["status"] == "success"
    assert result["jobs"] == []
