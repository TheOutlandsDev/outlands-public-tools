# Review a form revision and saved UI interactions offline

Use four released Python wheels to check a fictional service-request form,
validate a saved submission, review the recorded path through the flow, and
compare outcomes under two revisions. The exercise runs offline after
installation with Python 3.12 or 3.13 on Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Review the form | [Form Definition Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=form-definition-contract-checker) | Field definitions and conditions that control visibility and required fields. |
| Check the values | [Form Submission Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=form-submission-contract-checker) | Required fields and valid values under the exact form revision. |
| Review the interaction | [UI Transition History Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=ui-transition-history-checker) | Whether a saved event sequence follows the declared flow and reaches its end state. |
| Compare revisions | [UI Interaction Scenario Comparator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=ui-interaction-scenario-comparator) | Whether the same submissions and event sequences have different results under a candidate revision. |

Each card gives you an individual wheel, its SHA-256 hash, the install command,
and a runnable demo. Coding agents can read the same wheel URLs, hashes,
commands, Python entry points, and expected JSON under `project_quickstart`
in the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/forms-interaction/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/forms-interaction-wheels-v1.0.0/integrations/forms-interaction/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[Forms and Interaction v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/forms-interaction-wheels-v1.0.0).
For installation from saved wheels, see the [local-wheel setup](README.md#install-one-tool-or-all-four).

The exercise reports overall `PASS` when it reproduces these decisions.

| Fictional records | Expected result |
| --- | --- |
| A priority-2 service request under a form that allows priorities 1 through 5 | All four baseline checks pass. The saved flow reaches its declared end state, and the form and submission hashes agree across tools. |
| The same request and events under a candidate that lowers the priority maximum to 1 | The comparison returns `REVIEW_REQUIRED` and marks both the submission and the interaction as `observed_outcomes_changed`. |
| An identical priority-6 submission and its expected-invalid history under both original versions | The comparison reports `PASS` for matching outcomes. The saved submission and history are invalid under both versions. |
| The four bundled review examples | Each tool reports `REVIEW_REQUIRED` for its review fixture. |

The exercise operates on saved JSON and compares the selected cases without
starting a browser, inspecting a DOM, or sending requests.

## Call the Python API or CLI

Run this with the Form Submission Contract Checker wheel's bundled example.

```python
from importlib.resources import files

from outlands_form_submission_contract_checker.submissions import check

raw = files("outlands_form_submission_contract_checker").joinpath("examples", "input.json").read_bytes()
report = check(raw)
assert report["status"] == "PASS"
assert report["assessment"]["submissions"][0]["valid"] is True
```

The corresponding CLI demo is `outlands-form-submission-contract-checker-demo`.
To review your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-form-definition-contract-checker --input forms.json
outlands-form-submission-contract-checker --input submissions.json
outlands-ui-transition-history-checker --input histories.json
outlands-ui-interaction-scenario-comparator --input scenarios.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption. For comparisons, use the assessment
alongside the report status to see which outcomes agree and which cases are valid.
