# Reproduction report

## Result

**PASS — clean version 0.3 package reproduction**

The project was built as `universal_sports_engine-0.3.0-py3-none-any.whl`,
installed into the isolated `.repro-v3-venv`, and executed from the Windows
temporary directory without the editable development package.

- Wheel SHA-256: `4A6C44A0382BF9065DCCE4CAAF333A91BCD8761E142C2AE6EDDCC990F01C9675`
- Imported package version: `0.3.0`
- F1 smoke simulation: NHL, seed 42.
- F0 analytical smoke simulation: NBA, seed 42.
- Seven-league champion bundle verification: passed.
- Seven-record promotion-ledger hash-chain verification: passed.
- Shadow-adapted NBA ensemble simulation: passed.
- Embedded incumbent rollback smoke test: passed in the development environment.

## Commands

```powershell
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir dist
python -m venv .repro-v3-venv
.\.repro-v3-venv\Scripts\python.exe -m pip install --no-deps --force-reinstall `
  .\dist\universal_sports_engine-0.3.0-py3-none-any.whl
.\.repro-v3-venv\Scripts\sports-engine.exe verify-autonomy `
  --bundle reports\autonomy_v3_fixture\champion_bundle.json `
  --ledger reports\autonomy_v3_fixture\improvement_ledger.jsonl
.\.repro-v3-venv\Scripts\sports-engine.exe simulate-adaptive `
  --bundle reports\autonomy_v3_fixture\shadow_adapted_bundle.json `
  --league nba --seed 42 --home-strength 1.0 --away-strength 1.0
```

This proves packaging, deterministic execution, adaptive checkpoint loading,
ledger integrity, and governed ensemble simulation. It does not constitute
independent real-world calibration.
