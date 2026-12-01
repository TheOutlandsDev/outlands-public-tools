# Review saved metrics and traces offline

Use four released Python wheels to review a fictional report run. Check the
metric definitions, recorded values, and span graph, then verify a caller-supplied
link between a latency point and a span. The exercise runs offline after
installation with Python 3.12 or 3.13 on Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Review metric definitions | [Metric Definition Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=metric-definition-contract-checker) | Metric kinds, units, label rules, and the exact definitions selected for each series. |
| Check the snapshot | [Metric Snapshot Reconciler](https://theoutlandsdev.github.io/outlands-public-tools/?tool=metric-snapshot-reconciler) | Required series per run, scalar limits, and agreement between histogram buckets and total count. |
| Review the trace | [Trace Structure Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=trace-structure-checker) | The span graph, time intervals, and expected spans. |
| Verify the link | [Metric-to-Trace Correlation Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=metric-trace-correlation-checker) | Whether the pinned point and span share a run and the point falls inside the declared interval. |

Each card gives you an individual wheel, its SHA-256 hash, an install command,
and a runnable demo. Coding agents can read the same wheel URLs, hashes,
commands, Python entry points, and expected JSON under `project_quickstart`
in the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/metrics-traces/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/metrics-traces-wheels-v1.0.0/integrations/metrics-traces/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[Metrics and Traces v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/metrics-traces-wheels-v1.0.0).
For installation from saved wheels, see the [local-wheel setup](README.md#install-one-tool-or-the-four-tool-collection).

The exercise reports overall `PASS` when it reproduces these decisions.

| Fictional records | Expected result |
| --- | --- |
| Three points, three spans, and one required link | All four baseline checks pass. The source hashes agree across tools. |
| A latency point at the start of the span `[12, 18)` | The link at time 12 passes. At time 18 it returns `REVIEW_REQUIRED` with `LINK_TIME_OUTSIDE_SPAN`. |
| Histogram buckets `[1, 1, 0]` with count changed from 2 to 3 | The snapshot returns `REVIEW_REQUIRED`. |
| A missing required metric, a missing expected span, or a stale span hash | A missing metric or stale hash withholds the correlation assessment. A missing expected span requires trace review. |

The link check establishes consistency of the supplied records and time bounds.
The report sets `causation_inferred` and
`assessment.clock_synchronization_verified` to `false`.

## Call the Python API or CLI

Run this with the Metric-to-Trace Correlation Checker wheel's bundled example.

```python
from importlib.resources import files

from outlands_metric_trace_correlation_checker.correlations import check

raw = files("outlands_metric_trace_correlation_checker").joinpath("examples", "input.json").read_bytes()
report = check(raw)
assert report["status"] == "PASS"
assert report["assessment"]["requirements"][0]["covered"] is True
assert report["causation_inferred"] is False
```

The corresponding CLI demo is `outlands-metric-trace-correlation-checker-demo`.
To review your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-metric-definition-contract-checker --input definitions.json
outlands-metric-snapshot-reconciler --input snapshots.json
outlands-trace-structure-checker --input trace.json
outlands-metric-trace-correlation-checker --input correlations.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption. Read the assessment, issues, and
`qualified_scope_sha256` alongside the status.
