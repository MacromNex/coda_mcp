"""Black-box-adjacent batch behavior tests using the underlying MCP tools."""

from __future__ import annotations

import time


def test_batch_sequence_validation():
    from src.server import validate_dna_sequences

    sequences = [
        "ATCGATCGATCG",
        "GGCCTTAAGGCC",
        "INVALID123",
        "ATCGNNNATCG",
        "XYZTUVW",
        "atcgatcg",
        "ATCG-ATCG",
        "TTTTAAAAAGGGGCCCC",
        "",
        "ACGT" * 10,
    ]
    result = validate_dna_sequences.fn(sequences)

    assert result["status"] == "success"
    assert result["valid_sequences"] + result["invalid_sequences"] == len(sequences)
    assert result["valid_sequences"] >= 5


def test_batch_sequence_generation():
    from src.server import generate_dna_sequences

    total = 0
    for length, count in ((50, 2), (100, 3), (200, 5)):
        result = generate_dna_sequences.fn(
            algorithm="MockGeneration",
            length=length,
            n_proposals=count,
            energy_threshold=100.0,
        )
        assert result["status"] == "success"
        assert len(result["sequences"]) == count
        assert all(len(item["sequence"]) == length for item in result["sequences"])
        total += count

    assert total == 10


def test_concurrent_submission_tracks_all_jobs(monkeypatch, tmp_path):
    import src.server as server
    from src.jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs")
    monkeypatch.setattr(server, "job_manager", manager)
    submitted = []
    for length in (40, 50, 60, 70):
        result = server.submit_dna_sequence_generation.fn(
            algorithm="MockGeneration",
            length=length,
            n_proposals=1,
            output_dir=str(tmp_path / "out"),
        )
        assert result["status"] == "submitted"
        submitted.append(result["job_id"])

    assert len(set(submitted)) == len(submitted)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        jobs = manager.list_jobs()["jobs"]
        if len(jobs) == len(submitted) and all(
            job["status"] in {"completed", "failed"} for job in jobs
        ):
            break
        time.sleep(0.1)

    jobs = manager.list_jobs()["jobs"]
    assert {job["job_id"] for job in jobs} == set(submitted)
    assert all(job["status"] == "completed" for job in jobs)


def test_validation_and_generation_share_sequence_contract():
    from src.server import generate_dna_sequences, validate_dna_sequences

    generated = generate_dna_sequences.fn(
        algorithm="MockGeneration",
        length=80,
        n_proposals=4,
        energy_threshold=100.0,
    )
    sequences = [item["sequence"] for item in generated["sequences"]]
    validation = validate_dna_sequences.fn(sequences)

    assert validation["status"] == "success"
    assert validation["valid_sequences"] == len(sequences)
    assert validation["invalid_sequences"] == 0
