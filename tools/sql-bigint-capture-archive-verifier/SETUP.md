# Offline SQL BIGINT Capture Archive Verifier

Use Python 3.12 or 3.15. From the extracted ZIP directory, verify the fictional nine-row archive. On Ubuntu use `python3` if that is your interpreter command.

```text
python -B sql_bigint_capture_archive.py --contract examples/contract.json --manifest examples/prior_capture/manifest.json
```

The example reports nine rows, one restored SQL NULL, and the verified CSV SHA-256. The restored Python rows contain exact signed 64-bit integers. Empty strings and leading zeros in text columns are preserved.

## Input files

- Supply a separately reviewed contract and its three pinned local source files. The contract specifies the report, recorded server and database, date window, expected row count, and SHA-256 of the expected material/value pair multiset. Source paths are relative to the contract. The verifier reads and checks the source bytes without executing SQL.
- Place `manifest.json` and `raw.csv` together in a directory named `prior_capture`. For `adapter_capture`, pass `--mode adapter`. Use ordinary local files. The reader rejects links and Windows reparse points in the archive paths. The manifest uses schema `sql_bigint_capture.validation.v1` and records the adjacent CSV as `raw.csv`. It carries the CSV hash, expected source pins, row count, and zero-based null coordinates that exclude the header.
- The CSV header is `Name,TargetEntityId,MaterialName,Value`. TargetEntityId must be a canonical decimal in the signed 64-bit range or a declared NULL. A null coordinate can only replace an empty cell. The other fields retain their text exactly.

The contract and fixture must come from trusted local sources. A successful result confirms that the saved evidence matches the reviewed contract. The JSON summary includes counts and hashes. The Python API `load_previous` returns the restored rows with local provenance.

Exit 0 reports verified evidence. Exit 1 reports a rejected archive with a fixed stage and reason. Exit 2 reports an invalid contract or invocation. Limits are 64 KiB for the contract, 1 MiB per source file, 5 MiB for the manifest, and 50 MiB and 10,000 rows for the CSV. The verifier reads local files without changing them or connecting to a database.

## Verify the download

Compare the ZIP with `SHA256SUMS.txt`. On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath sql-bigint-capture-archive-verifier-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` for the four Windows and Ubuntu profiles.
