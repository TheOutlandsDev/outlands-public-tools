# Review an API exchange offline

Use the fictional service-proposal records bundled with the wheels to review
an operation, its requests and responses, and the effect of a contract
revision. Run the exercise offline after installation with Python 3.12 or
3.13 on Windows or Ubuntu.

## Pick the checks your project needs

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Review an operation definition | [API Operation Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=api-operation-contract-checker) | The declared fields, rules, routing uniqueness, and response variants. |
| Check a saved request | [API Request Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=api-request-contract-checker) | Whether the input meets the rules of the exact declared revision. |
| Check a saved response | [API Response Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=api-response-contract-checker) | Whether the supplied answer matches the declared variant for that request, including an error variant. |
| Compare two revisions | [API Exchange Scenario Comparator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=api-exchange-scenario-comparator) | Changes to validation for the same saved scenario and gaps in response coverage. |

Each card has a hash-pinned wheel, install command, demo, and Python entry
point. Coding agents can find the same details under `project_quickstart` in
the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json).

## Run the request-to-response exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/api-exchange/requirements-project.txt)
and [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/api-exchange-wheels-v1.0.0/integrations/api-exchange/exercise.py)
in a fresh project directory. Run these commands in the project's activated
virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four wheels from
[API Exchange v1.0.0](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/api-exchange-wheels-v1.0.0).
For offline installation from saved wheels, use the
[local-wheel setup](README.md#install-one-tool-or-all-four).

The exercise reports overall `PASS` when it reproduces the expected decisions.

| Saved records | Expected decision |
| --- | --- |
| A priority-2 request under a contract that allows priorities 1 through 5, with the declared successful response. | All four checks pass for the baseline examples. |
| A priority-6 request and a saved `400` error response allowed by the contract. | The request is invalid. The response passes review as the expected error variant. |
| The same priority-2 request under a candidate revision that lowers the maximum from 5 to 1. | The comparator reports `validation_changed`. The original request passed and the candidate fails validation. |
| The candidate request body changes or its response is omitted. | The comparator reports `REVIEW_REQUIRED` because the inputs represent a different case or the candidate lacks response coverage. |

## Use the Python API or CLI

For example, review response observations saved as JSON.

```python
from pathlib import Path

from outlands_api_response_contract_checker.responses import check

report = check(Path("responses.json").read_bytes())
if report["status"] != "PASS":
    raise ValueError("Response declarations require review")
requests = report["assessment"]["requests"]
responses = report["assessment"]["responses"]
```

Inspect request and response validity separately. The CLI takes the same JSON
input. Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for a refusal,
and 130 for interruption. See the [component guide](components.json) for the
exact input and output formats.

```text
outlands-api-operation-contract-checker --input operations.json
outlands-api-request-contract-checker --input requests.json
outlands-api-response-contract-checker --input responses.json
outlands-api-exchange-scenario-comparator --input comparisons.json
```

These checks report consistency of the supplied records. Live service
behavior, authentication, and compatibility beyond the supplied cases require
separate evidence.
