"""Replay a ClickHouse planning-case lookup using local response rows."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import date
import json
from pathlib import Path
from stat import S_ISREG

from pydantic import BaseModel, ConfigDict, Field


MAX_INPUT_BYTES = 262_144


class FlexOrder(BaseModel):
    """One bounded synthetic order supplied to the pure planning engine."""

    order_id: str = Field(min_length=1, max_length=80)
    sequence: int = Field(gt=0)
    modality: str = Field(min_length=1, max_length=40)
    part_number: str = Field(min_length=1, max_length=40)
    due_date: date
    quantity: int = Field(gt=0)

    model_config = ConfigDict(frozen=True)


class FlexWipLot(BaseModel):
    """Available WIP after any separately controlled import normalization."""

    lot_id: str = Field(min_length=1, max_length=80)
    modality: str = Field(min_length=1, max_length=40)
    part_number: str = Field(min_length=1, max_length=40)
    operation: str = Field(min_length=1, max_length=256)
    kanban: int = Field(ge=1, le=7)
    quantity: int = Field(gt=0)
    quantity_basis: str = Field(
        pattern=r"^available_after_legacy_import_normalization$"
    )

    model_config = ConfigDict(frozen=True)


class StoredFlexPlanningCase(BaseModel):
    """One bounded synthetic case and its normalized ClickHouse inputs."""

    case_id: str = Field(min_length=1, max_length=100)
    fixture_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    configuration_id: str = Field(min_length=1, max_length=100)
    configuration_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    planning_date: date
    modality: str = Field(min_length=1, max_length=40)
    part_number: str = Field(min_length=1, max_length=40)
    flow_name: str = Field(min_length=1, max_length=256)
    route_version: int = Field(gt=0)
    expected_lot_start_quantity: int = Field(gt=0)
    demand_input: int = Field(gt=0)
    expected_covered: int = Field(ge=0)
    expected_uncovered: int = Field(ge=0)
    expected_recommended_start: int = Field(ge=0)
    record_status: str = Field(pattern=r"^Synthetic Approved Fixture$")
    orders: tuple[FlexOrder, ...] = Field(min_length=1, max_length=20)
    wip: tuple[FlexWipLot, ...] = Field(min_length=1, max_length=50)

    model_config = ConfigDict(frozen=True)


class DatabaseUnavailable(RuntimeError):
    """A recorded query could not produce a valid result."""


class DuplicateCase(DatabaseUnavailable):
    """The first recorded response contained two case rows."""


class CaseQueryReplay:
    def __init__(self, client_factory: Callable, *, preflight: Callable[[], bool] | None = None):
        self._new_client = client_factory
        self._preflight = preflight

    def get_flex_planning_case(
        self,
        case_id: str,
    ) -> StoredFlexPlanningCase | None:
        """Read one fixed synthetic planning case with bounded child records."""

        client = None
        try:
            if self._preflight is not None:
                self._preflight()
            client = self._new_client()
            case_result = client.query(
                """
                SELECT
                    case_id,
                    toString(fixture_sha256) AS fixture_sha256,
                    configuration_id,
                    toString(configuration_sha256) AS configuration_sha256,
                    toString(planning_date) AS planning_date,
                    modality,
                    part_number,
                    flow_name,
                    route_version,
                    expected_lot_start_quantity,
                    demand_input,
                    expected_covered,
                    expected_uncovered,
                    expected_recommended_start,
                    record_status
                FROM demo_planning_cases
                WHERE case_id = {case_id:String}
                ORDER BY case_id
                LIMIT 2
                """,
                parameters={"case_id": case_id},
            )
            cases = list(case_result.named_results())
            if not cases:
                return None
            if len(cases) != 1:
                raise DuplicateCase("Flex planning case is not unique")

            order_result = client.query(
                """
                SELECT
                    order_id,
                    order_sequence AS sequence,
                    modality,
                    part_number,
                    toString(due_date) AS due_date,
                    quantity
                FROM demo_planning_orders
                WHERE case_id = {case_id:String}
                ORDER BY due_date, order_sequence, order_id
                LIMIT 20
                """,
                parameters={"case_id": case_id},
            )
            wip_result = client.query(
                """
                SELECT
                    lot_id,
                    modality,
                    part_number,
                    operation,
                    kanban,
                    quantity,
                    quantity_basis
                FROM demo_planning_wip
                WHERE case_id = {case_id:String}
                ORDER BY kanban DESC, quantity, lot_id
                LIMIT 50
                """,
                parameters={"case_id": case_id},
            )
            return StoredFlexPlanningCase.model_validate(
                {
                    **cases[0],
                    "orders": [
                        FlexOrder.model_validate(row)
                        for row in order_result.named_results()
                    ],
                    "wip": [
                        FlexWipLot.model_validate(row)
                        for row in wip_result.named_results()
                    ],
                }
            )
        except DatabaseUnavailable:
            raise
        except Exception as exc:
            raise DatabaseUnavailable("ClickHouse Flex planning query failed") from exc
        finally:
            if client is not None:
                client.close()


class RecordedRows:
    def __init__(self, rows: list[dict]):
        self._rows = rows

    def named_results(self):
        return iter(self._rows)


class RecordedClient:
    """Return fixture rows for the replay's fixed query destinations."""

    def __init__(self, case_id: str, rows_by_table: dict[str, list[dict]]):
        self._case_id = case_id
        self._rows_by_table = rows_by_table
        self.calls: list[dict] = []
        self.closed = False

    def query(self, query: str, parameters: dict[str, str] | None = None) -> RecordedRows:
        tokens = query.split()
        table = tokens[tokens.index("FROM") + 1]
        if self.closed or table not in self._rows_by_table or parameters != {"case_id": self._case_id}:
            raise DatabaseUnavailable("Unexpected replay query")
        self.calls.append({"sql": " ".join(tokens), "parameters": parameters})
        return RecordedRows(self._rows_by_table[table])

    def close(self) -> None:
        self.closed = True


def replay(fixture: object) -> tuple[dict, int]:
    if not isinstance(fixture, dict) or fixture.keys() != {"case_id", "cases", "orders", "wip"}:
        raise ValueError("Invalid fixture fields")
    case_id = fixture["case_id"]
    if not isinstance(case_id, str) or not 1 <= len(case_id) <= 100:
        raise ValueError("Invalid case ID")

    rows_by_table = {}
    for key, limit in (("cases", 2), ("orders", 20), ("wip", 50)):
        rows = fixture[key]
        if not isinstance(rows, list) or len(rows) > limit or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Invalid fixture rows")
        rows_by_table["demo_planning_" + key] = rows

    if any(row.get("case_id") != case_id for row in fixture["cases"]):
        raise ValueError("A recorded case does not match the requested ID")

    client = RecordedClient(case_id, rows_by_table)
    reader = CaseQueryReplay(lambda: client)
    result = None
    exit_code = 0
    try:
        result = reader.get_flex_planning_case(case_id)
        status = "missing_case" if result is None else "ok"
    except DuplicateCase:
        status = "duplicate_case"
        exit_code = 1
    except DatabaseUnavailable:
        status = "invalid_result"
        exit_code = 1

    return {
        "status": status,
        "queries": client.calls,
        "client_closed": client.closed,
        "case": result.model_dump(mode="json") if result is not None else None,
    }, exit_code


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return value


def _read_fixture(path: Path) -> object:
    if path.is_symlink() or not S_ISREG(path.stat().st_mode):
        raise ValueError("Expected a regular fixture file")
    with path.open("rb") as source:
        raw = source.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("Fixture exceeds the byte limit")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="Saved planning-case response rows")
    args = parser.parse_args()
    try:
        report, exit_code = replay(_read_fixture(args.fixture))
    except (OSError, ValueError, RecursionError):
        parser.exit(2, "invalid_fixture\n")
    print(json.dumps(report, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
