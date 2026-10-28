"""Small end-to-end scenarios that exercise the synchronized MCP paths."""

from __future__ import annotations


def test_generate_validate_predict_workflow():
    from src.server import (
        generate_dna_sequences,
        predict_dna_activity,
        validate_dna_sequences,
    )

    generated = generate_dna_sequences.fn(
        algorithm="MockGeneration",
        length=150,
        n_proposals=5,
        energy_threshold=100.0,
    )
    assert generated["status"] == "success"
    sequences = [item["sequence"] for item in generated["sequences"]]

    validation = validate_dna_sequences.fn(sequences)
    assert validation["status"] == "success"
    assert validation["valid_sequences"] == len(sequences)

    prediction = predict_dna_activity.fn(
        sequences=sequences[:2],
        validate_only=True,
    )
    assert prediction["status"] == "success"
    assert prediction["validation"]["valid_sequences"] == 2


def test_quality_control_workflow_reports_invalid_sequences():
    from src.server import validate_dna_sequences

    result = validate_dna_sequences.fn(
        ["ACGT" * 25, "XYZ123", "", "atcg" * 10]
    )

    assert result["status"] == "success"
    assert result["valid_sequences"] == 2
    assert result["invalid_sequences"] == 2
    assert len(result["validation_details"]["invalid"]) == 2


def test_researcher_discovery_workflow():
    from src.server import get_coda_info

    result = get_coda_info.fn()
    info = result["coda_info"]

    assert result["status"] == "success"
    assert len(info["submit_tools"]) == 4
    assert info["algorithms"][0] == "MockGeneration"
