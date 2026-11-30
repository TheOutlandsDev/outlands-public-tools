# Offline SQL Discovery Capture Replay

Use Python 3.12 or 3.15. Run these commands from the extracted ZIP directory. On Ubuntu use `python3` if that is your interpreter command.

```text
python -B sql_discovery_capture_replay.py matched --output-dir matched-evidence
python -B sql_discovery_capture_replay.py empty --output-dir empty-evidence
python -B sql_discovery_capture_replay.py leaf-failed --output-dir failed-evidence
```

Choose a new output directory for each run. The replay uses fictional data and connections, and it refuses to overwrite an existing directory.

- `matched` writes `candidates.csv` and its SHA-256 before selecting a day. It then writes the adapter and baseline CSVs and null maps under `comparison/`.
- `empty` saves a header-only candidate CSV and stops before selecting a day.
- `leaf-failed` keeps the candidate CSV and completed adapter CSV and records why the baseline failed.
- `source-changed` stops before any connection attempt. `bad-candidate` and `over-cap` stop before writing the candidate CSV or running a selected-day comparison.

Exit 0 means the matched or empty replay completed. Exit 1 means a gate rejected the replay. Exit 2 means output was unavailable or the invocation was invalid.

## Verify a saved verdict

Download the [Offline SQL Discovery Verdict Verifier](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/sql-discovery-verdict-verifier-v0.1.0). Run its `sql_discovery_verdict.py` with `--contract` pointing to this replay's `examples/contract.json` and `--manifest` pointing to `matched-evidence/manifest.json` or another replay's manifest. The verifier recomputes the verdict from the saved evidence.

## Verify the download

On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath sql-discovery-capture-replay-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. Compare against `SHA256SUMS.txt` and see `VALIDATION.json` for the four Windows and Ubuntu profiles.
