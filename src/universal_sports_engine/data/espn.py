"""Keyless, read-only ESPN scoreboard adapter.

The normalized contract is derived from Dummy's proven sports intake boundary,
but this module is standalone and contains no market, sportsbook, execution, or
credential behavior.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from universal_sports_engine.data.models import GameRecord
from universal_sports_engine.league_packs.registry import normalize_league_id

LEAGUE_TO_ESPN: dict[str, tuple[str, str]] = {
    "mlb": ("baseball", "mlb"),
    "nba": ("basketball", "nba"),
    "wnba": ("basketball", "wnba"),
    "ncaambb": ("basketball", "mens-college-basketball"),
    "nfl": ("football", "nfl"),
    "ncaaf": ("football", "college-football"),
    "nhl": ("hockey", "nhl"),
}

USER_AGENT = (
    "WaterboySportsEngine/0.4 "
    "(read-only public schedule research; https://github.com/ObtuseAI/waterboy)"
)
MAX_RESPONSE_BYTES = 32 * 1024 * 1024
Transport = Callable[[str, float], bytes]


class ScoreboardFeedError(RuntimeError):
    """A public feed failed or returned an invalid payload."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_dict(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _integer_score(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        numeric = float(str(value))
    except ValueError:
        return None
    return int(numeric) if numeric >= 0 and numeric.is_integer() else None


def _season_from(event: dict[str, Any], start_time: str) -> int | None:
    season = _as_dict(event.get("season")).get("year")
    try:
        return int(str(season)) if season is not None else None
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(start_time.replace("Z", "+00:00")).year
        except ValueError:
            return None


def scoreboard_url(league: str) -> str:
    normalized = normalize_league_id(league)
    try:
        sport, espn_league = LEAGUE_TO_ESPN[normalized]
    except KeyError as exc:
        raise ValueError(f"ESPN scoreboard is not configured for league: {league!r}") from exc
    return f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{espn_league}/scoreboard"


def parse_scoreboard(
    league: str,
    payload: dict[str, Any],
    *,
    observed_at: str,
    source_url: str,
) -> tuple[GameRecord, ...]:
    """Normalize a scoreboard payload while rejecting incomplete competitions."""

    normalized = normalize_league_id(league)
    games: list[GameRecord] = []
    for raw_event in _as_list(payload.get("events")):
        event = _as_dict(raw_event)
        event_id = str(event.get("id") or "").strip()
        start_time = str(event.get("date") or "").strip()
        competitions = _as_list(event.get("competitions"))
        if not event_id or not start_time or not competitions:
            continue
        competition = _as_dict(competitions[0])
        home: dict[str, Any] | None = None
        away: dict[str, Any] | None = None
        for raw_competitor in _as_list(competition.get("competitors")):
            competitor = _as_dict(raw_competitor)
            if competitor.get("homeAway") == "home":
                home = competitor
            elif competitor.get("homeAway") == "away":
                away = competitor
        if home is None or away is None:
            continue
        home_team = _as_dict(home.get("team"))
        away_team = _as_dict(away.get("team"))
        home_id = str(home_team.get("abbreviation") or home_team.get("id") or "").upper()
        away_id = str(away_team.get("abbreviation") or away_team.get("id") or "").upper()
        if not home_id or not away_id or home_id == away_id:
            continue
        state = str(
            _as_dict(_as_dict(competition.get("status")).get("type")).get("state") or "pre"
        ).lower()
        status = {"pre": "scheduled", "in": "in_progress", "post": "final"}.get(
            state, "scheduled"
        )
        home_score = _integer_score(home.get("score")) if status != "scheduled" else None
        away_score = _integer_score(away.get("score")) if status != "scheduled" else None
        if status == "final" and (home_score is None or away_score is None):
            status = "unresolved"
        venue_data = _as_dict(competition.get("venue"))
        canonical_event = json.dumps(event, sort_keys=True, separators=(",", ":")).encode()
        games.append(
            GameRecord(
                game_id=f"espn:{normalized}:{event_id}",
                league=normalized,
                season=_season_from(event, start_time),
                start_time=start_time,
                status=status,
                home_team_id=home_id,
                away_team_id=away_id,
                home_name=str(
                    home_team.get("displayName")
                    or home_team.get("shortDisplayName")
                    or home_id
                ),
                away_name=str(
                    away_team.get("displayName")
                    or away_team.get("shortDisplayName")
                    or away_id
                ),
                home_score=home_score,
                away_score=away_score,
                neutral_site=bool(competition.get("neutralSite", False)),
                venue=str(venue_data.get("fullName")) if venue_data.get("fullName") else None,
                source="espn_public_scoreboard",
                source_url=source_url,
                observed_at=observed_at,
                payload_hash=hashlib.sha256(canonical_event).hexdigest(),
            )
        )
    return tuple(games)


def _default_transport(url: str, timeout_seconds: float) -> bytes:
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        method="GET",
    )
    with urlopen(request, timeout=timeout_seconds) as response:
        content_length = response.headers.get("Content-Length")
        if content_length is not None and int(content_length) > MAX_RESPONSE_BYTES:
            raise ScoreboardFeedError("Scoreboard response exceeds the configured size limit")
        body = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(body) > MAX_RESPONSE_BYTES:
        raise ScoreboardFeedError("Scoreboard response exceeds the configured size limit")
    return body


class EspnScoreboardClient:
    """Bounded public GET client with deterministic on-disk response caching."""

    def __init__(
        self,
        cache_dir: Path,
        *,
        cache_ttl_seconds: int = 900,
        timeout_seconds: float = 20.0,
        max_retries: int = 2,
        transport: Transport | None = None,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_ttl_seconds = cache_ttl_seconds
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.transport = transport or _default_transport

    def _cache_path(self, url: str) -> Path:
        return self.cache_dir / f"{hashlib.sha256(url.encode()).hexdigest()}.json"

    def _cached(self, path: Path) -> tuple[dict[str, Any], str] | None:
        try:
            modified_at = path.stat().st_mtime
            age = time.time() - modified_at
            if age > self.cache_ttl_seconds:
                return None
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        document = _as_dict(value)
        if (
            document.get("cache_version") == 1
            and isinstance(document.get("observed_at"), str)
            and isinstance(document.get("payload"), dict)
        ):
            return _as_dict(document["payload"]), str(document["observed_at"])
        if document:
            legacy_observed_at = datetime.fromtimestamp(modified_at, UTC).isoformat()
            return document, legacy_observed_at
        return None

    def _write_cache(
        self,
        path: Path,
        payload: dict[str, Any],
        observed_at: str,
    ) -> None:
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(
                {
                    "cache_version": 1,
                    "observed_at": observed_at,
                    "payload": payload,
                },
                separators=(",", ":"),
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        temporary.replace(path)

    def games(
        self,
        league: str,
        start: date,
        end: date,
        *,
        force: bool = False,
    ) -> tuple[GameRecord, ...]:
        if end < start:
            raise ValueError(f"Scoreboard end precedes start: {start} > {end}")
        if (end - start).days > 31:
            raise ValueError("One scoreboard request may cover at most 32 days")
        base_url = scoreboard_url(league)
        parameters = {
            "dates": (
                f"{start:%Y%m%d}"
                if start == end
                else f"{start:%Y%m%d}-{end:%Y%m%d}"
            ),
            "limit": "1000",
        }
        request_url = f"{base_url}?{urlencode(parameters)}"
        cache_path = self._cache_path(request_url)
        cached = None if force else self._cached(cache_path)
        if cached is None:
            body: bytes | None = None
            last_error: Exception | None = None
            for attempt in range(self.max_retries + 1):
                try:
                    body = self.transport(request_url, self.timeout_seconds)
                    break
                except (HTTPError, URLError, TimeoutError, OSError) as exc:
                    last_error = exc
                    if attempt < self.max_retries:
                        time.sleep(0.5 * (2**attempt))
            if body is None:
                if start != end:
                    merged: dict[str, GameRecord] = {}
                    cursor = start
                    while cursor <= end:
                        for game in self.games(league, cursor, cursor, force=force):
                            merged[game.game_id] = game
                        cursor = date.fromordinal(cursor.toordinal() + 1)
                    return tuple(
                        sorted(merged.values(), key=lambda game: (game.start_time, game.game_id))
                    )
                raise ScoreboardFeedError(
                    f"ESPN scoreboard request failed after retries: {type(last_error).__name__}"
                ) from last_error
            try:
                parsed = json.loads(body)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ScoreboardFeedError("ESPN scoreboard returned invalid JSON") from exc
            payload = _as_dict(parsed)
            if not payload:
                raise ScoreboardFeedError("ESPN scoreboard returned an empty object")
            observed_at = _utc_now().isoformat()
            self._write_cache(cache_path, payload, observed_at)
        else:
            payload, observed_at = cached
        return parse_scoreboard(
            league,
            payload,
            observed_at=observed_at,
            source_url=request_url,
        )
