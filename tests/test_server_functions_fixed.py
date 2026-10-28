"""Regression checks for the corrected FastMCP `.fn` invocation contract."""

from __future__ import annotations

import inspect


def test_tool_fn_returns_plain_data_without_coroutines():
    from src.server import generate_dna_sequences, validate_dna_sequences

    validation = validate_dna_sequences.fn(["ATCGATCG", "INVALID123"])
    generation = generate_dna_sequences.fn(
        algorithm="MockGeneration",
        length=60,
        n_proposals=2,
        energy_threshold=100.0,
    )

    assert inspect.isawaitable(validation) is False
    assert inspect.isawaitable(generation) is False
    assert validation["status"] == "success"
    assert generation["status"] == "success"


def test_submit_functions_reject_missing_inputs():
    from src.server import (
        submit_coda_model_training,
        submit_dna_activity_prediction,
    )

    prediction = submit_dna_activity_prediction.fn(
        input_file="/missing/input.txt",
        model_path="/missing/model.tar.gz",
    )
    training = submit_coda_model_training.fn(
        data_file="/missing/train.tsv",
        output_dir="/data1024/macromnex/tmp/coda_mcp/test-output",
    )

    assert prediction["status"] == "error"
    assert training["status"] == "error"
