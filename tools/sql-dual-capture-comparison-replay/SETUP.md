# Offline SQL Dual Capture Comparison Replay

Use Python 3.12 or 3.15 and run from the extracted ZIP directory. On Ubuntu use `python3` if that is your interpreter command.

```text
python -B sql_dual_capture_replay.py matched --output-dir matched-evidence
python -B sql_dual_capture_replay.py null-mismatch --output-dir mismatch-evidence
python -B sql_dual_capture_replay.py source-changed --output-dir rejected-evidence
```

Choose a new output directory for each run. The CLI refuses to overwrite an existing directory. It uses a fictional driver and the two pinned local text sources in `examples/`. It needs no SQL driver, credentials, or database connection.

- `matched` compares reordered rows, including duplicates. Both captures close before the comparison.
- `null-mismatch` shows why the null map matters. The two CSVs can have identical bytes even though the typed rows differ.
- `source-changed` stops before either connection opens.
- `wrong-identity` closes the first connection before metadata or detail capture. `bad-metadata` closes it before detail capture.
- `empty` writes two header-only CSVs and reports `empty_not_validated`.

A completed capture writes `adapter.csv`, `baseline.csv`, and `manifest.json`. The manifest records the SHA-256 and zero-based SQL NULL coordinates for each CSV. Coordinates exclude the header. The CLI summary reports match counts and control-flow events and keeps report parity marked `not_established`.

Exit 0 means a nonempty match. Exit 1 means a mismatch, empty capture, or rejected replay. Exit 2 means output was unavailable or the invocation was invalid.

## Verify the download

On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath sql-dual-capture-comparison-replay-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. Compare against `SHA256SUMS.txt` and see `VALIDATION.json` for the four Windows and Ubuntu checks.
