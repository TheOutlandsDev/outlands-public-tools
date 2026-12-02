# Check a corrected record and its review requirements offline

Use four released Python wheels to trace a fictional service specification from
revision 1 to revision 2. Check the approval claims for the corrected item,
derive queue coverage, and find the downstream records to recheck. The exercise
runs offline after installation with Python 3.12 or 3.13 on Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Check the revision chain | [Correction Lineage Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=correction-lineage-checker) | The exact successor link and artifact fingerprints for the two revisions. |
| Check approval coverage | [Approval Scope Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=approval-scope-checker) | Grants and revocations that apply to the exact item and policy at the supplied review point. |
| Check the queue | [Review Queue Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=review-queue-contract-checker) | Missing roles and other blockers for the selected revision. |
| Plan downstream rechecks | [Change Impact Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=change-impact-planner) | The changed item and the dependent nodes reached through the supplied graph. |

Each card includes the individual wheel, SHA-256 hash, install command, and a
runnable demo. Coding agents can read the same wheel URLs, hashes, commands,
Python entry points, and expected JSON under `project_quickstart` in the
[catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/review-change/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/review-change-wheels-v1.0.0/integrations/review-change/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[Review and Change v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/review-change-wheels-v1.0.0).
For installation from saved wheels, see the [local-wheel setup](README.md#install-one-tool-or-the-four-tool-collection).

The exercise reports overall `PASS` when it reproduces these decisions.

| Fictional records | Expected result |
| --- | --- |
| A valid correction and two active grants for revision 2 | The exercise binds the corrected item to the approval and queue checks. The quality and service roles are covered, and the item is ready for manual review. |
| The same item after the quality grant is revoked | The approval check lists `quality` as missing. After the exercise recomputes coverage from active grants, the queue returns `REVIEW_REQUIRED`. |
| A changed specification with a dependent plan and review summary | The planner lists three nodes to recheck, including the specification. |
| A stale dependency fingerprint | The planner returns `REVIEW_REQUIRED` and withholds the impact assessment. |

Readiness describes the supplied declarations. The reports set
`approval_authority_verified` and `records_changed` to `false`.

## Call the Python API or CLI

Run this with the Approval Scope Checker's bundled revocation example.

```python
from importlib.resources import files

from outlands_approval_scope_checker.approvals import check

raw = files("outlands_approval_scope_checker").joinpath("examples", "needs-review.json").read_bytes()
report = check(raw)
assert report["status"] == "REVIEW_REQUIRED"
assert report["assessment"]["items"][0]["missing_roles"] == ["quality"]
assert report["review_scope_sha256"] is None
```

The CLI demo `outlands-approval-scope-checker-demo` runs the positive example.
To review your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-correction-lineage-checker --input lineage.json
outlands-approval-scope-checker --input approvals.json
outlands-review-queue-contract-checker --input queue.json
outlands-change-impact-planner --input impact.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption.
