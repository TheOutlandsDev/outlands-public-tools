"""Bounded capture, archive, and comparison logic for the offline replay."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import time
from typing import Callable, Sequence, TextIO

EXPECTED_SERVER_INSTANCE = "DEMO-SERVER"
EXPECTED_DATABASE = "ExampleDB"
CONNECTION_TIMEOUT_SECONDS = 10
QUERY_TIMEOUT_SECONDS = 60
MAX_DETAIL_ROWS = 10_000
FETCH_BATCH = 1_000

METADATA_SQL = (
    "SELECT CONVERT(nvarchar(128), SERVERPROPERTY('ServerName')) AS ServerInstance, "
    "DB_NAME() AS CurrentDatabase, "
    "CONVERT(nvarchar(40), CONNECTIONPROPERTY('auth_scheme')) AS Authentication, "
    "CONVERT(varchar(48), CONNECTIONPROPERTY('local_net_address')) AS ServerIP, "
    "CONVERT(int, CONNECTIONPROPERTY('local_tcp_port')) AS ServerTCPPort"
)

class ValidationError(Exception):
    """An allowlisted validation category; never contains source row data."""

    def __init__(self, category: str):
        self.category = category
        super().__init__(category)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def _write_csv_rows(handle: TextIO, columns: Sequence[str], rows: Sequence[tuple[object, ...]]) -> None:
    writer = csv.writer(handle)
    writer.writerow(columns)
    for row in rows:
        writer.writerow(["" if value is None else str(value) for value in row])


def _atomic_csv(path: Path, columns: Sequence[str], rows: Sequence[tuple[object, ...]]) -> None:
    temporary = path.with_name(path.name + ".partial")
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
        _write_csv_rows(handle, columns, rows)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def _atomic_json(path: Path, payload: dict[str, object]) -> None:
    temporary = path.with_name(path.name + ".partial")
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def _read_identity(connection: object) -> dict[str, object]:
    row = connection.cursor().execute(METADATA_SQL).fetchone()
    if row is None or len(row) != 5:
        raise ValidationError("connection_identity")
    if (str(row[0]).casefold(), str(row[1]).casefold()) != (EXPECTED_SERVER_INSTANCE.casefold(), EXPECTED_DATABASE.casefold()):
        raise ValidationError("connection_identity")
    return {"server_instance": str(row[0]), "database": str(row[1]), "authentication": str(row[2]) if row[2] is not None else None,
            "server_ip": str(row[3]) if row[3] is not None else None, "server_tcp_port": int(row[4]) if row[4] is not None else None}


def _archive_rows(path: Path, columns: tuple[str, ...], rows: Sequence[tuple[object, ...]]) -> dict[str, object]:
    _atomic_csv(path, columns, rows)
    return {"path": path.name, "sha256": _sha256(path.read_bytes()), "row_count": len(rows), "columns": list(columns),
            "null_cells_index_base": 0, "null_cells_data_rows_exclude_header": True,
            "null_cells": [[ri, ci] for ri, row in enumerate(rows) for ci, value in enumerate(row) if value is None]}


def fetch_rows(cursor: object, helper: object) -> list[tuple]:
    if cursor.description is None or tuple(column[0] for column in cursor.description) != helper.COLUMNS:
        raise ValidationError("result_shape")
    rows = []
    while True:
        batch = cursor.fetchmany(min(FETCH_BATCH, MAX_DETAIL_ROWS + 1 - len(rows)))
        if not batch:
            return helper.validate_rows(rows)
        rows.extend(tuple(row) for row in batch)
        if len(rows) > MAX_DETAIL_ROWS:
            raise ValidationError("detail_row_cap")


WINDOW_GUIDANCE = (
    "Use two YYYY-MM-DDTHH:MM:SS endpoints without timezone offsets, "
    "in the SQL datetime range and up to 24 hours apart."
)


ERROR_GUIDANCE = {
    "authentication": "The recorded capture failed authentication.",
    "previous_evidence": "The prior capture evidence could not be verified.",
    "source_changed": "The reviewed report or adapter source changed.",
    "result_shape": "The result columns or types could not be verified.",
    "unsupported_precision": "The comparison did not support the recorded timestamp precision.",
    "hard_timeout": "The recorded capture exceeded its deadline.",
    "supervision_failure": "The capture worker did not complete normally.",
    "parent_interrupted": "The recorded comparison was interrupted.",
    "worker_failure": "The capture worker did not return a complete manifest.",
    "connection_identity": "The recorded server or database identity differed from the approved identity.",
    "connection_cleanup": "The capture recorded a connection cleanup failure.",
    "detail_row_cap": "The recorded capture exceeded the 10,000-row limit.",
    "tls_validation": "The recorded capture failed certificate validation.",
    "connectivity": "The recorded capture failed to connect or timed out.",
    "driver": "The recorded capture encountered a database driver error.",
    "database_error": "The recorded database could not complete the query.",
    "invalid_window": WINDOW_GUIDANCE,
}


SAFE_SQLSTATES = frozenset((
    "28000", "08001", "08004", "08006", "08S01", "HYT00", "HYT01", "IM002",
    "IM003", "42000", "42S02", "42S22", "HY000", "HYC00",
))


EVIDENCE_STAGES = frozenset((
    "manifest_read", "manifest_schema", "source_hashes", "parameters", "identity",
    "fixture", "raw_path", "raw_read", "raw_hash", "csv", "nulls", "typed_rows", "fixture_digest",
))


def error_summary(error: object) -> dict:
    if not isinstance(error, dict):
        error = {}
    category = error.get("category")
    state = error.get("sqlstate")
    category = category if isinstance(category, str) else None
    state = state if isinstance(state, str) else None
    if category == "invalid_window":
        return {"error_category": "invalid_window", "error_sqlstate": "N/A", "guidance": WINDOW_GUIDANCE}
    result = {
        "error_category": category if category in ERROR_GUIDANCE else "capture_failed",
        "error_sqlstate": state if state in SAFE_SQLSTATES else "N/A",
        "guidance": ERROR_GUIDANCE.get(category, "Comparison failed. Review the sanitized local manifest."),
    }
    stage = error.get("evidence_stage")
    failure = error.get("evidence_failure")
    if isinstance(stage, str) and stage in EVIDENCE_STAGES:
        result["evidence_stage"] = stage
    if failure in ("access_denied", "missing", "invalid"):
        result["evidence_failure"] = failure
    return result


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def prepare(helper: object, *, start: str, end: str) -> dict:
    helper.validate_window(start, end)
    hashes, *_ = helper.prepare_baseline(start=start, end=end)
    _, _, adapter_hashes = helper.prepare_adapter(start=start, end=end)
    if hashes != adapter_hashes:
        raise ValidationError("source_changed")
    return hashes


def base_manifest(helper: object, run_dir: Path, hashes: dict, transport: dict, *, start: str, end: str) -> dict:
    helper.validate_window(start, end)
    return {
        "schema_version": "rdl_dataset_comparison.v1", "report": helper.REPORT_NAME,
        "report_id": helper.REPORT_ID, "status": "capturing_not_validated",
        "parity_status": "not_established", "parameters": {"StartDate": start, "EndDate": end},
        "source_hashes": hashes, "requested_transport": transport,
        "started_at_utc": now(), "manifest_path": "manifest.json",
        "columns": list(helper.COLUMNS), "raw_artifacts": {}, "result_metadata": {},
        "actual_connections": {}, "row_cap": MAX_DETAIL_ROWS,
        "window_limit_hours": 24, "adapter_capture_mode": "fresh_bounded_capture",
        "limitations": [
            "This replay uses fictional sources, metadata, and rows.",
            "Comparison covers the saved dataset values and counts. Report parity remains pending.",
        ],
    }

def capture_one(helper: object, connect: Callable, settings: str, kind: str,
                sql: str, parameters: tuple, statement: str, definitions: str,
                run_dir: Path, manifest: dict) -> list[tuple]:
    connection = connect(settings, readonly=True, autocommit=True, timeout=CONNECTION_TIMEOUT_SECONDS)
    primary_error = None
    started = time.monotonic()
    try:
        connection.timeout = QUERY_TIMEOUT_SECONDS
        manifest["actual_connections"][kind] = _read_identity(connection)
        cursor = connection.cursor()
        cursor.execute(helper.METADATA_SQL, statement, definitions)
        manifest["result_metadata"][kind] = helper.validate_metadata(
            [tuple(row) for row in cursor.fetchmany(len(helper.COLUMNS) + 1)])
        _atomic_json(run_dir / "manifest.json", manifest)
        cursor = connection.cursor()
        cursor.execute(sql, *parameters)
        rows = fetch_rows(cursor, helper)
        manifest["raw_artifacts"][kind] = _archive_rows(run_dir / f"{kind}.csv", helper.COLUMNS, rows)
        manifest["raw_artifacts"][kind]["capture_elapsed_seconds"] = round(time.monotonic() - started, 3)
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
                raise ValidationError("connection_cleanup") from None


def capture(helper: object, connect: Callable, settings: str, run_dir: Path,
            manifest: dict, *, start: str, end: str) -> dict:
    started = time.monotonic()
    helper.validate_window(start, end)
    if manifest.get("parameters") != {"StartDate": start, "EndDate": end}:
        raise ValidationError("invalid_window")
    if manifest.get("report_id") != helper.REPORT_ID or manifest.get("columns") != list(helper.COLUMNS):
        raise ValidationError("result_shape")
    hashes, statement, definitions, execute_sql, baseline_parameters = helper.prepare_baseline(start=start, end=end)
    adapter_sql, adapter_parameters, adapter_hashes = helper.prepare_adapter(start=start, end=end)
    if hashes != manifest["source_hashes"] or hashes != adapter_hashes:
        raise ValidationError("source_changed")
    manifest.update(baseline_statement_sha256=_sha256(statement.encode("utf-8")), parameter_definitions=definitions)
    _atomic_json(run_dir / "manifest.json", manifest)
    adapter = capture_one(helper, connect, settings, "adapter", adapter_sql, adapter_parameters,
                          statement, definitions, run_dir, manifest)
    baseline = capture_one(helper, connect, settings, "baseline", execute_sql, baseline_parameters,
                           statement, definitions, run_dir, manifest)
    # Both complete raw archives and NULL maps exist before any comparison.
    result = helper.compare_rows(adapter, baseline)
    indices = helper.ORDER_INDICES
    result["ordered_group_keys_match"] = (None if indices is None else
        [tuple(row[index] for index in indices) for row in adapter] ==
        [tuple(row[index] for index in indices) for row in baseline])
    result["order_check_applicable"] = indices is not None
    result["sql_metadata_match"] = manifest["result_metadata"]["adapter"] == manifest["result_metadata"]["baseline"]
    manifest.update(comparison=result, status="compared_not_validated", finished_at_utc=now(),
                    elapsed_seconds=round(time.monotonic() - started, 3))
    _atomic_json(run_dir / "manifest.json", manifest)
    return manifest

def summary(helper: object, run_dir: Path, manifest: dict, *, start: str, end: str) -> dict:
    helper.validate_window(start, end)
    result = {"report": helper.REPORT_NAME, "manifest_path": "manifest.json",
              "parameters": {"StartDate": start, "EndDate": end}, "parity_status": "not_established"}
    if manifest.get("status") != "compared_not_validated":
        return {**result, "status": "failed", **error_summary(manifest.get("error", {}))}
    if manifest.get("parameters") != result["parameters"]:
        return {**result, "status": "failed", **error_summary({"category": "invalid_window"})}
    values = manifest.get("comparison")
    if not isinstance(values, dict):
        values = {}
    for field in ("columns_compared", "expected_rows", "actual_rows", "matched_rows", "expected_only_rows", "actual_only_rows"):
        value = values.get(field)
        result[field] = value if type(value) is int and value >= 0 else None
    for field in ("all_values_match", "ordered_group_keys_match", "order_check_applicable", "sql_metadata_match"):
        value = values.get(field)
        result[field] = value if type(value) is bool else None
    elapsed = manifest.get("elapsed_seconds")
    result["elapsed_seconds"] = elapsed if type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed >= 0 else None
    count = result["expected_rows"]
    ordered = helper.ORDER_INDICES is not None
    order_pass = (result["ordered_group_keys_match"] is True and result["order_check_applicable"] is True if ordered else
                  values.get("ordered_group_keys_match", "missing") is None and result["order_check_applicable"] is False)
    passed = (values.get("status") == "match" and result["columns_compared"] == len(helper.COLUMNS) and type(count) is int and count <= MAX_DETAIL_ROWS
              and count == result["actual_rows"] == result["matched_rows"]
              and result["expected_only_rows"] == result["actual_only_rows"] == 0
              and result["all_values_match"] is True and result["sql_metadata_match"] is True and order_pass)
    if passed and count == 0:
        result.update(status="empty_not_validated", guidance="Both captures were empty. A nonempty case is needed for data validation.")
    elif passed:
        result.update(status="matched", guidance=f"All {len(helper.COLUMNS)} fields and row multiplicities matched for this case. Full report parity remains pending.")
    else:
        result.update(status="mismatch", guidance="A required value, metadata, count or ordering comparison did not pass. Review the saved evidence.")
    return result
