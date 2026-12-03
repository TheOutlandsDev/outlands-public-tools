# Review changes between two releases

Use four published tools to compare source inventories and dependency locks,
then check the packaged candidate against the approved archive hash. The
exercise uses fictional inputs and runs offline on Windows or Ubuntu with
Python 3.12 or 3.15 and PowerShell 7.6.10 LTS.

## Download the exercise and source ZIPs

Save [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/release-change-review/exercise.py)
and these four release ZIPs in one directory. Keep the filenames as shown.

| Tool | Pinned source ZIP | Checksums and validation |
| --- | --- | --- |
| [Source Inventory Diff](https://theoutlandsdev.github.io/outlands-public-tools/?tool=source-inventory-diff) | [source-inventory-diff-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/source-inventory-diff-v0.1.0/source-inventory-diff-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/source-inventory-diff-v0.1.0) |
| [Dependency Lock Tools](https://theoutlandsdev.github.io/outlands-public-tools/?tool=dependency-lock-tools) | [dependency-lock-tools-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/dependency-lock-tools-v0.1.0/dependency-lock-tools-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/dependency-lock-tools-v0.1.0) |
| [Dependency Lock Diff](https://theoutlandsdev.github.io/outlands-public-tools/?tool=dependency-lock-diff) | [dependency-lock-diff-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/dependency-lock-diff-v0.1.0/dependency-lock-diff-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/dependency-lock-diff-v0.1.0) |
| [ZIP Package Policy Verifier](https://theoutlandsdev.github.io/outlands-public-tools/?tool=zip-package-policy) | [zip-package-policy-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/zip-package-policy-v0.1.0/zip-package-policy-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/zip-package-policy-v0.1.0) |

Select Python 3.12 or 3.15 and [PowerShell 7.6.10 LTS](https://github.com/PowerShell/PowerShell/releases/tag/v7.6.10).
The [runtime pins](../../tools/zip-package-policy/docs/RUNTIMES.json) record the
official Windows x64 ZIP and Ubuntu x64 tarball hashes. Run from the download
directory after making the selected `pwsh` available on PATH.

```text
python -B exercise.py --archives .
```

You can also pass `--pwsh ABSOLUTE_PATH_TO_PWSH`. The exercise checks all four
SHA-256 pins before extraction, verifies the PowerShell version, and uses a
temporary workspace for the fictional reports and ZIPs. It exits 0 with
`status: PASS` when all outcomes match. A missing or changed tool archive
exits 2 with `status: ERROR`.

## Read the exercise results

| Check | Expected result |
| --- | --- |
| Inventory | The unchanged comparison reports four matching records. The changed fixture has one content change, one timestamp-only change, two added paths, and one removed path. A differing directory exclusion requires review even though the records match. |
| Lock generation and validation | Two fictional pip reports generate one lock each. Both locks pass validation. Reusing an existing output filename returns exit 2 and preserves the lock. |
| Lock comparison | The new lock retains version `1.2.3` and changes the declared SHA-256. The comparison returns exit 1 and reports `HASH_ONLY_CHANGED`. |
| ZIP policy | The approved ZIP passes. The candidate keeps both expected members but embeds the changed lock. The policy returns exit 1 and reports `archive_sha256_mismatch`. |

The lock digests are fictional declarations. The exercise never installs
packages or executes the contents of the candidate ZIP.

## Run one tool in your own project

Use the card's SHA-256 pin to verify its ZIP before extracting it to a new
directory. Use `Get-FileHash -Algorithm SHA256` on Windows or `sha256sum`
on Ubuntu. The [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
and [install plan](../install-plan.json) expose the same URLs, digests, example
arguments, and exit codes under `project_quickstart`.

| Tool | Command with project inputs | Exit codes |
| --- | --- | --- |
| Source Inventory Diff | `python -B inventory_diff.py --before BEFORE_INVENTORY --after AFTER_INVENTORY` | 0 matching records, 1 differences or review, 2 error, 130 interrupted. |
| Dependency Lock Tools | `python -B report_to_lock.py --report PIP_REPORT.json --output NEW_LOCK` then `python -B verify_locks.py NEW_LOCK` | 0 success, 2 refusal or error, 130 interrupted. |
| Dependency Lock Diff | `python -B lock_diff.py --before BEFORE.lock --after AFTER.lock` | 0 matching records, 1 differences, 2 error, 130 interrupted. |
| ZIP Package Policy Verifier | `pwsh -NoProfile -File Test-ZipPackagePolicy.ps1 -ArchivePath ABSOLUTE_ZIP -PolicyPath ABSOLUTE_POLICY_JSON` | 0 pass, 1 findings, 2 incomplete. |

Use explicit trusted local inputs. Keep reports, inventories, and locks in a
private workspace. For the ZIP policy, obtain the expected SHA-256 from your
reviewed release record before checking the candidate.
