"""Assertion-based tests for the public synchronous tool functions."""

from __future__ import annotations


def test_get_coda_info_contract():
    from src.server import get_coda_info

    result = get_coda_info.fn()
    assert result["status"] == "success"
    assert result["coda_info"]["algorithms"] == [
        "MockGeneration",
        "FastSeqProp",
        "SimulatedAnnealing",
    ]


def test_validate_dna_sequences_contract():
    from src.server import validate_dna_sequences

    result = validate_dna_sequences.fn(
        ["ATCGATCG", "GGCCTTAA", "INVALID123"]
    )
    assert result["status"] == "success"
    assert result["valid_sequences"] == 2
    assert result["invalid_sequences"] == 1


def test_mock_generation_contract():
    from src.server import generate_dna_sequences

    result = generate_dna_sequences.fn(
        algorithm="MockGeneration",
        length=100,
        n_proposals=3,
        energy_threshold=100.0,
    )
    assert result["status"] == "success"
    assert result["metadata"]["algorithm"] == "MockGeneration"
    assert len(result["sequences"]) == 3


def test_predict_validation_only_does_not_require_model():
    from src.server import predict_dna_activity

    result = predict_dna_activity.fn(
        sequences=["ATCG" * 20],
        validate_only=True,
    )
    assert result["status"] == "success"
    assert result["validation"]["valid_sequences"] == 1
