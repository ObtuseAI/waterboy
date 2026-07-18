from __future__ import annotations

from universal_sports_engine.dummy_bridge.contracts import evidence_from_result, generic_fixture
from universal_sports_engine.simulation import simulate_game


def test_generic_fixture_contains_no_sports_semantics() -> None:
    state, action, observation = generic_fixture(8)
    serialized = repr((state, action, observation)).lower()
    prohibited = ("league", "player", "ball", "puck", "possession", "wager")
    assert not any(term in serialized for term in prohibited)


def test_evidence_preserves_provisional_boundary() -> None:
    evidence = evidence_from_result(simulate_game("nhl", 8))
    assert evidence.validation_tier == "provisional_reference_anchor"
    assert any("No licensed point-in-time" in limitation for limitation in evidence.limitations)
