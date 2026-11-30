"""Replay and inspect a paired SQL dataset capture without opening a database."""

import argparse
import json
from pathlib import Path

import capture_core as core
import capture_fixture as fixture

SCENARIOS = ("matched", "null-mismatch", "source-changed", "wrong-identity", "bad-metadata", "empty")


def replay(scenario: str, run_dir: Path) -> dict[str, object]:
    if scenario not in SCENARIOS:
        raise ValueError("unknown scenario")
    start, end = fixture.START, fixture.END
    events = []
    report = {"mode": "offline_replay", "scenario": scenario, "actions": events}

    first = fixture.row()
    second = fixture.row(email="", schedule=2, activity="Another demo activity")
    adapter_rows, baseline_rows = [first, second, first], [second, first, first]
    if scenario == "null-mismatch":
        adapter_rows, baseline_rows = [fixture.row(email=None)], [fixture.row(email="")]
    elif scenario == "empty":
        adapter_rows, baseline_rows = [], []

    identity = ("OTHER", core.EXPECTED_DATABASE, "SQL", "192.0.2.10", 3433) if scenario == "wrong-identity" else None
    metadata = fixture.metadata()
    if scenario == "bad-metadata":
        metadata[8] = (9, "ScheduleType", "nvarchar(255)", 510, 0, 0, True, "Synthetic_CI_AS", None, None)
    connections = iter((
        fixture.Connection("adapter", events, rows=adapter_rows, identity=identity, metadata_rows=metadata),
        fixture.Connection("baseline", events, rows=baseline_rows),
    ))

    def connect(_settings, *, readonly, autocommit, timeout):
        if not readonly or not autocommit or timeout != core.CONNECTION_TIMEOUT_SECONDS:
            raise AssertionError("Unexpected replay connection settings")
        connection = next(connections)
        events.append(f"{connection.label}.connect")
        return connection

    try:
        hashes = core.prepare(fixture, start=start, end=end)
        manifest = core.base_manifest(fixture, run_dir, hashes, {"encrypt": "mandatory"}, start=start, end=end)
        if scenario == "source-changed":
            manifest["source_hashes"] = {**hashes, "source_sql_sha256": "0" * 64}
        final = core.capture(fixture, connect, "fictional", run_dir, manifest, start=start, end=end)
    except core.ValidationError as error:
        return {**report, "status": "failed", **core.error_summary({"category": error.category})}
    return {**report, **core.summary(fixture, run_dir, final, start=start, end=end)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for the replay archives")
    args = parser.parse_args()
    try:
        args.output_dir.mkdir()
        result = replay(args.scenario, args.output_dir)
    except OSError:
        print(json.dumps({"status": "output_unavailable"}))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "matched" else 1


if __name__ == "__main__":
    raise SystemExit(main())
