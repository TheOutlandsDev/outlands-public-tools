"""Verify a saved SQL discovery verdict against an independently approved scope."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re

ROW_CAP = 100
MAX_DETAIL_ROWS = 10_000
EXPECTED_COLUMNS = 8
MAX_INPUT_BYTES = 1_048_576
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}")


def parse_timestamp(value: object) -> datetime:
    if type(value) is not str or TIMESTAMP.fullmatch(value) is None:
        raise ValueError("invalid timestamp")
    timestamp = datetime.fromisoformat(value)
    if timestamp.year < 1753 or timestamp.isoformat(timespec="seconds") != value:
        raise ValueError("invalid timestamp")
    return timestamp


def validate_window(start: object, end: object) -> tuple[datetime, datetime]:
    first, last = parse_timestamp(start), parse_timestamp(end)
    if not timedelta(0) < last - first <= timedelta(days=1):
        raise ValueError("invalid comparison window")
    return first, last


def elapsed_value(elapsed: object) -> int | float | None:
    if type(elapsed) is int and elapsed >= 0:
        return elapsed
    if type(elapsed) is float and elapsed >= 0 and math.isfinite(elapsed):
        return elapsed
    return None


@dataclass(frozen=True)
class DiscoveryContract:
    report: str
    report_id: str
    search_start: str
    search_end: str

    def __post_init__(self) -> None:
        for value in (self.report, self.report_id):
            if type(value) is not str or not value.strip():
                raise ValueError("invalid report identity")
        if parse_timestamp(self.search_end) <= parse_timestamp(self.search_start):
            raise ValueError("invalid discovery window")

    @property
    def search_window(self) -> dict[str, str]:
        return {"start_inclusive": self.search_start, "end_exclusive": self.search_end}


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


def _comparison_verdict(contract: DiscoveryContract, manifest: dict, *, start: str, end: str) -> dict:
    validate_window(start, end)
    result = {"report": contract.report, "manifest_path": "comparison/manifest.json",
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
    result["elapsed_seconds"] = elapsed_value(elapsed)
    count = result["expected_rows"]
    order_pass = result["ordered_group_keys_match"] is True and result["order_check_applicable"] is True
    passed = (values.get("status") == "match" and result["columns_compared"] == EXPECTED_COLUMNS and type(count) is int and count <= MAX_DETAIL_ROWS
              and count == result["actual_rows"] == result["matched_rows"]
              and result["expected_only_rows"] == result["actual_only_rows"] == 0
              and result["all_values_match"] is True and result["sql_metadata_match"] is True and order_pass)
    if passed and count == 0:
        result.update(status="empty_not_validated", guidance="Both captures were empty. A nonempty case is needed for data validation.")
    elif passed:
        result.update(status="matched", guidance=f"All {EXPECTED_COLUMNS} fields and row multiplicities matched for this case. Full report parity remains pending.")
    else:
        result.update(status="mismatch", guidance="A required value, metadata, count or ordering comparison did not pass. Review the saved evidence.")
    return result


def summary(contract: DiscoveryContract, manifest: dict) -> dict:
    result = {"report": contract.report, "manifest_path": "manifest.json", "parity_status": "not_established",
              "search_window": contract.search_window}
    failed = {**result, "status": "failed", "guidance": "The saved discovery result disagrees with the approved scope or selected comparison."}
    if manifest.get("report_id") != contract.report_id or manifest.get("search_window") != result["search_window"]:
        return failed
    if manifest.get("status") == "failed":
        return {**result, "status": "failed", **error_summary(manifest.get("error", {}))}
    count = manifest.get("sampled_timestamp_rows")
    if type(count) is not int or not 0 <= count <= ROW_CAP:
        return failed
    result["sampled_timestamp_rows"] = count
    elapsed = manifest.get("elapsed_seconds")
    result["elapsed_seconds"] = elapsed_value(elapsed)
    if manifest.get("status") == "no_candidate_in_window" and count == 0 and manifest.get("selected_case") is None:
        return {**result, "status": "no_candidate_in_window",
                "guidance": "No candidate was recorded in the approved search window. No full comparison or wider search was run."}
    selected = manifest.get("selected_case")
    if manifest.get("status") != "completed" or count == 0 or not isinstance(selected, dict):
        return failed
    try:
        start, end = selected["StartDate"], selected["EndDate"]
        lower, upper = validate_window(start, end)
        if (lower != lower.replace(hour=0, minute=0, second=0, microsecond=0) or upper - lower != timedelta(days=1)
                or not datetime.fromisoformat(contract.search_start) <= lower < upper <= datetime.fromisoformat(contract.search_end)):
            return failed
    except (KeyError, ValueError):
        return failed
    leaf = manifest.get("comparison_summary")
    if (not isinstance(leaf, dict) or leaf.get("report") != contract.report or leaf.get("parameters") != selected
            or leaf.get("status") not in ("matched", "mismatch", "empty_not_validated")):
        return failed
    rebuilt = _comparison_verdict(contract, {
        "status": "compared_not_validated", "parameters": selected,
        "comparison": {**leaf, "status": "match" if leaf.get("all_values_match") is True else "mismatch"},
        "elapsed_seconds": leaf.get("elapsed_seconds")}, start=start, end=end)
    if rebuilt["status"] != leaf["status"]:
        return failed
    return {**result, "selected_case": {"StartDate": start, "EndDate": end},
            "comparison": rebuilt, "status": rebuilt["status"], "guidance": rebuilt["guidance"]}


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("Invalid JSON number")


def read_object(path: Path) -> dict:
    if not path.is_file():
        raise ValueError("input must be a regular file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("input exceeds byte limit")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
    if not isinstance(value, dict):
        raise ValueError("input must be an object")
    return value


def read_contract(path: Path) -> DiscoveryContract:
    value = read_object(path)
    if set(value) != {"report", "report_id", "search_window"}:
        raise ValueError("invalid contract fields")
    window = value["search_window"]
    if not isinstance(window, dict) or set(window) != {"start_inclusive", "end_exclusive"}:
        raise ValueError("invalid contract window")
    return DiscoveryContract(value["report"], value["report_id"],
                             window["start_inclusive"], window["end_exclusive"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, required=True, help="Independently approved discovery scope")
    parser.add_argument("--manifest", type=Path, required=True, help="Saved discovery evidence")
    args = parser.parse_args()
    try:
        contract = read_contract(args.contract)
        result = summary(contract, read_object(args.manifest))
        output = json.dumps(result, allow_nan=False)
    except (OSError, ValueError, RecursionError):
        print(json.dumps({"status": "invalid_input"}))
        return 2
    print(output)
    return 0 if result["status"] == "matched" else 1


if __name__ == "__main__":
    raise SystemExit(main())
