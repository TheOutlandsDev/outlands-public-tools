"""Build product mapping reports from explicitly selected saved captures."""

from __future__ import annotations

import argparse
import csv
import io
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from stat import S_ISREG
from typing import Iterable


SUMMARY_FILE = "05_PRODUCT_PROGRESSION_SUMMARY.csv"
UNPROVED_FILE = "07_UNPROVED_OR_UNRESOLVED_PROGRESSIONS.csv"
SUMMARY_OUTPUT = "product_progression_summary.csv"
EVENTS_OUTPUT = "product_progression_events.csv"
UNRESOLVED_OUTPUT = "unresolved_product_names.csv"
VALIDATION_MANIFEST_OUTPUT = "evidence_report_manifest.json"

MAX_CAPTURES = 16
MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_ROWS_PER_FILE = 20_000
MAX_TOTAL_ROWS = 75_000
IDENTITY_FIELDS = ("bridge_key", "bridge_family", "fe_product_name", "be_product_name")


def _read_csv(path: Path, status_column: str) -> list[dict[str, str]]:
    if path.is_symlink() or not S_ISREG(path.stat().st_mode):
        raise ValueError("Input must be a regular CSV file")
    with path.open("rb") as handle:
        raw = handle.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("Input exceeds the byte limit")
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)) or not {*IDENTITY_FIELDS, status_column}.issubset(headers):
            raise ValueError("Missing or repeated CSV headers")
        rows = []
        for row in reader:
            if len(rows) >= MAX_ROWS_PER_FILE:
                raise ValueError("Input exceeds the row limit")
            if (None in row or None in row.values() or not row["bridge_key"].strip()
                    or any("\x00" in value for value in row.values())):
                raise ValueError("Malformed CSV row")
            rows.append(row)
    return rows


def _csv_bytes(fields: list[str], rows: list[dict[str, object]]) -> bytes:
    with io.StringIO(newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        return stream.getvalue().encode()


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


def _safe_int(value: object) -> int:
    if value in (None, ""):
        return 0
    try:
        return int(str(value))
    except ValueError:
        return 0


def _is_progression_found(status: str) -> bool:
    return "progression_found" in status


def _is_not_found(status: str) -> bool:
    return "no_backend_product_in_lookback" in status


def _compact_list(values: Iterable[str], limit: int = 25) -> str:
    seen: list[str] = []
    for value in values:
        clean = str(value or "").strip()
        if clean and clean not in seen:
            seen.append(clean)
        if len(seen) >= limit:
            break
    return "; ".join(seen)


def _validation_status(found: int, not_found: int, other: int) -> str:
    if found:
        return "live_progression_found"
    if not_found:
        return "no_same_material_backend_product_in_lookback"
    if other:
        return "review_required"
    return "not_evaluated"


def _event_row(row: dict[str, str], source_capture: str) -> dict[str, object]:
    return {
        "event_type": "same_material_fe_to_be_product_progression",
        "bridge_key": row.get("bridge_key", ""),
        "bridge_family": row.get("bridge_family", ""),
        "fe_product_name": row.get("fe_product_name", ""),
        "be_product_name": row.get("be_product_name", ""),
        "material_id": row.get("material_id", ""),
        "material_name": row.get("material_name", ""),
        "current_product_name": row.get("current_product_name", ""),
        "current_step": row.get("current_step", ""),
        "first_fe_modified_on": row.get("first_fe_modified_on", ""),
        "first_fe_service_history_id": row.get("first_fe_service_history_id", ""),
        "first_be_product_name": row.get("first_be_product_name", ""),
        "first_be_step_name": row.get("first_be_step_name", ""),
        "first_be_modified_on": row.get("first_be_modified_on", ""),
        "first_be_service_history_id": row.get("first_be_service_history_id", ""),
        "history_rows": row.get("history_rows", ""),
        "distinct_products_seen": row.get("distinct_products_seen", ""),
        "source_capture": source_capture,
    }


def _unresolved_row(row: dict[str, str], source_capture: str) -> dict[str, object]:
    return {
        "bridge_key": row.get("bridge_key", ""),
        "bridge_family": row.get("bridge_family", ""),
        "fe_product_name": row.get("fe_product_name", ""),
        "be_product_name": row.get("be_product_name", ""),
        "fe_definition_id": row.get("fe_definition_id", ""),
        "be_definition_id": row.get("be_definition_id", ""),
        "candidate_materials": row.get("candidate_materials", ""),
        "backend_product_history_rows": row.get("backend_product_history_rows", ""),
        "review_status": row.get("review_status", ""),
        "source_capture": source_capture,
    }


def _build_summary_rows(summary_inputs: list[tuple[str, dict[str, str]]]) -> list[dict[str, object]]:
    grouped: dict[str, dict[str, object]] = {}
    status_counts: dict[str, defaultdict[str, int]] = defaultdict(lambda: defaultdict(int))
    positives: dict[str, list[str]] = defaultdict(list)
    source_dirs: dict[str, list[str]] = defaultdict(list)
    first_fe_seen: dict[str, list[str]] = defaultdict(list)
    first_be_seen: dict[str, list[str]] = defaultdict(list)

    for source_capture, row in summary_inputs:
        bridge_key = row.get("bridge_key", "")
        if not bridge_key:
            continue
        status = row.get("progression_status", "")
        grouped.setdefault(
            bridge_key,
            {
                "bridge_key": bridge_key,
                "bridge_family": row.get("bridge_family", ""),
                "fe_product_name": row.get("fe_product_name", ""),
                "be_product_name": row.get("be_product_name", ""),
                "candidate_material_rows": 0,
                "progression_found_rows": 0,
                "not_found_rows": 0,
                "other_status_rows": 0,
                "positive_materials": "",
                "first_fe_seen_min": "",
                "first_be_seen_min": "",
                "validation_status": "",
                "source_captures": "",
            },
        )
        grouped[bridge_key]["candidate_material_rows"] = _safe_int(grouped[bridge_key]["candidate_material_rows"]) + 1

        if _is_progression_found(status):
            grouped[bridge_key]["progression_found_rows"] = _safe_int(grouped[bridge_key]["progression_found_rows"]) + 1
            positives[bridge_key].append(row.get("material_name", ""))
            first_fe_seen[bridge_key].append(row.get("first_fe_modified_on", ""))
            first_be_seen[bridge_key].append(row.get("first_be_modified_on", ""))
        elif _is_not_found(status):
            grouped[bridge_key]["not_found_rows"] = _safe_int(grouped[bridge_key]["not_found_rows"]) + 1
        else:
            grouped[bridge_key]["other_status_rows"] = _safe_int(grouped[bridge_key]["other_status_rows"]) + 1

        status_counts[bridge_key][status] += 1
        source_dirs[bridge_key].append(source_capture)

    output_rows: list[dict[str, object]] = []
    for bridge_key in sorted(grouped):
        row = grouped[bridge_key]
        found = _safe_int(row["progression_found_rows"])
        not_found = _safe_int(row["not_found_rows"])
        other = _safe_int(row["other_status_rows"])
        fe_dates = sorted(value for value in first_fe_seen[bridge_key] if value)
        be_dates = sorted(value for value in first_be_seen[bridge_key] if value)
        row["positive_materials"] = _compact_list(positives[bridge_key])
        row["first_fe_seen_min"] = fe_dates[0] if fe_dates else ""
        row["first_be_seen_min"] = be_dates[0] if be_dates else ""
        row["validation_status"] = _validation_status(found, not_found, other)
        row["status_counts_json"] = json.dumps(dict(status_counts[bridge_key]), sort_keys=True)
        row["source_captures"] = _compact_list(source_dirs[bridge_key], limit=10)
        output_rows.append(row)
    return output_rows


def build_evidence_report(
    output_dir: Path | str,
    run_dirs: list[Path],
    generated_at_utc: str | None = None,
) -> dict[str, object]:
    """Read named captures and build a summary, event report, unresolved list, and manifest."""
    output_dir = Path(output_dir).absolute()
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError("Output directory must be new")
    if not 1 <= len(run_dirs) <= MAX_CAPTURES:
        raise ValueError("Select between one and 16 capture directories")
    captures = [Path(path).resolve(strict=True) for path in run_dirs]
    if len(set(captures)) != len(captures):
        raise ValueError("Select each capture directory once")
    if generated_at_utc is None:
        generated_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if datetime.strptime(generated_at_utc, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%dT%H:%M:%SZ") != generated_at_utc:
        raise ValueError("Use a canonical UTC timestamp")

    summary_inputs: list[tuple[str, dict[str, str]]] = []
    event_rows: list[dict[str, object]] = []
    unresolved_rows: list[dict[str, object]] = []
    capture_ids = []

    for index, run_dir in enumerate(captures, start=1):
        capture_id = f"capture-{index:03d}"
        capture_ids.append(capture_id)
        summary = _read_csv(run_dir / SUMMARY_FILE, "progression_status")
        unresolved = _read_csv(run_dir / UNPROVED_FILE, "review_status")
        if len(summary_inputs) + len(unresolved_rows) + len(summary) + len(unresolved) > MAX_TOTAL_ROWS:
            raise ValueError("Combined inputs exceed the row limit")
        for row in summary:
            summary_inputs.append((capture_id, row))
            if _is_progression_found(row.get("progression_status", "")):
                event_rows.append(_event_row(row, capture_id))
        unresolved_rows.extend(_unresolved_row(row, capture_id) for row in unresolved)

    summary_rows = _build_summary_rows(summary_inputs)

    summary_fields = [
        "bridge_key",
        "bridge_family",
        "fe_product_name",
        "be_product_name",
        "candidate_material_rows",
        "progression_found_rows",
        "not_found_rows",
        "other_status_rows",
        "positive_materials",
        "first_fe_seen_min",
        "first_be_seen_min",
        "validation_status",
        "status_counts_json",
        "source_captures",
    ]
    event_fields = [
        "event_type",
        "bridge_key",
        "bridge_family",
        "fe_product_name",
        "be_product_name",
        "material_id",
        "material_name",
        "current_product_name",
        "current_step",
        "first_fe_modified_on",
        "first_fe_service_history_id",
        "first_be_product_name",
        "first_be_step_name",
        "first_be_modified_on",
        "first_be_service_history_id",
        "history_rows",
        "distinct_products_seen",
        "source_capture",
    ]
    unresolved_fields = [
        "bridge_key",
        "bridge_family",
        "fe_product_name",
        "be_product_name",
        "fe_definition_id",
        "be_definition_id",
        "candidate_materials",
        "backend_product_history_rows",
        "review_status",
        "source_capture",
    ]

    proven_families = sorted(
        {
            str(row["bridge_family"])
            for row in summary_rows
            if _safe_int(row.get("progression_found_rows")) > 0 and row.get("bridge_family")
        }
    )
    no_progression_bridges = sorted(
        str(row["bridge_key"])
        for row in summary_rows
        if row.get("validation_status") == "no_same_material_backend_product_in_lookback"
    )
    unresolved_backend_product_names = sorted(
        {
            str(row["be_product_name"])
            for row in unresolved_rows
            if "unresolved" in str(row.get("review_status", "")) and row.get("be_product_name")
        }
    )

    row_counts = {
        "product_progression_summary": len(summary_rows),
        "product_progression_events": len(event_rows),
        "unresolved_product_names": len(unresolved_rows),
        "source_captures": len(captures),
    }
    manifest: dict[str, object] = {
        "generated_at_utc": generated_at_utc,
        "source_version": "saved_product_mapping_evidence.v1",
        "no_sql_executed": True,
        "source_captures": capture_ids,
        "outputs": {
            "product_progression_summary": SUMMARY_OUTPUT,
            "product_progression_events": EVENTS_OUTPUT,
            "unresolved_product_names": UNRESOLVED_OUTPUT,
        },
        "row_counts": row_counts,
        "proven_families": proven_families,
        "no_progression_bridges": no_progression_bridges,
        "unresolved_backend_product_names": unresolved_backend_product_names,
    }
    _publish_outputs(output_dir, {
        SUMMARY_OUTPUT: _csv_bytes(summary_fields, summary_rows),
        EVENTS_OUTPUT: _csv_bytes(event_fields, event_rows),
        UNRESOLVED_OUTPUT: _csv_bytes(unresolved_fields, unresolved_rows),
        VALIDATION_MANIFEST_OUTPUT: (json.dumps(manifest, indent=2) + "\n").encode(),
    })

    return {
        "ok": True,
        "generated_at_utc": generated_at_utc,
        "row_counts": row_counts,
        "outputs": manifest["outputs"],
        "validation_manifest": VALIDATION_MANIFEST_OUTPUT,
        "proven_families": proven_families,
        "no_progression_bridges": no_progression_bridges,
        "unresolved_backend_product_names": unresolved_backend_product_names,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, action="append", required=True, help="Saved capture folder. Repeat as needed.")
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for the four reports")
    parser.add_argument("--generated-at-utc", help="Optional fixed UTC timestamp for repeatable output")
    args = parser.parse_args()
    try:
        result = build_evidence_report(args.output_dir, args.run_dir, args.generated_at_utc)
    except (OSError, ValueError, csv.Error):
        parser.exit(2, "Product mapping evidence inputs or destination were rejected\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
