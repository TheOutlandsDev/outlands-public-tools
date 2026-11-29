"""Build a ranked review queue from two saved product mapping CSVs."""

from __future__ import annotations

import argparse
import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from stat import S_ISREG


SUMMARY_INPUT = "product_progression_summary.csv"
UNRESOLVED_INPUT = "unresolved_product_names.csv"
TARGET_OUTPUT = "review_queue.csv"
TARGET_MANIFEST_OUTPUT = "review_queue_manifest.json"
SOURCE_VERSION = "saved_product_mapping_reviews.v1"
MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_ROWS = 50_000

IDENTITY_FIELDS = ("bridge_key", "bridge_family", "fe_product_name", "be_product_name")
SUMMARY_FIELDS = (*IDENTITY_FIELDS, "candidate_material_rows", "progression_found_rows",
                  "not_found_rows", "validation_status")
UNRESOLVED_FIELDS = (*IDENTITY_FIELDS, "candidate_materials", "backend_product_history_rows", "review_status")
OUTPUT_FIELDS = (
    "target_rank", "target_type", *IDENTITY_FIELDS, "validation_status", "review_status",
    "candidate_material_rows", "progression_found_rows", "not_found_rows",
    "candidate_materials", "backend_product_history_rows", "recommended_review", "notes",
)


def _read_csv(path: Path, required_fields: tuple[str, ...]) -> list[dict[str, str]]:
    if path.is_symlink() or not S_ISREG(path.stat().st_mode):
        raise ValueError("Input must be a regular CSV file")
    with path.open("rb") as handle:
        raw = handle.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("Input exceeds the byte limit")
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)) or not set(required_fields).issubset(headers):
            raise ValueError("Missing or repeated CSV headers")
        rows = []
        for row in reader:
            if len(rows) >= MAX_ROWS:
                raise ValueError("Input exceeds the row limit")
            if None in row or None in row.values() or any("\x00" in value for value in row.values()):
                raise ValueError("Malformed CSV row")
            rows.append(row)
    return rows


def _target_sort_key(row: dict[str, object]) -> tuple[int, str, str]:
    order = {
        "unresolved_backend_product_name": 0,
        "no_progression_in_lookback": 1,
    }
    return (order.get(str(row.get("target_type", "")), 9), str(row.get("bridge_family", "")), str(row.get("bridge_key", "")))


def _target_from_summary(row: dict[str, str]) -> dict[str, object] | None:
    if row.get("validation_status") != "no_same_material_backend_product_in_lookback":
        return None
    return {
        "target_rank": "",
        "target_type": "no_progression_in_lookback",
        "bridge_key": row.get("bridge_key", ""),
        "bridge_family": row.get("bridge_family", ""),
        "fe_product_name": row.get("fe_product_name", ""),
        "be_product_name": row.get("be_product_name", ""),
        "validation_status": row.get("validation_status", ""),
        "review_status": "no_same_material_backend_product_in_lookback",
        "candidate_material_rows": row.get("candidate_material_rows", ""),
        "progression_found_rows": row.get("progression_found_rows", ""),
        "not_found_rows": row.get("not_found_rows", ""),
        "candidate_materials": "",
        "backend_product_history_rows": "",
        "recommended_review": "review_product_history_or_extend_window",
        "notes": "The upstream product resolved, but the saved history shows no matching downstream progression.",
    }


def _target_from_unresolved(row: dict[str, str]) -> dict[str, object] | None:
    review_status = row.get("review_status", "")
    if "unresolved_backend_product_name" not in review_status:
        return None
    return {
        "target_rank": "",
        "target_type": "unresolved_backend_product_name",
        "bridge_key": row.get("bridge_key", ""),
        "bridge_family": row.get("bridge_family", ""),
        "fe_product_name": row.get("fe_product_name", ""),
        "be_product_name": row.get("be_product_name", ""),
        "validation_status": "",
        "review_status": review_status,
        "candidate_material_rows": "",
        "progression_found_rows": "",
        "not_found_rows": "",
        "candidate_materials": row.get("candidate_materials", ""),
        "backend_product_history_rows": row.get("backend_product_history_rows", ""),
        "recommended_review": "review_downstream_product_aliases",
        "notes": "The saved review did not resolve the downstream product name.",
    }


def _publish_outputs(output_dir: Path, payloads: dict[str, bytes]) -> None:
    output_dir.mkdir()
    created = []
    try:
        for name, raw in payloads.items():
            path = output_dir / name
            with path.open("xb") as handle:
                created.append(path)
                handle.write(raw)
    except OSError:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        output_dir.rmdir()
        raise


def build_review_queue(
    input_dir: Path | str,
    output_dir: Path | str,
    generated_at_utc: str | None = None,
) -> dict[str, object]:
    """Read the two saved inputs and write a CSV and manifest in a new directory."""
    input_dir = Path(input_dir).resolve(strict=True)
    output_dir = Path(output_dir).absolute()
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError("Output directory must be new")
    if generated_at_utc is None:
        generated_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if datetime.strptime(generated_at_utc, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%dT%H:%M:%SZ") != generated_at_utc:
        raise ValueError("Use a canonical UTC timestamp")

    summary = _read_csv(input_dir / SUMMARY_INPUT, SUMMARY_FIELDS)
    unresolved = _read_csv(input_dir / UNRESOLVED_INPUT, UNRESOLVED_FIELDS)
    by_key: dict[str, dict[str, object]] = {}
    for row in summary:
        target = _target_from_summary(row)
        if target and target.get("bridge_key"):
            by_key[str(target["bridge_key"])] = target
    for row in unresolved:
        target = _target_from_unresolved(row)
        if target and target.get("bridge_key"):
            by_key[str(target["bridge_key"])] = target

    targets = sorted(by_key.values(), key=_target_sort_key)
    target_type_counts: dict[str, int] = {}
    for index, row in enumerate(targets, start=1):
        row["target_rank"] = index
        target_type = str(row["target_type"])
        target_type_counts[target_type] = target_type_counts.get(target_type, 0) + 1

    manifest = {
        "generated_at_utc": generated_at_utc,
        "source_version": SOURCE_VERSION,
        "no_sql_executed": True,
        "inputs": {"product_progression_summary": SUMMARY_INPUT, "unresolved_product_names": UNRESOLVED_INPUT},
        "outputs": {"review_queue": TARGET_OUTPUT},
        "row_counts": {"targets": len(targets), "target_type_counts": target_type_counts},
    }
    with io.StringIO(newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(targets)
        queue = stream.getvalue().encode("utf-8")
    _publish_outputs(output_dir, {
        TARGET_OUTPUT: queue,
        TARGET_MANIFEST_OUTPUT: (json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
    })
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True, help="Directory with the two saved CSVs")
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for the two outputs")
    parser.add_argument("--generated-at-utc", help="Optional fixed UTC timestamp for repeatable output")
    args = parser.parse_args()
    try:
        manifest = build_review_queue(args.input_dir, args.output_dir, args.generated_at_utc)
    except (OSError, ValueError, csv.Error):
        parser.exit(2, "Product mapping review inputs or destination were rejected\n")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
