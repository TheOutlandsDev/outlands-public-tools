# Check stock and fulfillment from saved records

Use the four released Python wheels to review a fictional HVAC filter order.
Follow the ledger closing balance into the inventory position and replenishment
proposal, then check receipt coverage for the reserved order. The exercise
runs offline after installation with Python 3.12 or 3.13 on Windows or Ubuntu.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Reconcile the ledger | [Stock Movement Ledger Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=stock-movement-ledger-checker) | The opening balance, ordered movements, and balance after each movement. |
| Calculate inventory position | [Inventory Position Calculator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=inventory-position-calculator) | On-hand stock, eligible inbound stock, and reserved demand at the supplied review point. |
| Review replenishment | [Replenishment Proposal Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=replenishment-proposal-planner) | The advisory quantity under the declared trigger, target, order multiple, and cap. |
| Reconcile shipment coverage | [Shipment Coverage Reconciler](https://theoutlandsdev.github.io/outlands-public-tools/?tool=shipment-coverage-reconciler) | Ordered, dispatched, and declared received quantities for the selected order-line revision. |

Each card includes an individual wheel, its SHA-256 hash, an install command,
and a runnable demo. Coding agents can find the same URLs, hashes, commands,
Python entry points, and expected JSON under `project_quickstart` in the
[catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/stock-fulfillment/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/stock-fulfillment-wheels-v1.0.0/integrations/stock-fulfillment/exercise.py)
in a fresh project directory. Run these commands in the project's activated
Python 3.12 or 3.13 virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four independent
[Stock and Fulfillment v1.0.0 wheels](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/stock-fulfillment-wheels-v1.0.0).
For installation from saved wheels, see the [installation guide](README.md#install).

The exercise returns an overall `PASS` when it reproduces these results.

| Check | Passing example | Review case |
| --- | --- | --- |
| Stock ledger | 12 opening units plus 4 received minus 6 issued gives 10 closing units. | An issue leaves a negative balance and reports `NEGATIVE_DECLARED_BALANCE`. |
| Inventory position | 10 on hand plus 2 eligible inbound minus 4 reserved gives a position of 8. | An overdue inbound line is excluded and reports `INBOUND_OVERDUE`. |
| Replenishment | A position of 8 against a target of 20 gives a proposal of 12, in multiples of 6. | A lower cap blocks the proposal and reports `PROPOSAL_CAP_EXCEEDED`. |
| Shipment coverage | The 4 ordered units match 4 dispatched and 4 declared received. | A declaration of 3 received leaves a shortage of 1 and reports `RECEIPT_SHORTFALL`. |

The checks use saved declarations. The reports set `stock_updated`,
`purchase_order_created`, and `shipment_executed` to `false`.

## Call the Python API or CLI

Run this with the Inventory Position Calculator's bundled example.

```python
from importlib.resources import files

from outlands_inventory_position_calculator.position import check

sample = files("outlands_inventory_position_calculator").joinpath("examples", "input.json")
report = check(sample.read_bytes())
assert report["status"] == "PASS"
assert report["assessment"]["stocks"][0]["inventory_position"] == 8
```

The demo `outlands-inventory-position-calculator-demo` runs that same fixture.
To check your own saved JSON, pass a file in the format declared by the
[component guide](components.json).

```text
outlands-stock-movement-ledger-checker --input movements.json
outlands-inventory-position-calculator --input position.json
outlands-replenishment-proposal-planner --input replenishment.json
outlands-shipment-coverage-reconciler --input shipments.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption.
