"""Replay SQL capture worker supervision with fictional evidence."""

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import time

WORKER_LIMIT_SECONDS = 270
SCHEMA = "sql_capture_worker_recovery.v1"
SCENARIOS = (
    "completed", "missing-manifest", "deadline", "interrupted", "uncontained",
)


class WorkerNotStoppedError(Exception):
    """The parent could not prove the worker is dead before touching outputs."""

    def __init__(self, run_dir: Path, pid: int | None):
        self.run_dir = run_dir
        self.pid = pid
        super().__init__("The validation worker could not be stopped")


def _atomic_json(path: Path, payload: dict[str, object]) -> None:
    temporary = path.with_name(path.name + ".partial")
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def _remove_unpublished(run_dir: Path) -> None:
    for name in ("raw.csv", "raw.csv.partial", "manifest.json.partial"):
        try:
            (run_dir / name).unlink(missing_ok=True)
        except OSError:
            pass


def _terminate_and_reap(process: object) -> bool:
    """Return true only after the worker is confirmed dead."""

    try:
        if not process.is_alive():
            process.join(0)
            return True
        try:
            process.terminate()
        except Exception:
            pass
        process.join(5)
        if process.is_alive():
            try:
                process.kill()
            except Exception:
                pass
            process.join(5)
        return not process.is_alive()
    except Exception:
        return False


def _join_or_stop(process: object, timeout: int = WORKER_LIMIT_SECONDS) -> bool:
    process.join(timeout)
    if not process.is_alive():
        return True
    if not _terminate_and_reap(process):
        raise RuntimeError("The validation worker could not be stopped")
    return False


def _supervise_worker(process, run_dir, *, utc_now=lambda: datetime.now(timezone.utc), monotonic=time.monotonic):
    started_at = utc_now()
    started = monotonic()
    process_started = False
    try:
        process.start()
        process_started = True
        completed = _join_or_stop(process)
    except BaseException as error:
        if process_started and not _terminate_and_reap(process):
            # The child may still be writing. Leave its directory untouched.
            raise WorkerNotStoppedError(run_dir, process.pid) from None
        _remove_unpublished(run_dir)
        if process_started:
            interrupted = isinstance(error, KeyboardInterrupt)
            failure = {"schema_version": SCHEMA, "parity_status": "not_established"}
            failure.update(
                status="failed", row_count=None,
                started_at_utc=started_at.isoformat(),
                finished_at_utc=utc_now().isoformat(),
                elapsed_seconds=round(monotonic() - started, 3),
                error={
                    "sqlstate": "N/A",
                    "category": "parent_interrupted" if interrupted else "supervision_failure",
                    "guidance": "The parent stopped the validation worker before publishing results.",
                },
            )
            _atomic_json(run_dir / "manifest.json", failure)
        raise RuntimeError("Could not start or supervise the validation worker") from None

    manifest_path = run_dir / "manifest.json"
    if not completed:
        _remove_unpublished(run_dir)
        failure = {"schema_version": SCHEMA, "parity_status": "not_established"}
        failure.update(
            status="failed", row_count=None,
            started_at_utc=started_at.isoformat(),
            finished_at_utc=utc_now().isoformat(),
            elapsed_seconds=round(monotonic() - started, 3),
            error={
                "sqlstate": "N/A", "category": "hard_timeout",
                "guidance": "The validation exceeded the parent-controlled 270-second worker limit.",
            },
        )
        _atomic_json(manifest_path, failure)
        return run_dir, failure
    if not manifest_path.exists():
        _remove_unpublished(run_dir)
        failure = {"schema_version": SCHEMA, "parity_status": "not_established"}
        failure.update(
            status="failed", row_count=None,
            started_at_utc=started_at.isoformat(),
            finished_at_utc=utc_now().isoformat(),
            elapsed_seconds=round(monotonic() - started, 3),
            error={
                "sqlstate": "N/A", "category": "worker_failure",
                "guidance": "The validation worker stopped without a manifest; inspect the local runtime setup.",
            },
        )
        _atomic_json(manifest_path, failure)
        return run_dir, failure
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return run_dir, manifest


class ReplayWorker:
    """Record worker operations and advance a fictional clock."""

    def __init__(self, scenario: str):
        self.scenario = scenario
        self.alive = scenario not in ("completed", "missing-manifest")
        self.pid = 1234
        self.seconds = 0
        self.actions = []

    def start(self) -> None:
        self.actions.append({"action": "start"})

    def join(self, seconds: int) -> None:
        self.actions.append({"action": "join", "limit_seconds": seconds})
        if self.scenario == "interrupted" and seconds == WORKER_LIMIT_SECONDS:
            self.seconds += 1
            raise KeyboardInterrupt()
        if self.alive:
            self.seconds += seconds

    def is_alive(self) -> bool:
        return self.alive

    def terminate(self) -> None:
        self.actions.append({"action": "terminate"})
        if self.scenario == "interrupted":
            self.alive = False

    def kill(self) -> None:
        self.actions.append({"action": "kill"})
        if self.scenario != "uncontained":
            self.alive = False

    def utc_now(self) -> datetime:
        return datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=self.seconds)

    def monotonic(self) -> int:
        return self.seconds


def replay(scenario: str) -> dict[str, object]:
    if scenario not in SCENARIOS:
        raise ValueError("unknown scenario")
    worker = ReplayWorker(scenario)
    with tempfile.TemporaryDirectory(prefix="sql-worker-replay-") as owned:
        run_dir = Path(owned)
        (run_dir / "case-note.txt").write_bytes(b"Fictional replay evidence.\n")
        (run_dir / "raw.csv").write_bytes(b"item\ndemo-item\n")
        manifest_path = run_dir / "manifest.json"
        if scenario == "completed":
            _atomic_json(manifest_path, {
                "schema_version": SCHEMA, "status": "captured_not_validated",
                "row_count": 1, "parity_status": "not_established",
            })
        else:
            (run_dir / "raw.csv.partial").write_bytes(b"fictional CSV fragment\n")
            (run_dir / "manifest.json.partial").write_bytes(b"fictional manifest fragment\n")

        before = {path.name: path.read_bytes() for path in run_dir.iterdir()}
        try:
            _, manifest = _supervise_worker(
                worker, run_dir, utc_now=worker.utc_now, monotonic=worker.monotonic,
            )
        except WorkerNotStoppedError:
            outcome = "worker_not_stopped"
            manifest = None
        except RuntimeError:
            if scenario != "interrupted":
                raise
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            outcome = manifest["error"]["category"]
        else:
            outcome = manifest["error"]["category"] if manifest["status"] == "failed" else "completed"

        after = {path.name: path.read_bytes() for path in run_dir.iterdir()}
        shared = before.keys() & after.keys()
        return {
            "scenario": scenario, "outcome": outcome, "worker_alive": worker.is_alive(),
            "actions": worker.actions, "manifest": manifest,
            "evidence": {
                "created": sorted(after.keys() - before.keys()),
                "removed": sorted(before.keys() - after.keys()),
                "changed": sorted(name for name in shared if before[name] != after[name]),
                "preserved": sorted(name for name in shared if before[name] == after[name]),
            },
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    args = parser.parse_args()
    print(json.dumps(replay(args.scenario), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
