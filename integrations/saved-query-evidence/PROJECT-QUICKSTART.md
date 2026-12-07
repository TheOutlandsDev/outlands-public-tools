# Verify and compare saved query evidence

Use four published tools to review saved SQL evidence offline. The exercise
uses the tools' separate fictional fixtures to check archive integrity,
comparison metadata, ordered JSON rows, and CSV exports. It runs on Windows
or Ubuntu with Python 3.12 or 3.15 and the standard library.

## Download and run

Save [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/saved-query-evidence/exercise.py)
and the four ZIPs in one directory. Keep the release filenames.

| Tool | Pinned source ZIP | Checksums and validation |
| --- | --- | --- |
| [Query Capture Archive Verifier](https://theoutlandsdev.github.io/outlands-public-tools/?tool=query-capture-archive-verifier) | [query-capture-archive-verifier-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/query-capture-archive-verifier-v0.1.0/query-capture-archive-verifier-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/query-capture-archive-verifier-v0.1.0) |
| [Query Capture Result Verifier](https://theoutlandsdev.github.io/outlands-public-tools/?tool=query-capture-result-verifier) | [query-capture-result-verifier-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/query-capture-result-verifier-v0.1.0/query-capture-result-verifier-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/query-capture-result-verifier-v0.1.0) |
| [Ordered Query Result Comparator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=ordered-query-result-comparator) | [ordered-query-result-comparator-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/ordered-query-result-comparator-v0.1.0/ordered-query-result-comparator-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/ordered-query-result-comparator-v0.1.0) |
| [Query Result CSV Comparator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=query-result-csv-comparator) | [query-result-csv-comparator-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/query-result-csv-comparator-v0.1.0/query-result-csv-comparator-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/query-result-csv-comparator-v0.1.0) |

Run the following command from the download directory.

```text
python -B exercise.py --archives .
```

The script verifies all four published SHA-256 pins before extracting the
tools into a temporary workspace. It exits 0 with `status: PASS` when all
checks agree with the expected results. A missing or modified tool ZIP
returns exit 2 and identifies the archive.

## Read the results

| Check | Passing evidence | Review or refusal |
| --- | --- | --- |
| Capture archive | The primary fixture verifies 36 rows and three NULL cells against an independent projection digest. The 13-row boundary fixture verifies artifact consistency with two NULL cells. | A one-byte addition to a copied CSV triggers exit 2. |
| Capture result | The summary reports `matched` for two rows and nine columns. Report-wide parity stays `not_established`. | Flipping the SQL metadata flag produces `mismatch` while the CLI still exits 0 because it produced a summary. |
| Ordered JSON | Four rows match, including the duplicate and the rows that trade places within a tied sort key. | Reordering distinct sort keys produces exit 1 even though all four row values and their multiplicities match. |
| CSV export | The explicit mapping aligns renamed columns and matches three rows. | The changed export matches two rows and reports one unmatched row on each side, with exit 1. |

## Connect the tools in a project

Use the individual card and its SHA-256 pin to verify the ZIP before
extracting into a fresh directory. Each card links its original setup and
validation records. The [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
and [install plan](../install-plan.json) expose the same artifact URLs,
digests, command arguments, and expected exits under `project_quickstart`.

| Tool entry point | Project arguments | How to interpret the result |
| --- | --- | --- |
| `python -B query_capture_archive_verifier.py` | `--contract CONTRACT.json --template TEMPLATE.sql --manifest MANIFEST.json` | Exit 0 verifies the selected case. Exit 2 refuses the archive or contract. Keep the manifest and its referenced CSV together. |
| `python -B query_capture_result_verifier.py` | `--contract CONTRACT.json --manifest MANIFEST.json` | Exit 0 means a summary was produced. Inspect `status` for `matched`, `mismatch`, `empty_not_validated`, or `failed`. Exit 2 means invalid input. |
| `python -B ordered_query_result_comparator.py` | `--expected EXPECTED.json --actual ACTUAL.json` | Exit 0 means a nonempty match. Exit 1 means mismatch or two empty sets. Exit 2 means invalid input. |
| `python -B -m rdl_query_lab.compare_results` | `LEFT.csv RIGHT.csv --mapping COLUMNS.json --max-examples 0` | Exit 0 means a match. Exit 1 means a mismatch. Exit 2 means invalid input. Use the mapping when headers differ. |

Use reviewed contracts and explicit local paths. Keep real captures and
reports private. A match covers the supplied evidence and the tool's stated
comparison rules.
