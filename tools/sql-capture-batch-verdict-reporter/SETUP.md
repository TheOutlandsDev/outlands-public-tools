# Offline SQL Capture Batch Verdict Reporter

Use Python 3.12 or 3.15. From the extracted ZIP directory, run the two fictional examples. On Ubuntu use `python3` if that is your interpreter command.

```text
python -B sql_capture_batch_verdict.py examples/primary.json examples/boundary.json
python -B sql_capture_batch_verdict.py examples/primary.json examples/boundary-mismatch.json
```

The first command completes both checks. The second reports a failed boundary distribution check.

## Input and verdict

Each file is a UTF-8 JSON object containing `start`, `end`, and a `manifest` object, limited to 1 MiB. Dates use `YYYY-MM-DD` and the end must be on or after the start. The primary file is evaluated first. The boundary file is opened only if the primary capture passes.

- Each manifest must declare `status: captured_not_validated`, `fixture_count_match: true`, and `fixture_instance_distribution_match: true`.
- The primary case requires `fixture_projection_match: true`. The boundary case expects no boolean projection result. Use JSON null or omit the field. The original summary treats other non-boolean values as null.
- The report carries allowlisted aggregate fields only. Its `manifest_path` values are fixed case labels, independent of the supplied file paths. The verdict uses saved assertions and keeps `parity_status` set to `not_established`.

Exit 0 means both checks passed. Exit 1 reports a failed check and includes the evaluated cases. Exit 2 indicates a usage error or an unreadable, malformed, or oversized file. The CLI reads saved fixtures without changing them or connecting to a database.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath sql-capture-batch-verdict-reporter-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` for all four Windows and Ubuntu profiles.
