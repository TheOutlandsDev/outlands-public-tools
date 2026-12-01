# Review saved test results and evidence offline

Use four released Python wheels to check a fictional test plan, reconcile
saved observations, compare baseline and candidate runs, and review declared
evidence. The exercise runs offline after installation with Python 3.12 or
3.13 on Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Review the plan | [Test Case Manifest Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=test-case-manifest-checker) | Case revisions and the exact expectations attached to each case. |
| Check the observations | [Test Run Coverage Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=test-run-coverage-checker) | Planned, completed, and matched cases, including the recorded exit code and output hashes. |
| Compare two runs | [Regression Comparison Reporter](https://theoutlandsdev.github.io/outlands-public-tools/?tool=regression-comparison-reporter) | Regressions, incomplete comparisons, and changed test contracts. |
| Check evidence completeness | [Evidence Completeness Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=evidence-completeness-checker) | Required roles and the bindings between the declared evidence and its run, case, result, and policy. |

Each card gives you the individual wheel, its SHA-256 hash, the install command,
and a runnable demo. Coding agents can read the same wheel URLs, hashes,
commands, Python entry points, and expected JSON under `project_quickstart`
in the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/test-evidence/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/test-evidence-wheels-v1.0.0/integrations/test-evidence/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[Test and Evidence v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/test-evidence-wheels-v1.0.0).
For installation from saved wheels, see the [local-wheel setup](README.md#install-one-tool-or-the-four-tool-collection).

The exercise reports overall `PASS` when it reproduces these decisions.

| Fictional records | Expected result |
| --- | --- |
| One planned case with an exact expectation and one matching baseline observation | The manifest passes and the baseline has one matched case. |
| A candidate with exit code 0 and a different output hash | Candidate coverage returns `REVIEW_REQUIRED`. The comparison reports one regression. |
| A complete capture linked to that failing candidate result | Evidence completeness passes. The observation still has `matched: false`, and `test_outcomes_upgraded` stays false. |
| The same result with its required capture omitted | Evidence completeness returns `REVIEW_REQUIRED` and reports the missing `capture` role. |
| A candidate with a revised case contract or an observation with a stale run hash | The changed contract is classified as `incomparable_contract`. The stale run binding withholds the coverage assessment. |

The tools review supplied JSON declarations. The exercise uses fictional
records and requires no test runner, evidence files, or network access.

## Call the Python API or CLI

Run this with the Test Run Coverage Checker wheel's bundled positive example.

```python
from importlib.resources import files

from outlands_test_run_coverage_checker.runs import check

raw = files("outlands_test_run_coverage_checker").joinpath("examples", "input.json").read_bytes()
report = check(raw)
assert report["status"] == "PASS"
assert report["assessment"]["matched_cases"] == 1
```

The corresponding CLI demo is `outlands-test-run-coverage-checker-demo`.
To review your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-test-case-manifest-checker --input cases.json
outlands-test-run-coverage-checker --input run.json
outlands-regression-comparison-reporter --input comparison.json
outlands-evidence-completeness-checker --input evidence.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption. Use the coverage and comparison reports
to evaluate the recorded outcome. Use the completeness report to review the
declared evidence that accompanies it.
