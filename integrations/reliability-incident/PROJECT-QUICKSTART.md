# Review an incident and its recovery evidence offline

Use four released Python wheels to review a fictional controller incident.
Check the saved health observations and incident timeline, group related alerts,
and check the declared evidence for manual recovery review. The exercise runs
offline after installation with Python 3.12 or 3.13 on Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Check component observations | [Component Health Snapshot Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=component-health-snapshot-checker) | Required observations, their declared health state, and their age at the supplied review point. |
| Check incident history | [Incident Timeline Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=incident-timeline-checker) | Event order, incident revisions, and the declared resolution state at the review point. |
| Group the alerts | [Alert Correlation Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=alert-correlation-planner) | Groups by component and key, with each window measured from its first alert. |
| Check recovery evidence | [Recovery Readiness Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=recovery-readiness-planner) | Whether each required role has fresh evidence for the selected incident revision and check. |

Each card gives you an individual wheel, its SHA-256 hash, the install command,
and a runnable demo. Coding agents can read the same wheel URLs, hashes,
commands, Python entry points, and expected JSON under `project_quickstart`
in the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/reliability-incident/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/reliability-incident-wheels-v1.0.0/integrations/reliability-incident/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[Reliability and Incident v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/reliability-incident-wheels-v1.0.0).
For installation from saved wheels, see the [local-wheel setup](README.md#install-one-tool-or-the-four-tool-collection).

The exercise uses supplied integer time values and reports overall `PASS`
when it reproduces these decisions.

| Fictional records | Expected result |
| --- | --- |
| Fresh health and resolution reports, plus a declared restore-drill result | The evidence requirements pass and the incident is ready for manual recovery review. |
| The same history with the resolution event removed | The timeline still passes with `resolved_as_of` set to false. The readiness report returns `REVIEW_REQUIRED`. |
| Three alerts in one partition at 10, 15, and 21 with a window of 10 | The first window covers 10 through 20. The alerts at 10 and 15 group together, and the alert at 21 starts a new group. |
| A healthy observation at exactly the maximum age, then one unit older | The observation passes at the boundary and requires review one unit later. |
| Missing recovery evidence or an alert with a stale component hash | Both require review. The stale hash also withholds the alert grouping assessment. |

Readiness describes the supplied evidence. The report keeps
`recovery_authorized` and `recovery_performed` set to `false`.

## Call the Python API or CLI

Run this with the Recovery Readiness Planner wheel's bundled example.

```python
from importlib.resources import files

from outlands_recovery_readiness_planner.recovery import check

raw = files("outlands_recovery_readiness_planner").joinpath("examples", "input.json").read_bytes()
report = check(raw)
assert report["status"] == "PASS"
assert report["assessment"]["incidents"][0]["ready_for_manual_recovery_review"] is True
assert report["recovery_authorized"] is False
```

The corresponding CLI demo is `outlands-recovery-readiness-planner-demo`.
To review your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-component-health-snapshot-checker --input health.json
outlands-incident-timeline-checker --input timeline.json
outlands-alert-correlation-planner --input alerts.json
outlands-recovery-readiness-planner --input evidence.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption. Read the assessment, issues, and
`qualified_scope_sha256` alongside the status.
