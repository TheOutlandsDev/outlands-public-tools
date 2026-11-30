# Check a saved inventory result before import

Use one fictional inventory snapshot to review declarations, row relationships,
join counts, and a saved query result. The example runs entirely offline after
installation and uses the fixtures bundled in the wheels. Use Python 3.12 or
3.13 on Windows or Ubuntu.

## Pick the checks your project needs

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Compare the declared schemas | [Relational Schema Diff](https://theoutlandsdev.github.io/outlands-public-tools/?tool=relational-schema-diff) | Differences in tables, column types, nullability, and key declarations. |
| Check row identity and references | [Key & Reference Integrity Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=key-reference-checker) | Duplicate IDs, missing foreign references, and permitted null references. |
| Explain why a join changes the row count | [Join Cardinality Analyzer](https://theoutlandsdev.github.io/outlands-public-tools/?tool=join-cardinality-analyzer) | Match counts, unmatched rows, and the effect of the selected null policy. |
| Check a saved result against its contract | [Query Result Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=query-result-contract-checker) | Columns, types, row limits, exact input hashes, and declared truncation. |

Each card has a pinned wheel, a hash-verified install command, an example, and
its Python entry point. Coding agents can find the same details under
`project_quickstart` in the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json).

## Run the saved-inventory example

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/relational-review/requirements-project.txt)
and [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/relational-review-wheels-v1.0.0/integrations/relational-review/exercise.py)
in a fresh project directory. In that project's activated virtual environment,
run these commands.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four individual wheels from
[Relational Review v1.0.0](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/relational-review-wheels-v1.0.0).
For an offline installation from downloaded files, follow the
[local-wheel setup](README.md#install-one-tool-or-the-four-tool-collection).

The exercise prints a JSON summary. Its overall `status` is `PASS` when the
following expected decisions are reproduced.

| Saved data | Expected decision |
| --- | --- |
| Valid schema, keys, and matching input hashes | All four checks pass. The join has 2 matching rows and the saved, complete result has 1 returned row. |
| A repeated inventory item ID | The key check returns `REVIEW_REQUIRED`. Join fanout increases to 4 matching rows. |
| A truncated result whose contract requires completeness | The result checker returns `REVIEW_REQUIRED` and withholds the result summary. |
| The same truncated result with truncation permitted | The result checker returns `PASS` and explicitly marks the result incomplete. |

## Use the Python API or CLI

Call the checker with a result record saved by your project. A caller that
requires complete data should keep that requirement in the result contract.

```python
from pathlib import Path

from outlands_query_result_contract_checker.results import check

report = check(Path("result-review.json").read_bytes())
if report["status"] != "PASS":
    raise ValueError("Saved result requires review")
```

The CLI accepts the same JSON bytes. Its exit status is 0 for `PASS`, 1 for
`REVIEW_REQUIRED`, and 2 for a refusal. Input formats and result fields are in
the [component guide](components.json).

```text
outlands-relational-schema-diff --input schemas.json
outlands-key-reference-checker --input keys.json
outlands-join-cardinality-analyzer --input join.json
outlands-query-result-contract-checker --input result-review.json
```

These checks establish consistency of supplied records. Source completeness,
query execution provenance, and any decision to import remain responsibilities
of the calling project.
