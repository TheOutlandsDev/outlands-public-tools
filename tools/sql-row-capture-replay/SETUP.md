# Offline SQL Row Capture Replay

Use Python 3.12 or 3.15. Run these commands from the extracted ZIP directory. On Ubuntu use `python3` if that is your interpreter command.

```text
python -B sql_row_capture_replay.py examples/options.json --mode options --cap 2
python -B sql_row_capture_replay.py examples/detail.json --mode detail
python -B sql_row_capture_replay.py examples/options.json --mode options --cap 1
```

The first command accepts exactly two rows. The second accepts the fictional detail row. The third rejects overflow after fetching two rows for a cap of one.

## Input and output

The fixture is a UTF-8 JSON object with `columns` and `rows`. Supply column names in their original order and one array per row. A null column list represents a cursor with no result description. Empty row lists are valid with the expected columns.

- Options mode expects `Product` and defaults to a cap of 1,000.
- Detail mode expects `Material, DataCollectionInstance, CreatedOn, CreatedBy, Product, Parameter, SampleId, Value` and defaults to 10,000. Write timestamps as `YYYY-MM-DDTHH:MM:SS` with up to six optional fractional digits. A time zone offset, date-only string, or invalid date is rejected.
- Both modes accept JSON null in any cell. Other cells must be strings, apart from the detail timestamp. The `--cap` option accepts a positive integer up to the mode default.

The CLI reports fetch sizes and fetched row counts without printing saved row values. Exit 0 means accepted. Exit 1 means the original reader rejected the result with `result_shape`, `options_row_cap`, or `detail_row_cap`. Exit 2 means invalid arguments or an unreadable, malformed, or oversized fixture. Files are limited to 4 MiB. The CLI reads the fixture without modifying it or connecting to a database.

## Verify the download

Compare the ZIP with `SHA256SUMS.txt`. On Windows run `Get-FileHash -Algorithm SHA256 -LiteralPath sql-row-capture-replay-0.1.0.zip`. On Ubuntu run `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` for the four Windows and Ubuntu profiles.
