# Offline ClickHouse Route Query Replay

Use Python 3.12 or 3.15. Open a terminal in the extracted ZIP. The runtime requirements pin Pydantic 2.14.3 and its dependencies by hash.

In Windows PowerShell, run the following commands.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements-runtime.txt
.\.venv\Scripts\python.exe -B route_query_replay.py examples/recorded-route.json
```

On Ubuntu, run the equivalent commands below.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r requirements-runtime.txt
.venv/bin/python -B route_query_replay.py examples/recorded-route.json
```

The example prints the route source, summary, and two occurrences of the same step. It also reports the three statements, the bound flow and version, and whether each recorded client closed. The replay uses a fictional SQL table and leaves the fixture untouched. It opens no database connection.

## Fixture and exit codes

Supply one UTF-8 JSON object with `flow_name`, `version`, and the `source`, `summaries`, and `details` arrays. The arrays accept up to 1, 20, and 500 rows respectively. The fixture limit is 8 MiB. Supply rows in their recorded order. Detail rows must have the requested flow and version.

- Exit 0 returns `ok`. An empty source returns `null`, while empty summaries or details return empty arrays. Every attempted query closes its recorded client.
- Exit 1 returns `invalid_result` and names the failed query. The report includes the query trace and withholds the route result.
- Exit 2 prints `invalid_fixture` for malformed or oversized input.

The JSON report includes selected fixture values. Use fictional inputs for reports you plan to share.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. In PowerShell use `Get-FileHash -Algorithm SHA256 -LiteralPath clickhouse-route-query-replay-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` for all four Windows and Ubuntu profiles with Python 3.12.16 and 3.15.2.
