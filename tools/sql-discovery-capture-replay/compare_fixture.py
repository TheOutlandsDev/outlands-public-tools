"""Fictional reviewed report and typed comparison rules."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
import re
from typing import Sequence
import xml.etree.ElementTree as ET

from capture_core import ValidationError, _sha256

REPORT_NAME = "Fictional Activity Discovery"
REPORT_ID = "demo-discovery"
COLUMNS = ("ItemName", "ServiceName", "ServiceEndTime", "EnteredAt", "StepName", "Notes", "ProductName", "CreatedBy")
DATE_INDICES = (2, 3)
ORDER_INDICES = (3,)
START = "2025-02-28T00:00:00"
END = "2025-03-01T00:00:00"
MAX_ROWS = 10_000
PARAMETER_DEFINITIONS = "@StartDate datetime, @EndDate datetime"
EXECUTE_SQL = "EXEC sys.sp_executesql ?, ?, ?, ?"
_ADAPTER_PREFIX = "DECLARE @StartDate datetime = ?;\nDECLARE @EndDate datetime = ?;\n\n"
SOURCE_RDL = Path(__file__).parent / "examples" / "report.rdl"
SOURCE_SQL = Path(__file__).parent / "examples" / "query.sql"
RDL_SHA256 = "04572F50671AF4324BECAC9867DC3013732402C70A7C65A81119DB0008612022"
SQL_SHA256 = "93EDFB003B1A7406FDF2571148784245D10F8FD621C9FEA728C2768DC52F7F01"

METADATA_COLUMNS = ("column_ordinal", "name", "system_type_name", "max_length", "precision", "scale", "is_nullable", "collation_name", "error_number", "error_type_desc")
METADATA_SQL = (
    "SELECT column_ordinal, name, system_type_name, max_length, precision, scale, "
    "is_nullable, collation_name, error_number, error_type_desc "
    "FROM sys.dm_exec_describe_first_result_set(?, ?, 0) ORDER BY column_ordinal"
)


def build_query(*, start_datetime, end_datetime):
    return _ADAPTER_PREFIX + SOURCE_SQL.read_bytes().decode("utf-8"), (start_datetime, end_datetime)


def validate_window(start: str, end: str) -> tuple[datetime, datetime]:
    """Require canonical SQL datetime endpoints for one nonzero, at-most-day case."""
    try:
        parsed = []
        for value in (start, end):
            if type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}", value):
                raise ValueError()
            timestamp = datetime.fromisoformat(value)
            if timestamp.tzinfo is not None or timestamp.microsecond or timestamp.year < 1753 or timestamp.isoformat(timespec="seconds") != value:
                raise ValueError()
            parsed.append(timestamp)
        if not timedelta(0) < parsed[1] - parsed[0] <= timedelta(days=1):
            raise ValueError()
        return parsed[0], parsed[1]
    except (TypeError, ValueError, OverflowError):
        raise ValidationError("invalid_window") from None


def _reviewed_sources() -> tuple[dict, str]:
    try:
        rdl_bytes, sql_bytes = SOURCE_RDL.read_bytes(), SOURCE_SQL.read_bytes()
        if _sha256(rdl_bytes) != RDL_SHA256 or _sha256(sql_bytes) != SQL_SHA256:
            raise ValueError()
        root = ET.fromstring(rdl_bytes)
        datasets = root.findall("./{*}DataSets/{*}DataSet")
        if len(datasets) != 1 or datasets[0].get("Name") != "DataSet1":
            raise ValueError()
        command = datasets[0].findtext("./{*}Query/{*}CommandText")
        if command is None or command.encode("utf-8") != sql_bytes:
            raise ValueError()
        expected_parameters = [("@StartDate", "=Parameters!StartDate.Value"), ("@EndDate", "=Parameters!EndDate.Value")]
        if [(p.get("Name"), p.findtext("{*}Value")) for p in datasets[0].findall("./{*}Query/{*}QueryParameters/{*}QueryParameter")] != expected_parameters:
            raise ValueError()
        expected_fields = {name: ("System.DateTime" if index in DATE_INDICES else "System.String") for index, name in enumerate(COLUMNS)}
        fields = datasets[0].findall("./{*}Fields/{*}Field")
        if len(fields) != len(COLUMNS) or {f.get("Name"): f.findtext("{*}TypeName") for f in fields} != expected_fields:
            raise ValueError()
        if any(f.get("Name") != f.findtext("{*}DataField") for f in fields):
            raise ValueError()
        return {"source_rdl_sha256": RDL_SHA256, "source_sql_sha256": SQL_SHA256,
                "bound_sql_sha256": _sha256((_ADAPTER_PREFIX + command).encode("utf-8"))}, command
    except Exception:
        raise ValidationError("source_changed") from None


def prepare_adapter(*, start: str = START, end: str = END) -> tuple[str, tuple[datetime, datetime], dict]:
    dates = validate_window(start, end)
    hashes, statement = _reviewed_sources()
    try:
        sql, parameters = build_query(start_datetime=dates[0], end_datetime=dates[1])
        if sql != _ADAPTER_PREFIX + statement or parameters != dates:
            raise ValueError()
        return sql, parameters, hashes
    except Exception:
        raise ValidationError("source_changed") from None


def prepare_baseline(*, start: str = START, end: str = END) -> tuple[dict, str, str, str, tuple]:
    dates = validate_window(start, end)
    hashes, statement = _reviewed_sources()
    return hashes, statement, PARAMETER_DEFINITIONS, EXECUTE_SQL, (statement, PARAMETER_DEFINITIONS, *dates)


def validate_metadata(rows: Sequence[Sequence[object]]) -> list[dict]:
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or len(rows) != len(COLUMNS):
        raise ValidationError("result_shape")
    validated = []
    for index, raw in enumerate(rows):
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) != len(METADATA_COLUMNS):
            raise ValidationError("result_shape")
        item = dict(zip(METADATA_COLUMNS, raw))
        if (item["error_number"] is not None or item["error_type_desc"] is not None
                or type(item["column_ordinal"]) is not int or item["column_ordinal"] != index + 1
                or item["name"] != COLUMNS[index]
                or any(type(item[key]) is not int for key in ("max_length", "precision", "scale"))
                or type(item["is_nullable"]) not in (int, bool) or item["is_nullable"] not in (0, 1, False, True)):
            raise ValidationError("result_shape")
        kind = item["system_type_name"]
        if not isinstance(kind, str):
            raise ValidationError("result_shape")
        if index in DATE_INDICES:
            match = re.fullmatch(r"datetime2\(([0-7])\)", kind)
            if match:
                scale = int(match.group(1))
                if scale == 7:
                    raise ValidationError("unsupported_precision")
                expected = (6 if scale <= 2 else 7 if scale <= 4 else 8, 19 if scale == 0 else 20 + scale, scale)
            else:
                expected = {"datetime": (8, 23, 3), "smalldatetime": (4, 16, 0)}.get(kind)
            if expected != (item["max_length"], item["precision"], item["scale"]) or item["collation_name"] is not None:
                raise ValidationError("result_shape")
        else:
            match = re.fullmatch(r"(n?varchar|n?char)\((max|[1-9][0-9]*)\)", kind)
            if not match or (match.group(2) == "max" and match.group(1) not in ("varchar", "nvarchar")):
                raise ValidationError("result_shape")
            expected_length = -1 if match.group(2) == "max" else int(match.group(2)) * (2 if kind.startswith("n") else 1)
            if (item["max_length"] != expected_length or item["precision"] != 0 or item["scale"] != 0
                    or not isinstance(item["collation_name"], str) or not item["collation_name"]):
                raise ValidationError("result_shape")
        validated.append(item)
    return validated


def validate_rows(rows: Sequence[Sequence[object]]) -> list[tuple]:
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or len(rows) > MAX_ROWS:
        raise ValidationError("result_shape")
    validated = []
    for raw in rows:
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) != len(COLUMNS):
            raise ValidationError("result_shape")
        row = tuple(raw)
        for index, value in enumerate(row):
            if value is None:
                continue
            if index in DATE_INDICES:
                if type(value) is not datetime or value.tzinfo is not None:
                    raise ValidationError("result_shape")
            elif type(value) is not str:
                raise ValidationError("result_shape")
        validated.append(row)
    return validated


def compare_rows(expected: Sequence[Sequence[object]], actual: Sequence[Sequence[object]]) -> dict:
    left, right = Counter(validate_rows(expected)), Counter(validate_rows(actual))
    left_only, right_only = left - right, right - left
    matched = not left_only and not right_only
    return {"status": "match" if matched else "mismatch", "all_values_match": matched, "columns_compared": len(COLUMNS),
            "expected_rows": sum(left.values()), "actual_rows": sum(right.values()), "matched_rows": sum((left & right).values()),
            "expected_only_rows": sum(left_only.values()), "actual_only_rows": sum(right_only.values()),
            "expected_only_distinct_rows": len(left_only), "actual_only_distinct_rows": len(right_only),
            "comparison_basis": "Exact eight-field typed multiset. Timestamp ordering is checked separately from report rendering."}
