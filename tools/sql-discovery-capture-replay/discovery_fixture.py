"""Fictional one-column timestamp diagnostic and newest-day selection."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Sequence

import compare_fixture as report
from compare_fixture import METADATA_COLUMNS, ValidationError

START = "2025-02-01T00:00:00"
END = "2025-03-01T00:00:00"
ROW_CAP = 100
COLUMNS = ("CandidateEnteredAt",)
SOURCE_SQL = Path(__file__).parent / "examples" / "discover.sql"
SQL_SHA256 = "654476C4582B2D412FBE73E6596ED7460CB5F167300ECB96038DCE54B59FD75A"
PARAMETER_DEFINITIONS = "@StartDate datetime, @EndDate datetime"
_PREFIX = "DECLARE @StartDate datetime = ?;\nDECLARE @EndDate datetime = ?;\n\n"


def _sources() -> tuple[str, dict]:
    try:
        hashes, _ = report._reviewed_sources()
        raw = SOURCE_SQL.read_bytes()
        if report._sha256(raw) != SQL_SHA256:
            raise ValueError()
        statement = raw.decode("utf-8")
        return statement, {**hashes, "discovery_sql_sha256": SQL_SHA256,
                           "bound_discovery_sql_sha256": report._sha256((_PREFIX + statement).encode("utf-8"))}
    except Exception:
        raise ValidationError("source_changed") from None


def prepare_query() -> tuple[str, tuple[datetime, datetime], dict]:
    statement, hashes = _sources()
    return _PREFIX + statement, (datetime.fromisoformat(START), datetime.fromisoformat(END)), hashes


def prepare_metadata() -> tuple[str, str]:
    statement, _ = _sources()
    return statement, PARAMETER_DEFINITIONS


def validate_metadata(rows: Sequence[Sequence[object]]) -> list[dict]:
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or len(rows) != 1:
        raise ValidationError("result_shape")
    raw = rows[0]
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) != len(METADATA_COLUMNS):
        raise ValidationError("result_shape")
    item = dict(zip(METADATA_COLUMNS, raw))
    if item["system_type_name"] == "datetime2(7)":
        raise ValidationError("unsupported_precision")
    # The reviewed candidate field has SQL datetime metadata.
    # A different SQL type requires a new source/metadata review.
    if (any(type(item[key]) is not int for key in ("column_ordinal", "max_length", "precision", "scale"))
            or item["column_ordinal"] != 1 or item["name"] != COLUMNS[0]
            or item["system_type_name"] != "datetime" or item["max_length"] != 8
            or item["precision"] != 23 or item["scale"] != 3
            or item["error_number"] is not None or item["error_type_desc"] is not None
            or item["collation_name"] is not None
            or type(item["is_nullable"]) not in (int, bool) or item["is_nullable"] not in (0, 1)):
        raise ValidationError("result_shape")
    return [item]


def validate_rows(rows: Sequence[Sequence[object]]) -> list[tuple[datetime]]:
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or len(rows) > ROW_CAP:
        raise ValidationError("result_shape")
    lower, upper = datetime.fromisoformat(START), datetime.fromisoformat(END)
    previous = None
    result = []
    for raw in rows:
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) != 1:
            raise ValidationError("result_shape")
        value = raw[0]
        if (type(value) is not datetime or value.tzinfo is not None or not lower <= value < upper
                or (previous is not None and value > previous)):
            raise ValidationError("result_shape")
        result.append((value,))
        previous = value
    return result


def select_case(rows: Sequence[Sequence[object]]) -> tuple[str, str] | None:
    validated = validate_rows(rows)
    if not validated:
        return None
    start = validated[0][0].replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    return start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")
