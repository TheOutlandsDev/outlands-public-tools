# Review a saved order revision

Check a candidate workbook for spreadsheet findings, compare saved order rows, verify the candidate's review events, and confirm the workbook bytes in the archive. The exercise uses fictional data, creates its fixtures in a temporary directory, and reports to stdout. The CLI checks run offline.

## Download and verify the release ZIPs

Put these four files in an `archives` directory beside [exercise.py](exercise.py). Compare each ZIP's SHA‑256 with the value below before extracting. Use `Get-FileHash -Algorithm SHA256 <zip-path>` in PowerShell or `sha256sum <zip-path>` on Ubuntu.

| Tool | Release ZIP and SHA‑256 |
| --- | --- |
| [Order Workbook Preflight Inspector](https://theoutlandsdev.github.io/outlands-public-tools/?tool=order-workbook-preflight-inspector) | [order-workbook-preflight-inspector-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/order-workbook-preflight-inspector-v0.1.0/order-workbook-preflight-inspector-0.1.0.zip)<br>`d5a792ad8b594e7c26a7a0798c2b02445ce7058af82f769480498274bf10bf70` |
| [Order Revision Comparator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=order-revision-comparator) | [order-revision-comparator-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/order-revision-comparator-v0.1.0/order-revision-comparator-0.1.0.zip)<br>`f0bf99a80da19f3c656c6432e13a2b49c8ebda6d229abd27be050dfa79358575` |
| [Order Revision Review Ledger Verifier](https://theoutlandsdev.github.io/outlands-public-tools/?tool=order-revision-review-ledger-verifier) | [order-revision-review-ledger-verifier-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/order-revision-review-ledger-verifier-v0.1.0/order-revision-review-ledger-verifier-0.1.0.zip)<br>`8b922df993060f41fb9e0b00beae066d5b9422103c06deb0baf93c4a1872b812` |
| [Order Revision Archive Verifier](https://theoutlandsdev.github.io/outlands-public-tools/?tool=order-revision-archive-verifier) | [order-revision-archive-verifier-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/order-revision-archive-verifier-v0.1.0/order-revision-archive-verifier-0.1.0.zip)<br>`c52d8b0c00b813ee070bd428d0ac04e1f2a9a3a5bf237c1003d0a24ab776680f` |

## Run the exercise

Use x64 CPython **3.12.16 or 3.15.2** on Windows or Ubuntu. The comparator, ledger verifier, and archive verifier share a `requirements-runtime.txt` that pins Pydantic 2.14.3 and every runtime dependency by wheel hash. The workbook inspector uses the standard library.

Extract the verified comparator ZIP into a fresh `tools` directory. Run the following from the directory containing `exercise.py`. The lock file's SHA‑256 is `0bd79d043633f68a6ceb6b9d1b5e4f2e5a37bd3f54cbf944dc425fb2fd1ae6e4`.

**Windows PowerShell**

~~~powershell
python -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install --require-hashes --only-binary=:all: -r tools/order-revision-comparator-0.1.0/requirements-runtime.txt
& $python -B exercise.py --archives archives
~~~

**Ubuntu**

~~~bash
python -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r tools/order-revision-comparator-0.1.0/requirements-runtime.txt
.venv/bin/python -B exercise.py --archives archives
~~~

For an offline install, run `python -B tools/order-revision-comparator-0.1.0/packaging/prepare_wheels.py --out <fresh-absolute-wheelhouse-path>` on a connected machine with the same OS, architecture, and Python minor version. Transfer the wheelhouse with the verified ZIPs, then add `--no-index --find-links <wheelhouse-path>` to the pip command.

## Read the results

The exercise verifies all four ZIP hashes before extracting any ZIP. Its JSON result includes `"status": "PASS"` when these checks succeed.

- The candidate workbook has zero external references or spreadsheet error tokens. A separate diagnostic workbook produces two of each. Findings are counts, and a readable workbook reports them with exit code 0.
- The comparison uses separately saved order snapshots. It counts two additions, two removals, and two changes even when only one detail per category is shown. A separate comparison changes physical row positions and reports zero differences.
- The ledger verifies two events tied to the actual candidate workbook's SHA‑256. It shows one event, with `AWAITING_REVIEW` as the latest decision. Changing the hidden older event in a copy gives exit code 2 without a report.
- The archive verifies both workbook and metadata pairs even when displaying one. Changing one byte of the older active workbook in a copy gives exit code 2 without a report. The original archive stays intact.

The workbook inspector reports findings from the supplied document. The comparator accepts saved JSON snapshots as input. Ledger event IDs and archive digests check consistency with the supplied data. Reviewer identity or record completeness requires a trusted source for comparison.

## Call each CLI on its own

Run from the corresponding extracted ZIP folder with the appropriate Python interpreter. The release setup guides describe the schemas and limits. The install plan includes the same release hashes, CLI argument arrays, and expected output fields for agents and build scripts. [Install plan](../install-plan.json)

| Tool | Example command | What to expect |
| --- | --- | --- |
| Workbook Preflight Inspector | `python -B examples/make_workbook.py fictional.xlsx`, then `python -B workbook_preflight.py fictional.xlsx` | Exit 0, two external references and two error tokens. |
| Order Revision Comparator | `python -B order_revisions.py examples/active.json examples/candidate.json --limit 1` | Exit 0, two additions, two removals, and two changes. |
| Review Ledger Verifier | `python -B review_ledger.py examples/ledger.json --limit 1` | Exit 0, two verified events and latest decision `AWAITING_REVIEW`. |
| Revision Archive Verifier | `python -B examples/make_demo_archive.py demo-archive`, then `python -B revision_archive.py demo-archive --limit 1` | Exit 0, two verified revisions and a verified active pointer. |
