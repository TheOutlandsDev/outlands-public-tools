# Offline SQL Connection Probe Replay

Use Python 3.12 or 3.15. Run these commands from the extracted ZIP directory. On Ubuntu use `python3` if that is your interpreter command.

```text
python -B sql_connection_probe_replay.py connected
python -B sql_connection_probe_replay.py missing-metadata
python -B sql_connection_probe_replay.py primary-and-close-failed
```

| Scenario | Expected result |
| --- | --- |
| `connected` | Returns fictional metadata after one fixed query and one close attempt. |
| `missing-metadata` | Returns `metadata_missing` and still closes. |
| `close-failed` | Returns `close_failed` with an allowlisted error. |
| `primary-and-close-failed` | Keeps the primary authentication failure and reports the cleanup failure separately. |
| `connect-failed` | Reports a connection failure before any cursor or close calls. |

The JSON report identifies itself as `offline_replay` and shows the driver call order and sanitized result. The CLI uses built-in fictional details and a simulated clock. It needs no ODBC installation, database connection, or credentials. Exit 0 means the replay completed, including scenarios that simulate failure. Invalid scenario names exit 2.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath sql-connection-probe-replay-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` for the four Windows and Ubuntu profiles.
