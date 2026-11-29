# Offline SQL Capture Worker Recovery Replay

Use Python 3.12 or 3.15. Run these commands from the extracted ZIP directory. On Ubuntu use `python3` if that is your interpreter command.

```text
python -B sql_capture_worker_recovery.py deadline
python -B sql_capture_worker_recovery.py interrupted
python -B sql_capture_worker_recovery.py uncontained
```

| Scenario | Expected outcome |
| --- | --- |
| `completed` | The worker finishes and the original capture manifest is preserved. |
| `missing-manifest` | The worker exits without its manifest. The supervisor removes unpublished files and records `worker_failure`. |
| `deadline` | The simulated 270-second join expires. The supervisor tries terminate, then kill, and confirms the worker stopped before removing unpublished files and recording `hard_timeout`. |
| `interrupted` | The parent is interrupted. It confirms the worker stopped before cleaning up and recording `parent_interrupted` with start, finish, and elapsed times. |
| `uncontained` | The worker remains alive after terminate and kill. The supervisor leaves every evidence file unchanged and reports `worker_not_stopped`. |

The JSON report includes the ordered worker actions, the manifest when one exists, and created, removed, changed, and preserved filenames. The clock and process actions are simulated, so the replay finishes immediately. The CLI creates its own temporary directory and uses no external capture files, worker processes, or database connections. Exit 0 means the replay completed, including scenarios that demonstrate supervisor failures.

## Verify the download

Compare the ZIP digest with `SHA256SUMS.txt`. On Windows use `Get-FileHash -Algorithm SHA256 -LiteralPath sql-capture-worker-recovery-replay-0.1.0.zip`. On Ubuntu use `sha256sum -c SHA256SUMS.txt`. See `VALIDATION.json` for the four Windows and Ubuntu profiles.
