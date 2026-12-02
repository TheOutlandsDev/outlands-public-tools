# Trace material requirements from a bill of materials to a handoff

Use four released Python wheels to review saved material records in a fictional
HVAC assembly project. Expand the bill of materials, resolve lot aliases,
check reservations against demand and available stock, and reconcile the
declared handoff with its receipt. The exercise runs offline after installation
with Python 3.12 or 3.13 on Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Expand the bill of materials | [BOM Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=bom-contract-checker) | Required component quantities and the leaf parts to reserve. |
| Resolve the inventory lots | [Lot Identity Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=lot-identity-checker) | Canonical lot IDs and the fingerprint of the lot declaration. |
| Check the reservations | [Material Allocation Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=material-allocation-checker) | Reserved and unreserved quantities, including reservations through an alias. |
| Reconcile the handoff | [Handoff Lifecycle Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=handoff-lifecycle-checker) | The canonical lot and accepted quantity recorded in the receipt. |

Each card provides a wheel URL, a SHA-256 digest, an install command, and a
runnable example. Coding agents can read the same details, including the API,
CLI, and expected JSON, under `project_quickstart` in the
[catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/material-traceability/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/material-traceability-wheels-v1.0.0/integrations/material-traceability/exercise.py)
in a fresh project directory. Run these commands in an activated Python 3.12
or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four
[Material Traceability v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/material-traceability-wheels-v1.0.0).
See the [installation guide](README.md#install) to install from saved wheels.

The exercise returns an overall `PASS` after checking the four passing
examples and four records that require review.

| Check | Passing example | Review fixture |
| --- | --- | --- |
| Bill of materials | The leaf requirements are 2 blower motors and 4 panel filters. | A component depends on itself indirectly and reports `COMPONENT_CYCLE`. |
| Lot identity | The alias `service-motor-label` resolves to `motor-lot-a`. | A chain of aliases loops and reports `ALIAS_CYCLE`. |
| Allocation | Reserving the required parts leaves 2 motors and 4 filters unreserved. The lot fingerprint matches the identity report. | The declarations exceed both demand and stock and report `DEMAND_OVERALLOCATED` and `LOT_OVERRESERVED`. |
| Handoff | The receipt accepts 2 motors from `motor-lot-a`. | The receipt quantity differs from the declared handoff and reports `RECEIPT_QUANTITY_MISMATCH`. |

The reports describe saved records. The exercise verifies that
`execution_authorized` and `target_changes_performed` are both `false`.

## Call the Python API or CLI

Run this with the BOM Contract Checker's bundled example.

```python
from importlib.resources import files

from outlands_bom_contract_checker.bom import check

sample = files("outlands_bom_contract_checker").joinpath("examples", "input.json")
report = check(sample.read_bytes())
assert report["status"] == "PASS"
assert {
    row["component_id"]: row["quantity"]
    for row in report["requirements"]
    if row["is_leaf"]
} == {"blower-motor": 2, "panel-filter": 4}
```

The command `outlands-bom-contract-checker-demo` runs the same fixture.
To check your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-bom-contract-checker --input bom.json
outlands-lot-identity-checker --input lots.json
outlands-material-allocation-checker --input allocation.json
outlands-handoff-lifecycle-checker --input handoff.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption.
