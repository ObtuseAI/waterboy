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
SOURCE_TIME_FIELDS = ("received_at", "result_available_at", "as_of")
DUMMY_SOURCE_FIELDS = (
    "game_id",
    "league",
    "season",
    "start_time",
    "status",
    "home",
    "away",
    "home_score",
    "away_score",
    "venue",
    "neutral",
    "source",
    "provenance_url",
    *SOURCE_TIME_FIELDS,
    "extra",
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _canonical_hash(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            allow_nan=False,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def _source_row_digest(row: sqlite3.Row) -> str:
    return _canonical_hash(
        {
            field: str(row[field]) if row[field] is not None else None
            for field in DUMMY_SOURCE_FIELDS
        }
    )


class DummyHistoryRowRejected(ValueError):
    """A source row cannot support a point-in-time-safe normalized observation."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _parse_source_timestamp(value: object, field: str) -> datetime | None:
    if value is None or not str(value).strip():
        return None
    raw = str(value).strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DummyHistoryRowRejected(f"malformed_timestamp:{field}") from exc
    if parsed.tzinfo is None:
        raise DummyHistoryRowRejected(f"timestamp_without_offset:{field}")
    return parsed.astimezone(UTC)


def _dummy_knowable_at(
    row: sqlite3.Row,
    *,
    imported_at: datetime,
    status: str,
) -> tuple[datetime, dict[str, str | None]]:
    """Derive the earliest defensible knowledge time without result leakage."""

    start_time = _parse_source_timestamp(row["start_time"], "start_time")
    if start_time is None:
        raise DummyHistoryRowRejected("missing_timestamp:start_time")
    raw_timestamps = {
        field: str(row[field]).strip() if row[field] is not None else None
        for field in SOURCE_TIME_FIELDS
    }
    parsed_timestamps = {
        field: _parse_source_timestamp(row[field], field)
        for field in SOURCE_TIME_FIELDS
    }
    future_fields = sorted(
        field
        for field, timestamp in parsed_timestamps.items()
        if timestamp is not None and timestamp > imported_at
    )
    if future_fields:
        raise DummyHistoryRowRejected(
            f"source_timestamp_after_import:{','.join(future_fields)}"
        )
    result_available_at = parsed_timestamps["result_available_at"]
    if (
        status == "final"
        and result_available_at is not None
        and result_available_at < start_time
    ):
        raise DummyHistoryRowRejected("final_result_available_before_start")
    valid_timestamps = tuple(
        timestamp for timestamp in parsed_timestamps.values() if timestamp is not None
    )
    knowable_at = max(valid_timestamps, default=imported_at)
    if status == "final" and knowable_at < start_time:
        raise DummyHistoryRowRejected("final_observation_before_start")
    return knowable_at, raw_timestamps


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
        imported_at = _parse_source_timestamp(observed_at, "imported_at")
        if imported_at is None:
            raise RuntimeError("Import receipt timestamp is unavailable")
        fetched_counts: dict[str, int] = {}
        stored_counts: dict[str, int] = {}
        quarantine_counts: dict[str, dict[str, int]] = {}
        quarantine_row_digests: dict[str, list[str]] = {}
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
                    raw_league = str(row["league"])
                    try:
                        league = DUMMY_LEAGUE_ALIASES.get(raw_league)
                        if league is None:
                            league = normalize_league_id(raw_league)
                    except ValueError:
                        continue
                    if league not in league_ids():
                        continue
                    fetched_counts[league] = fetched_counts.get(league, 0) + 1
                    raw_status = str(row["status"]).lower()
                    status = {
                        "post": "final",
                        "final": "final",
                        "in": "in_progress",
                        "in_progress": "in_progress",
                        "scheduled": "scheduled",
                        "pre": "scheduled",
                    }.get(raw_status, "unresolved")
                    try:
                        if not row["home"] or not row["away"] or not row["start_time"]:
                            raise DummyHistoryRowRejected("missing_required_identity")
                        home_team_id = str(row["home"]).strip().upper()
                        away_team_id = str(row["away"]).strip().upper()
                        if not home_team_id or not away_team_id:
                            raise DummyHistoryRowRejected("missing_required_identity")
                        if home_team_id == away_team_id:
                            raise DummyHistoryRowRejected("same_team_matchup")
                        external_id = str(row["game_id"] or "").strip()
                        if not external_id:
                            raise DummyHistoryRowRejected("missing_game_id")
                        try:
                            season = (
                                int(row["season"]) if row["season"] is not None else None
                            )
                            home_score = (
                                int(row["home_score"])
                                if row["home_score"] is not None
                                else None
                            )
                            away_score = (
                                int(row["away_score"])
                                if row["away_score"] is not None
                                else None
                            )
                            neutral_value = int(row["neutral"] or 0)
                        except (TypeError, ValueError, OverflowError) as exc:
                            raise DummyHistoryRowRejected(
                                "malformed_numeric_field"
                            ) from exc
                        if neutral_value not in {0, 1}:
                            raise DummyHistoryRowRejected("invalid_neutral_site")
                        neutral_site = bool(neutral_value)
                        if (home_score is not None and home_score < 0) or (
                            away_score is not None and away_score < 0
                        ):
                            raise DummyHistoryRowRejected("negative_score")
                        if status == "final" and (
                            home_score is None or away_score is None
                        ):
                            raise DummyHistoryRowRejected("final_score_missing")
                        knowable_at, source_timestamps = _dummy_knowable_at(
                            row,
                            imported_at=imported_at,
                            status=status,
                        )
                    except DummyHistoryRowRejected as exc:
                        reasons = quarantine_counts.setdefault(league, {})
                        reasons[exc.reason] = reasons.get(exc.reason, 0) + 1
                        quarantine_row_digests.setdefault(league, []).append(
                            _source_row_digest(row)
                        )
                        continue
                    source = str(row["source"] or "dummy_history")
                    identity = f"{source}:{league}:{external_id}"
                    extra = str(row["extra"] or "")
                    content = json.dumps(
                        {
                            "game_id": external_id,
                            "league": league,
                            "source": source,
                            "start_time": row["start_time"],
                            "status": status,
                            "home": row["home"],
                            "away": row["away"],
                            "home_score": row["home_score"],
                            "away_score": row["away_score"],
                            "neutral": row["neutral"],
                            "venue": row["venue"],
                            "provenance_url": row["provenance_url"],
                            "source_timestamps": source_timestamps,
                            "knowable_at": knowable_at.isoformat(),
                            "knowable_at_rule": "latest_valid_source_timestamp_v1",
                            "extra": extra,
                        },
                        allow_nan=False,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode("utf-8")
                    normalized_rows.append(
                        GameRecord(
                            game_id=(
                                f"espn:{league}:{external_id}"
                                if source == "espn"
                                else hashlib.sha256(identity.encode("utf-8")).hexdigest()
                            ),
                            league=league,
                            season=season,
                            start_time=str(row["start_time"]),
                            status=status,
                            home_team_id=home_team_id,
                            away_team_id=away_team_id,
                            home_name=str(row["home"]),
                            away_name=str(row["away"]),
                            home_score=home_score,
                            away_score=away_score,
                            neutral_site=neutral_site,
                            venue=str(row["venue"]) if row["venue"] else None,
                            source=f"dummy_read_only:{source}",
                            source_url=str(row["provenance_url"] or "local-read-only-import"),
                            observed_at=knowable_at.isoformat(),
                            payload_hash=hashlib.sha256(content).hexdigest(),
                        )
                    )
                    stored_counts[league] = stored_counts.get(league, 0) + 1
                self.store.upsert_games(normalized_rows)
        results: list[IngestResult] = []
        for league in league_ids():
            fetched = fetched_counts.get(league, 0)
            stored = stored_counts.get(league, 0)
            quarantine = quarantine_counts.get(league, {})
            quarantined_row_ids = quarantine_row_digests.get(league, [])
            quarantined = sum(quarantine.values())
            result = IngestResult(
                source="dummy_sports_history_read_only_import",
                league=league,
                window_start="historical",
                window_end="historical",
                fetched=fetched,
                stored=stored,
                status="partial" if quarantined else "ok",
                observed_at=observed_at,
                error=(
                    json.dumps(
                        {
                            "quarantined": quarantined,
                            "reasons": dict(sorted(quarantine.items())),
                            "row_set_digest": _canonical_hash(
                                sorted(quarantined_row_ids)
                            ),
                        },
                        separators=(",", ":"),
                        sort_keys=True,
                    )
                    if quarantined
                    else None
                ),
            )
            self.store.record_ingest(result)
            results.append(result)
        return tuple(results)
