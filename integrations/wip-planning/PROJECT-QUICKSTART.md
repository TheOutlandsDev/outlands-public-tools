# Review work-in-progress before planning

Use these four offline CLIs to normalize saved work-in-progress (WIP), check Kanban routing, review planning coverage, and see how much open demand the available quantity covers. The exercise uses fictional records, reports to stdout, and keeps its working files in a temporary directory.

## Get the release files

Place these four exact ZIPs in a directory named `archives` beside [exercise.py](exercise.py). Compare each ZIP's SHA-256 with the value below before extracting it. The Releases also include the individual setup guides and validation records.

| Tool | Source ZIP and SHA‑256 |
| --- | --- |
| [WIP Supply Normalizer](https://theoutlandsdev.github.io/outlands-public-tools/?tool=wip-supply-normalizer) | [wip-supply-normalizer-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/wip-supply-normalizer-v0.1.0/wip-supply-normalizer-0.1.0.zip)<br>`5d63c483e85dfbb8c05ef5547e103c03accd895de873c8ce57c0d150c4b6b207` |
| [WIP-to-Kanban Assignment Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=wip-kanban-assignment-checker) | [wip-kanban-assignment-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/wip-kanban-assignment-checker-v0.1.0/wip-kanban-assignment-checker-0.1.0.zip)<br>`2d7502b7eadcc663bba806929437554c16585ae9ceac50532e62e671708a1af6` |
| [Multi-Product Planning Coverage Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=multi-product-planning-coverage-checker) | [multi-product-planning-coverage-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/multi-product-planning-coverage-checker-v0.1.0/multi-product-planning-coverage-checker-0.1.0.zip)<br>`119847e03d3358098cce2df9b96d0cb3275bf0dc22493af79373184c7a7a9fdc` |
| [Order Demand and WIP Allocation Reporter](https://theoutlandsdev.github.io/outlands-public-tools/?tool=order-demand-wip-allocation-reporter) | [order-demand-wip-allocation-reporter-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/order-demand-wip-allocation-reporter-v0.1.0/order-demand-wip-allocation-reporter-0.1.0.zip)<br>`f98f24f6c7e9cc0fa31769d0fd837ecd07684b91ff25d0cb49295a178cdc168e` |

## Install the shared runtime

Use x64 CPython **3.12.16 or 3.15.2** on Windows or Ubuntu. All four ZIPs contain the same `requirements-runtime.txt`, which pins Pydantic 2.14.3 and every runtime dependency by wheel hash. The lock file's SHA-256 is `0bd79d043633f68a6ceb6b9d1b5e4f2e5a37bd3f54cbf944dc425fb2fd1ae6e4`.

From your project directory, extract the verified normalizer ZIP into a fresh `tools` directory. The paths below assume `tools/wip-supply-normalizer-0.1.0` is the extracted folder. Only the initial install needs network access.

**Windows PowerShell**

~~~powershell
python -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install --require-hashes --only-binary=:all: -r tools/wip-supply-normalizer-0.1.0/requirements-runtime.txt
& $python -B exercise.py --archives archives
~~~

**Ubuntu**

~~~bash
python -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r tools/wip-supply-normalizer-0.1.0/requirements-runtime.txt
.venv/bin/python -B exercise.py --archives archives
~~~

For offline dependency setup, prepare a wheelhouse on a connected machine with the same OS, architecture, and Python minor version. Run `python -B tools/wip-supply-normalizer-0.1.0/packaging/prepare_wheels.py --out <fresh-absolute-wheelhouse-path>`. Transfer the wheelhouse with the verified ZIPs. Add `--no-index --find-links <wheelhouse-path>` to your pip command to install from it.

## Expected result

The exercise checks all four archive hashes before extracting or running any tool. It ends with JSON `"status": "PASS"` and the following results.

- **Normalize and assign.** A 20% yield loss reduces two lots from 24 to 19 in-process units. Pass the normalizer's JSON `records` array unchanged under `records` in the assignment input, alongside the routing `configuration`. Both lots route to Kanban 1, with 12 units for DEMO-01 and 7 for DEMO-03.
- **Check coverage.** Two fictional order lines total 18 units. Repeat the same preflight and compare the result and digest. The review variant adds a mapped product with missing planning rules, an unmapped product, and an unrecognized operation. It returns exit code 1 and reports all three issues with zero plans generated.
- **Allocate by due date.** The exercise supplies a matching order snapshot and lot-start queue. For this fixture, only the 12 normalized DEMO-01 units qualify. The older order gets 10, the later order gets 2, and 6 units remain uncovered. Filtering to the later date keeps its 2-unit allocation and source hash. Changing order demand without updating the queue produces exit code 2 and no report.

## Use the CLIs in your own project

Extract each verified ZIP into a fresh directory and run the command from its extracted tool folder using your project virtual environment's Python. For coding agents, the install plan contains the same asset pins, dependency command, CLI argument arrays, and expected results. [Install plan](../install-plan.json)

| Tool | Command with its bundled example | Expected result |
| --- | --- | --- |
| WIP Supply Normalizer | `python -B wip_supply.py --input examples/normalization.json` | Exit 0. Normalized WIP is 11 and completed quantity is 7. |
| WIP-to-Kanban Assignment Checker | `python -B kanban_assignment.py examples/assignment.json` | Exit 0. There are two assignments and 180 total parts. Add `--preflight` to review eligibility. |
| Multi-Product Planning Coverage Checker | `python -B multi_product_preflight.py examples/coverage.json` | Exit 1. The review JSON has seven open orders, two missing planning configurations, one rejected WIP row, and zero generated plans. |
| Order Demand and WIP Allocation Reporter | `python -B order_needs.py examples/snapshot.json` | Exit 0. The bundled report has 550 units of remaining demand and 360 units covered by WIP. |

The coverage checker reads a complete fixture of orders, raw WIP, and reviewed configurations. The allocation reporter expects a saved queue with eligible quantities and source hashes supplied by the caller. The exercise builds that queue input explicitly from the fictional scenario.
