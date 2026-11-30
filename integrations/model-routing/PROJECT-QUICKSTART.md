# Validate a model-routing workflow

Review a fictional HVAC request with a primary model, a reserve model, and two
saved attempt records. The examples operate on bundled JSON and run offline
after installation. Use Python 3.12 or 3.13 on Windows or Ubuntu.

## Pick the checks your project needs

| Step | Install or run one tool | What the supplied example checks |
| --- | --- | --- |
| 1. Review model declarations | [Model Capability Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=model-capability-checker) | Two capability declarations satisfy their internal limit rules. |
| 2. Review a proposed assignment | [Request Routing Plan Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=request-routing-checker) | One proposed route satisfies the saved policy and declarations. |
| 3. Review the fallback sequence | [Fallback Chain Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=fallback-chain-checker) | The primary and reserve steps meet the declared transition rules and two-attempt limit. |
| 4. Reconcile the attempts | [Inference Receipt Reconciler](https://theoutlandsdev.github.io/outlands-public-tools/?tool=inference-receipt-reconciler) | Two supplied attempt records agree with the recomputed fallback plan and the saved result. |

Each card provides the pinned wheel and hash, a copyable install command, the
Python entry point, and a fictional CLI example. For automation, look up its
`project_quickstart` record in the
[catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json).

## Run the full example

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/model-routing/requirements-project.txt)
and [workflow_example.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/model-routing/workflow_example.py)
in a fresh project directory. In that project's activated virtual environment,
run the following commands.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python workflow_example.py
```

The requirements file pins the four individual wheels from
[Model Routing v1.0.0](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/model-routing-wheels-v1.0.0).
For an offline installation from downloaded wheels, follow the
[local-wheel setup](README.md#download-and-verify-the-wheels).

The output reports `PASS` for all four stages, with 2 consistent model
declarations, 1 eligible proposal, a limit of 2 attempts, and 2 recorded
attempts. The recorded terminal status is `succeeded`. The script checks that
all four inputs describe the same models and that the fallback and receipt
reports agree on the SHA-256 plan digest.

## Use the Python API or CLI

For example, call the route checker with a JSON file saved by your project.

```python
from pathlib import Path

from outlands_request_routing_checker.routes import check

report = check(Path("route.json").read_bytes())
if report["status"] != "PASS":
    raise ValueError("Route requires review")
```

The CLI equivalents read the same JSON bytes. Use a file with the input format
listed for the tool in the [component guide](components.json).

```text
outlands-model-capability-checker --input capabilities.json
outlands-request-routing-checker --input route.json
outlands-fallback-chain-checker --input fallback.json
outlands-inference-receipt-reconciler --input receipts.json
```

These checks establish consistency of the supplied records. Keep decisions about
dispatch, provider availability, receipt authenticity, and output quality in
the application that owns those operations.
