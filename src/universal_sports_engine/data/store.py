"""SQLite-backed local sports history with explicit source provenance."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from universal_sports_engine.data.models import (
    GameObservationRevision,
    GameRecord,
    IngestResult,
    TeamRecord,
)
from universal_sports_engine.league_packs.registry import normalize_league_id

SCHEMA_VERSION = 2


class FutureObservationError(ValueError):
    """The requested game exists, but every observation arrived after the cutoff."""


class ContradictoryObservationError(ValueError):
    """Multiple incompatible observations occupy the same point-in-time revision."""


def _parse_utc(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp: {value!r}") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a UTC offset: {value!r}")
    return parsed.astimezone(UTC)


def _utc_datetime(value: datetime, field: str) -> datetime:
    if value.tzinfo is None:
        raise ValueError(f"{field} must be timezone-aware")
    return value.astimezone(UTC)


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _revision_id(game: GameRecord) -> str:
    return hashlib.sha256(_canonical_json_bytes(asdict(game))).hexdigest()


def _truth_digest(game: GameRecord) -> str:
    """Identify material game truth independently from source provenance."""

    value = asdict(game)
    for field in ("source", "source_url", "observed_at", "payload_hash"):
        value.pop(field)
    return hashlib.sha256(_canonical_json_bytes(value)).hexdigest()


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
                CREATE TABLE IF NOT EXISTS game_observations(
                    revision_id TEXT PRIMARY KEY,
                    game_id TEXT NOT NULL,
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
                CREATE INDEX IF NOT EXISTS ix_game_observations_game_time
                    ON game_observations(game_id, observed_at, revision_id);
                CREATE INDEX IF NOT EXISTS ix_game_observations_league_time
                    ON game_observations(league, observed_at, game_id);
                CREATE TRIGGER IF NOT EXISTS game_observations_no_update
                BEFORE UPDATE ON game_observations
                BEGIN
                    SELECT RAISE(ABORT, 'game observations are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS game_observations_no_delete
                BEFORE DELETE ON game_observations
                BEGIN
                    SELECT RAISE(ABORT, 'game observations are append-only');
                END;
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
        self._backfill_observations()

    @staticmethod
    def _game_values(game: GameRecord) -> tuple[object, ...]:
        return (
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

    @classmethod
    def _observation_values(cls, game: GameRecord) -> tuple[object, ...]:
        return (_revision_id(game), *cls._game_values(game))

    def _backfill_observations(self) -> None:
        """Seed the append-only table when opening a schema-v1 database."""

        with closing(self._connect()) as connection:
            marker = connection.execute(
                """
                SELECT value FROM metadata
                WHERE key='game_observations_backfilled_v2'
                """
            ).fetchone()
            if marker is not None and str(marker["value"]) == "complete":
                return
            rows = connection.execute("SELECT * FROM games").fetchall()
            observations = [
                self._observation_values(self._game(row))
                for row in rows
            ]
            if observations:
                connection.executemany(
                    """
                    INSERT OR IGNORE INTO game_observations(
                        revision_id, game_id, league, season, start_time, status,
                        home_team_id, away_team_id, home_name, away_name,
                        home_score, away_score, neutral_site, venue,
                        source, source_url, observed_at, payload_hash
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    observations,
                )
            connection.execute(
                """
                INSERT INTO metadata(key, value)
                VALUES('game_observations_backfilled_v2', 'complete')
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """
            )
            connection.commit()

    def upsert_games(self, games: Iterable[GameRecord]) -> int:
        """Append observations and refresh the compatibility latest-state view.

        The method name remains import-compatible with the existing pipeline.
        Source truth is never updated or deleted: every distinct normalized
        observation is retained in ``game_observations``.
        """

        rows = tuple(games)
        if not rows:
            return 0
        for game in rows:
            _parse_utc(game.observed_at, "observed_at")
        observation_values = [self._observation_values(game) for game in rows]
        with closing(self._connect()) as connection:
            connection.executemany(
                """
                INSERT OR IGNORE INTO game_observations(
                    revision_id, game_id, league, season, start_time, status,
                    home_team_id, away_team_id, home_name, away_name,
                    home_score, away_score, neutral_site, venue,
                    source, source_url, observed_at, payload_hash
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                observation_values,
            )
            for game_id in sorted({game.game_id for game in rows}):
                observations = connection.execute(
                    "SELECT * FROM game_observations WHERE game_id=?",
                    (game_id,),
                ).fetchall()
                latest = max(
                    observations,
                    key=lambda row: (
                        _parse_utc(str(row["observed_at"]), "observed_at"),
                        str(row["revision_id"]),
                    ),
                )
                latest_game = self._game(latest)
                connection.execute(
                    """
                    INSERT INTO games(
                        game_id, league, season, start_time, status,
                        home_team_id, away_team_id, home_name, away_name,
                        home_score, away_score, neutral_site, venue,
                        source, source_url, observed_at, payload_hash
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(game_id) DO UPDATE SET
                        league=excluded.league,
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
                    self._game_values(latest_game),
                )
            connection.commit()
        return len(rows)

    @classmethod
    def _revision(cls, row: sqlite3.Row) -> GameObservationRevision:
        return GameObservationRevision(
            revision_id=str(row["revision_id"]),
            game=cls._game(row),
        )

    def game_revisions(self, game_id: str) -> tuple[GameObservationRevision, ...]:
        """Return every immutable revision in point-in-time order."""

        with closing(self._connect(read_only=True)) as connection:
            rows = connection.execute(
                "SELECT * FROM game_observations WHERE game_id=?",
                (game_id,),
            ).fetchall()
        revisions = (self._revision(row) for row in rows)
        return tuple(
            sorted(
                revisions,
                key=lambda revision: (
                    _parse_utc(revision.game.observed_at, "observed_at"),
                    revision.revision_id,
                ),
            )
        )

    @staticmethod
    def _latest_revision_as_of(
        revisions: tuple[GameObservationRevision, ...],
        cutoff: datetime,
    ) -> GameObservationRevision:
        eligible = tuple(
            revision
            for revision in revisions
            if _parse_utc(revision.game.observed_at, "observed_at") <= cutoff
        )
        if not eligible:
            raise FutureObservationError(
                "Every observation for the requested game was received after "
                f"the as-of cutoff: {cutoff.isoformat()}"
            )
        latest_time = max(
            _parse_utc(revision.game.observed_at, "observed_at")
            for revision in eligible
        )
        latest = tuple(
            revision
            for revision in eligible
            if _parse_utc(revision.game.observed_at, "observed_at") == latest_time
        )
        if len({_truth_digest(revision.game) for revision in latest}) != 1:
            raise ContradictoryObservationError(
                "Conflicting game observations share the latest received-at "
                f"timestamp: {latest_time.isoformat()}"
            )
        return min(latest, key=lambda revision: revision.revision_id)

    def game_revision_as_of(
        self,
        game_id: str,
        *,
        as_of: datetime,
    ) -> GameObservationRevision:
        cutoff = _utc_datetime(as_of, "as_of")
        revisions = self.game_revisions(game_id)
        if not revisions:
            raise KeyError(f"Unknown game observation: {game_id}")
        return self._latest_revision_as_of(revisions, cutoff)

    def completed_game_revisions_as_of(
        self,
        league: str,
        *,
        as_of: datetime,
        limit: int = 10_000,
    ) -> tuple[GameObservationRevision, ...]:
        """Select only final observations that were knowable at ``as_of``."""

        normalized = normalize_league_id(league)
        cutoff = _utc_datetime(as_of, "as_of")
        with closing(self._connect(read_only=True)) as connection:
            rows = connection.execute(
                "SELECT * FROM game_observations WHERE league=?",
                (normalized,),
            ).fetchall()
        by_game: dict[str, list[GameObservationRevision]] = {}
        for row in rows:
            revision = self._revision(row)
            by_game.setdefault(revision.game.game_id, []).append(revision)
        selected: list[GameObservationRevision] = []
        for revisions in by_game.values():
            eligible = tuple(
                revision
                for revision in revisions
                if _parse_utc(revision.game.observed_at, "observed_at") <= cutoff
            )
            if not eligible:
                continue
            latest = self._latest_revision_as_of(eligible, cutoff)
            game = latest.game
            game_time = _parse_utc(game.start_time, "start_time")
            if (
                game.status == "final"
                and game.home_score is not None
                and game.away_score is not None
                and game_time < cutoff
            ):
                selected.append(latest)
        selected.sort(
            key=lambda revision: (
                _parse_utc(revision.game.start_time, "start_time"),
                revision.game.game_id,
            )
        )
        return tuple(selected[-max(1, limit) :])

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
