from planning_case_replay import CaseQueryReplay


class FakeResult:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows

    def named_results(self):
        return iter(self.rows)


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str] | None]] = []
        self.closed = False

    def query(self, query: str, parameters: dict[str, str] | None = None):
        self.calls.append((query, parameters))
        if "FROM demo_planning_cases" in query:
            return FakeResult(
                [
                    {
                        "case_id": "DEMO-CASE",
                        "fixture_sha256": "a" * 64,
                        "configuration_id": "DEMO-CONFIG",
                        "configuration_sha256": "b" * 64,
                        "planning_date": "2040-05-15",
                        "modality": "DEMO-MODEL",
                        "part_number": "DEMO-PART",
                        "flow_name": "Demo Assembly",
                        "route_version": 6,
                        "expected_lot_start_quantity": 360,
                        "demand_input": 100,
                        "expected_covered": 100,
                        "expected_uncovered": 0,
                        "expected_recommended_start": 0,
                        "record_status": "Synthetic Approved Fixture",
                    }
                ]
            )
        if "FROM demo_planning_orders" in query:
            return FakeResult(
                [
                    {
                        "order_id": "ORDER-1",
                        "sequence": 1,
                        "modality": "DEMO-MODEL",
                        "part_number": "DEMO-PART",
                        "due_date": "2040-05-22",
                        "quantity": 100,
                    }
                ]
            )
        return FakeResult(
            [
                {
                    "lot_id": "DEMO-LOT",
                    "modality": "DEMO-MODEL",
                    "part_number": "DEMO-PART",
                    "operation": "Final Inspect",
                    "kanban": 6,
                    "quantity": 100,
                    "quantity_basis": "available_after_legacy_import_normalization",
                }
            ]
        )

    def close(self) -> None:
        self.closed = True


def test_flex_case_queries_are_select_only_parameterized_and_bounded() -> None:
    client = FakeClient()
    repository = CaseQueryReplay(lambda: client, preflight=lambda: True)

    case = repository.get_flex_planning_case("DEMO-CASE")

    assert case is not None
    assert len(case.orders) == 1
    assert len(case.wip) == 1
    assert client.closed is True
    assert len(client.calls) == 3
    for query, parameters in client.calls:
        normalized = " ".join(query.split()).upper()
        assert normalized.startswith("SELECT ")
        assert not any(
            token in normalized
            for token in (" INSERT ", " ALTER ", " DELETE ", " DROP ", " TRUNCATE ")
        )
        assert "{CASE_ID:STRING}" in normalized
        assert parameters == {"case_id": "DEMO-CASE"}
    assert "LIMIT 2" in client.calls[0][0]
    assert "LIMIT 20" in client.calls[1][0]
    assert "LIMIT 50" in client.calls[2][0]
