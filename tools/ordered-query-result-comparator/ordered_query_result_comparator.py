"""Compare exact typed query rows and the sequence of their sort keys."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
import json
from pathlib import Path
import re
from stat import S_ISREG
import sys


COLUMNS = ("item", "service", "service_ended_at", "step_entered_at",
           "step", "note", "product", "recorded_by")
DATE_INDICES = (2, 3)
ORDER_INDICES = (3,)
MAX_ROWS = 10_000
MAX_INPUT_BYTES = 16 * 1024 * 1024
_DATETIME_TEXT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?")


class ValidationError(ValueError):
    def __init__(self, category: str):
        self.category = category
        super().__init__(category)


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


def compare_rows(expected: Sequence[Sequence[object]], actual: Sequence[Sequence[object]], *,
                 check_order: bool = False) -> dict:
    expected_rows, actual_rows = validate_rows(expected), validate_rows(actual)
    left, right = Counter(expected_rows), Counter(actual_rows)
    left_only, right_only = left - right, right - left
    matched = not left_only and not right_only
    report = {"status": "match" if matched else "mismatch", "all_values_match": matched, "columns_compared": len(COLUMNS),
            "expected_rows": sum(left.values()), "actual_rows": sum(right.values()), "matched_rows": sum((left & right).values()),
            "expected_only_rows": sum(left_only.values()), "actual_only_rows": sum(right_only.values()),
            "expected_only_distinct_rows": len(left_only), "actual_only_distinct_rows": len(right_only),
            "comparison_basis": "Exact eight-field values and duplicate counts."}
    if check_order:
        left_keys = [tuple(row[index] for index in ORDER_INDICES) for row in expected_rows]
        right_keys = [tuple(row[index] for index in ORDER_INDICES) for row in actual_rows]
        key_match = left_keys == right_keys
        report["order_check_applicable"] = True
        report["ordered_group_keys_match"] = key_match
        if matched and key_match:
            report["status"] = "matched" if expected_rows else "empty_not_validated"
        else:
            report["status"] = "mismatch"
    return report


def _reject_constant(_value):
    raise ValidationError("invalid_input")


def _unique_keys(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValidationError("invalid_input")
        values[key] = value
    return values


def _load_rows(path: Path):
    if path.is_symlink() or not S_ISREG(path.stat().st_mode):
        raise ValidationError("invalid_input")
    with path.open("rb") as stream:
        raw = stream.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValidationError("invalid_input")
    rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValidationError("result_shape")
    for row in rows:
        if not isinstance(row, list) or len(row) != len(COLUMNS):
            raise ValidationError("result_shape")
        for index in DATE_INDICES:
            value = row[index]
            if value is None:
                continue
            if not isinstance(value, str) or not _DATETIME_TEXT.fullmatch(value):
                raise ValidationError("result_shape")
            try:
                row[index] = datetime.fromisoformat(value)
            except ValueError:
                raise ValidationError("result_shape") from None
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected", type=Path, required=True)
    parser.add_argument("--actual", type=Path, required=True)
    args = parser.parse_args()

    try:
        result = compare_rows(_load_rows(args.expected), _load_rows(args.actual), check_order=True)
    except ValidationError as error:
        category = error.category
    except (OSError, ValueError, RecursionError):
        category = "invalid_input"
    else:
        print(json.dumps(result, indent=2))
        return 0 if result["status"] == "matched" else 1

    print(json.dumps({"status": "rejected", "category": category}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
