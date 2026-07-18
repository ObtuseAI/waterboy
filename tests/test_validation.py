from __future__ import annotations

from universal_sports_engine.league_packs.registry import league_ids
from universal_sports_engine.validation import run_negative_controls, validate_all


def test_all_reference_anchor_validations_are_honestly_provisional() -> None:
    reports = validate_all(500, 700, 1)
    assert tuple(report.league for report in reports) == league_ids()
    assert all(report.status == "provisional_reference_anchor" for report in reports)


def test_negative_controls_pass() -> None:
    controls = run_negative_controls(2026)
    failures = tuple(control for control in controls if not control[1])
    assert not failures, failures
