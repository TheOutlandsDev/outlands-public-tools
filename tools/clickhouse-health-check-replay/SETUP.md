# Offline ClickHouse Health Check Replay

Use Python 3.12 or 3.15. From the extracted ZIP folder, run this command on Windows or Ubuntu. On Ubuntu use `python3` if that is your interpreter command.

```text
python -B clickhouse_health_replay.py examples/saved-outcomes.json
```

The tool reads a local JSON file and prints a JSON trace. It uses saved outcomes for both transports, opens no connections, and leaves the fixture untouched. Exit code 0 means the replay ran. Check each attempt’s `healthy` field for its simulated result. A malformed fixture exits with code 2 and prints `invalid_fixture` to standard error.

## Fixture and trace

Specify a `host`, integer `port`, and an ordered list of 1–32 `attempts` in a UTF-8 JSON file up to 64 KiB. Each attempt supplies a `tcp` object.

- Use `{"error":"unavailable"}` for a failed TCP preflight. The trace records the one-second timeout and skips HTTP.
- Use `{"peer":"198.51.100.44"}` for a successful preflight. Supply an `http` object with an integer `status` and a text `body`, or `{"error":"unavailable"}` to replay a transport failure. The health check requires status 200 and body `1` after stripping ASCII whitespace.
- Each successful TCP preflight updates the cached numeric peer. The HTTP check and the next TCP preflight use that address. A transport failure with a cached peer sets `refresh_requested` in the trace. The replay retains the recorded peer until another successful TCP observation supplies one.
- The trace includes attempted addresses, timeouts, HTTP status, and reason codes. It omits response bodies and accepts no credential fields.

The fictional example shows the initial TCP timeout, a healthy response, reuse of the cached peer, and failures caused by an unexpected HTTP status and an unexpected body.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. In PowerShell use `Get-FileHash -Algorithm SHA256 -LiteralPath clickhouse-health-check-replay-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`.

See `VALIDATION.json` on the release for the four Windows and Ubuntu profiles with Python 3.12.16 and 3.15.2. No third-party runtime packages are required.
