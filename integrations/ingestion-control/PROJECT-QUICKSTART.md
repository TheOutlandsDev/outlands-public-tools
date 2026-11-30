# Review a two-batch ingestion run

Use the bundled fictional records to review an intake mapping, decide which
batches need replay review, reconcile a selected group of batches with its
receipts, and check a proposed checkpoint. The exercise runs offline after
installation. Use Python 3.12 or 3.13 on Windows or Ubuntu.

## Pick the checks your project needs

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Compare two mapping declarations | [Intake Mapping Diff](https://theoutlandsdev.github.io/outlands-public-tools/?tool=intake-mapping-diff) | Changes to fields, identity rules, and unknown-column policy. |
| Review a replay candidate | [Batch Replay Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=batch-replay-planner) | Which declared matches can be skipped and which candidates need manual review. |
| Reconcile one batch selection | [Ingestion Run Coverage Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=ingestion-run-coverage-checker) | Matching receipts and declared totals counted once per batch. |
| Review a proposed checkpoint | [Checkpoint Progression Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=checkpoint-progression-checker) | Matching committed declarations for every ordinal in the proposed window. |

Each card has a pinned wheel, install command, example, and Python entry point.
Coding agents can find the same information under `project_quickstart` in the
[catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json).

## Run the two-batch exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/ingestion-control/requirements-project.txt)
and [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/ingestion-control-wheels-v1.0.0/integrations/ingestion-control/exercise.py)
in a fresh project directory. Run these commands in the project's activated
virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four individual wheels from
[Ingestion Control v1.0.0](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/ingestion-control-wheels-v1.0.0).
For offline installation from saved release assets, follow the
[local-wheel setup](README.md#install-one-tool-or-the-four-tool-collection).

The exercise prints a JSON summary with overall `status` of `PASS` when it
reproduces the expected decisions.

| Saved records | Expected decision |
| --- | --- |
| Replay sees one matching committed receipt and a second candidate with no receipt | Skip the declared match. Send the second candidate to manual review. |
| Coverage and checkpoint review see both expected committed receipts | Coverage passes with 6 declared input rows and 4 accepted records. The checker suggests ordinal 2 for explicit review. |
| The selected cohort includes only position 2 and its matching receipt | Coverage passes for that selection. The proposed advance to 2 returns `REVIEW_REQUIRED` and withholds its suggestion because position 1 is missing from the checkpoint window. |

## Use the Python API or CLI

For example, send a saved checkpoint proposal and its declared receipts to the
checker. Treat any returned suggestion as input to your review step.

```python
from pathlib import Path

from outlands_checkpoint_progression_checker.checkpoints import check

report = check(Path("checkpoint-window.json").read_bytes())
if report["status"] != "PASS":
    raise ValueError("Checkpoint requires review")
suggested_ordinal = report["suggested_checkpoint"]
```

The CLI takes the same JSON input. Exit status is 0 for `PASS`, 1 for
`REVIEW_REQUIRED`, and 2 for a refusal. See the
[component guide](components.json) for exact input and result formats.

```text
outlands-intake-mapping-diff --input mappings.json
outlands-batch-replay-planner --input replay.json
outlands-ingestion-run-coverage-checker --input coverage.json
outlands-checkpoint-progression-checker --input checkpoint-window.json
```

Results describe the supplied declarations. Keep receipt authenticity, source
counts, replay authorization, and checkpoint writes in the calling application.
