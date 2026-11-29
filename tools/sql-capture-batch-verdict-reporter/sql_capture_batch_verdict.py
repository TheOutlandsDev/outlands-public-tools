"""Report a verdict for two saved SQL capture manifests."""

import argparse
from collections.abc import Callable
from datetime import date
import json
from pathlib import Path
import sys

MAX_FIXTURE_BYTES = 1024 * 1024
CASE_LABELS = ("primary", "boundary")
CaseInput = tuple[dict[str, object], date, date]


def _summary(run_dir: Path, manifest: dict[str, object], start: date, end: date) -> dict[str, object]:
    # Explicitly filter fields. Never copy driver text, rows, identity or settings.
    summary = {"start": start.isoformat(), "end": end.isoformat(), "manifest_path": str(run_dir / "manifest.json"),
               "status": "captured_not_validated" if manifest.get("status") == "captured_not_validated" else "failed"}
    for field in ("row_count", "instance_count", "product_options_count"):
        value = manifest.get(field)
        summary[field] = value if type(value) is int else None
    distribution = manifest.get("instance_row_counts")
    summary["instance_row_counts"] = distribution if isinstance(distribution, list) and all(type(item) is int for item in distribution) else None
    for field in ("fixture_count_match", "fixture_instance_distribution_match", "fixture_projection_match"):
        value = manifest.get(field)
        summary[field] = value if type(value) is bool else None
    elapsed = manifest.get("elapsed_seconds")
    summary["elapsed_seconds"] = elapsed if type(elapsed) in (int, float) else None
    summary["parity_status"] = "not_established"
    return summary


def _passed(summary: dict[str, object], case_index: int) -> bool:
    if summary["status"] != "captured_not_validated":
        return False
    if summary["fixture_count_match"] is not True or summary["fixture_instance_distribution_match"] is not True:
        return False
    # Only the first case has an independently observed four-field digest.
    return summary["fixture_projection_match"] is True if case_index == 0 else summary["fixture_projection_match"] is None


def evaluate_batch(read_case: Callable[[int], CaseInput]) -> dict[str, object]:
    cases = []
    for index, label in enumerate(CASE_LABELS):
        manifest, start, end = read_case(index)
        summary = _summary(Path(label), manifest, start, end)
        cases.append(summary)
        if not _passed(summary, index):
            return {"status": "failed", "cases": cases, "parity_status": "not_established"}
    return {"status": "completed", "cases": cases, "parity_status": "not_established"}


def load_case(path: Path) -> CaseInput:
    with path.open("rb") as stream:
        payload = stream.read(MAX_FIXTURE_BYTES + 1)
    if len(payload) > MAX_FIXTURE_BYTES:
        raise ValueError("fixture size limit")
    fixture = json.loads(payload.decode("utf-8"))
    if not isinstance(fixture, dict) or set(fixture) != {"manifest", "start", "end"}:
        raise ValueError("invalid fixture shape")
    manifest, start_text, end_text = fixture["manifest"], fixture["start"], fixture["end"]
    if not isinstance(manifest, dict) or not isinstance(start_text, str) or not isinstance(end_text, str):
        raise ValueError("invalid fixture fields")
    start, end = date.fromisoformat(start_text), date.fromisoformat(end_text)
    if start.isoformat() != start_text or end.isoformat() != end_text or end < start:
        raise ValueError("invalid fixture dates")
    return manifest, start, end


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("primary", type=Path, help="Primary case fixture with a projection match")
    parser.add_argument("boundary", type=Path, help="Boundary case fixture without a projection result")
    args = parser.parse_args()
    paths = (args.primary, args.boundary)
    try:
        result = evaluate_batch(lambda index: load_case(paths[index]))
        output = json.dumps(result, allow_nan=False)
    except (OSError, ValueError, RecursionError):
        print("invalid_fixture", file=sys.stderr)
        return 2
    print(output)
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
