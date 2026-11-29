"""Original recorded-client test with a fictional load timestamp."""

from datetime import UTC, datetime

from ingestion_timestamp_replay import IngestionTimestampReplay, RecordedClient


def repository_and_client():
    client = RecordedClient([{"latest_ingestion_at": datetime(2040, 5, 15, 16, 4, 54, tzinfo=UTC)}])
    return IngestionTimestampReplay(lambda: client, preflight=lambda: True), client


def test_latest_ingestion_uses_all_core_tables_and_closes_client() -> None:
    repository, client = repository_and_client()
    latest = repository.latest_ingestion_timestamp()

    assert latest == datetime(2040, 5, 15, 16, 4, 54, tzinfo=UTC)
    query = client.trace["sql"]
    parameters = client.trace["parameters"]
    assert "SELECT max(loaded_at) AS latest_ingestion_at" in query
    assert "FROM demo_route_reference" in query
    assert "FROM demo_planning_cases" in query
    assert "FROM demo_planning_orders" in query
    assert "FROM demo_planning_wip" in query
    assert parameters is None
    assert client.closed is True
