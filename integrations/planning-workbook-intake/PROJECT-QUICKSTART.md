# Verify and load saved planning workbooks

Use four offline CLIs to check an XLSX manifest, extract typed order and inventory records, and load the paired workbooks as a development snapshot. The exercise uses fictional workbooks, creates fixtures in a temporary directory, and prints its results to stdout.

## Download and verify

Put these four ZIPs in an `archives` directory beside [exercise.py](exercise.py). Compare each ZIP's SHA‑256 with the value below before extracting. Run `Get-FileHash -Algorithm SHA256 <zip-path>` in PowerShell or `sha256sum <zip-path>` on Ubuntu.

| Tool | Release ZIP and SHA‑256 |
| --- | --- |
| [Workbook Snapshot Manifest Validator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=workbook-snapshot-manifest-validator) | [workbook-snapshot-manifest-validator-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/workbook-snapshot-manifest-validator-v0.1.0/workbook-snapshot-manifest-validator-0.1.0.zip)<br>`a254f9b5be4a93c83cd5a71cd1e83c519b923e89cd43c109daefe3dd32b56b0e` |
| [Order and Part Mapping Workbook Extractor](https://theoutlandsdev.github.io/outlands-public-tools/?tool=order-and-part-mapping-workbook-extractor) | [order-and-part-mapping-workbook-extractor-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/order-and-part-mapping-workbook-extractor-v0.1.0/order-and-part-mapping-workbook-extractor-0.1.0.zip)<br>`1b9d0378601a45b55dcce7a6d2ab823e16d4411ab737476103dc73bb7a9db6b5` |
| [Repeated-Block WIP Workbook Extractor](https://theoutlandsdev.github.io/outlands-public-tools/?tool=repeated-block-wip-workbook-extractor) | [repeated-block-wip-workbook-extractor-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/repeated-block-wip-workbook-extractor-v0.1.0/repeated-block-wip-workbook-extractor-0.1.0.zip)<br>`0926a0dcd23453b16c20a584a6e96ab97b0fe391d386d58fa247966d9582981b` |
| [Manifest-Backed Planning Snapshot Loader](https://theoutlandsdev.github.io/outlands-public-tools/?tool=manifest-backed-planning-snapshot-loader) | [manifest-backed-planning-snapshot-loader-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/manifest-backed-planning-snapshot-loader-v0.1.0/manifest-backed-planning-snapshot-loader-0.1.0.zip)<br>`2083fb92f74feffd2fb5221e895b5678ba4078b8f6c42c6ec98153b8ab0dbfe6` |

## Install the runtime and run the exercise

Use x64 CPython **3.12.16 or 3.15.2** on Windows or Ubuntu. The two extractors and the snapshot loader share a lock for openpyxl 3.1.5, Pydantic 2.14.3, and their dependencies. Its `requirements-runtime.txt` SHA‑256 is `6de2af092e800dc39f8ed00d64eff27049a84fd8cff5c33090c6467a4c1bc08a`. The manifest validator also runs on this runtime and has an openpyxl-only lock for standalone use. That lock's SHA‑256 is `192d7cc0b3f6b74f480ee1c822df7e6baf27a30ffbaad96e6a0976a06cf1cae3`.

Extract the verified snapshot-loader ZIP into a fresh `tools` directory. Run the commands from the directory containing `exercise.py`. Dependency setup can use the network. After installation the exercise runs offline.

**Windows PowerShell**

~~~powershell
python -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install --require-hashes --only-binary=:all: -r tools/manifest-backed-planning-snapshot-loader-0.1.0/requirements-runtime.txt
& $python -B exercise.py --archives archives
~~~

**Ubuntu**

~~~bash
python -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r tools/manifest-backed-planning-snapshot-loader-0.1.0/requirements-runtime.txt
.venv/bin/python -B exercise.py --archives archives
~~~

To install offline, run `python -B tools/manifest-backed-planning-snapshot-loader-0.1.0/packaging/prepare_wheels.py --out <fresh-absolute-wheelhouse-path>` on a connected machine with the same OS, architecture, and Python minor version. Transfer the wheelhouse and add `--no-index --find-links <wheelhouse-path>` to your pip command.

## Read the results

The exercise verifies all four release hashes before extracting any ZIP. It returns JSON with `"status": "PASS"` when these checks succeed.

- **Tabular manifest.** A separate inventory and scrap workbook pair contains three and five data rows. Changing a declared row count with the workbook bytes intact gives exit code 2 and no report.
- **Planning snapshot.** Both extractors read the exact order and inventory workbooks used by the snapshot loader. Their typed records, source row positions, and SHA‑256 digests agree with the loader. The pair produces 118 customer orders, two panel orders, nine mappings, and 130 WIP records.
- **Planning refusals.** An incorrect order count with matching workbook hashes gives exit code 2. Changing one inventory byte in a copy gives exit code 2 in both the WIP extractor and the loader. The original workbooks and manifest stay intact.

The manifest validator's tabular count includes any nonblank row in its declared data band. The loader's normalized WIP count follows the inventory record rules, including skipping totals and rows without the required identity fields. The per-tool WIP example has 131 lot rows. The loader's paired example has 130.

## Call each CLI on its own

Run in the corresponding extracted folder with your virtual environment's Python. For received workbooks, use hashes supplied by a trusted manifest or record. Calculating a hash from a workbook you just generated is useful for the fictional examples. The install plan has the same release pins, CLI arguments, and expected results for coding agents and build scripts. [Install plan](../install-plan.json)

| Tool | Bundled example | Expected result |
| --- | --- | --- |
| Manifest Validator | Run `python -B examples/make_snapshots.py demo`, then `python -B snapshot_manifest.py demo/manifest.json`. | Exit 0, three inventory rows and five scrap rows. |
| Order and Part Mapping Extractor | Run `python -B examples/make_orders.py fictional-orders.xlsx`, then `python -B order_mapping_workbook.py fictional-orders.xlsx --sha256 <fictional-workbook-hash>`. | Exit 0, 118 customer orders, two panel orders, nine mappings. |
| Repeated-Block WIP Extractor | Run `python -B examples/make_inventory.py fictional-inventory.xlsx`, then `python -B wip_workbook.py fictional-inventory.xlsx --sha256 <fictional-workbook-hash> --expected-count 131`. | Exit 0, 131 lot records with source row numbers. |
| Planning Snapshot Loader | Run `python -B examples/make_snapshot.py demo`, then `python -B planning_snapshot.py demo demo/manifest.json`. | Exit 0, four typed record arrays and a summary with both workbook hashes. |
