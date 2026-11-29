"""Replay the ClickHouse latest-ingestion lookup from a saved response."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import datetime
import json
from pathlib import Path
import re
from stat import S_ISREG


MAX_INPUT_BYTES = 65_536
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-5][0-9])?"
)
RESULT_FIELD = "latest_ingestion_at"


class DatabaseUnavailable(RuntimeError):
    """The supplied client could not return an ingestion status."""


class IngestionTimestampReplay:
    def __init__(self, client_factory: Callable, *, preflight: Callable[[], bool] | None = None):
        self._new_client = client_factory
        self._preflight = preflight

    def latest_ingestion_timestamp(self) -> datetime | None:
        """Return the newest controlled core-dataset load timestamp."""

        client = None
        try:
            if self._preflight is not None:
                self._preflight()
            client = self._new_client()
            result = client.query(
                """
                SELECT max(loaded_at) AS latest_ingestion_at
                FROM
                (
                    SELECT loaded_at FROM demo_route_reference
                    UNION ALL
                    SELECT loaded_at FROM demo_planning_cases
                    UNION ALL
                    SELECT loaded_at FROM demo_planning_orders
                    UNION ALL
                    SELECT loaded_at FROM demo_planning_wip
                )
                """
            )
            records = list(result.named_results())
            if not records:
                return None
            value = records[0].get("latest_ingestion_at")
            return value if isinstance(value, datetime) else None
        except Exception as exc:
            raise DatabaseUnavailable("ClickHouse ingestion status query failed") from exc
        finally:
            if client is not None:
                client.close()


class RecordedClient:
    """Serve one fixture result and retain the actual statement for inspection."""

    def __init__(self, rows: list[dict], *, query_error: bool = False):
        self.rows = rows
        self.query_error = query_error
        self.trace: dict | None = None
        self.closed = False

    def query(self, sql: str, parameters: dict[str, str] | None = None) -> RecordedClient:
        if self.trace is not None or self.closed:
            raise RuntimeError("Unexpected replay query")
        self.trace = {"sql": " ".join(sql.split()), "parameters": parameters}
        if self.query_error:
            raise OSError("Recorded query failure")
        return self

    def named_results(self):
        return iter(self.rows)

    def close(self) -> None:
        self.closed = True


def _decode_timestamp(value: object) -> object:
    if isinstance(value, str) and TIMESTAMP.fullmatch(value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return value


def _recorded_client(fixture: object) -> RecordedClient:
    if not isinstance(fixture, dict):
        raise ValueError("Expected a fixture object")
    if fixture.keys() == {"query_error"} and fixture["query_error"] is True:
        return RecordedClient([], query_error=True)
    if fixture.keys() != {"rows"}:
        raise ValueError("Expected saved rows or a query error")
    rows = fixture["rows"]
    if not isinstance(rows, list) or len(rows) > 1:
        raise ValueError("Expected at most one aggregate row")
    if not rows:
        return RecordedClient([])
    row = rows[0]
    if not isinstance(row, dict) or row.keys() - {RESULT_FIELD}:
        raise ValueError("Expected a timestamp row")
    return RecordedClient([{RESULT_FIELD: _decode_timestamp(row[RESULT_FIELD])}] if row else [{}])


def replay(fixture: object) -> tuple[dict, int]:
    client = _recorded_client(fixture)
    reader = IngestionTimestampReplay(lambda: client)
    try:
        timestamp = reader.latest_ingestion_timestamp()
        status, exit_code = "ok", 0
    except DatabaseUnavailable:
        timestamp = None
        status, exit_code = "query_failed", 1
    return {
        "status": status,
        RESULT_FIELD: timestamp.isoformat() if timestamp is not None else None,
        "query": client.trace,
        "client_closed": client.closed,
    }, exit_code


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return value


def _reject_constant(_value: str) -> None:
    raise ValueError("Non-finite JSON constant")


def _read_fixture(path: Path) -> object:
    if path.is_symlink() or not S_ISREG(path.stat().st_mode):
        raise ValueError("Expected a regular fixture file")
    with path.open("rb") as source:
        raw = source.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("Fixture exceeds the byte limit")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_reject_constant)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="Saved ingestion timestamp response")
    args = parser.parse_args()
    try:
        report, exit_code = replay(_read_fixture(args.fixture))
    except (OSError, ValueError, RecursionError):
        parser.exit(2, "invalid_fixture\n")
    print(json.dumps(report, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
