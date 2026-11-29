# Offline ClickHouse Planning Case Query Replay

Use Python 3.12 or 3.15. Open a terminal in the extracted ZIP and create a virtual environment. The runtime requirements pin Pydantic 2.14.3 and its dependencies by hash.

In Windows PowerShell, run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements-runtime.txt
.\.venv\Scripts\python.exe -B planning_case_replay.py examples/recorded-case.json
```

On Ubuntu, run:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r requirements-runtime.txt
.venv/bin/python -B planning_case_replay.py examples/recorded-case.json
```

The example prints the typed case and its order and work-in-progress rows, with a trace of the three `SELECT` statements and their bound case ID. The replay uses fictional table names and a local client that supplies the recorded rows. It opens no database connection and leaves the fixture untouched. Supply result rows in their recorded order.

## Fixture and exit codes

Provide one UTF-8 JSON object with `case_id`, `cases`, `orders`, and `wip`. The three arrays accept up to 2, 20, and 50 rows respectively. Case rows must match the requested ID. The fixture limit is 256 KiB.

- Exit 0 returns `ok` for one valid case or `missing_case` when the first result is empty. A missing case skips both child queries.
- Exit 1 returns `duplicate_case` or `invalid_result` without a case. Two case rows stop before either child query. The trace shows which reads occurred and whether the client closed.
- Exit 2 prints `invalid_fixture` for malformed or oversized input.

The JSON result includes selected fixture values. Use fictional fixtures for shared reports.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. In PowerShell use `Get-FileHash -Algorithm SHA256 -LiteralPath clickhouse-planning-case-query-replay-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` for the four Windows and Ubuntu results with Python 3.12.16 and 3.15.2.
