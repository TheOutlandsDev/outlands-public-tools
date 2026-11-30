"""Offline orchestration for a fictional timestamp discovery and comparison."""

from __future__ import annotations

from pathlib import Path
import time
from typing import Callable

import capture_core as core
from capture_core import _atomic_json
import compare_fixture as compare
import discovery_fixture as discovery


def diagnostic(error: BaseException) -> dict[str, str]:
    if isinstance(error, core.ValidationError):
        category = core.error_summary({"category": error.category})["error_category"]
    else:
        category = "capture_failed"
    return {"category": category, "sqlstate": "N/A"}


def preflight() -> dict:
    sql, _, hashes = discovery.prepare_query()
    statement, _ = discovery.prepare_metadata()
    report_hashes = core.prepare(compare, start=compare.START, end=compare.END)
    if (any(hashes.get(key) != value for key, value in report_hashes.items())
            or core._sha256(statement.encode("utf-8")) != hashes["discovery_sql_sha256"]
            or core._sha256(sql.encode("utf-8")) != hashes["bound_discovery_sql_sha256"]):
        raise core.ValidationError("source_changed")
    return hashes


def base_manifest(run_dir: Path, hashes: dict, transport: dict) -> dict:
    return {
        "schema_version": "sql_discovery_capture_replay.v1", "report": compare.REPORT_NAME, "report_id": compare.REPORT_ID,
        "status": "discovering", "parity_status": "not_established", "started_at_utc": core.now(),
        "manifest_path": "manifest.json", "source_hashes": hashes, "requested_transport": transport,
        "search_window": {"start_inclusive": discovery.START, "end_exclusive": discovery.END},
        "candidate_row_cap": discovery.ROW_CAP, "comparison_row_cap": core.MAX_DETAIL_ROWS,
        "raw_artifacts": {},
        "limitations": [
            "This replay uses fictional sources, metadata, and rows.",
            "A saved sample selects the newest matching day within the reviewed window.",
            "Comparison covers eight typed fields. Full report parity remains pending.",
        ],
    }


def fetch_candidates(cursor: object) -> list[tuple]:
    if cursor.description is None or tuple(item[0] for item in cursor.description) != discovery.COLUMNS:
        raise core.ValidationError("result_shape")
    rows = []
    while True:
        batch = cursor.fetchmany(discovery.ROW_CAP + 1 - len(rows))
        if not batch:
            return discovery.validate_rows(rows)
        rows.extend(tuple(row) for row in batch)
        if len(rows) > discovery.ROW_CAP:
            raise core.ValidationError("detail_row_cap")


def capture_candidates(connect: Callable, settings: str, run_dir: Path, manifest: dict) -> list[tuple]:
    sql, parameters, hashes = discovery.prepare_query()
    statement, definitions = discovery.prepare_metadata()
    if hashes != manifest["source_hashes"] or core._sha256(statement.encode("utf-8")) != hashes["discovery_sql_sha256"]:
        raise core.ValidationError("source_changed")
    connection = connect(settings, readonly=True, autocommit=True, timeout=core.CONNECTION_TIMEOUT_SECONDS)
    primary_error = None
    try:
        connection.timeout = core.QUERY_TIMEOUT_SECONDS
        manifest["actual_connection"] = core._read_identity(connection)
        cursor = connection.cursor()
        cursor.execute(compare.METADATA_SQL, statement, definitions)
        manifest["discovery_metadata"] = discovery.validate_metadata([tuple(row) for row in cursor.fetchmany(2)])
        _atomic_json(run_dir / "manifest.json", manifest)
        cursor = connection.cursor()
        cursor.execute(sql, *parameters)
        rows = fetch_candidates(cursor)
        manifest["raw_artifacts"]["candidates"] = core._archive_rows(run_dir / "candidates.csv", discovery.COLUMNS, rows)
        _atomic_json(run_dir / "manifest.json", manifest)
        return rows
    except BaseException as error:
        primary_error = error
        raise
    finally:
        try:
            connection.close()
        except BaseException:
            if primary_error is None:
                raise core.ValidationError("connection_cleanup") from None


def capture(connect: Callable, settings: str, run_dir: Path, manifest: dict) -> dict:
    started = time.monotonic()
    if (manifest.get("report_id") != compare.REPORT_ID
            or manifest.get("search_window") != {"start_inclusive": discovery.START, "end_exclusive": discovery.END}):
        raise core.ValidationError("invalid_window")
    if preflight() != manifest["source_hashes"]:
        raise core.ValidationError("source_changed")
    _atomic_json(run_dir / "manifest.json", manifest)
    rows = capture_candidates(connect, settings, run_dir, manifest)
    # The complete sample and its hash/NULL map are saved before day selection.
    selected = discovery.select_case(rows)
    manifest["sampled_timestamp_rows"] = len(rows)
    if selected is None:
        manifest.update(status="no_candidate_in_window", selected_case=None)
    else:
        start, end = selected
        compare.validate_window(start, end)
        manifest["selected_case"] = {"StartDate": start, "EndDate": end}
        leaf_dir = run_dir / "comparison"
        leaf_dir.mkdir(exist_ok=False)
        manifest.update(status="comparing", comparison_manifest_path="comparison/manifest.json")
        _atomic_json(run_dir / "manifest.json", manifest)
        hashes = core.prepare(compare, start=start, end=end)
        if any(manifest["source_hashes"].get(key) != value for key, value in hashes.items()):
            raise core.ValidationError("source_changed")
        leaf = core.base_manifest(compare, leaf_dir, hashes, manifest["requested_transport"], start=start, end=end)
        leaf_started = time.monotonic()
        try:
            core.capture(compare, connect, settings, leaf_dir, leaf, start=start, end=end)
        except BaseException as error:
            leaf.update(status="failed", error=diagnostic(error), finished_at_utc=core.now(),
                        elapsed_seconds=round(time.monotonic() - leaf_started, 3))
            try:
                _atomic_json(leaf_dir / "manifest.json", leaf)
            except BaseException:
                pass
            raise
        manifest["comparison_summary"] = core.summary(compare, leaf_dir, leaf, start=start, end=end)
        manifest["status"] = "completed"
    manifest.update(finished_at_utc=core.now(), elapsed_seconds=round(time.monotonic() - started, 3))
    _atomic_json(run_dir / "manifest.json", manifest)
    return manifest
