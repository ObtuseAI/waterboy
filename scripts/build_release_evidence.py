"""Generate the auditable release evidence bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from dataclasses import asdict
from pathlib import Path

from universal_sports_engine import __version__
from universal_sports_engine.analytical import simulate_many_analytical
from universal_sports_engine.league_packs.registry import league_ids
from universal_sports_engine.simulation import simulate_many
from universal_sports_engine.validation import run_negative_controls, validate_all


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--games", required=True, type=int)
    parser.add_argument("--benchmark-games", required=True, type=int)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--workers", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _source_manifest(root: Path) -> tuple[tuple[str, str], ...]:
    allowed_roots = (
        root / ".github",
        root / "src",
        root / "tests",
        root / "scripts",
        root / "data",
        root / "docs",
        root / "dummy_bridge",
    )
    files = tuple(
        sorted(
            path
            for allowed_root in allowed_roots
            for path in allowed_root.rglob("*")
            if path.is_file()
            and "__pycache__" not in path.parts
            and not any(part.endswith(".egg-info") for part in path.parts)
        )
    )
    documents = tuple(
        sorted(
            path
            for path in root.iterdir()
            if path.is_file()
            and (
                path.name
                in {
                    ".dockerignore",
                    ".gitattributes",
                    ".gitignore",
                    "Dockerfile",
                    "LICENSE",
                }
                or path.suffix in {".json", ".md", ".toml", ".yaml"}
            )
        )
    )
    return tuple(
        (
            path.relative_to(root).as_posix(),
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in (*files, *documents)
    )


def _benchmark(games: int, seed: int, workers: int) -> tuple[dict[str, object], ...]:
    rows: list[dict[str, object]] = []
    for index, league in enumerate(league_ids()):
        analytical_games = max(10_000, games * 100)
        analytical_started = time.perf_counter()
        analytical_results = simulate_many_analytical(
            league,
            analytical_games,
            seed + index * 100_000,
            1.0,
            1.0,
        )
        analytical_elapsed = time.perf_counter() - analytical_started
        rows.append(
            {
                "fidelity": "F0_ANALYTICAL",
                "league": league,
                "games": analytical_games,
                "workers": 1,
                "elapsed_seconds": analytical_elapsed,
                "games_per_second": analytical_games / analytical_elapsed,
                "events": 0,
                "results": len(analytical_results),
            }
        )
        started = time.perf_counter()
        results = simulate_many(league, games, seed + index * 100_000, workers)
        elapsed = time.perf_counter() - started
        rows.append(
            {
                "fidelity": "F1_EVENT",
                "league": league,
                "games": games,
                "workers": workers,
                "elapsed_seconds": elapsed,
                "games_per_second": games / elapsed,
                "events": sum(len(result.events) for result in results),
            }
        )
    return tuple(rows)


def _markdown(
    validations: tuple[dict[str, object], ...],
    controls: tuple[dict[str, object], ...],
    benchmarks: tuple[dict[str, object], ...],
    manifest_hash: str,
) -> str:
    validation_lines = "\n".join(
        f"| {row['league']} | {row['games']} | {row['observed_home_mean']:.3f} | "
        f"{row['observed_away_mean']:.3f} | {row['maximum_relative_error']:.3f} | "
        f"{row['total_sd_relative_error']:.3f} | {row['home_advantage_z_score']:.2f} | "
        f"{row['status']} |"
        for row in validations
    )
    benchmark_lines = "\n".join(
        f"| {row['fidelity']} | {row['league']} | {row['games']} | {row['events']} | "
        f"{row['elapsed_seconds']:.3f} | {row['games_per_second']:.2f} |"
        for row in benchmarks
    )
    control_failures = sum(not bool(row["passed"]) for row in controls)
    return f"""# Release Evidence

## Determination

**PROVISIONAL MULTI-LEAGUE F0/F1 ENGINE COMPLETE.**

This bundle verifies mechanics, determinism, replay integrity, league coverage,
reference-anchor sanity, headless execution, and the content-addressed autonomy
surface. It does not certify real-world predictive accuracy. No licensed point-in-time
event or tracking dataset was available.

## Reference-anchor validation

| League | Games | Home mean | Away mean | Mean error | Total SD error | Home z | Status |
|---|---:|---:|---:|---:|---:|---:|---|
{validation_lines}

## Negative controls

- Controls executed: {len(controls)}
- Failures: {control_failures}

## Headless benchmark

| Fidelity | League | Games | Events | Seconds | Games/second |
|---|---|---:|---:|---:|---:|
{benchmark_lines}

## Reproducibility

- Source manifest SHA-256: `{manifest_hash}`
- Every event stream is invariant-checked and SHA-256 chained during construction.
- External replay imports reverify both the event chain and complete result envelope.
- Same input and seed equality is exercised for every league.
- Cross-worker batch equality is exercised by the integration suite.
- Recursive profiles, ensembles, adaptive states, champion bundles, and promotion
  ledgers have independent content hashes.
- Autonomous search cannot mutate rules, evaluators, split boundaries, or source code.

## Certification boundary

`provisional_reference_anchor` is the strongest supported status. F2 spatial
calibration, F3 physics/rendering, player/team models, exhaustive rulebooks, and
held-out predictive validity remain blocked pending licensed data and scoped evidence.
"""


def main() -> None:
    args = _arguments()
    if args.games <= 0 or args.benchmark_games <= 0 or args.workers <= 0:
        raise ValueError("games, benchmark-games, and workers must be positive")
    root = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    validation_objects = validate_all(args.games, args.seed, args.workers)
    validations = tuple(asdict(report) for report in validation_objects)
    controls = tuple(
        {"control": name, "passed": passed, "description": description}
        for name, passed, description in run_negative_controls(args.seed)
    )
    benchmarks = _benchmark(args.benchmark_games, args.seed, args.workers)
    source_manifest = _source_manifest(root)
    manifest_json = json.dumps(source_manifest, sort_keys=True, separators=(",", ":"))
    manifest_hash = hashlib.sha256(manifest_json.encode()).hexdigest()
    release_manifest = {
        "engine_version": __version__,
        "evidence_status": "provisional_reference_anchor",
        "league_ids": league_ids(),
        "source_manifest_sha256": manifest_hash,
        "source_files": source_manifest,
    }
    _write_json(output / "VALIDATION_REPORT.json", validations)
    _write_json(output / "NEGATIVE_CONTROL_REPORT.json", controls)
    _write_json(output / "PERFORMANCE_BENCHMARK.json", benchmarks)
    _write_json(output / "RELEASE_MANIFEST.json", release_manifest)
    (output / "RELEASE_EVIDENCE.md").write_text(
        _markdown(validations, controls, benchmarks, manifest_hash),
        encoding="utf-8",
    )
    validation_failures = tuple(
        row for row in validations if row["status"] != "provisional_reference_anchor"
    )
    control_failures = tuple(row for row in controls if not row["passed"])
    if validation_failures or control_failures:
        raise RuntimeError(
            "Release evidence gates failed: "
            f"validation_failures={len(validation_failures)}, "
            f"control_failures={len(control_failures)}"
        )


if __name__ == "__main__":
    main()
