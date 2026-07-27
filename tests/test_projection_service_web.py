from __future__ import annotations

import asyncio
import hashlib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from universal_sports_engine.data.espn import EspnScoreboardClient
from universal_sports_engine.data.models import GameRecord
from universal_sports_engine.data.pipeline import SportsDataPipeline
from universal_sports_engine.data.store import SportsDataStore
from universal_sports_engine.projection import ProjectionEngine
from universal_sports_engine.service import SportsEngineService
from universal_sports_engine.web_app import create_app


def _game(
    game_id: str,
    start_time: str,
    *,
    home: str = "ALP",
    away: str = "BET",
    home_score: int | None = None,
    away_score: int | None = None,
) -> GameRecord:
    final = home_score is not None and away_score is not None
    return GameRecord(
        game_id=game_id,
        league="nba",
        season=2026,
        start_time=start_time,
        status="final" if final else "scheduled",
        home_team_id=home,
        away_team_id=away,
        home_name="Alphas" if home == "ALP" else "Betas",
        away_name="Betas" if away == "BET" else "Alphas",
        home_score=home_score,
        away_score=away_score,
        neutral_site=False,
        venue="Test Arena",
        source="fixture",
        source_url="https://example.test",
        observed_at="2026-07-26T00:00:00+00:00",
        payload_hash=hashlib.sha256(game_id.encode()).hexdigest(),
    )


def _service(tmp_path: Path) -> SportsEngineService:
    store = SportsDataStore(tmp_path / "sports.db")
    history = []
    start = datetime(2026, 6, 1, tzinfo=UTC)
    for index in range(24):
        game_time = (start + timedelta(days=index)).isoformat()
        if index % 2:
            history.append(
                _game(
                    f"h{index}",
                    game_time,
                    home="BET",
                    away="ALP",
                    home_score=101,
                    away_score=119,
                )
            )
        else:
            history.append(
                _game(f"h{index}", game_time, home_score=121, away_score=99)
            )
    history.append(_game("upcoming", "2026-07-27T00:00:00+00:00"))
    store.upsert_games(history)
    client = EspnScoreboardClient(
        tmp_path / "cache",
        transport=lambda _url, _timeout: b'{"events":[]}',
    )
    return SportsEngineService(
        store,
        SportsDataPipeline(store, client),
        ProjectionEngine(store),
    )


def test_projection_is_reproducible_and_team_aware(tmp_path: Path) -> None:
    service = _service(tmp_path)
    as_of = datetime(2026, 7, 26, tzinfo=UTC)
    first = service.projections.project(
        "nba",
        "ALP",
        "BET",
        simulations=1_000,
        seed=42,
        as_of=as_of,
    )
    second = service.projections.project(
        "nba",
        "ALP",
        "BET",
        simulations=1_000,
        seed=42,
        as_of=as_of,
    )
    assert first == second
    assert first.projected_home_score > first.projected_away_score
    assert first.home_win_probability > first.away_win_probability
    assert first.data_games == 24
    assert first.evidence_status == "historical_form_provisional_not_calibrated"


def test_service_week_and_hypothetical_alias(tmp_path: Path) -> None:
    service = _service(tmp_path)
    week = service.week(start=date(2026, 7, 26), simulations=100)
    assert len(week["games"]) == 1
    assert week["games"][0]["projection"]["home_team_id"] == "ALP"
    cold = service.hypothetical(
        league="wba",
        home_team_id="ONE",
        away_team_id="TWO",
        simulations=100,
        seed=7,
    )
    assert cold["league"] == "wnba"
    assert cold["confidence_label"] == "LOW"


def test_web_api_and_dashboard_security_headers(tmp_path: Path) -> None:
    async def exercise_api() -> None:
        transport = httpx.ASGITransport(app=create_app(service=_service(tmp_path)))
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            dashboard = await client.get("/")
            assert dashboard.status_code == 200
            assert "Every league" in dashboard.text
            assert "From raw game history to a replayable decision surface." in dashboard.text
            assert "Anatomy of a projection" in dashboard.text
            assert "Stop reading. Run Waterboy." in dashboard.text
            assert 'id="leagues"' in dashboard.text
            assert 'id="evidence"' in dashboard.text
            assert 'id="live-engine"' in dashboard.text
            assert "style=" not in dashboard.text
            assert dashboard.headers["x-frame-options"] == "DENY"
            assert "default-src 'self'" in dashboard.headers["content-security-policy"]

            health = await client.get("/api/v1/health")
            assert health.status_code == 200
            assert health.json()["engine_name"] == "Waterboy"
            assert health.json()["execution_authority"] is False
            assert health.json()["database"]["database"] == "sports.db"
            assert str(tmp_path) not in health.text
            week = await client.get("/api/v1/week?start=2026-07-26&simulations=100")
            assert week.status_code == 200
            assert len(week.json()["games"]) == 1
            dumbmoney = await client.post(
                "/api/v1/exports/dumbmoney/sports-forecast",
                json={
                    "game_id": "upcoming",
                    "as_of": "2026-07-26T00:00:00+00:00",
                    "draws": 100,
                    "seed": 12,
                },
            )
            assert dumbmoney.status_code == 200
            assert (
                dumbmoney.json()["schema"]
                == "dumbmoney.sports-forecast-envelope.v1"
            )
            assert dumbmoney.json()["candidate_only"] is True
            assert dumbmoney.json()["order_authority"] is False
            assert dumbmoney.json()["capital_authority"] is False
            matchup = await client.post(
                "/api/v1/simulations/hypothetical",
                json={
                    "league": "nba",
                    "home_team_id": "ALP",
                    "away_team_id": "BET",
                    "simulations": 100,
                    "seed": 12,
                },
            )
            assert matchup.status_code == 200
            assert matchup.json()["model_version"].startswith("hierarchical")
            rejected = await client.post(
                "/api/v1/simulations/hypothetical",
                json={
                    "league": "nba",
                    "home_team_id": "ALP",
                    "away_team_id": "ALP",
                    "simulations": 100,
                },
            )
            assert rejected.status_code == 422

    asyncio.run(exercise_api())
