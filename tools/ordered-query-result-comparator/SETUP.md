# Use Offline Ordered Query Result Comparator

Download the source ZIP and checksums from the [GitHub release](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/ordered-query-result-comparator-v0.1.0). Verify the ZIP before extracting.

On Windows, use PowerShell.

```powershell
Get-FileHash .\ordered-query-result-comparator-0.1.0.zip -Algorithm SHA256
Expand-Archive .\ordered-query-result-comparator-0.1.0.zip .\ordered-results-demo
Set-Location .\ordered-results-demo\ordered-query-result-comparator-0.1.0
python -B ordered_query_result_comparator.py --expected examples/expected.json --actual examples/tied-match.json
```

On Ubuntu, use a shell.

```sh
sha256sum -c SHA256SUMS.txt
unzip ordered-query-result-comparator-0.1.0.zip
cd ordered-query-result-comparator-0.1.0
python3 -B ordered_query_result_comparator.py --expected examples/expected.json --actual examples/tied-match.json
```

The fictional example passes. The files contain the same four rows, including a duplicate. Rows with the same sort key appear in a different order. Use `examples/reordered-keys.json` as the actual file to see a mismatch even though all four row values still match.

## Input and results

- Each file holds a JSON array of up to 10,000 rows. Write each row as eight fields in this order. The fields are item, service, service end time, step entry time, step, note, product, and recorder.
- Fields three and four accept timezone-free timestamps in `YYYY-MM-DDTHH:MM:SS` or `YYYY-MM-DD HH:MM:SS` format with up to six fractional digits. The other fields accept exact text. Any field can be null. Empty text, whitespace, case, and leading zeros remain significant.
- The full-row comparison preserves duplicate counts. The key comparison uses field four in the order supplied. The tool compares sequences and accepts reordering within equal keys.
- The CLI returns exit code 0 for a nonempty match and 1 for a mismatch or two empty captures. Two empty captures report `empty_not_validated`. Exit code 2 reports a fixed error category for invalid input. Output includes counts and comparison flags without row values or file paths.
- Each file must be regular UTF-8 JSON and can use up to 16 MiB. A UTF-8 BOM is accepted. The CLI reads the two files and prints the report, using only the standard library.

The validation records cover the five original direct tests, three adapted order and empty-capture assertions, and seven CLI check groups on Windows and Ubuntu with Python 3.12.16 and 3.15.2.
