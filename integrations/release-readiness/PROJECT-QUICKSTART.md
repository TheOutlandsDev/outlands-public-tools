# Check a release folder before publishing

Run four existing Outlands tools on a fictional release folder. The example
records SHA-256 hashes, checks Markdown links and JSON, verifies the expected
package files and Python syntax, and compares the release against a reviewed
inventory. Run it on Windows or Ubuntu with Python 3.12 or 3.15.

## Download the exercise and source ZIPs

Save [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/release-readiness/exercise.py)
and these four ZIPs in one directory. Keep their original filenames.

| Tool | Pinned source ZIP | Checksums and validation |
| --- | --- | --- |
| [Source Inventory](https://theoutlandsdev.github.io/outlands-public-tools/?tool=source-inventory) | [source-inventory-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/source-inventory-v0.1.0/source-inventory-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/source-inventory-v0.1.0) |
| [Documentation Check](https://theoutlandsdev.github.io/outlands-public-tools/?tool=documentation-check) | [documentation-check-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/documentation-check-v0.1.0/documentation-check-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/documentation-check-v0.1.0) |
| [Package Layout Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=package-layout-checker) | [package-layout-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/package-layout-checker-v0.1.0/package-layout-checker-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/package-layout-checker-v0.1.0) |
| [Public Release Audit](https://theoutlandsdev.github.io/outlands-public-tools/?tool=public-release-audit) | [public-release-audit-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/public-release-audit-v0.1.0/public-release-audit-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/public-release-audit-v0.1.0) |

From that directory, use the Python interpreter for the version you want to
verify.

```text
python -B exercise.py --archives .
```

The exercise verifies all four archives against their embedded SHA-256 pins
before extracting or running any tool. It then creates and removes a temporary
workspace for the fictional inputs and evidence. It runs offline with the
standard library and prints a JSON report. A successful run exits 0 and
reports `status: PASS`. A missing or changed archive exits 2 and reports
`status: ERROR`.

## Read the exercise results

The clean candidate has four files. Source Inventory records their hashes,
the documentation and layout checks pass, and Public Release Audit records
`NO_PATTERN_FINDINGS`. The exercise compares the audit manifest against the
source inventory to confirm the same four hashes, then verifies the manifest
against the clean candidate.

| Changed candidate | Expected result |
| --- | --- |
| Broken Markdown link | Documentation Check exits 1 and records `MISSING_OR_LINKED_TARGET`. |
| Missing `src/demo.py` | Package Layout Checker exits 1 and records `MISSING`. |
| Fictional private marker | Public Release Audit exits 1 and reports `PRIVATE_LITERAL`. The report omits the literal. |
| Changed file bytes | Public Release Audit exits 1 and reports `MANIFEST_MISMATCH` against the saved manifest. |

The exercise also checks that an attempt to overwrite the saved manifest
exits 2 and preserves it, and that the tools leave all candidate trees intact.

## Run one tool in your own project

Start with the individual card and compare the ZIP's SHA-256 digest with the
displayed pin. On Windows use `Get-FileHash -Algorithm SHA256 <filename>`.
On Ubuntu use `sha256sum <filename>`. Extract the verified ZIP into a
fresh directory and run the card's example from the named subdirectory.

For a project integration, pass explicit paths to your tools and check both
the process exit code and the JSON response. Use a separate directory for
reports, snapshots, and the approved manifest. The [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
and [install plan](../install-plan.json) expose the verified asset details,
example arguments, and exit codes under `project_quickstart`.

| Tool | CLI arguments for project inputs | Exit codes |
| --- | --- | --- |
| Source Inventory | `source_inventory.py --root CANDIDATE --output-dir EVIDENCE --label release-audit --tree` | 0 complete with selected exclusions, 2 incomplete, 130 interrupted. |
| Documentation Check | `docs_check.py --root CANDIDATE` | 0 pass, 1 findings, 2 error, 130 interrupted. |
| Package Layout Checker | `layout_check.py --root CANDIDATE --manifest EXPECTED_LAYOUT.json` | 0 pass, 1 findings, 2 rejected, 130 interrupted. |
| Public Release Audit | `release_audit.py --root CANDIDATE --manifest REVIEWED_INVENTORY.json` | 0 no pattern findings, 1 review required, 2 error, 130 interrupted. |

Invoke these scripts with `python -B`. Keep reports and marker files private.
Review the exact release contents before using `--write-manifest` to record a
baseline. The audit checks selected patterns and hashes. Publication still
requires reviewing the files themselves.
