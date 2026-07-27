from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.error import HTTPError

from universal_sports_engine.data.espn import EspnScoreboardClient, parse_scoreboard
from universal_sports_engine.data.pipeline import SportsDataPipeline
from universal_sports_engine.data.store import SportsDataStore


def _payload() -> dict[str, object]:
    return {
        "events": [
            {
                "id": "401",
                "date": "2026-07-26T19:10:00Z",
                "season": {"year": 2026},
                "competitions": [
                    {
                        "neutralSite": False,
                        "venue": {"fullName": "Research Field"},
                        "status": {"type": {"state": "pre"}},
                        "competitors": [
                            {
                                "homeAway": "home",
                                "team": {
                                    "id": "1",
                                    "abbreviation": "HOM",
                                    "displayName": "Home Club",
                                },
                            },
                            {
                                "homeAway": "away",
                                "team": {
                                    "id": "2",
                                    "abbreviation": "AWY",
                                    "displayName": "Away Club",
                                },
                            },
                        ],
                    }
                ],
            }
        ]
    }


def test_espn_parser_preserves_schedule_truth_and_provenance() -> None:
    games = parse_scoreboard(
        "mlb",
        _payload(),
        observed_at="2026-07-26T12:00:00+00:00",
        source_url="https://example.test/scoreboard",
    )
    assert len(games) == 1
    game = games[0]
    assert game.game_id == "espn:mlb:401"
    assert game.status == "scheduled"
    assert game.home_score is None and game.away_score is None
    assert game.home_name == "Home Club"
    assert game.source == "espn_public_scoreboard"
    assert len(game.payload_hash) == 64


def test_espn_client_cache_avoids_repeat_network_reads(tmp_path: Path) -> None:
    calls: list[str] = []

    def transport(url: str, _timeout: float) -> bytes:
        calls.append(url)
        return json.dumps(_payload()).encode()

    client = EspnScoreboardClient(tmp_path / "cache", transport=transport)
    first = client.games("mlb", date(2026, 7, 26), date(2026, 7, 27))
    second = client.games("mlb", date(2026, 7, 26), date(2026, 7, 27))
    assert first == second
    assert len(calls) == 1


def test_espn_client_falls_back_to_bounded_daily_reads(tmp_path: Path) -> None:
    calls: list[str] = []

    def transport(url: str, _timeout: float) -> bytes:
        calls.append(url)
        if "dates=20260726-20260727" in url:
            raise HTTPError(url, 400, "date range rejected", None, None)
        return json.dumps(_payload()).encode()

    client = EspnScoreboardClient(
        tmp_path / "cache",
        max_retries=0,
        transport=transport,
    )
    games = client.games("ncaambb", date(2026, 7, 26), date(2026, 7, 27))
    assert len(games) == 1
    assert len(calls) == 3
    assert all("dates=20260726-20260727" not in url for url in calls[1:])


def test_store_and_read_only_dummy_import(tmp_path: Path) -> None:
    source = tmp_path / "dummy.db"
    connection = sqlite3.connect(source)
    connection.execute(
        """
        CREATE TABLE games(
            game_id TEXT, league TEXT, season INTEGER, start_time TEXT, status TEXT,
            home TEXT, away TEXT, home_score INTEGER, away_score INTEGER,
            venue TEXT, neutral INTEGER, source TEXT, provenance_url TEXT,
            result_available_at TEXT, received_at TEXT, as_of TEXT, extra TEXT
        )
        """
    )
    connection.execute(
        """
        INSERT INTO games VALUES(
            'g1','ncaamb',2026,'2026-03-01T18:00:00Z','final',
            'AAA','BBB',81,72,'Arena',0,'espn','https://example.test/g1',
            '2026-03-01T21:00:00Z','2026-03-01T21:01:00Z',NULL,'{}'
        )
        """
    )
    connection.execute(
        """
        INSERT INTO games VALUES(
            'g2','ncaamb',2026,'2026-03-02T18:00:00Z','final',
            'SAME','SAME',70,68,'Arena',0,'espn','https://example.test/g2',
            '2026-03-02T21:00:00Z','2026-03-02T21:01:00Z',NULL,'{}'
        )
        """
    )
    connection.commit()
    connection.close()
    before = source.read_bytes()

    store = SportsDataStore(tmp_path / "target.db")
    pipeline = SportsDataPipeline(
        store,
        EspnScoreboardClient(tmp_path / "cache", transport=lambda _url, _timeout: b"{}"),
    )
    results = pipeline.import_dummy_history(source)
    assert source.read_bytes() == before
    assert sum(result.stored for result in results) == 1
    basketball_result = next(result for result in results if result.league == "ncaambb")
    assert basketball_result.fetched == 2
    assert basketball_result.stored == 1
    assert basketball_result.status == "partial"
    assert basketball_result.error is not None
    assert '"same_team_matchup":1' in basketball_result.error
    games = store.completed_games("ncaam")
    assert len(games) == 1
    assert games[0].league == "ncaambb"
    assert games[0].home_score == 81
    assert games[0].observed_at == "2026-03-01T21:01:00+00:00"
    assert {team.team_id for team in store.teams("ncaambb")} == {"AAA", "BBB"}


def test_dummy_import_uses_latest_knowable_time_and_quarantines_contradictions(
    tmp_path: Path,
) -> None:
    source = tmp_path / "dummy-timing.db"
    connection = sqlite3.connect(source)
    connection.execute(
        """
        CREATE TABLE games(
            game_id TEXT, league TEXT, season INTEGER, start_time TEXT, status TEXT,
            home TEXT, away TEXT, home_score INTEGER, away_score INTEGER,
            venue TEXT, neutral INTEGER, source TEXT, provenance_url TEXT,
            result_available_at TEXT, received_at TEXT, as_of TEXT, extra TEXT
        )
        """
    )
    connection.executemany(
        """
        INSERT INTO games VALUES(
            ?, 'nba', 2026, ?, 'final', ?, ?, ?, ?, 'Arena', 0, 'espn',
            ?, ?, ?, ?, '{}'
        )
        """,
        (
            (
                "late-result",
                "2026-07-01T18:00:00Z",
                "AAA",
                "BBB",
                101,
                99,
                "https://example.test/late",
                "2026-07-01T21:00:00Z",
                "2026-07-01T19:00:00Z",
                "2026-07-01T18:30:00Z",
            ),
            (
                "late-result",
                "2026-07-01T18:00:00Z",
                "AAA",
                "BBB",
                101,
                99,
                "https://example.test/late",
                "2026-07-01T21:00:00Z",
                "2026-07-01T22:00:00Z",
                "2026-07-01T18:30:00Z",
            ),
            (
                "prestart-result",
                "2026-07-02T18:00:00Z",
                "CCC",
                "DDD",
                90,
                80,
                "https://example.test/prestart",
                "2026-07-02T17:00:00Z",
                "2026-07-02T19:00:00Z",
                "2026-07-02T19:00:00Z",
            ),
            (
                "malformed-time",
                "2026-07-03T18:00:00Z",
                "EEE",
                "FFF",
                88,
                87,
                "https://example.test/malformed",
                "not-a-timestamp",
                "2026-07-03T21:00:00Z",
                "2026-07-03T20:00:00Z",
            ),
            (
                "future-contradiction",
                "2026-07-04T18:00:00Z",
                "GGG",
                "HHH",
                77,
                70,
                "https://example.test/future",
                "2099-07-04T21:00:00Z",
                "2099-07-04T21:01:00Z",
                "2099-07-04T21:01:00Z",
            ),
        ),
    )
    connection.commit()
    connection.close()
    before = source.read_bytes()

    store = SportsDataStore(tmp_path / "target-timing.db")
    pipeline = SportsDataPipeline(
        store,
        EspnScoreboardClient(tmp_path / "cache-timing", transport=lambda *_args: b"{}"),
    )
    results = pipeline.import_dummy_history(source)

    assert source.read_bytes() == before
    nba_result = next(result for result in results if result.league == "nba")
    assert nba_result.fetched == 5
    assert nba_result.stored == 2
    assert nba_result.status == "partial"
    assert nba_result.error is not None
    quarantine = json.loads(nba_result.error)
    assert quarantine["quarantined"] == 3
    assert quarantine["reasons"] == {
        "final_result_available_before_start": 1,
        "malformed_timestamp:result_available_at": 1,
        "source_timestamp_after_import:as_of,received_at,result_available_at": 1,
    }
    assert len(quarantine["row_set_digest"]) == 64

    revision = store.game_revisions("espn:nba:late-result")
    assert len(revision) == 2
    assert revision[0].game.observed_at == "2026-07-01T21:00:00+00:00"
    assert revision[1].game.observed_at == "2026-07-01T22:00:00+00:00"
    assert revision[0].game.payload_hash != revision[1].game.payload_hash
    before_result = store.completed_game_revisions_as_of(
        "nba",
        as_of=datetime(2026, 7, 1, 20, tzinfo=UTC),
    )
    at_result = store.completed_game_revisions_as_of(
        "nba",
        as_of=datetime(2026, 7, 1, 21, tzinfo=UTC),
    )
    assert before_result == ()
    assert tuple(item.game.game_id for item in at_result) == ("espn:nba:late-result",)
