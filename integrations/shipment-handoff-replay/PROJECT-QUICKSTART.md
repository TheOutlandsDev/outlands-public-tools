# Review a saved shipment handoff and replay

Check what a saved lot handoff leaves ready for logistics, verify event identities, and replay an outbound snapshot. The exercise uses fictional records, creates working copies in a temporary directory, and prints its results to stdout. It performs no handoff, shipment, or database writes.

## Download and verify the release ZIPs

Put these four files in an `archives` directory beside [exercise.py](exercise.py). Compare each SHA‑256 before extracting. Use `Get-FileHash -Algorithm SHA256 <zip-path>` in PowerShell or `sha256sum <zip-path>` on Ubuntu.

| Tool | Release ZIP and SHA‑256 |
| --- | --- |
| [Shipment Readiness Reporter](https://theoutlandsdev.github.io/outlands-public-tools/?tool=shipment-readiness-reporter) | [shipment-readiness-reporter-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/shipment-readiness-reporter-v0.1.0/shipment-readiness-reporter-0.1.0.zip)<br>`fc8674a788426494a9cb824a0033313d1d2c4051f77b756d84db338234a36f38` |
| [Shipment Event and Handoff Validator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=shipment-event-handoff-validator) | [shipment-event-handoff-validator-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/shipment-event-handoff-validator-v0.1.0/shipment-event-handoff-validator-0.1.0.zip)<br>`dac038f893f6473945e896f0cb6889e40994d6c94298f5ad9bbad771caffdbd3` |
| [Outbound Event Identity and Lot Allocation Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=outbound-event-identity-allocation-checker) | [outbound-event-identity-allocation-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/outbound-event-identity-allocation-checker-v0.1.0/outbound-event-identity-allocation-checker-0.1.0.zip)<br>`9b9e68c0f79a42cbddb20358b1fcb8ddd975f9a0c5a8311f56129ab7ce4e2974` |
| [Outbound Event Projection Reporter](https://theoutlandsdev.github.io/outlands-public-tools/?tool=outbound-event-projection-reporter) | [outbound-event-projection-reporter-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/outbound-event-projection-reporter-v0.1.0/outbound-event-projection-reporter-0.1.0.zip)<br>`fc9e948e550775029e7d75dc48efa730bf9108910130ec45b91ab9b92720b882` |

## Set up Python and run

Use x64 CPython **3.12.16 or 3.15.2** on Windows or Ubuntu. The readiness reporter, handoff validator, and projection reporter share a `requirements-runtime.txt` that pins Pydantic 2.14.3 and its dependencies by wheel hash. The lock file's SHA‑256 is `0bd79d043633f68a6ceb6b9d1b5e4f2e5a37bd3f54cbf944dc425fb2fd1ae6e4`. The identity checker uses the standard library.

Extract the verified readiness reporter ZIP into a fresh `tools` directory. Run these commands from the directory containing `exercise.py`.

**Windows PowerShell**

~~~powershell
python -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install --require-hashes --only-binary=:all: -r tools/shipment-readiness-reporter-0.1.0/requirements-runtime.txt
& $python -B exercise.py --archives archives
~~~

**Ubuntu**

~~~bash
python -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r tools/shipment-readiness-reporter-0.1.0/requirements-runtime.txt
.venv/bin/python -B exercise.py --archives archives
~~~

For offline dependency installation, run `python -B tools/shipment-readiness-reporter-0.1.0/packaging/prepare_wheels.py --out <fresh-absolute-wheelhouse-path>` on a connected machine with the same OS, architecture, and Python minor version. Transfer the wheelhouse and add `--no-index --find-links <wheelhouse-path>` to the pip command. The exercise itself runs offline.

## Read the exercise results

The exercise verifies the four release ZIP hashes before opening any ZIP. It reports JSON with `"status": "PASS"` when these checks succeed.

- **Readiness.** The saved docked order starts with 180 units ready for logistics and 120 still in production. After a simulated return in a copy of the snapshot, the ready quantity drops to zero and 300 units remain in production.
- **Event validation.** The identity checker reproduces the saved dock event ID that the handoff validator verifies. The validator accepts four saved records. Changing a handoff quantity while keeping its original ID returns exit code 2 with no report.
- **Outbound projection.** The verified outbound ID and paired 180- and 120-unit lot fields produce one new row. The row carries the ID and the lot count. Carrier, tracking, operator, comments, and individual lot values stay out of the projected row. Marking the ID as seen results in one replay and zero new rows. An unseen event with a missing lot quantity returns exit code 2.

The event ID covers the revision, order row, and version. The identity checker validates allocation fields separately. The projector uses the supplied seen IDs to identify replays. Both the original records and the example snapshot remain intact.

## Call each CLI on its own

Run from the corresponding extracted ZIP folder with your project's Python. The machine-readable install plan has the same release pins, setup commands, argument arrays, and expected results. [Install plan](../install-plan.json)

| Tool | Bundled example | Expected result |
| --- | --- | --- |
| Shipment Readiness Reporter | `python -B shipment_readiness.py examples/snapshot.json` | Exit 0. Four rows, with 180 units ready for logistics. |
| Shipment Event and Handoff Validator | Run `python -B examples/make_records.py demo.json`, then `python -B shipment_events.py demo.json`. | Exit 0 and four verified records. |
| Identity and Lot Allocation Checker | `python -B outbound_event_identity_checker.py examples/outbound-event.json` | Exit 0, a deterministic event ID, and two lot allocations. |
| Outbound Event Projection Reporter | `python -B outbound_event_projection.py examples/fictional-shipments.json` | Exit 0, one new event, and zero replays. |
