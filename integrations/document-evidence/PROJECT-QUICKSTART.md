# Check retrieval and citation integrity offline

Use four released Python wheels to check a fictional document, plan overlapping
chunks, score a saved ranking, and verify a citation against the exact source.
Run the exercise with Python 3.12 or 3.13 on Windows or Ubuntu. The exercise
uses the bundled fixtures and runs offline after installation.

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Validate the source | [Context Manifest Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=context-manifest-checker) | Document IDs, revisions, text hashes, and dependency order. |
| Plan chunks | [Document Chunk Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=document-chunk-planner) | Start and end offsets, substring hashes, and the original document pin. |
| Evaluate a ranking | [Retrieval Evaluation Calculator](https://theoutlandsdev.github.io/outlands-public-tools/?tool=retrieval-evaluation-calculator) | Exact precision, recall, and reciprocal rank against supplied relevance judgments. |
| Check citation integrity | [Answer Evidence Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=answer-evidence-checker) | Whether the quote matches the span of the pinned source revision. |

Each card includes an individual wheel, SHA-256 hash, install command, demo,
and Python entry point. Coding agents can read the same fields under
`project_quickstart` in the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
or the [install plan](../install-plan.json).

## Install the four wheels and run the exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/document-evidence/requirements-project.txt)
and the [release's exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/document-evidence-wheels-v1.0.0/integrations/document-evidence/exercise.py)
in a fresh project directory. Use Python 3.12 or 3.13 in the project's
activated virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file installs four independent wheels from
[Document and Answer Evidence v1.0.0](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/document-evidence-wheels-v1.0.0).
For installation from saved files, see the [local-wheel setup](README.md#install-one-tool-or-the-four-tool-collection).

The exercise reports overall `PASS` when it reproduces these decisions.

| Fictional records | Expected result |
| --- | --- |
| One pinned 11-character document, chunk width 5, and overlap 2 | Chunk ranges `[0, 5)`, `[3, 8)`, and `[6, 11)` use Unicode code-point offsets with exclusive ends. |
| One relevant result at rank 1 with `k=2` | Precision is 1/2, recall is 1, and reciprocal rank is 1. With no results and a supplied judgment, the metrics are zero. With no relevance judgment, the report withholds metrics. |
| A citation to the middle window | The quote hash matches the planned chunk hash and citation integrity passes. An unrelated answer with the same valid quote also passes citation integrity. Both reports leave `claim_support_verified` and `factual_truth_verified` set to `false`. |
| A wrong quote, a stale revision, or a dependency cycle | The affected check returns `REVIEW_REQUIRED` and withholds its derived evidence or manifest. |

The checks operate on supplied JSON and return reports without contacting a
model or search service. The exercise verifies that the reports omit the
fictional document, answer, and quote text.

## Call the Python API or CLI

Run this against the Answer Evidence Checker wheel's bundled fictional data.

```python
from importlib.resources import files

from outlands_answer_evidence_checker.evidence import check

raw = files("outlands_answer_evidence_checker").joinpath("examples", "input.json").read_bytes()
report = check(raw)
assert report["status"] == "PASS"
assert report["factual_truth_verified"] is False
```

The matching CLI demo is `outlands-answer-evidence-checker-demo`. To check
saved JSON in the format documented for each tool, use these commands.

```text
outlands-context-manifest-checker --input context.json
outlands-document-chunk-planner --input chunks.json
outlands-retrieval-evaluation-calculator --input rankings.json
outlands-answer-evidence-checker --input citations.json
```

Exit status is 0 for `PASS`, 1 for `REVIEW_REQUIRED`, 2 for refused input
or output, and 130 for interruption. See the [component guide](components.json)
for exact schemas, sample inputs, and result fields.
