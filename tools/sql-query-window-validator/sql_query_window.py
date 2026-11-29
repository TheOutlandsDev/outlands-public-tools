"""Validate a proposed SQL datetime query window offline."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import json
import re


class ValidationError(Exception):
    """An allowlisted validation category; never contains source row data."""

    def __init__(self, category: str):
        self.category = category
        super().__init__(category)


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--start", required=True, help="Start in YYYY-MM-DDTHH:MM:SS format")
    parser.add_argument("--end", required=True, help="End in YYYY-MM-DDTHH:MM:SS format")
    args = parser.parse_args()
    try:
        start, end = validate_window(args.start, args.end)
    except ValidationError as exc:
        parser.exit(2, f"{exc.category}\n")

    print(json.dumps({
        "start": start.isoformat(timespec="seconds"),
        "end": end.isoformat(timespec="seconds"),
        "duration_seconds": int((end - start).total_seconds()),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
