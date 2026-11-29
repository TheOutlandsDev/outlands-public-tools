"""Replay saved ClickHouse health-check outcomes without opening connections."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from ipaddress import ip_address
import json
from pathlib import Path
import re
from stat import S_ISREG


MAX_INPUT_BYTES = 65_536
MAX_ATTEMPTS = 32
HOSTNAME = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?")


class DatabaseUnavailable(RuntimeError):
    def __init__(self, message: str, *, reason: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class ReplaySettings:
    host: str
    port: int = 8123
    connect_timeout: int = 1
    query_timeout: int = 5


class HealthCheck:
    """Apply the original TCP and HTTP decisions to supplied transports."""

    def __init__(
        self,
        settings: ReplaySettings,
        *,
        connection_factory: Callable,
        response_factory: Callable,
    ) -> None:
        self.settings = settings
        self.connection_factory = connection_factory
        self.response_factory = response_factory
        self.resolved_host: str | None = None
        self.refresh_requested = False

    def ping(self) -> bool:
        self.refresh_requested = False
        connection = None
        try:
            connection = self.connection_factory(
                (self.resolved_host or self.settings.host, self.settings.port),
                timeout=self.settings.connect_timeout,
            )
            peername_reader = getattr(connection, "getpeername", None)
            if callable(peername_reader):
                peername = peername_reader()
                if isinstance(peername, tuple) and peername:
                    self.resolved_host = str(peername[0])
        except Exception as exc:
            self.refresh_requested = self.resolved_host is not None
            raise DatabaseUnavailable("ClickHouse is unavailable", reason="tcp_unavailable") from exc
        finally:
            if connection is not None:
                connection.close()

        request_host = self.resolved_host or self.settings.host
        try:
            with self.response_factory(
                (request_host, self.settings.port),
                timeout=self.settings.query_timeout,
            ) as response:
                response_body = response.read().strip()
                if response.status != 200 or response_body != b"1":
                    raise DatabaseUnavailable("ClickHouse health query failed", reason="unexpected_http_response")
                return True
        except DatabaseUnavailable:
            raise
        except Exception as exc:
            self.refresh_requested = self.resolved_host is not None
            raise DatabaseUnavailable("ClickHouse is unavailable", reason="http_unavailable") from exc


@dataclass(frozen=True)
class RecordedConnection:
    peer: str
    port: int

    def getpeername(self) -> tuple[str, int]:
        return self.peer, self.port

    def close(self) -> None:
        pass


@dataclass(frozen=True)
class RecordedResponse:
    status: int
    body: bytes

    def __enter__(self) -> RecordedResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        pass

    def read(self) -> bytes:
        return self.body


def _object(value: object, keys: set[str]) -> dict:
    if not isinstance(value, dict) or value.keys() != keys:
        raise ValueError("Unexpected replay fields")
    return value


def _numeric_address(value: object) -> str:
    if not isinstance(value, str) or len(value) > 45 or "%" in value:
        raise ValueError("Expected a numeric peer address")
    ip_address(value)
    return value


def _host(value: object) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 253:
        raise ValueError("Invalid host")
    try:
        return _numeric_address(value)
    except ValueError:
        if all(HOSTNAME.fullmatch(label) for label in value.split(".")):
            return value
        raise ValueError("Invalid host") from None


def _bounded_int(value: object, lower: int, upper: int) -> int:
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("Invalid integer")
    return value


def _read_attempt(value: object, port: int) -> tuple[RecordedConnection | None, RecordedResponse | None]:
    if isinstance(value, dict) and value.keys() == {"tcp"}:
        if _object(value["tcp"], {"error"})["error"] != "unavailable":
            raise ValueError("Unknown TCP outcome")
        return None, None
    item = _object(value, {"tcp", "http"})
    peer = _numeric_address(_object(item["tcp"], {"peer"})["peer"])
    http = item["http"]
    if isinstance(http, dict) and http.keys() == {"error"}:
        if http["error"] != "unavailable":
            raise ValueError("Unknown HTTP outcome")
        return RecordedConnection(peer, port), None
    response = _object(http, {"status", "body"})
    status = _bounded_int(response["status"], 100, 599)
    body = response["body"]
    if not isinstance(body, str) or len(body) > 4_096:
        raise ValueError("Invalid response body")
    return RecordedConnection(peer, port), RecordedResponse(status, body.encode("utf-8"))


def replay(payload: object) -> list[dict]:
    case = _object(payload, {"host", "port", "attempts"})
    settings = ReplaySettings(_host(case["host"]), _bounded_int(case["port"], 1, 65_535))
    attempts = case["attempts"]
    if not isinstance(attempts, list) or not 1 <= len(attempts) <= MAX_ATTEMPTS:
        raise ValueError("Invalid attempt count")
    observed = [_read_attempt(attempt, settings.port) for attempt in attempts]

    def connect(address: tuple[str, int], *, timeout: int) -> RecordedConnection:
        trace["tcp"] = {"host": address[0], "port": address[1], "timeout_seconds": timeout}
        if connection is None:
            raise TimeoutError("Recorded TCP preflight failure")
        return connection

    def respond(address: tuple[str, int], *, timeout: int) -> RecordedResponse:
        trace["http"] = {
            "host": address[0], "port": address[1], "timeout_seconds": timeout,
            "status": response.status if response is not None else None,
        }
        if response is None:
            raise OSError("Recorded HTTP transport failure")
        return response

    check = HealthCheck(settings, connection_factory=connect, response_factory=respond)
    results = []
    for number, (connection, response) in enumerate(observed, 1):
        trace = {"attempt": number, "tcp": None, "http": None}
        try:
            trace["healthy"] = check.ping()
            trace["reason"] = None
        except DatabaseUnavailable as exc:
            trace["healthy"] = False
            trace["reason"] = exc.reason
        trace["cached_peer"] = check.resolved_host
        trace["refresh_requested"] = check.refresh_requested
        results.append(trace)
    return results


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
    parser.add_argument("fixture", type=Path, help="Saved JSON outcomes")
    args = parser.parse_args()
    try:
        results = replay(_read_fixture(args.fixture))
    except (OSError, ValueError, RecursionError):
        parser.exit(2, "invalid_fixture\n")
    print(json.dumps({"attempts": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
