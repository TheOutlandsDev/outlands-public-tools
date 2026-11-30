# Review a configuration change before rollout

Use the bundled fictional records to review a configuration change for a UI
and worker. The exercise runs offline after installation and uses declarations
about fields, versions, and migration steps. Use Python 3.12 or 3.13 on Windows
or Ubuntu.

## Pick the checks your project needs

| Step | Individual tool | What to inspect |
| --- | --- | --- |
| Review ordered layers and overrides | [Configuration Overlay Planner](https://theoutlandsdev.github.io/outlands-public-tools/?tool=configuration-overlay-planner) | Whether replacements are allowed and which field metadata comes from each layer. |
| Compare the baseline and candidate contracts | [Configuration Contract Diff](https://theoutlandsdev.github.io/outlands-public-tools/?tool=configuration-contract-diff) | Changes to the contract header and declared field types, requirements, defaults, or constraints. |
| Review a requested UI and worker pair | [Compatibility Matrix Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=compatibility-matrix-checker) | Whether the exact pair is declared supported, unsupported, or unlisted. |
| Review the proposed migration steps | [Configuration Migration Path Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=configuration-migration-path-checker) | Whether the ordered steps connect the pinned source and target contracts. |

Each card has a hash-pinned wheel, install command, demo, and Python entry
point. Coding agents can find the same details under `project_quickstart` in
the [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json).

## Run the configuration review exercise

Save [requirements-project.txt](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/configuration-review/requirements-project.txt)
and [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/configuration-review-wheels-v1.0.0/integrations/configuration-review/exercise.py)
in a fresh project directory. Run these commands in the project's activated
virtual environment.

```text
python -m pip install --require-hashes --only-binary=:all: -r requirements-project.txt
python -B exercise.py
```

The requirements file pins the four wheels from
[Configuration Review v1.0.0](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/configuration-review-wheels-v1.0.0).
For offline installation from saved wheels, use the
[local-wheel setup](README.md#install-one-tool-or-all-four).

The exercise reports overall `PASS` when it reproduces the expected decisions.

| Saved records | Expected decision |
| --- | --- |
| Two layers explicitly allow replacement of `queue_limit`. The requested UI and worker pair is declared supported, and the declared migration step reaches the target contract. | All four checks pass. The overlay reports three effective field descriptors. The contract header changes while field metadata stays equal. |
| The same `queue_limit` replacement is denied. | The overlay reports `REVIEW_REQUIRED` and withholds the effective configuration fingerprint. |
| The supplied migration steps stop before the target. | The path checker reports `REVIEW_REQUIRED` and sets `target_reached` to `false`. A gap or cycle withholds assessment. |

## Use the Python API or CLI

For example, check a migration proposal saved as JSON.

```python
from pathlib import Path

from outlands_configuration_migration_path_checker.migrations import check

report = check(Path("migration-path.json").read_bytes())
if report["status"] != "PASS":
    raise ValueError("Migration declarations require review")
```

The CLI takes the same JSON input. Exit status is 0 for `PASS`, 1 for
`REVIEW_REQUIRED`, and 2 for a refusal. See the
[component guide](components.json) for the exact input and output formats.

```text
outlands-configuration-overlay-planner --input overlays.json
outlands-configuration-contract-diff --input contracts.json
outlands-compatibility-matrix-checker --input version-pairs.json
outlands-configuration-migration-path-checker --input migration-path.json
```

These checks report consistency of the supplied declarations. The calling
application owns settings-value validation, runtime compatibility testing,
adapter verification, and authorization to apply any change.
