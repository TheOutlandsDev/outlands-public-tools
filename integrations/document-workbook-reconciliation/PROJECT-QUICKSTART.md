# Reconcile a Word table with spreadsheet records

Use four published tools to compare fictional order rows from DOCX, CSV, and
XLSX. The exercise selects one Word table, maps all three formats to the same
typed fields, and reconciles the accepted records by `record_id`. It runs
offline with Python 3.12 or 3.15 on Windows or Ubuntu.

## Download the exercise and source ZIPs

Save [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/document-workbook-reconciliation/exercise.py)
and the four ZIPs in the same directory. Keep the filenames shown below.

| Tool | Pinned source ZIP | Checksums and validation |
| --- | --- | --- |
| [DOCX Table Extractor](https://theoutlandsdev.github.io/outlands-public-tools/?tool=docx-table-extractor) | [docx-table-extractor-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/docx-table-extractor-v0.1.0/docx-table-extractor-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/docx-table-extractor-v0.1.0) |
| [Document Intake Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=document-intake-checker) | [document-intake-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/document-intake-checker-v0.1.0/document-intake-checker-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/document-intake-checker-v0.1.0) |
| [Workbook & CSV Intake Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=workbook-intake-checker) | [workbook-intake-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/workbook-intake-checker-v0.1.0/workbook-intake-checker-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/workbook-intake-checker-v0.1.0) |
| [Tabular Reconciliation Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=tabular-reconciliation-checker) | [tabular-reconciliation-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/tabular-reconciliation-checker-v0.1.0/tabular-reconciliation-checker-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/tabular-reconciliation-checker-v0.1.0) |

From the download directory, run the exercise with the selected Python interpreter.

```text
python -B exercise.py --archives .
```

The script verifies all four SHA-256 pins before extracting the tools into
a temporary workspace. It uses the standard library and prints a JSON report.
Exit 0 with `status: PASS` confirms that the expected results below were
observed. A missing or altered tool ZIP returns exit 2 and `status: ERROR`.

## Read the results

| Check | Expected result |
| --- | --- |
| Select the Word table | The extractor lists `table-1`. The selected table has the four headers `Record`, `Units`, `Due`, and `Active`. |
| Preview the typed rows | DOCX, CSV, and XLSX each have three input rows, two accepted records, and one identical duplicate. The two spreadsheet inputs each reconcile with the DOCX records as `MATCH`. |
| Compare a changed export | The next CSV changes `sample-a` from 12 to 14 units and replaces the 7-unit `sample-b` with the 5-unit `sample-c`. The reconciler returns exit 1 and `DIFFERENCES`, with 19 units on each side and zero delta. |
| Stop on ambiguous input | A DOCX table with two different rows for the same ID returns exit 1 and `IDENTITY_CONFLICT`. An XLSX with a cached formula returns exit 2 and `XLSX_ACTIVE_OR_HIDDEN_CONTENT`. Both are held before creating a reconciliation input. |

## Connect the tools in a project

Use [the shared mapping](../../tools/document-intake-checker/examples/mapping.json)
and [the reconciliation contract](../../tools/tabular-reconciliation-checker/examples/contract.json)
as examples. Require intake exit 0, `status: PASS`, and
`ready_for_explicit_review: true` before handing rows to the comparator.
Copy each `accepted[].record` into the `records` array of an
`outlands-record-set-v1` object. This preserves typed values and keeps the
source-row accounting in the original preview. Save a fresh record-set JSON
for each side.

Use explicit paths to the extracted scripts and trusted local inputs.
Invoke each script with `python -E -s -B`.

| CLI | Arguments for a project |
| --- | --- |
| `docx_tables.py` | `--input ORDER.docx` to list tables, then add `--table table-1` to select one. |
| `document_intake.py` | `--input ORDER.docx --table table-1 --mapping MAPPING.json` |
| `intake.py` | `--input EXPORT.csv --format csv --mapping MAPPING.json`, or `--input EXPORT.xlsx --format xlsx --sheet Records --mapping MAPPING.json` |
| `reconcile.py` | `--before WORD_RECORDS.json --after EXPORT_RECORDS.json --contract CONTRACT.json` |

Exit 0 means `PASS` or `MATCH`. Exit 1 reports a completed review or
comparison with findings. Exit 2 indicates refusal or error. Interruptions
return 130. The extract, intake, and reconciliation reports may include
identifiers and typed values. Keep real inputs and reports private.

For a single-tool example, verify the ZIP against the card's SHA-256 pin
and extract it into a fresh directory. The [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
and [install plan](../install-plan.json) carry the same pins, example arguments,
and expected exit codes under `project_quickstart`.
