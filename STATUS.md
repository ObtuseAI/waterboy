# Status

## Executive determination

**VERSION 0.4 PRODUCTION APPLICATION IMPLEMENTED; REAL-WORLD PREDICTIVE
CERTIFICATION REMAINS PROVISIONAL**

Waterboy now includes a provenance-backed sports-data layer, read-only
historical import, bounded current-scoreboard ingestion, a deterministic
recency/opponent-adjusted projection model, current-week boards, hypothetical
matchups, a versioned HTTP API, and a responsive seven-league dashboard.

Supported user-facing categories are MLB, NFL, NCAAF, NBA, WNBA (`wba` alias),
NCAAM (`ncaam`/`ncaamb` aliases), and NHL. Projected scores are displayed to one
decimal place and the higher-probability team is marked with a check.

## Local operational snapshot

On 2026-07-26, the protected Dummy sports-history database was read through a
query-only SQLite connection and copied into the target repository's independent
runtime store:

- 179,383 valid historical game rows across seven league packs.
- 107 unique games on the live seven-day board after a bounded public refresh.
- 94 scheduled games received pregame projections; live games displayed observed
  scores and withheld pregame projections.
- The weekly board completed in approximately 1.1 seconds at the smoke-test
  simulation tier.

This snapshot is time-sensitive. Operators must run `refresh-data` to obtain a
new current-week view.

## Evidence boundary

The deterministic kernel, replay envelope, league packs, API contracts, ingestion
controls, and UI flows are testable software claims. Forecast quality is a
different claim. The application reports intervals, sample counts, data-through
times, sparse/stale evidence states, and limitations, but it is not certified as
best-in-class or profitable.

No licensed point-in-time event/tracking dataset or independent prospective
held-out campaign is included. F2 tracking calibration, F3 physics/rendering, live
injury/roster/weather context, betting, and order execution remain outside scope.
See `KNOWN_LIMITATIONS.md`.

## Operations

The server binds to localhost by default. Remote binding is an explicit action and
requires an authenticated TLS reverse proxy, rate limits, monitoring, backups, and
network policy. See `PRODUCTION_RUNBOOK.md` and `DATA_PIPELINE_LINEAGE.md`.

Historic version 0.3 evidence remains preserved in `reports/RELEASE_EVIDENCE.md`.
Version 0.4 verification is recorded separately in
`reports/RELEASE_EVIDENCE_V4.md`.
