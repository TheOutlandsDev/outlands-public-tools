# Offline SQL Product Option Validator

Use Python 3.12 or 3.15. Run these commands in the extracted ZIP directory. On Ubuntu use `python3` if that is your interpreter command. Each command requires a fresh output directory under an existing parent.

```text
python -B product_option_validator.py examples/accepted.json --output-dir accepted-evidence
python -B product_option_validator.py examples/rejected-null.json --output-dir rejected-evidence
```

The first command accepts the selection. The second rejects the null option and retains the evidence. Each evidence directory contains `product_options.csv` and `manifest.json`. The manifest records the CSV’s SHA-256 and null-cell coordinates. The first data row is row zero. The coordinates distinguish a captured null from a captured empty string.

## Input and result

Supply a UTF-8 JSON object with an `options` array of captured strings or nulls and a `requested_products` array of unique nonblank strings. The file limit is 1 MiB, and each array can contain at most 1,000 entries. Values retain their original spelling and whitespace. Membership uses exact string equality.

- Exit 0 reports `accepted` and sets `detail_allowed` to `true`.
- Exit 1 reports `product_options` for an empty, null, blank, or duplicate option list, or `product_membership` when a requested product is absent. In either case `detail_allowed` is `false`, and the completed evidence remains available.
- Exit 2 reports `invalid_input_or_output` for an unreadable or malformed fixture or an unavailable output directory. The CLI refuses to overwrite an existing directory.

The tool opens no database connection and runs no detail query. The CSV preserves captured text, so use fictional inputs for shared examples.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath sql-product-option-validator-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` for all four Windows and Ubuntu profiles with Python 3.12.16 and 3.15.2.
