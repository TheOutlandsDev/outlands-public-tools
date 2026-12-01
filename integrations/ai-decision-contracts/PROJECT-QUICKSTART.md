# Review a classifier revision offline

Use four released Python wheels to review a fictional HVAC request classifier.
Compare its prompt and label changes, reproduce candidate decisions from saved
scores, and compare baseline and candidate predictions on the same three cases.
The exercise runs offline after installation with Python 3.12 or 3.13 on
Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Compare prompt revisions | [Prompt Contract Diff](https://theoutlandsdev.github.io/outlands-public-tools/?tool=prompt-contract-diff) | Changes to messages, variables, output fields, and taxonomy. |
| Review the label mapping | [Label Mapping Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=label-mapping-contract-checker) | The rename from `filter-service` to `filter-check` and any split or merge that needs a record-level rule. |
| Check saved scores | [Score & Abstention Policy Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=score-abstention-policy-checker) | The label or abstention computed for each case under the supplied policy. |
| Check the review criteria | [Candidate Evaluation Gate Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=candidate-evaluation-gate-planner) | Accuracy, abstention, and eligibility for manual review on the declared cohort. |

Each card gives you an individual wheel, its SHA-256 hash, an install command,
and a runnable demo. Coding agents can read the same wheel URLs, hashes,
commands, Python entry points, and expected JSON under `project_quickstart`
in the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/ai-decision-contracts/requirements-project.txt)
and [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/ai-decision-contracts/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[AI Decision Contracts v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/ai-decision-contracts-wheels-v1.0.0).
To install from saved wheels, see the [local-wheel setup](README.md#download-and-install-one-tool).

The exercise reports overall `PASS` when it reproduces these decisions.

| Fictional records | Expected result |
| --- | --- |
| A revised prompt and label taxonomy | The prompt diff returns `REVIEW_REQUIRED`. The exact one-to-one rename passes the label check. A split or merge requires a record-level rule. |
| Three saved score vectors | The policy reproduces two labels and one abstention. Changing the declared decision for one case returns `REVIEW_REQUIRED`. |
| Baseline and candidate predictions on the same three cases | Accuracy rises from 1/3 to 2/3, with one abstention per run. The candidate clears the 0.6 minimum and becomes eligible for manual review. |
| The same predictions with a 0.9 minimum | The metrics stay the same and the candidate returns `REVIEW_REQUIRED`. |
| A candidate pin that points to the earlier prompt revision | The gate reports a prompt pin mismatch and withholds the metrics. |

The exercise checks that the candidate's prompt, taxonomy, policy, and
predictions match the corresponding reports. Accuracy counts the full cohort,
including abstentions. The gate reports eligibility for manual review with
`deploy_authorized` set to `false`.

## Call the Python API or CLI

Run this with the Candidate Evaluation Gate Planner wheel's bundled example.

```python
from importlib.resources import files

from outlands_candidate_evaluation_gate_planner.gates import check

raw = files("outlands_candidate_evaluation_gate_planner").joinpath("examples", "input.json").read_bytes()
report = check(raw)
assert report["status"] == "PASS"
assert report["metrics"]["candidate"]["accuracy"]["exact_fraction"] == "2/3"
assert report["assessment"]["eligible_for_manual_review"] is True
```

The corresponding CLI demo is `outlands-candidate-evaluation-gate-planner-demo`.
To review your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-prompt-contract-diff --input prompts.json
outlands-label-mapping-contract-checker --input mapping.json
outlands-score-abstention-policy-checker --input scores.json
outlands-candidate-evaluation-gate-planner --input evaluation.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption.
