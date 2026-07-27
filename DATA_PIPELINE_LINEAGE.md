# Data Pipeline Lineage

## Boundary

Dummy is a protected source. Waterboy never imports Dummy modules,
writes to Dummy's checkout, migrates its database, or controls its processes. The
only reuse is a clean-room implementation of the required sports-history flow and
a query-only copy of eligible game rows into a target-owned database.

## Component map

| Capability observed in Dummy | Waterboy implementation | Boundary |
|---|---|---|
| Normalized sports history | `data.models.GameRecord` | New target-owned contract |
| SQLite sports history | `data.store.SportsDataStore` | New schema and provenance columns |
| Historical league rows | `data.pipeline.DummyHistoryImporter` | Source opened `mode=ro` plus `query_only` |
| Public score refresh | `data.espn.EspnScoreboardClient` | Bounded GET, timeout, retry, cache, payload hash |
| Sports ingestion orchestration | `data.pipeline.SportsDataPipeline` | Target-owned league aliases and ingest runs |
| Board/model consumption | `projection.ProjectionEngine` and `service.SportsEngineService` | No Dummy runtime dependency |

## Copied records

The importer selects only sports-history fields needed to reconstruct completed
games: source record identifier, league, UTC start time, home/away team IDs and
names, scores, and final status. It normalizes league aliases and rejects malformed
or same-team records that violate the target contract.

Each copied observation receives an immutable provenance reference to the protected
source database and source row. The target database can be discarded and rebuilt
without altering the source.

## Explicit exclusions

The implementation does not copy or activate:

- prediction-market, portfolio, brokerage, order, or execution paths;
- credentials, tokens, user data, environment files, logs, or runtime settings;
- model claims, profitability artifacts, settled-market evidence, or readiness
  labels;
- Dummy code imports, database migrations, background jobs, or process controls;
- odds feeds, betting lines, injury data, private providers, or restricted data.

## Current public refresh

Current-week schedules and scores are normalized from a public, read-only
scoreboard endpoint. The client records the exact request URL, retrieval timestamp,
and SHA-256 of the raw payload. Requests are bounded by timeout, retry count,
response size, date span, and a local cache. College endpoints that reject a date
range fall back to bounded daily requests.

Provider availability is not guaranteed, and provider terms govern use. A fetch
failure stays visible as an ingest error and never becomes synthetic current data.

## Verification

Automated tests create temporary source and destination databases, verify that the
source bytes remain unchanged, exercise normalization and aliases, and inspect the
HTTP/API projection contracts. Operationally, recheck `git status` in Dummy after
an import and confirm it is clean.
