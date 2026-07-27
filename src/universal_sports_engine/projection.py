"""Team-aware probabilistic score projections and hypothetical matchups."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from universal_sports_engine.analytical import simulate_analytical
from universal_sports_engine.core.rng import normal
from universal_sports_engine.data.models import GameRecord
from universal_sports_engine.data.store import SportsDataStore
from universal_sports_engine.league_packs.registry import normalize_league_id
from universal_sports_engine.reference import ANCHORS, ReferenceAnchor

PROJECTION_MODEL_VERSION = "hierarchical-recency-opponent-adjusted-v1"


@dataclass(frozen=True, slots=True)
class ProjectionConfig:
    half_life_days: float
    prior_games: float
    posterior_strength_sd: float
    minimum_effective_games: float


PROJECTION_CONFIGS = {
    "mlb": ProjectionConfig(35.0, 12.0, 0.10, 8.0),
    "nba": ProjectionConfig(55.0, 10.0, 0.08, 8.0),
    "wnba": ProjectionConfig(45.0, 8.0, 0.09, 6.0),
    "ncaambb": ProjectionConfig(65.0, 10.0, 0.11, 8.0),
    "nfl": ProjectionConfig(120.0, 5.0, 0.12, 4.0),
    "ncaaf": ProjectionConfig(110.0, 5.0, 0.14, 4.0),
    "nhl": ProjectionConfig(55.0, 10.0, 0.10, 8.0),
}


@dataclass(frozen=True, slots=True)
class TeamRating:
    team_id: str
    offense: float
    defense: float
    effective_games: float
    games: int
    uncertainty: float
    last_game_at: str | None
    data_age_days: float | None
    status: str


@dataclass(frozen=True, slots=True)
class ScoreInterval:
    low: int
    high: int


@dataclass(frozen=True, slots=True)
class MatchupProjection:
    projection_id: str
    model_version: str
    league: str
    home_team_id: str
    away_team_id: str
    home_team_name: str
    away_team_name: str
    neutral_site: bool
    simulations: int
    seed: int
    projected_home_score: float
    projected_away_score: float
    projected_total: float
    projected_margin: float
    home_win_probability: float
    away_win_probability: float
    tie_probability: float
    home_score_interval_80: ScoreInterval
    away_score_interval_80: ScoreInterval
    total_interval_80: ScoreInterval
    home_rating: TeamRating
    away_rating: TeamRating
    data_games: int
    data_through: str | None
    source_counts: tuple[tuple[str, int], ...]
    confidence_label: str
    evidence_status: str
    generated_at: str
    limitations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ProjectionContext:
    league: str
    as_of: datetime
    history: tuple[GameRecord, ...]
    ratings: dict[str, TeamRating]
    observation_revision_ids: tuple[str, ...]


@dataclass(slots=True)
class _Accumulator:
    weighted_for: float = 0.0
    weighted_against: float = 0.0
    total_weight: float = 0.0
    games: int = 0
    last_game_at: str | None = None


def _parse_time(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _quantile(values: tuple[int, ...], fraction: float) -> int:
    if not values:
        raise ValueError("Quantile input cannot be empty")
    ordered = sorted(values)
    index = round((len(ordered) - 1) * fraction)
    return ordered[index]


def _rating_weight(game_time: datetime, as_of: datetime, half_life_days: float) -> float:
    age_days = max(0.0, (as_of - game_time).total_seconds() / 86_400.0)
    return math.exp(-math.log(2.0) * age_days / half_life_days)


def _neutral_rating(team_id: str) -> TeamRating:
    return TeamRating(
        team_id=team_id,
        offense=1.0,
        defense=1.0,
        effective_games=0.0,
        games=0,
        uncertainty=1.0,
        last_game_at=None,
        data_age_days=None,
        status="cold_start_reference_only",
    )


class TeamStrengthEstimator:
    """Recency weighted, opponent-adjusted attack and defense estimator.

    Ratios shrink to the league prior before four fixed-point opponent
    adjustment passes. This prevents tiny or stale samples from appearing
    more certain than the underlying observations support.
    """

    def estimate(
        self,
        league: str,
        games: tuple[GameRecord, ...],
        *,
        as_of: datetime,
    ) -> dict[str, TeamRating]:
        normalized = normalize_league_id(league)
        config = PROJECTION_CONFIGS[normalized]
        anchor = ANCHORS[normalized]
        usable: list[tuple[GameRecord, datetime, float]] = []
        for game in games:
            home_score = game.home_score
            away_score = game.away_score
            if home_score is None or away_score is None:
                continue
            game_time = _parse_time(game.start_time)
            if game_time is None or game_time >= as_of:
                continue
            weight = _rating_weight(game_time, as_of, config.half_life_days)
            if weight < 0.0001:
                continue
            usable.append((game, game_time, weight))
        team_ids = {
            team_id
            for game, _game_time, _weight in usable
            for team_id in (game.home_team_id, game.away_team_id)
        }
        if not team_ids:
            return {}
        offense = dict.fromkeys(team_ids, 1.0)
        defense = dict.fromkeys(team_ids, 1.0)
        final_accumulators: dict[str, _Accumulator] = {}
        for _iteration in range(4):
            accumulators = {team_id: _Accumulator() for team_id in team_ids}
            for game, _game_time, weight in usable:
                home_score = game.home_score
                away_score = game.away_score
                if home_score is None or away_score is None:
                    continue
                home = accumulators[game.home_team_id]
                away = accumulators[game.away_team_id]
                home_expected_base = anchor.mean_home_score
                away_expected_base = anchor.mean_away_score
                home_for_ratio = float(home_score) / max(
                    0.1, home_expected_base * defense[game.away_team_id]
                )
                away_for_ratio = float(away_score) / max(
                    0.1, away_expected_base * defense[game.home_team_id]
                )
                home_against_ratio = float(away_score) / max(
                    0.1, away_expected_base * offense[game.away_team_id]
                )
                away_against_ratio = float(home_score) / max(
                    0.1, home_expected_base * offense[game.home_team_id]
                )
                home.weighted_for += weight * home_for_ratio
                home.weighted_against += weight * home_against_ratio
                home.total_weight += weight
                home.games += 1
                home.last_game_at = max(home.last_game_at or "", game.start_time)
                away.weighted_for += weight * away_for_ratio
                away.weighted_against += weight * away_against_ratio
                away.total_weight += weight
                away.games += 1
                away.last_game_at = max(away.last_game_at or "", game.start_time)
            for team_id, accumulator in accumulators.items():
                denominator = config.prior_games + accumulator.total_weight
                offense[team_id] = _clamp(
                    (config.prior_games + accumulator.weighted_for) / denominator,
                    0.55,
                    1.65,
                )
                defense[team_id] = _clamp(
                    (config.prior_games + accumulator.weighted_against) / denominator,
                    0.55,
                    1.65,
                )
            final_accumulators = accumulators
        ratings: dict[str, TeamRating] = {}
        for team_id in sorted(team_ids):
            accumulator = final_accumulators[team_id]
            last_time = _parse_time(accumulator.last_game_at or "")
            age_days = (
                max(0.0, (as_of - last_time).total_seconds() / 86_400.0)
                if last_time is not None
                else None
            )
            sample_uncertainty = math.sqrt(
                config.prior_games / (config.prior_games + accumulator.total_weight)
            )
            stale_penalty = (
                min(0.35, max(0.0, age_days - config.half_life_days) / 365.0)
                if age_days is not None
                else 0.35
            )
            uncertainty = _clamp(sample_uncertainty + stale_penalty, 0.08, 1.0)
            status = (
                "historical_team_form_provisional"
                if accumulator.total_weight >= config.minimum_effective_games
                and (age_days is None or age_days <= config.half_life_days * 2.0)
                else "sparse_or_stale_team_history"
            )
            ratings[team_id] = TeamRating(
                team_id=team_id,
                offense=offense[team_id],
                defense=defense[team_id],
                effective_games=round(accumulator.total_weight, 3),
                games=accumulator.games,
                uncertainty=round(uncertainty, 4),
                last_game_at=accumulator.last_game_at,
                data_age_days=round(age_days, 1) if age_days is not None else None,
                status=status,
            )
        return ratings


class ProjectionEngine:
    """Generate deterministic posterior-predictive score distributions."""

    def __init__(self, store: SportsDataStore) -> None:
        self.store = store
        self.estimator = TeamStrengthEstimator()

    def _history(
        self,
        league: str,
        as_of: datetime,
    ) -> tuple[tuple[GameRecord, ...], dict[str, TeamRating], tuple[str, ...]]:
        revisions = self.store.completed_game_revisions_as_of(
            league,
            as_of=as_of,
            limit=10_000,
        )
        history = tuple(revision.game for revision in revisions)
        return (
            history,
            self.estimator.estimate(league, history, as_of=as_of),
            tuple(revision.revision_id for revision in revisions),
        )

    def prepare_context(
        self,
        league: str,
        *,
        as_of: datetime | None = None,
    ) -> ProjectionContext:
        normalized = normalize_league_id(league)
        decision_time = (as_of or datetime.now(UTC)).astimezone(UTC)
        history, ratings, revision_ids = self._history(normalized, decision_time)
        return ProjectionContext(
            normalized,
            decision_time,
            history,
            ratings,
            revision_ids,
        )

    def project(
        self,
        league: str,
        home_team_id: str,
        away_team_id: str,
        *,
        home_team_name: str | None = None,
        away_team_name: str | None = None,
        neutral_site: bool = False,
        simulations: int = 5_000,
        seed: int = 20_260_726,
        as_of: datetime | None = None,
        context: ProjectionContext | None = None,
    ) -> MatchupProjection:
        normalized = normalize_league_id(league)
        if normalized not in ANCHORS:
            raise ValueError(f"Unsupported projection league: {league!r}")
        home_id = home_team_id.strip().upper()
        away_id = away_team_id.strip().upper()
        if not home_id or not away_id or home_id == away_id:
            raise ValueError("Hypothetical matchups require two distinct team IDs")
        if not 100 <= simulations <= 50_000:
            raise ValueError(f"simulations must be within [100, 50000]: {simulations}")
        if seed < 0:
            raise ValueError(f"seed must be non-negative: {seed}")
        decision_time = (as_of or datetime.now(UTC)).astimezone(UTC)
        if context is None:
            history, ratings, _revision_ids = self._history(normalized, decision_time)
        else:
            if context.league != normalized:
                raise ValueError(
                    f"Projection context league mismatch: {context.league} != {normalized}"
                )
            decision_time = context.as_of
            history, ratings = context.history, context.ratings
        home_rating = ratings.get(home_id, _neutral_rating(home_id))
        away_rating = ratings.get(away_id, _neutral_rating(away_id))
        anchor = ANCHORS[normalized]
        home_base, away_base = _site_bases(anchor, neutral_site)
        expected_home = home_base * home_rating.offense * away_rating.defense
        expected_away = away_base * away_rating.offense * home_rating.defense
        home_strength = _clamp(expected_home / anchor.mean_home_score, 0.25, 2.0)
        away_strength = _clamp(expected_away / anchor.mean_away_score, 0.25, 2.0)
        config = PROJECTION_CONFIGS[normalized]
        home_scores: list[int] = []
        away_scores: list[int] = []
        for index in range(simulations):
            draw_seed = seed + index
            home_parameter = normal(
                draw_seed,
                math.log(home_strength),
                config.posterior_strength_sd * home_rating.uncertainty,
                normalized,
                home_id,
                "home_strength_posterior",
            )
            away_parameter = normal(
                draw_seed,
                math.log(away_strength),
                config.posterior_strength_sd * away_rating.uncertainty,
                normalized,
                away_id,
                "away_strength_posterior",
            )
            result = simulate_analytical(
                normalized,
                draw_seed,
                _clamp(math.exp(home_parameter), 0.25, 2.0),
                _clamp(math.exp(away_parameter), 0.25, 2.0),
            )
            home_scores.append(result.home_score)
            away_scores.append(result.away_score)
        home_tuple = tuple(home_scores)
        away_tuple = tuple(away_scores)
        totals = tuple(
            home + away for home, away in zip(home_tuple, away_tuple, strict=True)
        )
        home_wins = sum(home > away for home, away in zip(home_tuple, away_tuple, strict=True))
        away_wins = sum(away > home for home, away in zip(home_tuple, away_tuple, strict=True))
        ties = simulations - home_wins - away_wins
        source_counts: dict[str, int] = {}
        for game in history:
            source_counts[game.source] = source_counts.get(game.source, 0) + 1
        data_through = max((game.start_time for game in history), default=None)
        confidence = _confidence_label(home_rating, away_rating)
        evidence_status = (
            "historical_form_provisional_not_calibrated"
            if confidence != "LOW"
            else "reference_anchor_or_sparse_history_only"
        )
        identity_payload = {
            "model_version": PROJECTION_MODEL_VERSION,
            "league": normalized,
            "home": home_id,
            "away": away_id,
            "neutral_site": neutral_site,
            "simulations": simulations,
            "seed": seed,
            "as_of": decision_time.isoformat(),
            "home_rating": asdict(home_rating),
            "away_rating": asdict(away_rating),
        }
        projection_id = hashlib.sha256(
            json.dumps(identity_payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return MatchupProjection(
            projection_id=projection_id,
            model_version=PROJECTION_MODEL_VERSION,
            league=normalized,
            home_team_id=home_id,
            away_team_id=away_id,
            home_team_name=home_team_name or home_id,
            away_team_name=away_team_name or away_id,
            neutral_site=neutral_site,
            simulations=simulations,
            seed=seed,
            projected_home_score=round(statistics.fmean(home_tuple), 1),
            projected_away_score=round(statistics.fmean(away_tuple), 1),
            projected_total=round(statistics.fmean(totals), 1),
            projected_margin=round(
                statistics.fmean(
                    home - away
                    for home, away in zip(home_tuple, away_tuple, strict=True)
                ),
                1,
            ),
            home_win_probability=round(home_wins / simulations, 4),
            away_win_probability=round(away_wins / simulations, 4),
            tie_probability=round(ties / simulations, 4),
            home_score_interval_80=ScoreInterval(
                _quantile(home_tuple, 0.10), _quantile(home_tuple, 0.90)
            ),
            away_score_interval_80=ScoreInterval(
                _quantile(away_tuple, 0.10), _quantile(away_tuple, 0.90)
            ),
            total_interval_80=ScoreInterval(
                _quantile(totals, 0.10), _quantile(totals, 0.90)
            ),
            home_rating=home_rating,
            away_rating=away_rating,
            data_games=len(history),
            data_through=data_through,
            source_counts=tuple(sorted(source_counts.items())),
            confidence_label=confidence,
            evidence_status=evidence_status,
            generated_at=decision_time.isoformat(),
            limitations=(
                "Projection is a simulation, not a guarantee or certified real-world forecast.",
                "Roster, injury, player, coaching, weather, and travel inputs are not yet modeled.",
                "Confidence describes data coverage and freshness, not demonstrated accuracy.",
            ),
        )

    def project_game(
        self,
        game: GameRecord,
        *,
        simulations: int = 5_000,
        seed: int = 20_260_726,
        as_of: datetime | None = None,
        context: ProjectionContext | None = None,
    ) -> MatchupProjection:
        return self.project(
            game.league,
            game.home_team_id,
            game.away_team_id,
            home_team_name=game.home_name,
            away_team_name=game.away_name,
            neutral_site=game.neutral_site,
            simulations=simulations,
            seed=seed,
            as_of=as_of,
            context=context,
        )


def _site_bases(anchor: ReferenceAnchor, neutral_site: bool) -> tuple[float, float]:
    if not neutral_site:
        return anchor.mean_home_score, anchor.mean_away_score
    neutral = (anchor.mean_home_score + anchor.mean_away_score) / 2.0
    return neutral, neutral


def _confidence_label(home: TeamRating, away: TeamRating) -> str:
    maximum_uncertainty = max(home.uncertainty, away.uncertainty)
    if maximum_uncertainty <= 0.55 and all(
        rating.status == "historical_team_form_provisional" for rating in (home, away)
    ):
        return "HIGH_DATA_COVERAGE"
    if maximum_uncertainty <= 0.8 and all(rating.games > 0 for rating in (home, away)):
        return "MEDIUM_DATA_COVERAGE"
    return "LOW"
