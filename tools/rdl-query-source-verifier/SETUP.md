# Use Offline RDL Query Source Verifier

Download the source ZIP and its SHA-256 checksums from the [GitHub release](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/rdl-query-source-verifier-v0.1.0). Verify the ZIP before extracting.

On Windows, use PowerShell.

```powershell
Get-FileHash .\rdl-query-source-verifier-0.1.0.zip -Algorithm SHA256
Expand-Archive .\rdl-query-source-verifier-0.1.0.zip .\rdl-demo
Set-Location .\rdl-demo\rdl-query-source-verifier-0.1.0
python -B rdl_query_source_verifier.py --contract examples/contract.json --rdl examples/example.rdl --sql examples/example.sql --generated-copy examples/generated/example-report/001_DataSet1.sql
```

On Ubuntu, use a shell.

```sh
sha256sum -c SHA256SUMS.txt
unzip rdl-query-source-verifier-0.1.0.zip
cd rdl-query-source-verifier-0.1.0
python3 -B rdl_query_source_verifier.py --contract examples/contract.json --rdl examples/example.rdl --sql examples/example.sql --generated-copy examples/generated/example-report/001_DataSet1.sql
```

The fictional example reports three SHA-256 digests for the saved RDL, extracted SQL and SQL with the original date-binding prefix. Use the reviewed contract to verify another copy of the source.

## What the verifier checks

- The contract supplies uppercase SHA-256 digests in `source_rdl_sha256` and `source_sql_sha256` and eight distinct column names in SQL result order. Columns three and four are `System.DateTime`. The other columns are `System.String`.
- The RDL has one dataset named `DataSet1`. Its decoded command text, encoded to UTF-8, must exactly match the supplied SQL file. XML's normal text decoding applies. The verifier does not trim or normalize the supplied SQL file.
- `StartDate` and `EndDate` must map to their matching report parameters in that order. Each field must have the correct type and a matching `DataField`. Field declaration order in the RDL can differ from SQL order.
- The optional generated copy must match the same SQL bytes. XML with a doctype is rejected. The contract limit is 64 KiB. Each source file is limited to 1 MiB.
- The CLI reads saved files and prints digests on success. Exit code 2 reports a fixed error category. Diagnostics omit SQL and report content. The tool runs offline with the Python standard library.

The validation records cover the three adapted original tests and seven copied-CLI check groups on Windows and Ubuntu with Python 3.12.16 and 3.15.2.
