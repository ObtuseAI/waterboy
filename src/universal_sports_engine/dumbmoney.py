"""Candidate-only, point-in-time forecast exports for DumbMoney.

This boundary deliberately contains no order, brokerage, wagering, portfolio,
or capital interface. It exports a deterministic research artifact that a
separate consumer must evaluate under its own authority controls.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from universal_sports_engine.data.models import GameObservationRevision
from universal_sports_engine.data.store import FutureObservationError, SportsDataStore
from universal_sports_engine.projection import (
    PROJECTION_MODEL_VERSION,
    MatchupProjection,
    ProjectionEngine,
    ScoreInterval,
)

SCHEMA_ID: Literal["dumbmoney.sports-forecast-envelope.v1"] = (
    "dumbmoney.sports-forecast-envelope.v1"
)
DEFAULT_CHAMPION_ID = "waterboy.projection-incumbent"
DEFAULT_FIDELITY = "F0"


class StaleObservationError(ValueError):
    """The target observation is too old to export as a current candidate."""


def canonical_json_bytes(value: object) -> bytes:
    """Encode canonical JSON with the shared DumbMoney convention."""

    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _digest(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)


def _parse_utc(value: str, field_name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO-8601 timestamp: {value!r}") from exc
    return _utc(parsed, field_name)


def _iso(value: datetime) -> str:
    return _utc(value, "timestamp").isoformat()


def observation_set_digest(revision_ids: tuple[str, ...]) -> str:
    """Commit to the exact append-only observations used by a forecast."""

    if not revision_ids:
        raise ValueError("A forecast observation set cannot be empty")
    return _digest(
        {
            "schema": "waterboy.observation-set.v1",
            "revision_ids": sorted(revision_ids),
        }
    )


@dataclass(frozen=True, slots=True)
class ForecastTargetV1:
    game_id: str
    league: str
    starts_at: str
    home_team_id: str
    away_team_id: str
    home_team_name: str
    away_team_name: str
    neutral_site: bool


@dataclass(frozen=True, slots=True)
class ForecastModelV1:
    model_id: str
    model_version: str
    champion_id: str
    champion_version: str
    seed: int
    draws: int
    fidelity: str


@dataclass(frozen=True, slots=True)
class ScoreDistributionV1:
    mean: float
    lower: int
    upper: int
    interval_mass: float


@dataclass(frozen=True, slots=True)
class OutcomeDistributionV1:
    home_win: float
    away_win: float
    tie: float


@dataclass(frozen=True, slots=True)
class ForecastDistributionsV1:
    home_score: ScoreDistributionV1
    away_score: ScoreDistributionV1
    total_score: ScoreDistributionV1
    expected_margin: float
    outcome: OutcomeDistributionV1


@dataclass(frozen=True, slots=True)
class SourceProvenanceV1:
    source: str
    observation_count: int
    latest_observed_at: str
    source_urls: tuple[str, ...]
    payload_set_digest: str


@dataclass(frozen=True, slots=True)
class ForecastProvenanceV1:
    target_revision_id: str
    observation_count: int
    sources: tuple[SourceProvenanceV1, ...]


@dataclass(frozen=True, slots=True)
class DataRightsV1:
    status: str
    source_terms_apply: bool
    redistribution_status: str
    model_training_status: str
    references: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SportsForecastEnvelopeV1:
    """A deterministic research candidate with structurally absent authority."""

    as_of: str
    expires_at: str
    observation_set_digest: str
    target: ForecastTargetV1
    model: ForecastModelV1
    distributions: ForecastDistributionsV1
    confidence_status: str
    calibration_status: str
    evidence_status: str
    freshness_status: str
    provenance: ForecastProvenanceV1
    data_rights: DataRightsV1
    limitations: tuple[str, ...]
    schema: Literal["dumbmoney.sports-forecast-envelope.v1"] = field(
        default=SCHEMA_ID,
        init=False,
    )
    candidate_only: Literal[True] = field(default=True, init=False)
    order_authority: Literal[False] = field(default=False, init=False)
    capital_authority: Literal[False] = field(default=False, init=False)
    canonical_digest: str = field(default="", init=False)

    def __post_init__(self) -> None:
        as_of = _parse_utc(self.as_of, "as_of")
        expires_at = _parse_utc(self.expires_at, "expires_at")
        if expires_at <= as_of:
            raise ValueError("expires_at must be after as_of")
        if len(self.observation_set_digest) != 64:
            raise ValueError("observation_set_digest must be a SHA-256 hex digest")
        if self.model.seed < 0 or self.model.draws <= 0:
            raise ValueError("Forecast model seed and draw count are invalid")
        outcome = self.distributions.outcome
        probabilities = (outcome.home_win, outcome.away_win, outcome.tie)
        if any(not math.isfinite(value) or not 0.0 <= value <= 1.0 for value in probabilities):
            raise ValueError("Outcome distribution contains an invalid probability")
        if not math.isclose(sum(probabilities), 1.0, abs_tol=0.0002):
            raise ValueError("Outcome probabilities must sum to one")
        payload = asdict(self)
        payload.pop("canonical_digest", None)
        object.__setattr__(self, "canonical_digest", _digest(payload))

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _score_distribution(mean: float, interval: ScoreInterval) -> ScoreDistributionV1:
    return ScoreDistributionV1(
        mean=mean,
        lower=interval.low,
        upper=interval.high,
        interval_mass=0.8,
    )


def _source_provenance(
    revisions: tuple[GameObservationRevision, ...],
) -> tuple[SourceProvenanceV1, ...]:
    by_source: dict[str, list[GameObservationRevision]] = {}
    for revision in revisions:
        by_source.setdefault(revision.game.source, []).append(revision)
    output: list[SourceProvenanceV1] = []
    for source in sorted(by_source):
        source_revisions = by_source[source]
        output.append(
            SourceProvenanceV1(
                source=source,
                observation_count=len(source_revisions),
                latest_observed_at=max(
                    _parse_utc(revision.game.observed_at, "observed_at")
                    for revision in source_revisions
                ).isoformat(),
                source_urls=tuple(
                    sorted({revision.game.source_url for revision in source_revisions})
                ),
                payload_set_digest=_digest(
                    sorted(revision.game.payload_hash for revision in source_revisions)
                ),
            )
        )
    return tuple(output)


def _data_rights(revisions: tuple[GameObservationRevision, ...]) -> DataRightsV1:
    references = tuple(
        sorted(
            {
                revision.game.source_url
                for revision in revisions
                if revision.game.source_url
            }
        )
    )
    return DataRightsV1(
        status="source_terms_and_local_authorization_must_be_verified",
        source_terms_apply=True,
        redistribution_status="not_granted_by_this_envelope",
        model_training_status="not_granted_by_this_envelope",
        references=references,
    )


def _distributions(projection: MatchupProjection) -> ForecastDistributionsV1:
    return ForecastDistributionsV1(
        home_score=_score_distribution(
            projection.projected_home_score,
            projection.home_score_interval_80,
        ),
        away_score=_score_distribution(
            projection.projected_away_score,
            projection.away_score_interval_80,
        ),
        total_score=_score_distribution(
            projection.projected_total,
            projection.total_interval_80,
        ),
        expected_margin=projection.projected_margin,
        outcome=OutcomeDistributionV1(
            home_win=projection.home_win_probability,
            away_win=projection.away_win_probability,
            tie=projection.tie_probability,
        ),
    )


class DumbMoneyForecastExporter:
    """Export Waterboy projections without importing or granting execution."""

    def __init__(
        self,
        store: SportsDataStore,
        projections: ProjectionEngine,
        *,
        max_target_observation_age: timedelta = timedelta(hours=24),
    ) -> None:
        if max_target_observation_age <= timedelta(0):
            raise ValueError("max_target_observation_age must be positive")
        self.store = store
        self.projections = projections
        self.max_target_observation_age = max_target_observation_age

    def export(
        self,
        game_id: str,
        *,
        as_of: datetime,
        draws: int = 5_000,
        seed: int = 20_260_726,
        champion_id: str = DEFAULT_CHAMPION_ID,
        champion_version: str = PROJECTION_MODEL_VERSION,
        fidelity: str = DEFAULT_FIDELITY,
        valid_for: timedelta = timedelta(minutes=15),
    ) -> SportsForecastEnvelopeV1:
        cutoff = _utc(as_of, "as_of")
        if fidelity != DEFAULT_FIDELITY:
            raise ValueError("Only evidence-supported F0 exports are available")
        if valid_for <= timedelta(0):
            raise ValueError("valid_for must be positive")
        target_revision = self.store.game_revision_as_of(game_id, as_of=cutoff)
        target = target_revision.game
        observed_at = _parse_utc(target.observed_at, "target.observed_at")
        if observed_at > cutoff:
            raise FutureObservationError(
                "The target observation was received after the as-of cutoff"
            )
        observation_age = cutoff - observed_at
        if observation_age > self.max_target_observation_age:
            raise StaleObservationError(
                "The target observation is stale at the as-of cutoff: "
                f"age={observation_age}, maximum={self.max_target_observation_age}"
            )
        if target.status != "scheduled":
            raise ValueError(
                "Candidate exports require the latest as-of target observation "
                f"to be scheduled, not {target.status!r}"
            )
        starts_at = _parse_utc(target.start_time, "target.start_time")
        if starts_at <= cutoff:
            raise ValueError("Candidate exports require a future scheduled start time")
        context = self.projections.prepare_context(target.league, as_of=cutoff)
        projection = self.projections.project_game(
            target,
            simulations=draws,
            seed=seed,
            context=context,
        )
        history_revisions = tuple(
            GameObservationRevision(revision_id, game)
            for revision_id, game in zip(
                context.observation_revision_ids,
                context.history,
                strict=True,
            )
        )
        revisions = (target_revision, *history_revisions)
        if any(
            _parse_utc(revision.game.observed_at, "observed_at") > cutoff
            for revision in revisions
        ):
            raise FutureObservationError(
                "The selected forecast observation set crosses the as-of cutoff"
            )
        revision_ids = tuple(revision.revision_id for revision in revisions)
        expiry = min(cutoff + valid_for, starts_at)
        sources = _source_provenance(revisions)
        limitations = tuple(
            dict.fromkeys(
                (
                    *projection.limitations,
                    "Candidate-only research artifact; it grants no order or capital authority.",
                    "Source terms and data rights must be verified by downstream consumers.",
                )
            )
        )
        return SportsForecastEnvelopeV1(
            as_of=_iso(cutoff),
            expires_at=_iso(expiry),
            observation_set_digest=observation_set_digest(revision_ids),
            target=ForecastTargetV1(
                game_id=target.game_id,
                league=target.league,
                starts_at=_iso(starts_at),
                home_team_id=target.home_team_id,
                away_team_id=target.away_team_id,
                home_team_name=target.home_name,
                away_team_name=target.away_name,
                neutral_site=target.neutral_site,
            ),
            model=ForecastModelV1(
                model_id="waterboy.projection-engine",
                model_version=projection.model_version,
                champion_id=champion_id,
                champion_version=champion_version,
                seed=seed,
                draws=draws,
                fidelity=fidelity,
            ),
            distributions=_distributions(projection),
            confidence_status=projection.confidence_label,
            calibration_status="provisional_not_independently_calibrated",
            evidence_status=projection.evidence_status,
            freshness_status="fresh_as_of_cutoff",
            provenance=ForecastProvenanceV1(
                target_revision_id=target_revision.revision_id,
                observation_count=len(revisions),
                sources=sources,
            ),
            data_rights=_data_rights(revisions),
            limitations=limitations,
        )
