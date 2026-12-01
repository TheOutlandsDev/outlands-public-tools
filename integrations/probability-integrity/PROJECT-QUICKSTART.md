# Review saved probabilities offline

Use four released Python wheels to review fictional HVAC fault predictions.
Validate the class probabilities, score the selected positive class against
recorded outcomes, inspect fixed bins, and review a proposed calibration map.
The exercise runs offline after installation with Python 3.12 or 3.13 on
Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Check probability vectors | [Probability Vector Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=probability-vector-checker) | Whether each declared class is present, each value is in range, and the values sum exactly to 1. |
| Score the predictions | [Binary Probability Error Calculator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=binary-probability-error-calculator) | Total and mean squared error against supplied binary outcomes. |
| Compare predictions and outcomes by bin | [Fixed-Bin Reliability Reporter](https://theoutlandsdev.github.io/outlands-public-tools/?tool=reliability-bin-reporter) | Mean prediction and observed outcome rate in each supplied range, including the accounting for empty bins. |
| Review the proposed map | [Calibration Map Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=calibration-map-checker) | Range, monotonicity, and changes between declared revisions. |

Each card gives you an individual wheel, its SHA-256 hash, an install command,
and a runnable demo. Coding agents can read the same wheel URLs, hashes,
commands, Python entry points, and expected JSON under `project_quickstart`
in the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/probability-integrity/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/probability-integrity-wheels-v1.0.0/integrations/probability-integrity/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[Probability Integrity v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/probability-integrity-wheels-v1.0.0).
To install from saved wheels, see the [local-wheel setup](README.md#install-one-tool-or-all-four).

The exercise reports overall `PASS` when it reproduces these decisions.

| Fictional records | Expected result |
| --- | --- |
| Four valid vectors and one selected positive class | Each vector has complete class coverage and totals 1. The exercise carries the selected probability into the binary evaluation. |
| The same four predictions and outcomes in both aggregate reports | Total squared error is `3/8`, mean squared error is `3/32`, and the weighted absolute bin gap is `1/4`. The input hashes agree across reports. |
| The same cohort with one outcome removed | Both aggregate reports withhold their metrics. |
| A proposed monotone map with a changed midpoint | The map check returns `REVIEW_REQUIRED` and identifies the changed point. The report sets `mapping_applied` to `false`. |

The bin gap describes the supplied cases and bin boundaries. The reports set
`calibration_established` to `false`.

## Call the Python API or CLI

Run this with the Binary Probability Error Calculator wheel's bundled example.

```python
from importlib.resources import files

from outlands_binary_probability_error_calculator.errors import check

raw = files("outlands_binary_probability_error_calculator").joinpath("examples", "input.json").read_bytes()
report = check(raw)
assert report["status"] == "PASS"
assert report["metrics"]["mean_squared_error"]["exact_fraction"] == "3/32"
```

The corresponding CLI demo is `outlands-binary-probability-error-calculator-demo`.
To review your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-probability-vector-checker --input vectors.json
outlands-binary-probability-error-calculator --input evaluation.json
outlands-reliability-bin-reporter --input bins.json
outlands-calibration-map-checker --input map.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption.
