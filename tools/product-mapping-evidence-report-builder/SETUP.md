# Offline Product Mapping Evidence Report Builder

Use Python 3.12 or 3.15 with its standard library. From the extracted directory, run this command in PowerShell or Ubuntu. On Ubuntu, use `python3` if that is your interpreter command.

```text
python product_mapping_evidence_report.py --run-dir examples/alpha --run-dir examples/beta --output-dir evidence-output --generated-at-utc 2025-01-04T16:45:00Z
```

The example writes a three-row mapping summary, two confirmed events, one unresolved-name row, and a JSON manifest. Choose a fresh output directory under an existing parent. Keep the same capture order and supply a fixed UTC timestamp to reproduce the same files. Captures remain unchanged.

## Capture and output formats

Each explicitly selected folder must contain `05_PRODUCT_PROGRESSION_SUMMARY.csv` and `07_UNPROVED_OR_UNRESOLVED_PROGRESSIONS.csv`. Both files need `bridge_key`, `bridge_family`, `fe_product_name`, and `be_product_name`. The progression summary needs `progression_status`. The unresolved file needs `review_status`. Header-only files are valid. The fictional captures show the optional detail columns. Nonempty keys are required on data rows.

- `product_progression_summary.csv` groups rows by mapping key and reports positive, missing, and other statuses. Positive status takes precedence when assigning the mapping’s overall status. The original status-token matching is case sensitive. Earliest observations use the original lexical ordering, which assumes consistently formatted saved timestamps.
- `product_progression_events.csv` lists the rows whose saved status contains `progression_found`.
- `unresolved_product_names.csv` preserves the captured review rows and their status. The manifest lists distinct downstream names marked unresolved.
- `evidence_report_manifest.json` records the output filenames, counts, and synthetic capture IDs such as `capture-001`. IDs follow the supplied directory order. Folder paths and folder names are omitted. The CSVs retain the selected evidence fields, so review those values before sharing.

Select up to 16 distinct captures. Each input CSV has an 8 MiB and 20,000-row limit, and the combined input limit is 75,000 rows. Invalid inputs and existing outputs are rejected with exit code 2.

## Build the review queue

Extract the released [Offline Product Mapping Review Queue Builder v0.1.0](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/product-mapping-review-queue-builder-v0.1.0). From the evidence builder directory, run the queue script where you extracted it.

```text
python /path/to/product_mapping_review_queue.py --input-dir evidence-output --output-dir review-output
```

The queue reads the summary and unresolved-name CSVs directly. The fictional input produces two follow-ups, with the unresolved downstream name ranked first.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath product-mapping-evidence-report-builder-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. The release includes the four Windows and Ubuntu qualification profiles in `VALIDATION.json`, including the SHA-256 of the queue release used for the compatibility check.
