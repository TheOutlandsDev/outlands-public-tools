# Use Offline Equipment State Matrix Builder

Download the source ZIP and SHA-256 checksums from the [GitHub release](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/equipment-state-matrix-builder-v0.1.0). Verify the ZIP before extracting.

On Windows, use PowerShell.

```powershell
Get-FileHash .\equipment-state-matrix-builder-0.1.0.zip -Algorithm SHA256
Expand-Archive .\equipment-state-matrix-builder-0.1.0.zip .\matrix-demo
Set-Location .\matrix-demo\equipment-state-matrix-builder-0.1.0
python -B equipment_state_matrix_builder.py --run-dir examples/run --output-dir example-output
```

On Ubuntu, use a shell.

```sh
sha256sum -c SHA256SUMS.txt
unzip equipment-state-matrix-builder-0.1.0.zip
cd equipment-state-matrix-builder-0.1.0
python3 -B equipment_state_matrix_builder.py --run-dir examples/run --output-dir example-output
```

The fictional example builds a nine-chamber matrix, two family-specific CSVs, two unique process-time records, and a refresh manifest. The missing required temperature flags on two active records yield `ok_with_warnings`.

## Input and output

- Use a saved `manifest.json` with `result_sets` entries. Index 1 identifies the active records, and index 2 identifies the chamber roster. The first row's `ACTIVE_ROWS` or `STATE_SHELL` label also participates in classification. The `csv_path` should name a CSV in the same directory.
- Matching active records replace roster rows by chamber ID, preserving roster order. Multiple active records for one ID use the last record in input order. Missing or duplicate roster IDs, normalization collisions, and active IDs absent from the roster cause rejection.
- The sample uses fictional ALPHA and BETA families with CELL labels. The normalized labels and per-family output filenames follow that convention. Process-time records are deduplicated by family, modality, step, recipe, required temperature, and process time. Warning totals come from the saved `validation_status` fields.
- Choose a new output directory with an existing trusted parent. The tool validates and serializes the inputs before creating results and writes `refresh_manifest.json` last. It leaves existing output directories and source files unchanged. A rejection exits with code 2.
- The runtime uses only the Python standard library. The manifest is limited to 64 KiB and each CSV to 16 MiB and 10,000 rows. Use trusted local saved records. CSV outputs preserve supplied cell text, so choose a text-safe viewer for untrusted values.

Validation covers all three adapted original tests and seven CLI check groups on Windows and Ubuntu with Python 3.12.16 and 3.15.2.
