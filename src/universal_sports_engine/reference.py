"""Transparent provisional league-level reference anchors."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ReferenceAnchor:
    mean_home_score: float
    mean_away_score: float
    total_score_sd: float
    margin_sd: float
    tolerance_fraction: float
    evidence_status: str


ANCHORS = {
    "mlb": ReferenceAnchor(4.55, 4.30, 4.60, 4.40, 0.25, "provisional_reference_anchor"),
    "nba": ReferenceAnchor(116.0, 113.0, 20.0, 15.0, 0.20, "provisional_reference_anchor"),
    "wnba": ReferenceAnchor(82.0, 80.0, 17.5, 14.0, 0.22, "provisional_reference_anchor"),
    "ncaambb": ReferenceAnchor(75.0, 72.0, 16.5, 14.0, 0.22, "provisional_reference_anchor"),
    "nfl": ReferenceAnchor(23.5, 21.8, 13.7, 14.0, 0.25, "provisional_reference_anchor"),
    "ncaaf": ReferenceAnchor(29.0, 26.5, 15.7, 18.0, 0.25, "provisional_reference_anchor"),
    "nhl": ReferenceAnchor(3.20, 2.95, 2.30, 2.40, 0.30, "provisional_reference_anchor"),
}
