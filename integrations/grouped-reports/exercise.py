"""Review a fictional grouped work log with the four installed wheels."""

import json
from importlib.resources import files

from outlands_group_membership_coverage_checker.membership import check as check_membership
from outlands_grouped_aggregate_reconciler.aggregates import check as reconcile_aggregates
from outlands_grouped_report_contract_checker.contracts import check as check_contracts
from outlands_grouped_report_scenario_comparator.scenarios import check as compare_scenarios


def example(package, filename="input.json"):
    return files(package).joinpath("examples", filename).read_bytes()


def main():
    membership_package = "outlands_group_membership_coverage_checker"
    aggregate_package = "outlands_grouped_aggregate_reconciler"
    contract = check_contracts(example("outlands_grouped_report_contract_checker"))
    membership = check_membership(example(membership_package))
    aggregates = reconcile_aggregates(example(aggregate_package))
    assert contract["status"] == membership["status"] == aggregates["status"] == "PASS"

    assert contract["cohort_sha256"]["definitions"] == membership["cohort_sha256"]["definitions"]
    assert membership["cohort_sha256"] == aggregates["cohort_sha256"]
    groups = aggregates["assessment"][0]["expected"]
    assert groups == membership["assessment"][0]["expected"]
    assert len(groups) == 2
    north = next(group for group in groups if group["key"] == ["north"])
    assert north["row_ids"] == ["job_a", "job_b"]
    assert north["values"] == {"hours_sum": "2.50", "jobs": 2, "known": 1}

    duplicate_membership = check_membership(example(membership_package, "needs-review.json"))
    duplicate_aggregate = reconcile_aggregates(example(aggregate_package, "needs-review.json"))
    for report in (duplicate_membership, duplicate_aggregate):
        assert report["status"] == "REVIEW_REQUIRED"
        assert {issue["code"] for issue in report["issues"]} == {
            "DUPLICATE_CONTRIBUTOR", "MEMBERSHIP_MISMATCH",
        }
        assert report["qualified_scope_sha256"] is None

    scenario = compare_scenarios(example("outlands_grouped_report_scenario_comparator"))
    assert scenario["status"] == "REVIEW_REQUIRED"
    assert [issue["code"] for issue in scenario["issues"]] == ["GROUPED_OUTCOME_CHANGED"]
    assert scenario["cohort_sha256"]["baseline_definitions"] == aggregates["cohort_sha256"]["definitions"]
    assert scenario["cohort_sha256"]["snapshots"] == aggregates["cohort_sha256"]["snapshots"]
    comparison = scenario["assessment"][0]
    assert comparison["equal"] is False and comparison["baseline"] == groups
    assert comparison["candidate"] == [
        {**group, "values": {"hours_sum": group["values"]["hours_sum"], "jobs": group["values"]["jobs"]}}
        for group in groups
    ]

    for report in (contract, membership, aggregates, duplicate_membership, duplicate_aggregate, scenario):
        assert report["database_opened"] is False
        assert report["sql_executed"] is False
        assert report["network_requests_performed"] is False
        assert report["target_changes_performed"] is False

    print(json.dumps({
        "status": "PASS",
        "groups": len(groups),
        "north_jobs": north["values"]["jobs"],
        "north_known_hours": north["values"]["known"],
        "north_hours_sum": north["values"]["hours_sum"],
        "duplicate_contributor": duplicate_membership["status"],
        "scenario": scenario["status"],
        "scenario_issue": scenario["issues"][0]["code"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
