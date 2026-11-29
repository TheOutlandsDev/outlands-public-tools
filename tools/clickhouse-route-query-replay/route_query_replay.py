"""Replay ClickHouse route lookups from local response rows."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import date
import json
from pathlib import Path
from stat import S_ISREG

from pydantic import BaseModel, ConfigDict, Field


MAX_INPUT_BYTES = 8 * 1024 * 1024
ROW_LIMITS = {"source": 1, "summaries": 20, "details": 500}


class RouteReferenceSource(BaseModel):
    """Provenance for the single accepted static route reference."""

    source_file: str = Field(min_length=1, max_length=256)
    source_sha256: str = Field(min_length=64, max_length=64)
    controlled_csv_sha256: str = Field(min_length=64, max_length=64)
    source_extracted_on: date
    total_occurrences: int = Field(gt=0, le=1000)

    model_config = ConfigDict(frozen=True)


class RouteSummary(BaseModel):
    """One flow/version summary calculated from ClickHouse occurrences."""

    requested_flow_name: str = Field(min_length=1, max_length=256)
    requested_version: str = Field(min_length=1, max_length=50)
    occurrence_count: int = Field(gt=0, le=500)
    first_step: str = Field(min_length=1, max_length=256)
    last_step: str = Field(min_length=1, max_length=256)

    model_config = ConfigDict(frozen=True)


class RouteOccurrence(BaseModel):
    """One ordered route occurrence; repeated step identifiers stay distinct."""

    requested_flow_name: str = Field(min_length=1, max_length=256)
    requested_version: str = Field(min_length=1, max_length=50)
    route_order_key: str = Field(pattern=r"^R:", max_length=4000)
    step_position: int = Field(gt=0, le=1000)
    step_name: str = Field(min_length=1, max_length=256)
    area_names: str = Field(min_length=1, max_length=2000)
    layer_name: str | None = Field(default=None, max_length=256)
    step_id: str = Field(pattern=r"^ID:", max_length=64)
    step_correlation_id: str = Field(pattern=r"^CID:", max_length=64)
    logical_flow_path: str = Field(min_length=1, max_length=4000)
    component_flow_name: str = Field(min_length=1, max_length=256)
    hierarchy_depth: int = Field(ge=0, le=20)

    model_config = ConfigDict(frozen=True)


class DatabaseUnavailable(RuntimeError):
    """A recorded query could not produce a valid result."""


class RouteQueryReplay:
    def __init__(self, client_factory: Callable, *, preflight: Callable[[], bool] | None = None):
        self._new_client = client_factory
        self._preflight = preflight

    def route_reference_source(self) -> RouteReferenceSource | None:
        client = None
        try:
            if self._preflight is not None:
                self._preflight()
            client = self._new_client()
            result = client.query(
                """
                SELECT
                    source_file,
                    source_sha256,
                    controlled_csv_sha256,
                    toString(source_extracted_on) AS source_extracted_on,
                    count() AS total_occurrences
                FROM demo_route_reference
                GROUP BY
                    source_file,
                    source_sha256,
                    controlled_csv_sha256,
                    source_extracted_on
                ORDER BY source_extracted_on DESC, source_sha256
                LIMIT 1
                """
            )
            records = list(result.named_results())
            if not records:
                return None
            return RouteReferenceSource.model_validate(records[0])
        except Exception as exc:
            raise DatabaseUnavailable("ClickHouse route source query failed") from exc
        finally:
            if client is not None:
                client.close()

    def list_route_summaries(self) -> list[RouteSummary]:
        client = None
        try:
            if self._preflight is not None:
                self._preflight()
            client = self._new_client()
            result = client.query(
                """
                SELECT
                    requested_flow_name,
                    requested_version,
                    count() AS occurrence_count,
                    argMin(step_name, route_order_key) AS first_step,
                    argMax(step_name, route_order_key) AS last_step
                FROM demo_route_reference
                GROUP BY requested_flow_name, requested_version
                ORDER BY requested_flow_name, requested_version
                LIMIT 20
                """
            )
            return [
                RouteSummary.model_validate(row)
                for row in result.named_results()
            ]
        except Exception as exc:
            raise DatabaseUnavailable("ClickHouse route summary query failed") from exc
        finally:
            if client is not None:
                client.close()

    def list_route_occurrences(
        self,
        requested_flow_name: str,
        requested_version: str,
    ) -> list[RouteOccurrence]:
        client = None
        try:
            if self._preflight is not None:
                self._preflight()
            client = self._new_client()
            result = client.query(
                """
                SELECT
                    requested_flow_name,
                    requested_version,
                    route_order_key,
                    step_position,
                    step_name,
                    area_names,
                    layer_name,
                    step_id,
                    step_correlation_id,
                    logical_flow_path,
                    component_flow_name,
                    hierarchy_depth
                FROM demo_route_reference
                WHERE requested_flow_name = {requested_flow_name:String}
                  AND requested_version = {requested_version:String}
                ORDER BY route_order_key, step_position, step_correlation_id
                LIMIT 500
                """,
                parameters={
                    "requested_flow_name": requested_flow_name,
                    "requested_version": requested_version,
                },
            )
            return [
                RouteOccurrence.model_validate(row)
                for row in result.named_results()
            ]
        except Exception as exc:
            raise DatabaseUnavailable("ClickHouse route detail query failed") from exc
        finally:
            if client is not None:
                client.close()


class RecordedRows:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows

    def named_results(self):
        return iter(self.rows)


class RecordedClient:
    """Supply one saved response and record the statement and bindings used."""

    def __init__(self, operation: str, rows: list[dict]) -> None:
        self.operation = operation
        self.rows = rows
        self.trace: dict | None = None
        self.closed = False

    def query(self, query: str, parameters: dict[str, str] | None = None) -> RecordedRows:
        if self.closed or self.trace is not None:
            raise DatabaseUnavailable("Unexpected replay query")
        self.trace = {"operation": self.operation, "sql": " ".join(query.split()), "parameters": parameters}
        if self.operation == "details":
            if parameters is None or any(
                row.get(key) != bound for row in self.rows for key, bound in parameters.items()
            ):
                raise DatabaseUnavailable("Recorded detail does not match the bound flow and version")
        return RecordedRows(self.rows)

    def close(self) -> None:
        self.closed = True


def replay(fixture: object) -> tuple[dict, int]:
    if not isinstance(fixture, dict) or fixture.keys() != {"flow_name", "version", *ROW_LIMITS}:
        raise ValueError("Invalid fixture fields")
    flow, version = fixture["flow_name"], fixture["version"]
    if not (
        isinstance(flow, str) and 1 <= len(flow) <= 256
        and isinstance(version, str) and 1 <= len(version) <= 50
    ):
        raise ValueError("Invalid flow or version")

    clients = []
    for operation, limit in ROW_LIMITS.items():
        rows = fixture[operation]
        if not isinstance(rows, list) or len(rows) > limit or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Invalid recorded rows")
        clients.append(RecordedClient(operation, rows))

    available = iter(clients)
    reader = RouteQueryReplay(available.__next__)
    reads = (reader.route_reference_source, reader.list_route_summaries,
             lambda: reader.list_route_occurrences(flow, version))
    status, failed_query, exit_code = "ok", None, 0
    results = {}
    trace = []
    for client, read in zip(clients, reads, strict=True):
        try:
            result = read()
            if isinstance(result, list):
                results[client.operation] = [row.model_dump(mode="json") for row in result]
            else:
                results[client.operation] = result.model_dump(mode="json") if result is not None else None
        except DatabaseUnavailable:
            status, failed_query, exit_code = "invalid_result", client.operation, 1
        finally:
            if client.trace is not None:
                trace.append({**client.trace, "client_closed": client.closed})
        if failed_query is not None:
            break

    return {
        "status": status,
        "result": results if failed_query is None else None,
        "failed_query": failed_query,
        "queries": trace,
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
    parser.add_argument("fixture", type=Path, help="Saved route response rows")
    args = parser.parse_args()
    try:
        report, exit_code = replay(_read_fixture(args.fixture))
    except (OSError, ValueError, RecursionError):
        parser.exit(2, "invalid_fixture\n")
    print(json.dumps(report, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
