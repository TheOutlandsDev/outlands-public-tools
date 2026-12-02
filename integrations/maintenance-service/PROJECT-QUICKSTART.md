# Review maintenance records from meter history to service completion

Use four released Python wheels to review fictional maintenance records.
Calculate usage across a meter reset, assess whether service is due, check a
work order's event history, and reconcile its completion record. The exercise
runs offline after installation with Python 3.12 or 3.13 on Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Check meter history | [Meter History Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=meter-history-checker) | The cumulative usage and reset count computed from saved readings. |
| Assess maintenance due dates | [Maintenance Due Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=maintenance-due-planner) | The due state, remaining usage, and age of the declared meter reading. |
| Check work-order events | [Work Order Lifecycle Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=work-order-lifecycle-checker) | The final state, revision, and SHA-256 digest of the supplied order snapshot. |
| Reconcile service completion | [Service Completion Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=service-completion-checker) | The completion status and reported gaps in tasks, parts, or evidence for the pinned order. |

Each card includes a wheel URL, its SHA-256 digest, an install command, and
a runnable example. Coding agents can read those same fields, including the
Python API, CLI, and expected JSON, under `project_quickstart` in the
[catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/maintenance-service/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/maintenance-service-wheels-v1.0.0/integrations/maintenance-service/exercise.py)
in a fresh project directory. Run these commands in your activated Python
3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four
[Maintenance & Service v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/maintenance-service-wheels-v1.0.0).
To install from saved wheel files, use the [installation guide](README.md#install).

The exercise returns `PASS` after checking four passing examples and four
records that require review.

| Check | Passing example | Review fixture |
| --- | --- | --- |
| Meter history | Two samples and one declared reset yield 12 usage cycles. | The counter drops without a valid reset and reports `COUNTER_DECREASE_WITHOUT_VALID_RESET`. |
| Maintenance due | At the supplied review time and usage, the plan reports `not_due` with 3 usage cycles remaining. | The time interval is reached and the reading is stale. The report includes `MAINTENANCE_DUE` and `METER_STALE`. |
| Work-order lifecycle | Five events yield a completed order at revision 5. | The declared order disagrees with its event history and reports `ORDER_SNAPSHOT_MISMATCH`. |
| Service completion | The completion report uses the same order digest and confirms the supplied task and parts contract. | The parts totals fail to balance and the order reports `SERVICE_COMPLETION_REQUIRES_REVIEW`. |

The due fixture repeats the 12-cycle meter result as a supplied declaration.
The exercise compares those values and checks the exact SHA-256 link between
the work-order and completion examples. The reports describe saved records,
and the exercise performs no operational changes.

## Call the Python API or CLI

Run this with the Meter History Checker's bundled example.

```python
from importlib.resources import files

from outlands_meter_history_checker.meters import check

sample = files("outlands_meter_history_checker").joinpath("examples", "input.json")
report = check(sample.read_bytes())
assert report["status"] == "PASS"
assert report["snapshots"][0]["total_usage"] == 12
assert report["snapshots"][0]["reset_count"] == 1
```

The command `outlands-meter-history-checker-demo` runs the same fixture.
To check your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-meter-history-checker --input meters.json
outlands-maintenance-due-planner --input due.json
outlands-work-order-lifecycle-checker --input order.json
outlands-service-completion-checker --input completion.json
```

The CLI exits with 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused
input or output, and 130 for interruption.
