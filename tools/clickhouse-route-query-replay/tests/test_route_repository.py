from route_query_replay import RouteQueryReplay


class FakeResult:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows

    def named_results(self):
        return iter(self.rows)


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str] | None]] = []
        self.closed = False

    def query(
        self,
        query: str,
        parameters: dict[str, str] | None = None,
    ) -> FakeResult:
        self.calls.append((query, parameters))
        if "GROUP BY\n                    source_file" in query:
            return FakeResult(
                [
                    {
                        "source_file": "demo-route.xlsx",
                        "source_sha256": "a" * 64,
                        "controlled_csv_sha256": "b" * 64,
                        "source_extracted_on": "2040-05-15",
                        "total_occurrences": 17,
                    }
                ]
            )
        if "argMin(step_name" in query:
            return FakeResult(
                [
                    {
                        "requested_flow_name": "Demo Assembly",
                        "requested_version": "6",
                        "occurrence_count": 6,
                        "first_step": "Start",
                        "last_step": "Finish",
                    }
                ]
            )
        return FakeResult(
            [
                {
                    "requested_flow_name": "Demo Assembly",
                    "requested_version": "6",
                    "route_order_key": "R:0001",
                    "step_position": 1,
                    "step_name": "Start",
                    "area_names": "Demo area",
                    "layer_name": None,
                    "step_id": "ID:1001",
                    "step_correlation_id": "CID:1",
                    "logical_flow_path": "Demo Assembly/1",
                    "component_flow_name": "Demo Assembly",
                    "hierarchy_depth": 0,
                }
            ]
        )

    def close(self) -> None:
        self.closed = True


def repository_and_client() -> tuple[RouteQueryReplay, FakeClient]:
    client = FakeClient()
    repository = RouteQueryReplay(lambda: client, preflight=lambda: True)
    return repository, client


def test_route_source_query_is_bounded_and_closes_client() -> None:
    repository, client = repository_and_client()
    source = repository.route_reference_source()

    assert source is not None
    assert source.total_occurrences == 17
    query, parameters = client.calls[0]
    assert "LIMIT 1" in query
    assert parameters is None
    assert client.closed is True


def test_route_summary_query_is_ordered_and_bounded() -> None:
    repository, client = repository_and_client()
    summaries = repository.list_route_summaries()

    assert len(summaries) == 1
    assert summaries[0].occurrence_count == 6
    query, parameters = client.calls[0]
    assert "ORDER BY requested_flow_name, requested_version" in query
    assert "LIMIT 20" in query
    assert parameters is None
    assert client.closed is True


def test_route_detail_query_is_parameterized_ordered_and_bounded() -> None:
    repository, client = repository_and_client()
    records = repository.list_route_occurrences("Demo Assembly", "6")

    assert len(records) == 1
    assert records[0].step_name == "Start"
    query, parameters = client.calls[0]
    assert "{requested_flow_name:String}" in query
    assert "{requested_version:String}" in query
    assert "ORDER BY route_order_key, step_position, step_correlation_id" in query
    assert "LIMIT 500" in query
    assert parameters == {
        "requested_flow_name": "Demo Assembly",
        "requested_version": "6",
    }
    assert client.closed is True
