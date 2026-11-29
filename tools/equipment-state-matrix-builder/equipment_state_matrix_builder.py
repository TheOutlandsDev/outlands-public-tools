"""Build a loader matrix from a saved chamber roster and active-run records."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
from stat import S_ISREG
import sys


MAX_CSV_BYTES = 16 * 1024 * 1024
MAX_MANIFEST_BYTES = 65_536
MAX_ROWS = 10_000


LOADER_COLUMNS = [
    "refresh_timestamp_utc",
    "tool_family",
    "tool_id",
    "chamber_number",
    "chamber_id",
    "chamber_label",
    "lot",
    "material_name",
    "modality",
    "step_name",
    "recipe",
    "required_temp_c",
    "current_temp_c",
    "state",
    "process_start_utc",
    "process_time_hr",
    "buffer_hr",
    "planned_time_hr",
    "projected_complete_utc",
    "source_report",
    "validation_status",
]

STATE_COLUMNS = [
    "refresh_timestamp_utc",
    "tool_family",
    "tool_id",
    "chamber_number",
    "chamber_id",
    "lot",
    "material_name",
    "modality",
    "step_name",
    "recipe",
    "required_temp_c",
    "current_temp_c",
    "state",
    "process_start_utc",
    "source_report",
]

PROCESS_TIME_COLUMNS = [
    "tool_family",
    "modality",
    "step_name",
    "recipe",
    "required_temp_c",
    "process_time_hr",
    "source",
    "updated_at_utc",
]


def utc_now_text() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_regular(path: Path, limit: int) -> bytes:
    if path.is_symlink() or not S_ISREG(path.stat().st_mode):
        raise ValueError("Input must be a regular file")
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Input exceeds its byte limit")
    return raw


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate manifest key")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("Invalid manifest number")


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    raw = _read_regular(path, MAX_CSV_BYTES)
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    columns = reader.fieldnames
    if not columns or "chamber_id" not in columns or len(set(columns)) != len(columns) or "" in columns:
        raise ValueError("CSV requires unique headers and chamber_id")
    rows = []
    for row in reader:
        if len(rows) >= MAX_ROWS or None in row or any(value is None for value in row.values()):
            raise ValueError("Malformed or oversized CSV result set")
        rows.append(row)
    return rows


def _csv_bytes(rows: list[dict[str, str]], columns: list[str]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    writer.writerows({column: str(row.get(column, "") or "") for column in columns} for row in rows)
    return stream.getvalue().encode("utf-8")


def load_manifest(run_dir: Path) -> dict:
    raw = _read_regular(run_dir / "manifest.json", MAX_MANIFEST_BYTES)
    manifest = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
    if not isinstance(manifest, dict):
        raise ValueError("Manifest must be a JSON object")
    return manifest


def _csv_path(run_dir: Path, value: str) -> Path:
    if not isinstance(value, str):
        raise ValueError("Manifest must identify a local CSV")
    path = Path(value)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.csv", path.name, re.IGNORECASE):
        raise ValueError("Manifest must identify a local CSV")
    sibling = run_dir / path.name
    # A Windows caller can supply an input directory using a short path name.
    canonical_sibling = run_dir.resolve(strict=True) / path.name
    if value != path.name and path not in (sibling, canonical_sibling):
        raise ValueError("CSV must be directly inside the input directory")
    return canonical_sibling


def classify_result_sets(run_dir: Path, manifest: dict):
    result_sets = manifest.get("result_sets") or []
    if not isinstance(result_sets, list) or len(result_sets) > 16:
        raise ValueError("Manifest result_sets must be an array of at most 16 entries")
    captures = {}
    for entry in result_sets:
        if not isinstance(entry, dict):
            raise ValueError("Invalid result set")
        path = _csv_path(run_dir, entry.get("csv_path"))
        index = int(entry.get("index") or 0)
        rows = read_csv_rows(path)
        label = rows[0].get("source_report", "") if rows else ""
        if label.startswith("ACTIVE_ROWS") or index == 1:
            role = "active_rows"
        elif label.startswith("STATE_SHELL") or index == 2:
            role = "state_shell"
        else:
            continue
        if role in captures:
            raise ValueError("Multiple captures declared for one result set")
        captures[role] = (path.name, rows)
    return captures


def overlay_active_rows(shell_rows: list[dict[str, str]], active_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    shell_by_chamber: dict[str, dict[str, str]] = {}
    shell_order: list[str] = []
    for row in shell_rows:
        chamber_id = str(row.get("chamber_id", "")).strip()
        if not chamber_id:
            raise ValueError("State shell contains a row without chamber_id")
        if chamber_id in shell_by_chamber:
            raise ValueError("State shell contains duplicate chamber_id")
        shell_by_chamber[chamber_id] = {column: str(row.get(column, "") or "") for column in LOADER_COLUMNS}
        shell_order.append(chamber_id)

    for row in active_rows:
        chamber_id = str(row.get("chamber_id", "")).strip()
        if chamber_id not in shell_by_chamber:
            raise ValueError("Active row has chamber_id not present in state shell")
        shell_by_chamber[chamber_id] = {column: str(row.get(column, "") or "") for column in LOADER_COLUMNS}

    return [normalize_chamber_identity(shell_by_chamber[chamber_id]) for chamber_id in shell_order]


def normalize_chamber_identity(row: dict[str, str]) -> dict[str, str]:
    """Normalize chamber labels for the two fictional equipment families."""
    normalized = dict(row)
    family = str(normalized.get("tool_family", "")).strip().upper()
    chamber_id = str(normalized.get("chamber_id", "")).strip()
    chamber_label = str(normalized.get("chamber_label", "")).strip()
    tool_id = str(normalized.get("tool_id", "")).strip()

    if family == "ALPHA":
        alpha_match = re.search(r"CELL[_\s-]?0?([1-5])", chamber_label or chamber_id or tool_id, re.IGNORECASE)
        if alpha_match:
            number = alpha_match.group(1)
            label = f"CELL0{number}"
            normalized["tool_id"] = label
            normalized["chamber_number"] = number
            normalized["chamber_id"] = label
            normalized["chamber_label"] = label
        return normalized

    if family == "BETA":
        beta_match = re.search(r"CELL[_\s-]?0?6(?:[_\s-]*Chamber)?[_\s-]*([A-D])", chamber_label or chamber_id or tool_id, re.IGNORECASE)
        if beta_match:
            chamber_letter = beta_match.group(1).upper()
            label = f"CELL06-{chamber_letter}"
            normalized["tool_id"] = label
            normalized["chamber_number"] = str(ord(chamber_letter) - ord("A") + 1)
            normalized["chamber_id"] = label
            normalized["chamber_label"] = label
        return normalized

    return normalized


def process_time_rows(loader_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str, str, str, str, str]] = set()
    rows: list[dict[str, str]] = []
    for row in loader_rows:
        process_time = str(row.get("process_time_hr", "")).strip()
        if not process_time:
            continue
        key = (
            str(row.get("tool_family", "")).strip(),
            str(row.get("modality", "")).strip(),
            str(row.get("step_name", "")).strip(),
            str(row.get("recipe", "")).strip(),
            str(row.get("required_temp_c", "")).strip(),
            process_time,
        )
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "tool_family": key[0],
                "modality": key[1],
                "step_name": key[2],
                "recipe": key[3],
                "required_temp_c": key[4],
                "process_time_hr": key[5],
                "source": "RecordedProcessTime",
                "updated_at_utc": str(row.get("refresh_timestamp_utc", "")).strip(),
            }
        )
    return rows


def warning_counts(loader_rows: list[dict[str, str]]) -> dict[str, int]:
    return {
        "missing_required_temp": sum(
            1 for row in loader_rows if str(row.get("validation_status", "")).strip() == "missing_required_temp"
        ),
        "missing_process_time": sum(
            1 for row in loader_rows if str(row.get("validation_status", "")).strip() == "missing_process_time"
        ),
    }


def _publish_outputs(output_dir: Path, payloads: dict[str, bytes]) -> None:
    # Validate and serialize before claiming the destination. Publish the manifest last.
    output_dir.mkdir()
    created = []
    try:
        for name, raw in payloads.items():
            path = output_dir / name
            with path.open("xb") as handle:
                created.append(path)
                handle.write(raw)
    except BaseException:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        output_dir.rmdir()
        raise


def assemble_artifacts(run_dir: Path | str, output_dir: Path | str) -> dict:
    run_dir = Path(run_dir).absolute()
    output_dir = Path(output_dir).absolute()
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError("Output directory must be new")
    if not output_dir.parent.is_dir():
        raise ValueError("Output parent directory must exist")

    captures = classify_result_sets(run_dir, load_manifest(run_dir))
    if "state_shell" not in captures:
        raise ValueError("No state shell result set was found in the manifest")
    if "active_rows" not in captures:
        raise ValueError("No active rows result set was found in the manifest")
    shell_name, shell_rows = captures["state_shell"]
    active_name, active_rows = captures["active_rows"]
    loader_rows = overlay_active_rows(shell_rows, active_rows)
    if len({row["chamber_id"].strip() for row in loader_rows}) != len(loader_rows):
        raise ValueError("Loader matrix contains duplicate chamber_id after normalization")
    alpha_rows = [row for row in loader_rows if row.get("tool_family") == "ALPHA"]
    beta_rows = [row for row in loader_rows if row.get("tool_family") == "BETA"]
    process_rows = process_time_rows(loader_rows)

    tables = {
        "loader_matrix": (loader_rows, LOADER_COLUMNS),
        "alpha_loader_state": (alpha_rows, STATE_COLUMNS),
        "beta_loader_state": (beta_rows, STATE_COLUMNS),
        "process_time_reference": (process_rows, PROCESS_TIME_COLUMNS),
    }
    warnings = warning_counts(loader_rows)
    manifest = {
        "schema_version": "equipment_state_matrix.v1",
        "refreshed_at_utc": utc_now_text(),
        "status": "ok_with_warnings" if any(warnings.values()) else "ok",
        "raw_artifacts": {"probe_manifest": "manifest.json", "active_rows": active_name, "state_shell": shell_name},
        "processed_artifacts": {**{name: name + ".csv" for name in tables}, "refresh_manifest": "refresh_manifest.json"},
        "row_counts": {
            "active_rows": len(active_rows), "state_shell": len(shell_rows),
            **{name: len(rows) for name, (rows, _) in tables.items()},
        },
        "warnings": warnings,
    }
    payloads = {name + ".csv": _csv_bytes(rows, columns) for name, (rows, columns) in tables.items()}
    payloads["refresh_manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    _publish_outputs(output_dir, payloads)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True, help="Saved manifest and local CSVs")
    parser.add_argument("--output-dir", type=Path, required=True, help="New output directory")
    args = parser.parse_args()

    try:
        manifest = assemble_artifacts(args.run_dir, args.output_dir)
    except (OSError, ValueError, TypeError, OverflowError, csv.Error, RecursionError):
        print("Equipment matrix inputs or destination were rejected", file=sys.stderr)
        return 2
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
