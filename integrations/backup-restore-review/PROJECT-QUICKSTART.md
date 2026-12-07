# Back up and restore a fictional database

Use the published SQLite and transfer tools to create a verified backup, bundle
it after its connections have closed, and restore it into a new directory. Two
separate fictional plans demonstrate how to review declared backup dependencies
and retention for independent full snapshots. The exercise runs offline on
Windows or Ubuntu with Python 3.12 or 3.15 and the standard library.

## Download and run

Save [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/backup-restore-review/exercise.py)
and these four ZIPs in one directory. Keep their original names.

| Tool | Pinned source ZIP | Checksums and validation |
| --- | --- | --- |
| [SQLite Integrity and Backup](https://theoutlandsdev.github.io/outlands-public-tools/?tool=sqlite-integrity-backup) | [sqlite-integrity-backup-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/sqlite-integrity-backup-v0.1.0/sqlite-integrity-backup-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/sqlite-integrity-backup-v0.1.0) |
| [Verified Transfers](https://theoutlandsdev.github.io/outlands-public-tools/?tool=verified-transfers) | [verified-transfers-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/verified-transfers-v0.1.0/verified-transfers-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/verified-transfers-v0.1.0) |
| [Backup Chain Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=backup-chain-checker) | [backup-chain-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/backup-chain-checker-v0.1.0/backup-chain-checker-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/backup-chain-checker-v0.1.0) |
| [Backup Retention Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=backup-retention-planner) | [backup-retention-planner-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/backup-retention-planner-v0.1.0/backup-retention-planner-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/backup-retention-planner-v0.1.0) |

Run the following command from the download directory. Use a local temporary
filesystem that supports hard links for SQLite's create-new backup behavior.

```text
python -B exercise.py --archives .
```

The script verifies all four SHA-256 pins before extraction. It creates
the fictional data and reports in a temporary workspace and prints a JSON
summary. Exit 0 with `status: PASS` confirms the expected checks. A missing
or modified tool ZIP returns exit 2 and identifies the archive.

## Read the results

| Check | What the exercise verifies |
| --- | --- |
| SQLite backup | The source passes a full integrity check. The resulting backup matches the reported SHA-256 and size. A second backup to the same filename is refused. |
| Verified transfer and restore | The bundle inventory matches the backup. A wrong manifest pin and an unconfirmed restore are refused. A confirmed restore writes to a fresh directory. Repeating it preserves the existing copy. |
| Restored database | The restored bytes match the backup, the database passes a full integrity and foreign-key check, and its one fictional row matches the source. |
| Backup chain | The full snapshot and its two incrementals appear in declared order. A missing parent returns `PARENT_NOT_FOUND` with an empty selected order. |
| Retention | The independent-full plan protects five snapshots and marks one `REVIEW`. The keep-only example protects all three. Both results leave deletion unauthorized. |

## Connect the tools in a project

Compare each ZIP's SHA-256 to its catalog pin before extracting it.
Use `Get-FileHash -Algorithm SHA256` on Windows or `sha256sum` on Ubuntu.
The [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
and [install plan](../install-plan.json) expose the same URLs, pins, example
arguments, and exit codes under `project_quickstart`.

| Command | Project inputs and result |
| --- | --- |
| `python -B -m opskit sqlite check DATABASE --full` | Exit 0 passes integrity and foreign-key checks. Exit 1 reports findings. Exit 2 indicates an incomplete check. |
| `python -B -m opskit sqlite backup SOURCE NEW_BACKUP` | Exit 0 publishes the validated SQLite backup and reports its SHA-256. Choose a fresh destination. |
| `python -I -B transfer.py backup --source CLOSED_DIRECTORY --destination NEW_BUNDLE --confirm-stopped` | The stopped flag records the caller's assertion. Use it only after closing the source being bundled. |
| `python -I -B transfer.py verify --bundle BUNDLE --expected-manifest-sha REVIEWED_PIN` | Review the manifest against the expected file inventory before recording its hash. Exit 0 verifies the bundle. Exit 2 refuses or fails the operation. |
| `python -I -B transfer.py restore --bundle BUNDLE --destination NEW_DIRECTORY --expected-manifest-sha REVIEWED_PIN --confirm-stopped` | Restore into a fresh directory, then verify the database itself. Exit 0 confirms the transfer. Exit 2 refuses or fails it. |
| `python -B chain_check.py --plan CHAIN.json` | Exit 0 means the declared chain is consistent. Exit 1 requires review. Exit 2 refuses the input. |
| `python -B retention_plan.py --plan RETENTION.json` | Exit 0 returns a keep-only plan. Exit 1 requires review. Exit 2 refuses the input. Use independent full snapshots in this plan. |

Keep real manifests, backups, and recovery reports in private storage. Chain and
retention plans review supplied declarations. Verify actual recovery by restoring
to a fresh location and checking the restored data.
