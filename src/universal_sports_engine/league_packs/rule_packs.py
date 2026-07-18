"""Versioned rule-source manifests for supported complete-game flows."""

from __future__ import annotations

from universal_sports_engine.core.rules import Rule, RulePack, validate_rule_pack
from universal_sports_engine.core.types import UnknownLeagueError


def _rule(rule_id: str, description: str, source: str, season: int) -> Rule:
    return Rule(rule_id, description, source, season)


PACKS = {
    "mlb": RulePack(
        "mlb",
        "2026.2",
        "complete_game_flow_subset",
        "2026 Official Baseball Rules",
        (
            _rule(
                "game.innings",
                "Regulation consists of nine innings.",
                "https://mktg.mlbstatic.com/mlb/official-information/"
                "2026-official-baseball-rules.pdf",
                2026,
            ),
            _rule(
                "extra.runner",
                "Regular-season extra innings use the configured automatic runner.",
                "https://mktg.mlbstatic.com/mlb/official-information/"
                "2026-official-baseball-rules.pdf",
                2026,
            ),
        ),
    ),
    "nba": RulePack(
        "nba",
        "2025-26.2",
        "complete_game_flow_subset",
        "2025-26 NBA Rulebook",
        (
            _rule(
                "game.length",
                "Regulation uses four 12-minute periods.",
                "https://official.nba.com/rulebook/",
                2025,
            ),
            _rule(
                "overtime",
                "Tied regulation games continue through five-minute overtime periods.",
                "https://official.nba.com/rulebook/",
                2025,
            ),
        ),
    ),
    "wnba": RulePack(
        "wnba",
        "2026.2",
        "complete_game_flow_subset",
        "2026 WNBA Official Rule Book",
        (
            _rule(
                "game.length",
                "Regulation uses four 10-minute periods.",
                "https://www.wnba.com/wnba-rule-book",
                2026,
            ),
            _rule(
                "overtime",
                "Tied regulation games continue through overtime.",
                "https://www.wnba.com/wnba-rule-book",
                2026,
            ),
        ),
    ),
    "ncaambb": RulePack(
        "ncaambb",
        "2025-26.2",
        "complete_game_flow_subset",
        "2025-26 NCAA Men's Basketball Rules",
        (
            _rule(
                "game.length",
                "Regulation uses two 20-minute halves.",
                "https://www.ncaa.org/sports/2013/11/6/basketball-rules-of-the-game.aspx",
                2025,
            ),
            _rule(
                "overtime",
                "Tied regulation games continue through overtime.",
                "https://www.ncaa.org/sports/2013/11/6/basketball-rules-of-the-game.aspx",
                2025,
            ),
        ),
    ),
    "nfl": RulePack(
        "nfl",
        "2025.2",
        "complete_game_flow_subset",
        "2025 NFL Rulebook",
        (
            _rule(
                "game.length",
                "Regulation uses four 15-minute periods.",
                "https://operations.nfl.com/rules-officiating/2025-nfl-rulebook",
                2025,
            ),
            _rule(
                "overtime.possessions",
                "Both teams receive an overtime possession opportunity under 2025 rules.",
                "https://operations.nfl.com/rules-officiating/2025-nfl-rulebook",
                2025,
            ),
        ),
    ),
    "ncaaf": RulePack(
        "ncaaf",
        "2025.2",
        "complete_game_flow_subset",
        "2025 NCAA Football Rules",
        (
            _rule(
                "game.length",
                "Regulation uses four periods.",
                "https://www.ncaa.org/championships/playing-rules/football-playing-rules/",
                2025,
            ),
            _rule(
                "overtime",
                "Tied games use alternating overtime possessions.",
                "https://www.ncaa.org/championships/playing-rules/football-playing-rules/",
                2025,
            ),
        ),
    ),
    "nhl": RulePack(
        "nhl",
        "2025-26.2",
        "complete_game_flow_subset",
        "2025-26 NHL Official Rules",
        (
            _rule(
                "game.length",
                "Regulation uses three 20-minute periods.",
                "https://media.nhl.com/site/asset/public/ext/2025-26/2025-26Rules.pdf",
                2025,
            ),
            _rule(
                "overtime",
                "Tied regular-season games proceed to overtime and then a shootout.",
                "https://media.nhl.com/site/asset/public/ext/2025-26/2025-26Rules.pdf",
                2025,
            ),
        ),
    ),
}


def rule_pack_for(league: str) -> RulePack:
    normalized = league.strip().lower()
    pack = PACKS.get(normalized)
    if pack is None:
        raise UnknownLeagueError(f"No rule pack for league: {league!r}")
    validate_rule_pack(pack)
    return pack
