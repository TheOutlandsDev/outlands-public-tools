# Offline SQL Discovery Verdict Verifier

Use Python 3.12 or 3.15. Run these commands from the extracted ZIP directory. On Ubuntu use `python3` if that is your interpreter command.

```text
python -B sql_discovery_verdict.py --contract examples/contract.json --manifest examples/matched.json
python -B sql_discovery_verdict.py --contract examples/contract.json --manifest examples/no-candidate.json
```

The contract declares the reviewed report name, report ID, and a search window with an inclusive start and exclusive end. Dates use `YYYY-MM-DDTHH:MM:SS` without timezone offsets. Use independently reviewed contract values. The manifest must declare the same identity and window. The verifier accepts up to 100 sampled timestamps and checks that any selected case is exactly one midnight-to-midnight day inside that window.

A selected case must have a comparison summary for the same report and parameters. The verifier rebuilds its verdict from the saved counts and flags. A match requires eight compared columns, identical row counts and multiplicities, matching SQL metadata, and matching order keys. The saved and recomputed verdicts must agree. Full report parity remains `not_established` and the CLI reads saved evidence without running any SQL.

- `matched` exits 0 for a nonempty match.
- `no_candidate_in_window`, `empty_not_validated`, `mismatch`, and `failed` exit 1. Each retains its distinct meaning in the report.
- Invalid inputs or invocation exit 2. Each input must be a UTF-8 JSON object of at most 1 MiB. Duplicate keys are rejected.

## Verify the download

On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath sql-discovery-verdict-verifier-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. Compare against `SHA256SUMS.txt` and see `VALIDATION.json` for the four Windows and Ubuntu profiles.
