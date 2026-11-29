# Offline SQL Query Window Validator

Use Python 3.12 or 3.15. From the extracted ZIP folder, run the command in Windows PowerShell or Ubuntu. Use `python3` on Ubuntu if that is your interpreter command.

```text
python -B sql_query_window.py --start 2040-05-15T00:00:00 --end 2040-05-16T00:00:00
```

The command exits with code 0 and prints this JSON on standard output.

```json
{"start": "2040-05-15T00:00:00", "end": "2040-05-16T00:00:00", "duration_seconds": 86400}
```

The inputs must be exact `YYYY-MM-DDTHH:MM:SS` timestamps with years from 1753 through 9999. The window must last at least one second and at most 24 hours. The validator rejects invalid dates, time-zone suffixes, fractional seconds, and zero-length or reversed windows. An invalid window exits with code 2 and writes `invalid_window` to standard error.

The command reads its endpoints from the flags and writes only to the console. It opens no data files or database connections. An accepted window says the two timestamps meet these rules. Downstream reports determine how their queries include or exclude boundary rows.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. In PowerShell use `Get-FileHash -Algorithm SHA256 -LiteralPath sql-query-window-validator-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`.

See `VALIDATION.json` on the release for Windows and Ubuntu results using Python 3.12.16 and 3.15.2. The runtime requires no third-party packages.
