"""Standalone sports data pipeline with an optional read-only Dummy bootstrap."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from universal_sports_engine.data.espn import EspnScoreboardClient
from universal_sports_engine.data.models import GameRecord, IngestResult
from universal_sports_engine.data.store import SportsDataStore
from universal_sports_engine.league_packs.registry import league_ids, normalize_league_id

DUMMY_LEAGUE_ALIASES = {"ncaamb": "ncaambb"}


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _chunks(start: date, end: date, days: int) -> Iterable[tuple[date, date]]:
    cursor = start
    while cursor <= end:
        chunk_end = min(end, cursor + timedelta(days=days - 1))
        yield cursor, chunk_end
        cursor = chunk_end + timedelta(days=1)


class SportsDataPipeline:
    """Orchestrate isolated, fail-soft league ingestion runs."""

    def __init__(self, store: SportsDataStore, client: EspnScoreboardClient) -> None:
        self.store = store
        self.client = client

    def refresh_window(
        self,
        start: date,
        end: date,
        *,
        leagues: tuple[str, ...] | None = None,
        force: bool = False,
    ) -> tuple[IngestResult, ...]:
        selected = leagues or league_ids()
        results: list[IngestResult] = []
        for requested in selected:
            league = normalize_league_id(requested)
            observed_at = _utc_now_iso()
            try:
                games = self.client.games(league, start, end, force=force)
                stored = self.store.upsert_games(games)
                result = IngestResult(
                    source="espn_public_scoreboard",
                    league=league,
                    window_start=start.isoformat(),
                    window_end=end.isoformat(),
                    fetched=len(games),
                    stored=stored,
                    status="ok",
                    observed_at=observed_at,
                )
            except Exception as exc:
                result = IngestResult(
                    source="espn_public_scoreboard",
                    league=league,
                    window_start=start.isoformat(),
                    window_end=end.isoformat(),
                    fetched=0,
                    stored=0,
                    status="error",
                    observed_at=observed_at,
                    error=f"{type(exc).__name__}: {str(exc)[:240]}",
                )
            self.store.record_ingest(result)
            results.append(result)
        return tuple(results)

    def refresh_current_week(
        self,
        *,
        start: date | None = None,
        days: int = 7,
        force: bool = False,
    ) -> tuple[IngestResult, ...]:
        if not 1 <= days <= 14:
            raise ValueError(f"Current-week days must be within [1, 14]: {days}")
        window_start = start or datetime.now(UTC).date()
        return self.refresh_window(
            window_start,
            window_start + timedelta(days=days - 1),
            force=force,
        )

    def refresh_history(
        self,
        *,
        lookback_days: int = 180,
        chunk_days: int = 28,
        leagues: tuple[str, ...] | None = None,
        force: bool = False,
    ) -> tuple[IngestResult, ...]:
        if not 1 <= lookback_days <= 1_095:
            raise ValueError(f"History lookback must be within [1, 1095]: {lookback_days}")
        if not 1 <= chunk_days <= 32:
            raise ValueError(f"History chunk size must be within [1, 32]: {chunk_days}")
        end = datetime.now(UTC).date()
        start = end - timedelta(days=lookback_days)
        results: list[IngestResult] = []
        for chunk_start, chunk_end in _chunks(start, end, chunk_days):
            results.extend(
                self.refresh_window(
                    chunk_start,
                    chunk_end,
                    leagues=leagues,
                    force=force,
                )
            )
        return tuple(results)

    def import_dummy_history(
        self,
        source_database: Path,
        *,
        batch_size: int = 2_000,
    ) -> tuple[IngestResult, ...]:
        """Copy sports rows through a query-only connection.

        The Dummy database is never migrated, vacuumed, checkpointed, or
        modified. All normalized writes go only to this engine's store.
        """

        if batch_size <= 0:
            raise ValueError(f"batch_size must be positive: {batch_size}")
        if not source_database.is_file():
            raise FileNotFoundError(f"Dummy sports history database is missing: {source_database}")
        observed_at = _utc_now_iso()
        counts: dict[str, int] = {}
        with closing(
            sqlite3.connect(
                f"file:{source_database.as_posix()}?mode=ro",
                uri=True,
                timeout=5,
            )
        ) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA query_only=ON")
            cursor = connection.execute(
                """
                SELECT game_id, league, season, start_time, status, home, away,
                       home_score, away_score, venue, neutral, source,
                       provenance_url, result_available_at, received_at, as_of, extra
                FROM games ORDER BY league, start_time, game_id
                """
            )
            while True:
                rows = cursor.fetchmany(batch_size)
                if not rows:
                    break
                normalized_rows: list[GameRecord] = []
                for row in rows:
                    if not row["home"] or not row["away"] or not row["start_time"]:
                        continue
                    home_team_id = str(row["home"]).upper()
                    away_team_id = str(row["away"]).upper()
                    if home_team_id == away_team_id:
                        continue
                    league = DUMMY_LEAGUE_ALIASES.get(
                        str(row["league"]), normalize_league_id(str(row["league"]))
                    )
                    if league not in league_ids():
                        continue
                    raw_status = str(row["status"]).lower()
                    status = {
                        "post": "final",
                        "final": "final",
                        "in": "in_progress",
                        "in_progress": "in_progress",
                        "scheduled": "scheduled",
                        "pre": "scheduled",
                    }.get(raw_status, "unresolved")
                    source = str(row["source"] or "dummy_history")
                    external_id = str(row["game_id"])
                    identity = f"{source}:{league}:{external_id}"
                    extra = str(row["extra"] or "")
                    content = json.dumps(
                        {
                            "game_id": external_id,
                            "league": league,
                            "start_time": row["start_time"],
                            "status": status,
                            "home": row["home"],
                            "away": row["away"],
                            "home_score": row["home_score"],
                            "away_score": row["away_score"],
                            "extra": extra,
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                    normalized_rows.append(
                        GameRecord(
                            game_id=(
                                f"espn:{league}:{external_id}"
                                if source == "espn"
                                else hashlib.sha256(identity.encode()).hexdigest()
                            ),
                            league=league,
                            season=int(row["season"]) if row["season"] is not None else None,
                            start_time=str(row["start_time"]),
                            status=status,
                            home_team_id=home_team_id,
                            away_team_id=away_team_id,
                            home_name=str(row["home"]),
                            away_name=str(row["away"]),
                            home_score=(
                                int(row["home_score"]) if row["home_score"] is not None else None
                            ),
                            away_score=(
                                int(row["away_score"]) if row["away_score"] is not None else None
                            ),
                            neutral_site=bool(row["neutral"]),
                            venue=str(row["venue"]) if row["venue"] else None,
                            source=f"dummy_read_only:{source}",
                            source_url=str(row["provenance_url"] or "local-read-only-import"),
                            observed_at=str(
                                row["received_at"]
                                or row["result_available_at"]
                                or row["as_of"]
                                or observed_at
                            ),
                            payload_hash=hashlib.sha256(content).hexdigest(),
                        )
                    )
                    counts[league] = counts.get(league, 0) + 1
                self.store.upsert_games(normalized_rows)
        results: list[IngestResult] = []
        for league in league_ids():
            count = counts.get(league, 0)
            result = IngestResult(
                source="dummy_sports_history_read_only_import",
                league=league,
                window_start="historical",
                window_end="historical",
                fetched=count,
                stored=count,
                status="ok",
                observed_at=observed_at,
            )
            self.store.record_ingest(result)
            results.append(result)
        return tuple(results)
