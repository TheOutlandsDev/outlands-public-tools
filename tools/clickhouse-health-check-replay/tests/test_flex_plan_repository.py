"""Original health-check tests using only fictional transports."""

import pytest

from clickhouse_health_replay import DatabaseUnavailable, HealthCheck, ReplaySettings


def unexpected_http(*_args, **_kwargs):
    pytest.fail("HTTP ran after the TCP preflight failed")


def test_clickhouse_ping_fails_at_the_bounded_tcp_preflight() -> None:
    calls: list[tuple[tuple[str, int], int]] = []

    def unavailable(address: tuple[str, int], *, timeout: int):
        calls.append((address, timeout))
        raise TimeoutError("synthetic unavailable socket")

    repository = HealthCheck(
        ReplaySettings("test-only.invalid"),
        connection_factory=unavailable,
        response_factory=unexpected_http,
    )

    with pytest.raises(DatabaseUnavailable, match="unavailable"):
        repository.ping()

    assert calls == [(('test-only.invalid', 8123), 1)]


def test_clickhouse_ping_reuses_the_last_successful_numeric_address() -> None:
    connection_calls: list[tuple[str, int]] = []

    class FakeSocket:
        def getpeername(self) -> tuple[str, int]:
            return ("198.51.100.44", 8123)

        def close(self) -> None:
            return None

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def read(self) -> bytes:
            return b"1\n"

    def available(address: tuple[str, int], *, timeout: int) -> FakeSocket:
        assert timeout == 1
        connection_calls.append(address)
        return FakeSocket()

    repository = HealthCheck(
        ReplaySettings("test-only.invalid"),
        connection_factory=available,
        response_factory=lambda *_args, **_kwargs: FakeResponse(),
    )

    assert repository.ping() is True
    assert repository.ping() is True
    assert connection_calls == [("test-only.invalid", 8123), ("198.51.100.44", 8123)]
