# Waterboy Version 0.4 Release Evidence

## Scope

This record covers the production application added around the existing
deterministic simulation kernel: data ingestion and provenance, current-week
projections, hypothetical matchups, HTTP API, dashboard, packaging, and deployment.

## Verification result

The final local release gate completed on 2026-07-26:

| Gate | Result |
|---|---|
| Ruff | PASS |
| Strict mypy (`src`, `scripts`) | PASS, 43 source files |
| Pytest | PASS, 74 tests, zero warnings |
| Patch whitespace (`git diff --check`) | PASS |
| Browser, 1600x1000 and 1440x900 | PASS, showcase, weekly board, and matchup lab |
| Browser, 390x844 | PASS, responsive weekly board |
| Browser console | PASS, zero errors and zero warnings |
| Wheel build | PASS, `waterboy_sports_engine-0.4.0-py3-none-any.whl` |
| Wheel isolated install | PASS, CLI import and packaged dashboard assets |
| Container build | NOT RUN, Docker is not installed on the validation host |

The wheel SHA-256 was
`470e3344ddc1a457f883a85784f96ecaa492ded78e0a79ee4d38270d821dcfe5`.
Four required static assets and both Waterboy compatibility modules were inspected
inside the wheel before an independent Python 3.12 installation. The new
`waterboy` command, legacy `sports-engine` command, `waterboy` package, and original
`universal_sports_engine` package all passed isolated smoke checks.

Historic version 0.3 kernel evidence remains in `RELEASE_EVIDENCE.md`; it is not
rewritten here.

## Operational smoke snapshot

On 2026-07-26, a query-only import copied 179,383 valid historical game rows from
the protected local Dummy database into the target-owned runtime store. A bounded
seven-day public refresh produced 107 unique games, of which 94 scheduled games
received pregame projections. In-progress games showed observed scores and
withheld pregame projections.

This is a time-sensitive operational snapshot, not held-out forecast validation.

## Deterministic release bundle

`scripts/build_release_evidence.py` ran with 500 reference games per league, a
100-game benchmark tier, seed `20260726`, and two workers:

- seven of seven league reports returned `provisional_reference_anchor`;
- 49 negative/mechanism controls ran with zero failures;
- 14 F0/F1 benchmark rows were emitted;
- release reports and a content-addressed source manifest were written to the local
  ignored `output/release-evidence-v4` directory.

## UI contract

Scheduled projection cards and hypothetical results display decimal scores with
one fractional digit. The team with the higher simulated win probability has an
accessible `✓` immediately beside its name. Final and in-progress observations
remain integer scores and are labeled as observed rather than projected.

## Required evidence boundary

Passing code, replay, API, browser, and package tests supports software readiness.
It does not establish forecast superiority, profitability, or real-world
certification. The model remains provisional until independently governed,
prospective, point-in-time calibration evidence exists.
