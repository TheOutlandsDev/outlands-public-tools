# Verify route occurrences and Kanban coverage offline

Use one fictional route CSV to check source integrity, reconcile a saved occurrence inventory, and review a selected route. Then use separate fictional XML flows to check operation-to-Kanban assignments. The exercise creates working files in a temporary directory and prints a JSON report.

## Download and verify the release ZIPs

Put the four ZIPs in an `archives` directory beside [exercise.py](exercise.py). Compare each SHA‑256 before extracting. Use `Get-FileHash -Algorithm SHA256 <zip-path>` in PowerShell or `sha256sum <zip-path>` on Ubuntu.

| Tool | Release ZIP and SHA‑256 |
| --- | --- |
| [Route Reference Validator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=route-reference-validator) | [route-reference-validator-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/route-reference-validator-v0.1.0/route-reference-validator-0.1.0.zip)<br>`85a567b9fde6817de1096591cabba054341af95a1536fc87e4106eec89209a31` |
| [Route Occurrence Reconciler](https://theoutlandsdev.github.io/outlands-public-tools/?tool=route-occurrence-reconciler) | [route-occurrence-reconciler-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/route-occurrence-reconciler-v0.1.0/route-occurrence-reconciler-0.1.0.zip)<br>`94ae894fef5e3c6ef30ebae8600645e8f07166830c871f8e009797397121b43e` |
| [Route Selection Detail Reporter](https://theoutlandsdev.github.io/outlands-public-tools/?tool=route-selection-detail-reporter) | [route-selection-detail-reporter-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/route-selection-detail-reporter-v0.1.0/route-selection-detail-reporter-0.1.0.zip)<br>`1f0e5a8de592a25a61170cec5a8a2231b4b99a001d26f19942740975ca5e4a41` |
| [Route-to-Kanban Coverage Validator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=route-kanban-coverage-validator) | [route-kanban-coverage-validator-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/route-kanban-coverage-validator-v0.1.0/route-kanban-coverage-validator-0.1.0.zip)<br>`f885b48aa472038a6927e796a5287626285c8bd8f3e065678ddd9d8403a5e7f1` |

## Set up Python and run

Use x64 CPython **3.12.16 or 3.15.2** on Windows or Ubuntu. The CSV validator, reconciler, and detail reporter use the standard library. The Kanban coverage validator's `requirements-runtime.txt` pins Pydantic 2.14.3 and its dependencies by wheel hash. The lock file's SHA‑256 is `0bd79d043633f68a6ceb6b9d1b5e4f2e5a37bd3f54cbf944dc425fb2fd1ae6e4`.

Extract the verified Kanban coverage validator ZIP into a fresh `tools` directory. Run the commands from the directory containing `exercise.py`.

**Windows PowerShell**

~~~powershell
python -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install --require-hashes --only-binary=:all: -r tools/route-kanban-coverage-validator-0.1.0/requirements-runtime.txt
& $python -B exercise.py --archives archives
~~~

**Ubuntu**

~~~bash
python -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r tools/route-kanban-coverage-validator-0.1.0/requirements-runtime.txt
.venv/bin/python -B exercise.py --archives archives
~~~

For offline dependency installation, run `python -B tools/route-kanban-coverage-validator-0.1.0/packaging/prepare_wheels.py --out <fresh-absolute-wheelhouse-path>` on a connected machine with the same OS, architecture, and Python minor version. Transfer the wheelhouse and add `--no-index --find-links <wheelhouse-path>` to the pip command. The exercise itself runs offline.

## Read the exercise results

The exercise verifies all four ZIP hashes before opening any archive. A passing result reports `"status": "PASS"` and the following results.

- **Reference and reconciliation.** The validated CSV contains 239 occurrences across five route versions. The exercise builds a fictional complete inventory using the released API's occurrence keys and row hashes. All 239 rows match. Removing the saved occurrence at position 26 yields exit code 1, with 238 matches and exactly one missing occurrence. Changing the CSV bytes under the original metadata gives exit code 2 in the exercise's API wrapper.
- **Route detail.** The detail reporter receives a JSON snapshot adapted from the same CSV. It selects Demo Circuit version 6 with 42 steps and preserves the repeated check at positions 15, 26, and 28 with distinct correlation IDs.
- **Kanban coverage.** The separate XML fixtures keep both appearances of `Station 01`. The 38-step fixture assigns `Fictional Grading` to Kanban 2, and the 40-step fixture assigns it to Kanban 4. Removing the grading operation from the product mapping gives exit code 2 with no report.

For a real reconciliation, use an independently saved inventory and trusted source metadata. The exercise derives its complete inventory from the fictional reference solely to demonstrate the handoff and the missing-occurrence case.

## Call each tool on its own

Run from the corresponding extracted ZIP folder with your project's Python. The machine-readable install plan has the same release pins, setup commands, argument arrays, and expected output. [Install plan](../install-plan.json)

| Tool | Bundled example | Expected result |
| --- | --- | --- |
| Route Reference Validator | Call `validate_route_dataset` from `production_planning.route_reference` using `data/route_reference/demo_routes.csv` and its `metadata.json`. | 239 verified rows. The project card includes a runnable Python example. |
| Route Occurrence Reconciler | `python -B route_occurrence.py examples/demo_routes.csv examples/metadata.json examples/empty-inventory.json` | Exit 1 and 239 missing occurrences across five route versions. |
| Route Selection Detail Reporter | `python -B route_detail.py examples/contract.json examples/snapshot.json` | Exit 0 and three selected occurrences in the bundled Assembly Lab example. |
| Route-to-Kanban Coverage Validator | `python -B route_kanban_coverage.py examples/flow-38.xml examples/product-38.json examples/assignment-rules.json` | Exit 0 and 38 checked steps. |
