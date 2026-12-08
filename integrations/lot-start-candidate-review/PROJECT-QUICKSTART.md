# Review a lot-start candidate offline

Use the workbook and queue tools to check proposed lot identities. Use the policy and demand tools to calculate a separate fictional candidate. The exercise writes temporary fixtures and prints results to stdout. It performs no reservations or production updates.

## Download and verify the release ZIPs

Put these four files in an `archives` directory beside [exercise.py](exercise.py). Compare each ZIP's SHA‑256 with the value below before extracting. Use `Get-FileHash -Algorithm SHA256 <zip-path>` in PowerShell or `sha256sum <zip-path>` on Ubuntu.

| Tool | Release ZIP and SHA‑256 |
| --- | --- |
| [Last-Lot Workbook Extractor](https://theoutlandsdev.github.io/outlands-public-tools/?tool=last-lot-workbook-extractor) | [last-lot-workbook-extractor-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/last-lot-workbook-extractor-v0.1.0/last-lot-workbook-extractor-0.1.0.zip)<br>`773e42e9ffd27e2df0ff50ef5e29ed5afc071fad89758e1363886c7575cf8b1c` |
| [Lot-Start Identity Reconciler](https://theoutlandsdev.github.io/outlands-public-tools/?tool=lot-start-identity-reconciler) | [lot-start-identity-reconciler-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/lot-start-identity-reconciler-v0.1.0/lot-start-identity-reconciler-0.1.0.zip)<br>`152c7d7684bf35c1fb2146eb5390da2ed2f652c161a6d54b48d2c83c522c60d1` |
| [Lot-Start Reservation Policy Projector](https://theoutlandsdev.github.io/outlands-public-tools/?tool=lot-start-reservation-policy-projector) | [lot-start-reservation-policy-projector-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/lot-start-reservation-policy-projector-v0.1.0/lot-start-reservation-policy-projector-0.1.0.zip)<br>`93107d2a4d3a74e7deaa13373ba9d2a4d030206b9e876f6be3b903b9df090dc7` |
| [Lot-Start Candidate Calculator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=lot-start-candidate-calculator) | [lot-start-candidate-calculator-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/lot-start-candidate-calculator-v0.1.0/lot-start-candidate-calculator-0.1.0.zip)<br>`fd70da819613907630a823de8b61bd25acf2b13956b5df7879de6bb966e5763b` |

## Set up Python and run

Use x64 CPython **3.12.16 or 3.15.2** on Windows or Ubuntu. The extractor's `requirements-runtime.txt` pins openpyxl 3.1.5, Pydantic 2.14.3, and their dependencies by wheel hash. Its SHA‑256 is `6de2af092e800dc39f8ed00d64eff27049a84fd8cff5c33090c6467a4c1bc08a`. The reconciler and projector share a Pydantic-only lock for standalone use. The calculator uses the standard library.

Extract the verified extractor ZIP into a fresh `tools` directory. Run these commands from the folder containing `exercise.py`.

**Windows PowerShell**

~~~powershell
python -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install --require-hashes --only-binary=:all: -r tools/last-lot-workbook-extractor-0.1.0/requirements-runtime.txt
& $python -B exercise.py --archives archives
~~~

**Ubuntu**

~~~bash
python -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r tools/last-lot-workbook-extractor-0.1.0/requirements-runtime.txt
.venv/bin/python -B exercise.py --archives archives
~~~

For offline dependency installation, run `python -B tools/last-lot-workbook-extractor-0.1.0/packaging/prepare_wheels.py --out <fresh-absolute-wheelhouse-path>` on a connected machine with the same OS, architecture, and Python minor version. Transfer the wheelhouse and add `--no-index --find-links <wheelhouse-path>` to the pip command. The exercise itself runs offline.

## Read the exercise results

The exercise checks all four ZIP digests before opening any archive. A successful run reports `"status": "PASS"` and verifies these two handoffs.

- **Workbook and queue.** Merge the extractor's `last_lots` array with the bundled fictional `queue`. The reconciler accepts 21 mappings and proposes `DEMO-01-AABA` and `DEMO-01-AABB` after `DEMO-01-AAAZ`. The other 20 mappings are reference-only. Changing the declared next lot in a copy returns exit code 2 with no report.
- **Policy and demand.** Give the calculator the projector's actual JSON output as the first argument. The separate request supplies 300 units of demand and `DEMO-01-AAAA` as observed history. It produces one 300-unit candidate, `DEMO-01-AAAB`, with authority `DEVELOPMENT_CANDIDATE_NOT_RESERVED`. Missing history for that prefix and an attempt to use the comparison factor as the active factor both return exit code 2.

The exercise checks that the source workbook, queue, policy, and request stay intact.

## Call each CLI on its own

Run the commands from each extracted tool folder with the appropriate Python interpreter. The install plan gives coding agents the same release pins, dependency commands, argument arrays, and expected results. [Install plan](../install-plan.json)

| Tool | Bundled example | Expected result |
| --- | --- | --- |
| Last-Lot Workbook Extractor | Run `python -B examples/make_workbook.py fictional.xlsx`, then `python -B last_lot_workbook.py fictional.xlsx`. | Exit 0 and 21 last-lot mappings. |
| Lot-Start Identity Reconciler | `python -I -B lot_identity.py --input examples/reconciliation.json` | Exit 0 and two rows in the standalone example, including one reference-only row. |
| Reservation Policy Projector | `python -B reservation_policy.py examples/candidate-policy.json` | Exit 0 and a `CANDIDATE_SHADOW_ONLY` policy with production authority and development cutover authorization set to false. |
| Lot-Start Candidate Calculator | `python -B lot_start_candidate.py examples/projected-policy.json examples/request.json` | Exit 0 and one 300-unit candidate. |
