"""Direct contract tests for the registered FastMCP tools."""

from __future__ import annotations


def test_server_import_and_tool_inventory():
    from src.server import mcp

    tools = set(mcp._tool_manager._tools)
    expected = {
        "predict_dna_activity",
        "generate_dna_sequences",
        "submit_dna_activity_prediction",
        "submit_dna_sequence_generation",
        "submit_coda_model_training",
        "submit_batch_dna_prediction",
        "get_job_status",
        "get_job_result",
        "get_job_log",
        "cancel_job",
        "list_jobs",
        "validate_dna_sequences",
        "get_coda_info",
    }
    assert tools == expected


def test_get_coda_info():
    from src.server import get_coda_info

    result = get_coda_info.fn()
    assert result["status"] == "success"
    assert result["coda_info"]["cell_types"] == {
        "0": "K562",
        "1": "HepG2",
        "2": "SKNSH",
    }


def test_validate_sequences():
    from src.server import validate_dna_sequences

    result = validate_dna_sequences.fn(
        ["ATCGATCG", "GGCCTTAA", "INVALID123"]
    )
    assert result["status"] == "success"
    assert result["valid_sequences"] == 2
    assert result["invalid_sequences"] == 1


def test_mock_generation():
    from src.server import generate_dna_sequences

    result = generate_dna_sequences.fn(
        algorithm="MockGeneration",
        length=100,
        n_proposals=3,
        energy_threshold=100.0,
    )
    assert result["status"] == "success"
    assert len(result["sequences"]) == 3


def test_job_manager():
    from jobs.manager import job_manager

    result = job_manager.list_jobs()
    assert result["status"] == "success"


def test_predict_validation_only():
    from src.server import predict_dna_activity

    result = predict_dna_activity.fn(
        sequences=["ATCG" * 20],
        validate_only=True,
    )
    assert result["status"] == "success"
    assert result["validation"]["valid_sequences"] == 1
