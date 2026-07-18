"""Declarative rule-pack validation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Rule:
    rule_id: str
    description: str
    source: str
    effective_season: int


@dataclass(frozen=True, slots=True)
class RulePack:
    league: str
    version: str
    coverage_status: str
    source_version: str
    rules: tuple[Rule, ...]


def validate_rule_pack(pack: RulePack) -> None:
    """Fail closed on incomplete or duplicate declarative rules."""

    if (
        not pack.league
        or not pack.version
        or not pack.coverage_status
        or not pack.source_version
        or not pack.rules
    ):
        raise ValueError(f"Incomplete rule pack: {pack!r}")
    identifiers = tuple(rule.rule_id for rule in pack.rules)
    if len(set(identifiers)) != len(identifiers):
        raise ValueError(f"Duplicate rule IDs in {pack.league} {pack.version}: {identifiers!r}")
    for rule in pack.rules:
        if not rule.description or not rule.source or rule.effective_season < 1900:
            raise ValueError(f"Incomplete rule definition: {rule!r}")
