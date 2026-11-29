# Offline Product Mapping Review Queue Builder

Use Python 3.12 or 3.15. The runtime uses the standard library and reads two local UTF-8 CSVs. Run this command from the extracted directory on Windows PowerShell or Ubuntu.

```text
python product_mapping_review_queue.py --input-dir examples/saved --output-dir review-output --generated-at-utc 2025-01-02T17:00:00Z
```

On Ubuntu, use `python3` if your installation provides that command. Choose a fresh output directory under an existing parent. The optional timestamp makes repeated runs with the same input byte-for-byte reproducible.

The fictional example produces two rows in `review-output/review_queue.csv`. The unknown downstream product comes first. The mapping with no recorded progression follows. The mapping with confirmed progression contributes no row. The accompanying manifest records the counts by category. The CLI prints the manifest and reports invalid input or output with exit code 2.

## Input and ranking rules

- `product_progression_summary.csv` accepts these headers: `bridge_key, bridge_family, fe_product_name, be_product_name, candidate_material_rows, progression_found_rows, not_found_rows, validation_status`.
- `unresolved_product_names.csv` accepts these headers: `bridge_key, bridge_family, fe_product_name, be_product_name, candidate_materials, backend_product_history_rows, review_status`.
- A progression row qualifies when its status is exactly `no_same_material_backend_product_in_lookback`. An unresolved row qualifies when its review status contains `unresolved_backend_product_name`. Empty keys are skipped.
- For each exact key, the last qualifying row within a source wins. A qualifying unresolved row takes precedence over the progression record with the same key. The queue sorts by category, then family and key, using case-sensitive string order.
- Both inputs must exist. A header-only CSV is valid. Each CSV may contain up to 50,000 data rows and 8 MiB. Input columns outside the output schema are omitted.
- Outputs retain the selected mapping IDs and evidence values. Open untrusted CSVs as text before sharing or importing them into a spreadsheet.

## Verify the download

Compare the archive digest with `SHA256SUMS.txt`. In Windows PowerShell use `Get-FileHash -Algorithm SHA256 -LiteralPath product-mapping-review-queue-builder-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` on the release for the four Windows and Ubuntu qualification profiles.
