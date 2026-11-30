# Review a worker handoff and result commit

Use the saved fictional records bundled with the wheels to review one job from
its declared handler and metadata through its lease, acknowledgement, and result
commit. The exercise runs offline after installation. Use Python 3.12 or 3.13
on Windows or Ubuntu.

## Pick the checks your project needs

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Check the job declaration | [Work Item Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=work-item-contract-checker) | The exact handler binding and the presence of required metadata names. |
| Review the lease history | [Worker Lease History Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=worker-lease-history-checker) | Who held the lease at a given ordinal, including renewal, expiry, and takeover. |
| Reconcile delivery and acknowledgement records | [Queue Acknowledgement Reconciler](https://theoutlandsdev.github.io/outlands-public-tools/?tool=queue-acknowledgement-reconciler) | Which acknowledgement claims agree with the declared deliveries and lease history. |
| Review the result and commit records | [Worker Result Commit Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=worker-result-commit-checker) | Whether the recorded worker held the lease at both the result and commit ordinals and whether the record hashes agree. |

Each card has a hash-pinned wheel, install command, demo, and Python entry
point. Coding agents can find the same details under `project_quickstart` in
the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json).

## Run the handoff exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/worker-queue/requirements-project.txt)
and [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/worker-queue-wheels-v1.0.0/integrations/worker-queue/exercise.py)
in a fresh project directory. Run these commands in the project's activated
virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four wheels from
[Worker Queue v1.0.0](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/worker-queue-wheels-v1.0.0).
For offline installation from saved wheels, use the
[local-wheel setup](README.md#install-one-tool-or-all-four).

The exercise reports overall `PASS` when it reproduces the expected decisions.
The ordinals below are positions in the fictional history.

| Saved records | Expected decision |
| --- | --- |
| Alpha holds the lease from 10 until 20. Beta takes over at 20, renews until 50, acknowledges the current delivery, and records a result at 34 and a commit at 35. | All four checks pass. Beta is the declared owner at ordinal 40. |
| Alpha claims an acknowledgement at 25, after handing off to Beta. | The report retains `ACK_OWNER_NOT_ACTIVE` alongside Beta's consistent acknowledgement. |
| Beta's commit is moved to 50, the exact lease expiry boundary. | The report retains `COMMIT_OWNER_NOT_ACTIVE` and qualifies no commit for the job, even though the result was recorded within the lease. |

## Use the Python API or CLI

For example, check a result and commit snapshot saved by your project.

```python
from pathlib import Path

from outlands_worker_result_commit_checker.commits import check

report = check(Path("result-commit.json").read_bytes())
if report["status"] != "PASS":
    raise ValueError("Result commit claims require review")
```

The CLI accepts the same JSON input. See the
[component guide](components.json) for exact input and output formats.

```text
outlands-work-item-contract-checker --input work-items.json
outlands-worker-lease-history-checker --input lease-history.json
outlands-queue-acknowledgement-reconciler --input queue-acknowledgements.json
outlands-worker-result-commit-checker --input result-commit.json
```

These checks report consistency of the submitted records. The calling
application owns worker authentication, lease enforcement, acknowledgements,
artifact verification, and commit authorization.
