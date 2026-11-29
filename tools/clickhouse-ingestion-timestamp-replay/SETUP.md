# Offline ClickHouse Ingestion Timestamp Replay

Use Python 3.12 or 3.15. From the extracted ZIP, run the example in Windows PowerShell or Ubuntu. Use `python3` on Ubuntu if that is your interpreter command.

```text
python -B ingestion_timestamp_replay.py examples/recorded-ingestion.json
```

The example prints `2040-05-15T16:04:54+00:00` as `latest_ingestion_at`, the aggregate statement with fictional table names, and `client_closed: true`. The statement takes the latest load timestamp across routes, planning cases, orders, and work in progress. The replay reads the saved aggregate response and leaves the fixture unchanged. It opens no database connection.

## Fixture and exit codes

Use a regular UTF-8 JSON file up to 64 KiB. Supply either `{"rows":[]}`, `{"rows":[{"latest_ingestion_at":"2040-05-15T16:04:54Z"}]}`, or `{"query_error":true}`.

- Exit 0 returns `ok` with a timestamp or `null`. Empty rows, a missing or null timestamp, and non-datetime values return `null`. Valid timestamp strings include seconds, with optional microseconds and an optional offset.
- Exit 1 returns `query_failed`, the attempted statement, and the recorded client cleanup status.
- Exit 2 prints `invalid_fixture` for malformed input or a response with more than one aggregate row.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. In PowerShell use `Get-FileHash -Algorithm SHA256 -LiteralPath clickhouse-ingestion-timestamp-replay-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` for Windows and Ubuntu records with Python 3.12.16 and 3.15.2. No third-party runtime packages are required.
