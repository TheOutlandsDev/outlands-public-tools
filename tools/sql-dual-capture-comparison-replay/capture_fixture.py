"""Independently pinned fictional sources and two in-memory driver connections."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
import re
from typing import Sequence
import xml.etree.ElementTree as ET

import capture_core as core
from capture_core import ValidationError, _sha256

REPORT_NAME = "Fictional Capture Comparison"
REPORT_ID = "demo-capture"
COLUMNS = (
    "OwnerRole", "PlanName", "Contact", "ModifiedOn", "ActivityName",
    "Description", "Resource", "Reference", "ScheduleType",
)
ORDER_INDICES = None
START = "2025-02-01T00:00:00"
END = "2025-02-02T00:00:00"
MAX_ROWS = core.MAX_DETAIL_ROWS
PARAMETER_DEFINITIONS = "@StartDate datetime, @EndDate datetime"
EXECUTE_SQL = "EXEC sys.sp_executesql ?, ?, ?, ?"
_ADAPTER_PREFIX = "DECLARE @StartDate datetime = ?;\nDECLARE @EndDate datetime = ?;\n\n"
SOURCE_RDL = Path(__file__).parent / "examples" / "report.rdl"
SOURCE_SQL = Path(__file__).parent / "examples" / "query.sql"
RDL_SHA256 = "8D11B0B3A427F905C816C193EB13699FE0B0C27E3245B1DA714A6B89B69E3328"
SQL_SHA256 = "ADB40702998FEB845A9B27722D17BF4E75BCF8CFF28FC3E216658325F598C670"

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


def _reviewed_sources() -> tuple[dict[str, str], str]:
    """Require pinned bytes and exact XML text without newline normalization."""
    try:
        rdl_bytes, sql_bytes = SOURCE_RDL.read_bytes(), SOURCE_SQL.read_bytes()
        if _sha256(rdl_bytes) != RDL_SHA256 or _sha256(sql_bytes) != SQL_SHA256:
            raise ValueError()
        root = ET.fromstring(rdl_bytes)
        datasets = [item for item in root.findall("./{*}DataSets/{*}DataSet") if item.get("Name") == "DataSet1"]
        if len(datasets) != 1:
            raise ValueError()
        commands = datasets[0].findall("./{*}Query/{*}CommandText")
        if len(commands) != 1 or len(commands[0]) or not commands[0].text:
            raise ValueError()
        statement = commands[0].text
        if statement.encode("utf-8") != sql_bytes or statement.count("@StartDate") != 1 or statement.count("@EndDate") != 1:
            raise ValueError()
        return {"source_rdl_sha256": RDL_SHA256, "source_sql_sha256": SQL_SHA256,
                "bound_sql_sha256": _sha256((_ADAPTER_PREFIX + statement).encode("utf-8"))}, statement
    except Exception:
        raise ValidationError("source_changed") from None


def prepare_adapter(*, start: str = START, end: str = END) -> tuple[str, tuple[datetime, datetime], dict[str, str]]:
    """Validate one bounded case, then verify the adapter's exact text/binding."""
    expected = validate_window(start, end)
    hashes, statement = _reviewed_sources()
    try:
        sql, parameters = build_query(start_datetime=expected[0], end_datetime=expected[1])
        if sql != _ADAPTER_PREFIX + statement or parameters != expected:
            raise ValueError()
        return sql, parameters, hashes
    except Exception:
        raise ValidationError("source_changed") from None


def prepare_baseline(*, start: str = START, end: str = END) -> tuple[dict[str, str], str, str, str, tuple[object, ...]]:
    """Read and bind the original RDL independently of the adapter binder."""
    dates = validate_window(start, end)
    hashes, statement = _reviewed_sources()
    return hashes, statement, PARAMETER_DEFINITIONS, EXECUTE_SQL, (statement, PARAMETER_DEFINITIONS, *dates)


def validate_metadata(rows: Sequence[Sequence[object]]) -> list[dict[str, object]]:
    """Check ordered SQL fields, representable timestamps, and reviewed integers."""
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or len(rows) != len(COLUMNS):
        raise ValidationError("result_shape")
    validated = []
    for index, raw in enumerate(rows):
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) != len(METADATA_COLUMNS):
            raise ValidationError("result_shape")
        item = dict(zip(METADATA_COLUMNS, raw))
        if item["error_number"] is not None or item["error_type_desc"] is not None:
            raise ValidationError("result_shape")
        if type(item["column_ordinal"]) is not int or item["column_ordinal"] != index + 1 or item["name"] != COLUMNS[index]:
            raise ValidationError("result_shape")
        if any(type(item[field]) is not int for field in ("max_length", "precision", "scale")):
            raise ValidationError("result_shape")
        if (item["max_length"] <= 0 and item["max_length"] != -1) or item["precision"] < 0 or item["scale"] < 0:
            raise ValidationError("result_shape")
        if type(item["is_nullable"]) not in (bool, int) or item["is_nullable"] not in (False, True, 0, 1):
            raise ValidationError("result_shape")
        sql_type = item["system_type_name"]
        if not isinstance(sql_type, str):
            raise ValidationError("result_shape")
        if index == 3:
            match = re.fullmatch(r"datetime2\(([0-7])\)", sql_type)
            if match and int(match.group(1)) == 7:
                raise ValidationError("unsupported_precision")
            expected_scale = int(match.group(1)) if match else {"datetime": 3, "smalldatetime": 0}.get(sql_type)
            if expected_scale is None or item["scale"] != expected_scale or item["collation_name"] is not None:
                raise ValidationError("result_shape")
        elif index == 8:
            expected = {"int": (4, 10, 0), "smallint": (2, 5, 0), "tinyint": (1, 3, 0)}.get(sql_type)
            if expected != (item["max_length"], item["precision"], item["scale"]) or item["collation_name"] is not None:
                raise ValidationError("result_shape")
        elif (not re.fullmatch(r"(?:n?varchar|n?char)\((?:max|[1-9][0-9]*)\)", sql_type)
              or item["precision"] != 0 or item["scale"] != 0 or not isinstance(item["collation_name"], str)):
            raise ValidationError("result_shape")
        validated.append(item)
    return validated


def validate_rows(rows: Sequence[Sequence[object]]) -> list[tuple[object, ...]]:
    """Preserve NULLs and strings; ModifiedOn is naive and ScheduleType is int32."""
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
            if index == 3:
                if type(value) is not datetime or value.tzinfo is not None:
                    raise ValidationError("result_shape")
            elif index == 8:
                if type(value) is not int or not -(2 ** 31) <= value < 2 ** 31:
                    raise ValidationError("result_shape")
            elif type(value) is not str:
                raise ValidationError("result_shape")
        validated.append(row)
    return validated


def compare_rows(expected: Sequence[Sequence[object]], actual: Sequence[Sequence[object]]) -> dict[str, object]:
    """Compare all typed values and duplicate multiplicities without raw output."""
    left, right = Counter(validate_rows(expected)), Counter(validate_rows(actual))
    left_only, right_only = left - right, right - left
    matched = not left_only and not right_only
    return {"status": "match" if matched else "mismatch", "all_values_match": matched, "columns_compared": len(COLUMNS),
            "expected_rows": sum(left.values()), "actual_rows": sum(right.values()), "matched_rows": sum((left & right).values()),
            "expected_only_rows": sum(left_only.values()), "actual_only_rows": sum(right_only.values()),
            "expected_only_distinct_rows": len(left_only), "actual_only_distinct_rows": len(right_only),
            "comparison_basis": "Exact typed nine-field multiset with NULLs and duplicates. Grouping and display counts require separate checks."}


def row(*, email="synthetic@example.invalid", schedule=0, activity="Synthetic activity"):
    return (
        "Synthetic owner", "Synthetic plan", email, datetime(2025, 2, 1, 12, 34, 56, 123000),
        activity, "Synthetic description", "Synthetic resource", None, schedule,
    )


def metadata():
    values = []
    for ordinal, name in enumerate(COLUMNS, 1):
        sql_type, length, precision, scale, collation = "nvarchar(255)", 510, 0, 0, "Synthetic_CI_AS"
        if name == "ModifiedOn":
            sql_type, length, precision, scale, collation = "datetime", 8, 23, 3, None
        elif name == "ScheduleType":
            sql_type, length, precision, scale, collation = "int", 4, 10, 0, None
        values.append((ordinal, name, sql_type, length, precision, scale, True, collation, None, None))
    return values


class Cursor:
    def __init__(self, label, events, *, rows=(), columns=None, identity=None):
        self.label, self.events, self.rows = label, events, list(rows)
        self.description = [(name,) for name in columns] if columns is not None else None
        self.identity = identity
        self.calls, self.fetch_sizes = [], []

    def execute(self, *args):
        self.events.append(self.label)
        self.calls.append(args)
        return self

    def fetchone(self):
        return self.identity

    def fetchmany(self, size):
        self.fetch_sizes.append(size)
        result, self.rows = self.rows[:size], self.rows[size:]
        return result


class Connection:
    def __init__(self, label, events, *, rows=(), identity=None, metadata_rows=None, close_error=None):
        self.label, self.events, self.closed, self.index = label, events, False, 0
        self.timeout = None
        self.close_error = close_error
        if identity is None:
            identity = (core.EXPECTED_SERVER_INSTANCE, core.EXPECTED_DATABASE, "SQL", "192.0.2.10", 3433)
        if metadata_rows is None:
            metadata_rows = metadata()
        self.cursors = [
            Cursor(label + ".identity", events, identity=identity),
            Cursor(label + ".metadata", events, rows=metadata_rows),
            Cursor(label + ".detail", events, rows=rows, columns=COLUMNS),
        ]

    def cursor(self):
        result = self.cursors[self.index]
        self.index += 1
        return result

    def close(self):
        self.events.append(self.label + ".close")
        self.closed = True
        if self.close_error is not None:
            raise self.close_error
