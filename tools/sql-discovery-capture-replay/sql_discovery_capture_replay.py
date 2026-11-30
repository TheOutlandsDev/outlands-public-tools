"""Replay SQL timestamp discovery and selected-day capture without a database."""

import argparse
from datetime import datetime
import json
from pathlib import Path

import capture_core as core
from fake_driver import CANDIDATE, Connection, candidate_connection, row
import discovery_capture as runner

SCENARIOS = ("matched", "empty", "source-changed", "bad-candidate", "over-cap", "leaf-failed")


def replay(scenario: str, run_dir: Path) -> tuple[dict[str, object], int]:
    if scenario == "empty":
        candidates = []
    elif scenario == "bad-candidate":
        candidates = [(datetime(2025, 3, 1),)]
    elif scenario == "over-cap":
        candidates = [(CANDIDATE,)] * 101
    else:
        candidates = [(CANDIDATE,)]
    data = row(entered=CANDIDATE)
    connections = iter((
        ("discovery", candidate_connection(candidates)),
        ("adapter", Connection([data, data])),
        ("baseline", Connection([data, data], meta=[] if scenario == "leaf-failed" else None)),
    ))
    attempted = []
    report = {"mode": "offline_replay", "scenario": scenario, "connection_attempts": attempted,
              "parity_status": "not_established"}

    def connect(_settings, *, readonly, autocommit, timeout):
        if not readonly or not autocommit or timeout != core.CONNECTION_TIMEOUT_SECONDS:
            raise AssertionError("Unexpected replay connection settings")
        label, connection = next(connections)
        attempted.append(label)
        return connection

    try:
        hashes = runner.preflight()
        if scenario == "source-changed":
            hashes = {**hashes, "discovery_sql_sha256": "0" * 64}
        manifest = runner.base_manifest(run_dir, hashes, {"encrypt": "mandatory"})
        try:
            result = runner.capture(connect, "fictional", run_dir, manifest)
        except core.ValidationError as error:
            if (run_dir / "manifest.json").is_file():
                manifest.update(status="failed", error=runner.diagnostic(error), finished_at_utc=core.now())
                core._atomic_json(run_dir / "manifest.json", manifest)
            raise
    except core.ValidationError as error:
        return {**report, "status": "failed", **core.error_summary(runner.diagnostic(error))}, 1
    report.update(status=result["status"], sampled_timestamp_rows=result["sampled_timestamp_rows"],
                  selected_case=result["selected_case"])
    if "comparison_summary" in result:
        report["comparison_status"] = result["comparison_summary"]["status"]
    return report, 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for the replay archives")
    args = parser.parse_args()
    try:
        args.output_dir.mkdir()
        result, code = replay(args.scenario, args.output_dir)
    except OSError:
        print(json.dumps({"status": "output_unavailable"}))
        return 2
    print(json.dumps(result, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
