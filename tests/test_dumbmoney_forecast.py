from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import FrozenInstanceError, asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from universal_sports_engine.data.models import GameRecord
from universal_sports_engine.data.store import (
    ContradictoryObservationError,
    FutureObservationError,
    SportsDataStore,
)
from universal_sports_engine.dumbmoney import (
    DumbMoneyForecastExporter,
    StaleObservationError,
    canonical_json_bytes,
)
from universal_sports_engine.projection import ProjectionEngine

CUTOFF = datetime(2026, 7, 26, 12, tzinfo=UTC)


def _game(
    game_id: str,
    *,
    start: datetime,
    observed_at: datetime,
    status: str = "scheduled",
    home: str = "ALP",
    away: str = "BET",
    home_score: int | None = None,
    away_score: int | None = None,
    venue: str = "Research Arena",
) -> GameRecord:
    identity = (
        f"{game_id}|{start.isoformat()}|{observed_at.isoformat()}|{status}|"
        f"{home_score}|{away_score}|{venue}"
    )
    return GameRecord(
        game_id=game_id,
        league="nba",
        season=2026,
        start_time=start.isoformat(),
        status=status,
        home_team_id=home,
        away_team_id=away,
        home_name="Alphas",
        away_name="Betas",
        home_score=home_score,
        away_score=away_score,
        neutral_site=False,
        venue=venue,
        source="licensed_fixture",
        source_url="https://example.test/source-terms",
        observed_at=observed_at.isoformat(),
        payload_hash=hashlib.sha256(identity.encode()).hexdigest(),
    )


def _records() -> tuple[GameRecord, ...]:
    history: list[GameRecord] = []
    for index in range(12):
        start = datetime(2026, 6, 1 + index, 20, tzinfo=UTC)
        history.append(
            _game(
                f"history-{index}",
                start=start,
                observed_at=start + timedelta(hours=3),
                status="final",
                home_score=110 + index % 4,
                away_score=102 - index % 3,
            )
        )
    target = _game(
        "target",
        start=datetime(2026, 7, 27, 1, tzinfo=UTC),
        observed_at=CUTOFF - timedelta(minutes=30),
    )
    return (*history, target)


def _exporter(tmp_path: Path, records: tuple[GameRecord, ...]) -> DumbMoneyForecastExporter:
    store = SportsDataStore(tmp_path / "sports.db")
    store.upsert_games(records)
    return DumbMoneyForecastExporter(store, ProjectionEngine(store))


def test_envelope_identity_is_deterministic_and_authority_free(tmp_path: Path) -> None:
    exporter = _exporter(tmp_path, _records())
    first = exporter.export(
        "target",
        as_of=CUTOFF,
        draws=100,
        seed=41,
        valid_for=timedelta(minutes=10),
    )
    second = exporter.export(
        "target",
        as_of=CUTOFF,
        draws=100,
        seed=41,
        valid_for=timedelta(minutes=10),
    )

    assert first == second
    assert first.schema == "dumbmoney.sports-forecast-envelope.v1"
    assert first.candidate_only is True
    assert first.order_authority is False
    assert first.capital_authority is False
    assert first.model.fidelity == "F0"
    assert first.model.draws == 100
    assert first.provenance.observation_count == 13
    fixture = json.loads(
        (
            Path(__file__).parent
            / "fixtures"
            / "dumbmoney_sports_forecast_envelope_v1.json"
        ).read_text(encoding="utf-8")
    )
    assert json.loads(canonical_json_bytes(first.as_dict())) == fixture
    payload = asdict(first)
    digest = payload.pop("canonical_digest")
    assert digest == hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
    with pytest.raises(FrozenInstanceError):
        first.order_authority = True  # type: ignore[misc]


def test_as_of_export_rejects_future_target_and_ignores_future_history(
    tmp_path: Path,
) -> None:
    future_target = replace(
        _records()[-1],
        observed_at=(CUTOFF + timedelta(seconds=1)).isoformat(),
        payload_hash="f" * 64,
    )
    exporter = _exporter(tmp_path / "future-target", (*_records()[:-1], future_target))
    with pytest.raises(FutureObservationError, match="after the as-of cutoff"):
        exporter.export("target", as_of=CUTOFF, draws=100)

    baseline = _exporter(tmp_path / "baseline", _records())
    future_final = _game(
        "late-result",
        start=CUTOFF - timedelta(days=1),
        observed_at=CUTOFF + timedelta(seconds=1),
        status="final",
        home_score=200,
        away_score=20,
    )
    with_future = _exporter(tmp_path / "future-history", (*_records(), future_final))
    baseline_envelope = baseline.export("target", as_of=CUTOFF, draws=100, seed=9)
    future_envelope = with_future.export("target", as_of=CUTOFF, draws=100, seed=9)
    assert future_envelope == baseline_envelope

    future_target_revision = replace(
        _records()[-1],
        status="final",
        home_score=150,
        away_score=50,
        observed_at=(CUTOFF + timedelta(hours=14)).isoformat(),
        payload_hash="e" * 64,
    )
    target_with_future_result = _exporter(
        tmp_path / "future-target-revision",
        (*_records(), future_target_revision),
    )
    historical_target_envelope = target_with_future_result.export(
        "target",
        as_of=CUTOFF,
        draws=100,
        seed=9,
    )
    assert historical_target_envelope == baseline_envelope


def test_stale_or_contradictory_target_data_fails_closed(tmp_path: Path) -> None:
    stale_target = replace(
        _records()[-1],
        observed_at=(CUTOFF - timedelta(hours=25)).isoformat(),
        payload_hash="a" * 64,
    )
    stale = _exporter(tmp_path / "stale", (*_records()[:-1], stale_target))
    with pytest.raises(StaleObservationError, match="stale"):
        stale.export("target", as_of=CUTOFF, draws=100)

    records = _records()
    conflicting = replace(
        records[-1],
        venue="Contradictory Arena",
        payload_hash="b" * 64,
    )
    contradictory = _exporter(tmp_path / "contradictory", (*records, conflicting))
    with pytest.raises(ContradictoryObservationError, match="Conflicting"):
        contradictory.export("target", as_of=CUTOFF, draws=100)


def test_game_observations_are_append_only_revisions(tmp_path: Path) -> None:
    store = SportsDataStore(tmp_path / "sports.db")
    scheduled = _game(
        "revision-game",
        start=CUTOFF + timedelta(hours=2),
        observed_at=CUTOFF - timedelta(hours=2),
    )
    in_progress = replace(
        scheduled,
        status="in_progress",
        home_score=12,
        away_score=10,
        observed_at=(CUTOFF + timedelta(hours=2, minutes=10)).isoformat(),
        payload_hash="c" * 64,
    )
    final = replace(
        scheduled,
        status="final",
        home_score=99,
        away_score=95,
        observed_at=(CUTOFF + timedelta(hours=5)).isoformat(),
        payload_hash="d" * 64,
    )
    store.upsert_games((scheduled,))
    store.upsert_games((in_progress,))
    store.upsert_games((final,))

    revisions = store.game_revisions("revision-game")
    assert [revision.game.status for revision in revisions] == [
        "scheduled",
        "in_progress",
        "final",
    ]
    latest = store.games_between(
        (CUTOFF - timedelta(days=1)).isoformat(),
        (CUTOFF + timedelta(days=1)).isoformat(),
    )
    assert len(latest) == 1
    assert latest[0].status == "final"
    assert latest[0].home_score == 99

    connection = sqlite3.connect(store.path)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute(
            "UPDATE game_observations SET status='scheduled' WHERE game_id=?",
            ("revision-game",),
        )
    connection.close()
