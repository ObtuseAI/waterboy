# Production Runbook

## Scope

This runbook operates Waterboy 0.4 as a read-only projection and
simulation service. It does not provide wagering, trading, or order execution.

## Bootstrap

Python 3.12 is the supported runtime.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Create the target-owned history store without writing to Dummy:

```powershell
.\.venv\Scripts\waterboy.exe import-dummy-history
.\.venv\Scripts\waterboy.exe refresh-data --days 7
```

The importer opens Dummy with SQLite URI `mode=ro` and enables
`PRAGMA query_only=ON`. The destination defaults to
`runtime/universal_sports_engine/sports.db`.

## Local operation

```powershell
.\.venv\Scripts\waterboy.exe serve --host 127.0.0.1 --port 8765
```

Health check:

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/v1/health
```

Refresh and weekly projection checks:

```powershell
.\.venv\Scripts\waterboy.exe refresh-data --days 7
.\.venv\Scripts\waterboy.exe project-week --simulations 500
.\.venv\Scripts\waterboy.exe simulate-matchup --league nfl --away KC --home PHI
```

## Container

```powershell
docker build -t waterboy:0.4.0 .
docker run --read-only --tmpfs /tmp -p 127.0.0.1:8765:8765 `
  -v waterboy-data:/data waterboy:0.4.0
```

The image runs as a non-root user and stores mutable state only below `/data`.

## Remote deployment controls

The application refuses a non-loopback bind unless `--allow-remote` is present.
That flag is an acknowledgement, not a security layer. Before remote exposure:

- terminate TLS at an authenticated reverse proxy;
- restrict refresh endpoints to an operator identity;
- apply request-size, request-rate, and concurrency limits;
- restrict egress to approved data-source hosts;
- persist `/data` on encrypted storage;
- collect access, application, refresh, and health logs;
- alert on failed refreshes, stale league data, elevated latency, and disk growth;
- keep at least one tested database backup outside the serving host.

Do not expose the Uvicorn process directly to the public internet.

## Data refresh

Refresh is idempotent at the normalized game identifier and records an ingest run
for auditability. A partial source failure is explicit in the command/API result;
previously stored observations remain available.

Recommended cadence:

- in season: every 15 minutes while games are active, hourly otherwise;
- out of season: daily;
- after deploy: one forced refresh followed by `/api/v1/health`.

Respect provider terms, cache controls, rate limits, and permitted-use boundaries.
This repository does not grant data redistribution rights.

## Backup and restore

Stop the serving process or use SQLite's online backup API before copying the
database. Preserve the database, its checksum, UTC timestamp, application version,
and configuration together. After restoration:

1. start on a non-production port;
2. call `/api/v1/health`;
3. run `PRAGMA integrity_check` through an approved SQLite operator tool;
4. compare row counts and latest observation times;
5. run one deterministic hypothetical matchup twice and compare results.

## Incident behavior

If a feed fails, retain the last valid observations, surface stale evidence, and
investigate; never manufacture a current score. If integrity checks fail, remove
the instance from service and restore a verified backup. If forecasts behave
unexpectedly, preserve the database and seed, reproduce locally, and keep the
software/evidence boundary explicit.

## Release gate

Before deployment, require:

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe src scripts
.\.venv\Scripts\pytest.exe -q
git diff --check
```

Also build and inspect a wheel, exercise the browser at desktop and mobile widths,
and validate the container when Docker is available.
