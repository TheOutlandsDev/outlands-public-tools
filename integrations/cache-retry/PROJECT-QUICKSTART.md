# Review a cache refresh and retry history offline

Use four released Python wheels to review a fictional cached result, see why
it needs attention, and check the records of a failed refresh. The exercise
runs offline after installation with Python 3.12 or 3.13 on Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Check the cache key | [Cache Key Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=cache-key-contract-checker) | Namespace, key version, dependency fingerprints, and consistent reuse of the key. |
| Review freshness | [Cache Freshness Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=cache-freshness-planner) | Entry lifetime and exact dependency invalidations at a supplied time value. |
| Check the retry budget | [Retry Budget Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=retry-budget-checker) | Attempt history, remaining attempts, and the earliest time for manual review under the supplied policy. |
| Reconcile the outcome | [Idempotency Ledger Reconciler](https://theoutlandsdev.github.io/outlands-public-tools/?tool=idempotency-ledger-reconciler) | Agreement among the recorded operation key, payload hash, and result claim. |

Each card gives you the individual wheel, its SHA-256 hash, the install command,
and a runnable demo. Coding agents can read the same wheel URLs, hashes,
commands, Python entry points, and expected JSON under `project_quickstart`
in the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/cache-retry/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/cache-retry-wheels-v1.0.0/integrations/cache-retry/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[Cache and Retry v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/cache-retry-wheels-v1.0.0).
For installation from saved wheels, see the [local-wheel setup](README.md#install-independently-or-as-a-four-tool-group).

The exercise uses caller-supplied integer time values in a common unit and
reports overall `PASS` when it reproduces these decisions.

| Fictional records | Expected result |
| --- | --- |
| A key pinned to its dependencies and a saved entry reviewed at `as_of=40` | The key bindings agree. The freshness report returns `REVIEW_REQUIRED` and marks the entry both invalidated and expired. |
| A timeout recorded at 10 under a policy with an initial delay of 5 | The earliest retry review point is 15. At 40 the operation is `ready_for_manual_review`, and `retry_authorized` remains false. |
| A ledger claim bound to that same refresh operation and result | The ledger agrees on the recorded `failed` outcome. |
| A refresh with an unknown outcome | The retry report withholds eligibility, and the ledger leaves the claim unresolved. |

The exercise reads fictional JSON and emits reports. It leaves cache contents,
requests, and ledger records untouched.

## Call the Python API or CLI

Run this with the Retry Budget Checker wheel's bundled example.

```python
from importlib.resources import files

from outlands_retry_budget_checker.retries import check

raw = files("outlands_retry_budget_checker").joinpath("examples", "input.json").read_bytes()
report = check(raw)
assert report["status"] == "PASS"
operation = report["assessment"]["operations"][0]
assert operation["earliest_next_at"] == 15
assert operation["eligible_for_manual_attempt_review"] is True
assert report["retry_authorized"] is False
```

The corresponding CLI demo is `outlands-retry-budget-checker-demo`.
To review your saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-cache-key-contract-checker --input keys.json
outlands-cache-freshness-planner --input freshness.json
outlands-retry-budget-checker --input attempts.json
outlands-idempotency-ledger-reconciler --input ledger.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption. Use the report's status, assessment, and
verified bindings together when deciding whether an operation needs review.
