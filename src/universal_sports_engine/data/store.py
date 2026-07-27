"""SQLite-backed local sports history with explicit source provenance."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import Any, cast

from universal_sports_engine.data.models import GameRecord, IngestResult, TeamRecord
from universal_sports_engine.league_packs.registry import normalize_league_id

SCHEMA_VERSION = 1


class SportsDataStore:
    """Small, concurrency-safe local history database.

    Connections are short lived so FastAPI workers and refresh commands do not
    share mutable sqlite connection state.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        if read_only:
            connection = sqlite3.connect(
                f"file:{self.path.as_posix()}?mode=ro",
                uri=True,
                timeout=5,
            )
        else:
            connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def initialize(self) -> None:
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS metadata(
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS games(
                    game_id TEXT PRIMARY KEY,
                    league TEXT NOT NULL,
                    season INTEGER,
                    start_time TEXT NOT NULL,
                    status TEXT NOT NULL,
                    home_team_id TEXT NOT NULL,
                    away_team_id TEXT NOT NULL,
                    home_name TEXT NOT NULL,
                    away_name TEXT NOT NULL,
                    home_score INTEGER,
                    away_score INTEGER,
                    neutral_site INTEGER NOT NULL DEFAULT 0,
                    venue TEXT,
                    source TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    CHECK(home_team_id <> away_team_id),
                    CHECK(home_score IS NULL OR home_score >= 0),
                    CHECK(away_score IS NULL OR away_score >= 0)
                );
                CREATE INDEX IF NOT EXISTS ix_games_league_start
                    ON games(league, start_time);
                CREATE INDEX IF NOT EXISTS ix_games_league_status
                    ON games(league, status, start_time);
                CREATE TABLE IF NOT EXISTS ingest_runs(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    league TEXT NOT NULL,
                    window_start TEXT NOT NULL,
                    window_end TEXT NOT NULL,
                    fetched INTEGER NOT NULL,
                    stored INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    error TEXT
                );
                CREATE INDEX IF NOT EXISTS ix_ingest_source_league
                    ON ingest_runs(source, league, id DESC);
                """
            )
            connection.execute(
                """
                INSERT INTO metadata(key, value) VALUES('schema_version', ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (str(SCHEMA_VERSION),),
            )
            connection.commit()

    def upsert_games(self, games: Iterable[GameRecord]) -> int:
        rows = tuple(games)
        if not rows:
            return 0
        values = [
            (
                game.game_id,
                game.league,
                game.season,
                game.start_time,
                game.status,
                game.home_team_id,
                game.away_team_id,
                game.home_name,
                game.away_name,
                game.home_score,
                game.away_score,
                int(game.neutral_site),
                game.venue,
                game.source,
                game.source_url,
                game.observed_at,
                game.payload_hash,
            )
            for game in rows
        ]
        with closing(self._connect()) as connection:
            connection.executemany(
                """
                INSERT INTO games(
                    game_id, league, season, start_time, status,
                    home_team_id, away_team_id, home_name, away_name,
                    home_score, away_score, neutral_site, venue,
                    source, source_url, observed_at, payload_hash
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(game_id) DO UPDATE SET
                    season=excluded.season,
                    start_time=excluded.start_time,
                    status=excluded.status,
                    home_team_id=excluded.home_team_id,
                    away_team_id=excluded.away_team_id,
                    home_name=excluded.home_name,
                    away_name=excluded.away_name,
                    home_score=excluded.home_score,
                    away_score=excluded.away_score,
                    neutral_site=excluded.neutral_site,
                    venue=excluded.venue,
                    source=excluded.source,
                    source_url=excluded.source_url,
                    observed_at=excluded.observed_at,
                    payload_hash=excluded.payload_hash
                """,
                values,
            )
            connection.commit()
        return len(rows)

    def record_ingest(self, result: IngestResult) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO ingest_runs(
                    source, league, window_start, window_end, fetched, stored,
                    status, observed_at, error
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    result.source,
                    result.league,
                    result.window_start,
                    result.window_end,
                    result.fetched,
                    result.stored,
                    result.status,
                    result.observed_at,
                    result.error,
                ),
            )
            connection.commit()

    @staticmethod
    def _game(row: sqlite3.Row) -> GameRecord:
        return GameRecord(
            game_id=str(row["game_id"]),
            league=str(row["league"]),
            season=int(row["season"]) if row["season"] is not None else None,
            start_time=str(row["start_time"]),
            status=str(row["status"]),
            home_team_id=str(row["home_team_id"]),
            away_team_id=str(row["away_team_id"]),
            home_name=str(row["home_name"]),
            away_name=str(row["away_name"]),
            home_score=int(row["home_score"]) if row["home_score"] is not None else None,
            away_score=int(row["away_score"]) if row["away_score"] is not None else None,
            neutral_site=bool(row["neutral_site"]),
            venue=str(row["venue"]) if row["venue"] is not None else None,
            source=str(row["source"]),
            source_url=str(row["source_url"]),
            observed_at=str(row["observed_at"]),
            payload_hash=str(row["payload_hash"]),
        )

    def games_between(
        self,
        start_time: str,
        end_time: str,
        *,
        league: str | None = None,
    ) -> tuple[GameRecord, ...]:
        query = "SELECT * FROM games WHERE start_time >= ? AND start_time < ?"
        parameters: list[object] = [start_time, end_time]
        if league is not None:
            query += " AND league = ?"
            parameters.append(normalize_league_id(league))
        query += " ORDER BY start_time, league, game_id"
        with closing(self._connect(read_only=True)) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return tuple(self._game(row) for row in rows)

    def completed_games(
        self,
        league: str,
        *,
        before: str | None = None,
        limit: int = 10_000,
    ) -> tuple[GameRecord, ...]:
        normalized = normalize_league_id(league)
        query = (
            "SELECT * FROM games WHERE league=? AND status='final' "
            "AND home_score IS NOT NULL AND away_score IS NOT NULL"
        )
        parameters: list[object] = [normalized]
        if before is not None:
            query += " AND start_time < ?"
            parameters.append(before)
        query += " ORDER BY start_time DESC LIMIT ?"
        parameters.append(max(1, limit))
        with closing(self._connect(read_only=True)) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return tuple(reversed(tuple(self._game(row) for row in rows)))

    def teams(self, league: str) -> tuple[TeamRecord, ...]:
        normalized = normalize_league_id(league)
        with closing(self._connect(read_only=True)) as connection:
            rows = connection.execute(
                """
                WITH appearances AS (
                    SELECT league, home_team_id AS team_id, home_name AS display_name,
                           start_time
                    FROM games WHERE league=?
                    UNION ALL
                    SELECT league, away_team_id AS team_id, away_name AS display_name,
                           start_time
                    FROM games WHERE league=?
                ),
                latest AS (
                    SELECT league, team_id, MAX(start_time) AS last_game_at,
                           COUNT(*) AS games
                    FROM appearances GROUP BY league, team_id
                )
                SELECT latest.league, latest.team_id, appearances.display_name,
                       latest.games, latest.last_game_at
                FROM latest
                JOIN appearances
                  ON appearances.league=latest.league
                 AND appearances.team_id=latest.team_id
                 AND appearances.start_time=latest.last_game_at
                GROUP BY latest.league, latest.team_id
                ORDER BY appearances.display_name, latest.team_id
                """,
                (normalized, normalized),
            ).fetchall()
        return tuple(
            TeamRecord(
                league=str(row["league"]),
                team_id=str(row["team_id"]),
                display_name=str(row["display_name"]),
                games=int(row["games"]),
                last_game_at=str(row["last_game_at"]) if row["last_game_at"] else None,
            )
            for row in rows
        )

    def health(self) -> dict[str, Any]:
        with closing(self._connect(read_only=True)) as connection:
            integrity = str(connection.execute("PRAGMA quick_check").fetchone()[0])
            game_rows = connection.execute(
                """
                SELECT league, COUNT(*) AS games,
                       SUM(CASE WHEN status='final' THEN 1 ELSE 0 END) AS finals,
                       MAX(observed_at) AS last_observed_at
                FROM games GROUP BY league ORDER BY league
                """
            ).fetchall()
            latest_ingest = connection.execute(
                """
                SELECT source, league, status, observed_at, error
                FROM ingest_runs ORDER BY id DESC LIMIT 1
                """
            ).fetchone()
        return {
            "database": self.path.name,
            "integrity": integrity,
            "leagues": [dict(cast(Iterable[tuple[str, Any]], row)) for row in game_rows],
            "latest_ingest": (
                dict(cast(Iterable[tuple[str, Any]], latest_ingest))
                if latest_ingest is not None
                else None
            ),
        }
