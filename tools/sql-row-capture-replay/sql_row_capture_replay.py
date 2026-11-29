"""Replay saved SQL result rows through a bounded cursor read."""

import argparse
from collections.abc import Sequence
from datetime import datetime
from itertools import islice
import json
from pathlib import Path
import re
import sys

EXPECTED_COLUMNS = ("Material", "DataCollectionInstance", "CreatedOn", "CreatedBy", "Product", "Parameter", "SampleId", "Value")
MAX_OPTION_ROWS = 1_000
MAX_DETAIL_ROWS = 10_000
FETCH_BATCH = 1_000
MAX_FIXTURE_BYTES = 4 * 1024 * 1024
OPTION_COLUMNS = ("Product",)
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})?")


class ValidationError(Exception):
    """An allowlisted validation category; never contains source row data."""

    def __init__(self, category: str):
        self.category = category
        super().__init__(category)


def _fetch_rows(cursor: object, columns: tuple[str, ...], cap: int, *, detail: bool) -> list[tuple[object, ...]]:
    if cursor.description is None or tuple(str(item[0]) for item in cursor.description) != columns:
        raise ValidationError("result_shape")
    rows = []
    while True:
        batch = cursor.fetchmany(min(FETCH_BATCH, cap + 1 - len(rows)))
        if not batch:
            return rows
        for raw in batch:
            row = tuple(raw)
            if len(row) != len(columns):
                raise ValidationError("result_shape")
            for index, value in enumerate(row):
                if value is None:
                    continue
                if detail and index == 2:
                    if not isinstance(value, datetime) or value.tzinfo is not None:
                        raise ValidationError("result_shape")
                elif not isinstance(value, str):
                    raise ValidationError("result_shape")
            rows.append(row)
        if len(rows) > cap:
            raise ValidationError("detail_row_cap" if detail else "options_row_cap")


class ReplayCursor:
    def __init__(self, columns, rows, *, detail):
        self.description = None if columns is None else [(name,) for name in columns]
        self.rows = iter(rows)
        self.detail = detail
        self.fetch_sizes = []
        self.rows_fetched = 0

    def fetchmany(self, count):
        self.fetch_sizes.append(count)
        batch = list(islice(self.rows, count))
        self.rows_fetched += len(batch)
        return [self.decode_row(row) for row in batch]

    def decode_row(self, row):
        if not isinstance(row, list):
            return ()
        if self.detail and len(row) > 2:
            value = row[2]
            if isinstance(value, str) and TIMESTAMP.fullmatch(value):
                try:
                    row[2] = datetime.fromisoformat(value)
                except ValueError:
                    pass  # The row reader rejects the original string.
        return row


def load_fixture(path):
    with path.open("rb") as stream:
        payload = stream.read(MAX_FIXTURE_BYTES + 1)
    if len(payload) > MAX_FIXTURE_BYTES:
        raise ValueError("fixture size limit")
    fixture = json.loads(payload.decode("utf-8"))
    if not isinstance(fixture, dict) or set(fixture) != {"columns", "rows"}:
        raise ValueError("expected columns and rows")
    columns, rows = fixture["columns"], fixture["rows"]
    if columns is not None and (
        not isinstance(columns, list) or any(not isinstance(name, str) for name in columns)
    ):
        raise ValueError("invalid columns")
    if not isinstance(rows, list):
        raise ValueError("invalid rows")
    return columns, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--mode", choices=("options", "detail"), required=True)
    parser.add_argument("--cap", type=int, help="Override the maximum accepted rows for the selected mode")
    args = parser.parse_args()

    detail = args.mode == "detail"
    maximum = MAX_DETAIL_ROWS if detail else MAX_OPTION_ROWS
    cap = maximum if args.cap is None else args.cap
    if not 1 <= cap <= maximum:
        print("invalid_cap", file=sys.stderr)
        return 2
    try:
        columns, rows = load_fixture(args.fixture)
    except (OSError, ValueError, RecursionError):
        print("invalid_fixture", file=sys.stderr)
        return 2

    cursor = ReplayCursor(columns, rows, detail=detail)
    expected_columns = EXPECTED_COLUMNS if detail else OPTION_COLUMNS
    try:
        accepted = _fetch_rows(cursor, expected_columns, cap, detail=detail)
        result = {"status": "accepted", "row_count": len(accepted)}
        status = 0
    except ValidationError as error:
        result = {"status": "rejected", "category": error.category}
        status = 1
    result.update(rows_fetched=cursor.rows_fetched, fetch_sizes=cursor.fetch_sizes)
    print(json.dumps(result))
    return status


if __name__ == "__main__":
    sys.exit(main())
