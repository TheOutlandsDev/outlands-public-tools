# Check grouped report results offline

Use four released Python wheels to review a fictional maintenance work log.
Check its report definition, verify which rows contribute to each area,
reconcile the totals, and compare results under two report revisions. The
exercise runs offline after installation with Python 3.12 or 3.13 on Windows
or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Check the definition | [Grouped Report Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=grouped-report-contract-checker) | The declared columns, types, group keys, and measures. |
| Check group membership | [Group Membership Coverage Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=group-membership-coverage-checker) | Whether each group claims the right contributor rows exactly once. |
| Reconcile the aggregates | [Grouped Aggregate Reconciler](https://theoutlandsdev.github.io/outlands-public-tools/?tool=grouped-aggregate-reconciler) | Row counts, counts of non-null values, and exact decimal totals. |
| Compare two revisions | [Grouped Report Scenario Comparator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=grouped-report-scenario-comparator) | Which grouped results change when the same rows are evaluated under a different definition. |

Each card includes an individual wheel, its SHA-256 hash, an install command,
and a runnable demo. Coding agents can find the same URLs, hashes, commands,
Python entry points, and expected JSON under `project_quickstart` in the
[catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/grouped-reports/requirements-project.txt)
and [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/grouped-reports/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[Grouped Reports v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/grouped-reports-wheels-v1.0.0).
For installation from saved wheels, see the [installation guide](README.md).

The exercise returns an overall `PASS` when it reproduces these results.

| Fictional records | Expected result |
| --- | --- |
| Three work-log rows grouped into north and south | The report definition, group membership, and aggregate checks pass. |
| Two north jobs, one with 2.50 hours and one with missing hours | North has two jobs, one non-null hours value, and a total of `2.50` hours. |
| A claimed contributor appears twice | Both membership and aggregate checks return `REVIEW_REQUIRED` with `DUPLICATE_CONTRIBUTOR` and `MEMBERSHIP_MISMATCH`. |
| The candidate drops the non-null hours count from the same rows | Counts of jobs and total hours agree across revisions. The missing measure changes the grouped outcome and returns `REVIEW_REQUIRED` with `GROUPED_OUTCOME_CHANGED`. |

The tools recompute results from the supplied JSON. The reports set
`sql_executed`, `database_opened`, and `network_requests_performed` to `false`.

## Call the Python API or CLI

Run this with the Grouped Aggregate Reconciler's bundled example.

```python
from importlib.resources import files

from outlands_grouped_aggregate_reconciler.aggregates import check

sample = files("outlands_grouped_aggregate_reconciler").joinpath("examples", "input.json")
report = check(sample.read_bytes())
assert report["status"] == "PASS"
north = next(group for group in report["assessment"][0]["expected"] if group["key"] == ["north"])
assert north["values"] == {"hours_sum": "2.50", "jobs": 2, "known": 1}
```

The demo `outlands-grouped-aggregate-reconciler-demo` runs that same fixture.
The demo `outlands-grouped-report-scenario-comparator-demo` exits 1 to signal
the expected review finding. To check your own saved JSON, pass a file in the
format declared by the [component guide](components.json).

```text
outlands-grouped-report-contract-checker --input definitions.json
outlands-group-membership-coverage-checker --input membership.json
outlands-grouped-aggregate-reconciler --input aggregates.json
outlands-grouped-report-scenario-comparator --input scenarios.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption.
