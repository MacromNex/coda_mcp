#!/usr/bin/env python3
"""Smoke tests for the CODA MCP server."""

from __future__ import annotations

import sys
from pathlib import Path


PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "src"))


def test_server_import():
    from src.server import mcp

    assert mcp.name == "coda"


def test_job_manager():
    from jobs.manager import job_manager

    result = job_manager.list_jobs()
    assert result["status"] == "success"


def test_validation():
    from scripts.lib.boda_utils import validate_sequences

    result = validate_sequences(["ATCGATCG", "INVALID123"])
    assert result["status"] == "success"
    assert result["valid_sequences"] == 1
    assert len(result["invalid_sequences"]) == 1


def test_mock_generation():
    from scripts.coda_sequence_generation import run_coda_generation

    result = run_coda_generation(
        algorithm="MockGeneration",
        length=50,
        n_proposals=3,
        config={"energy_threshold": 100.0},
    )
    assert result["status"] == "success"
    assert len(result["sequences"]) == 3


if __name__ == "__main__":
    tests = [
        test_server_import,
        test_job_manager,
        test_validation,
        test_mock_generation,
    ]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print(f"PASS {len(tests)}/{len(tests)}")
