# Check a project before running its first task

Use four published tools to stage fictional settings in a project workspace,
check for the declared files and program, validate settings, and review task
dependencies. The exercise runs offline on Windows or Ubuntu with Python
3.12 or 3.15 and the standard library.

## Download and run

Save [exercise.py](https://raw.githubusercontent.com/TheOutlandsDev/outlands-public-tools/main/integrations/project-setup-preflight/exercise.py)
and these four ZIPs in one directory. Keep the original filenames.

| Tool | Pinned source ZIP | Checksums and validation |
| --- | --- | --- |
| [Project Workspace](https://theoutlandsdev.github.io/outlands-public-tools/?tool=project-workspace) | [project-workspace-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/project-workspace-v0.1.0/project-workspace-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/project-workspace-v0.1.0) |
| [Environment Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=environment-contract-checker) | [environment-contract-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/environment-contract-checker-v0.1.0/environment-contract-checker-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/environment-contract-checker-v0.1.0) |
| [Configuration Contract Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=configuration-contract-checker) | [configuration-contract-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/configuration-contract-checker-v0.1.0/configuration-contract-checker-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/configuration-contract-checker-v0.1.0) |
| [Workflow Plan Checker](https://theoutlandsdev.github.io/outlands-public-tools/?tool=workflow-plan-checker) | [workflow-plan-checker-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/workflow-plan-checker-v0.1.0/workflow-plan-checker-0.1.0.zip) | [Release assets](https://github.com/TheOutlandsDev/outlands-public-tools/releases/tag/workflow-plan-checker-v0.1.0) |

Run the following command from the download directory.

```text
python -B exercise.py --archives .
```

The script verifies all four SHA-256 pins before extraction. It creates the
fictional inputs and workspace in a temporary directory and prints a JSON
summary. Exit 0 with `status: PASS` means the exercise observed the expected
results. A missing or modified tool ZIP returns exit 2 and identifies the
archive.

## Read the results

| Check | Ready example | Review or refusal |
| --- | --- | --- |
| Workspace | The plan writes nothing. Explicit creation makes original and working copies with matching bytes and a recorded source SHA-256. | An attempt to create the same workspace with a different input is refused. The original copies are preserved. |
| Environment | The supplied scope contains the preserved input, the working directory, and a program candidate. | A different search directory yields `PROGRAM_NOT_FOUND`. Presence checks use metadata. |
| Configuration | The working settings copy passes five declared checks. | The invalid settings include an inverted integer bound and produce `INTEGER_ORDER_VIOLATED`. |
| Workflow | The declared plan lists `sample_check` as eligible and `sample_package` as waiting. | A missing dependency gives `PREREQUISITE_NOT_FOUND` and an empty eligible list. The exercise executes no tasks. |

## Connect the tools in a project

Verify each ZIP's SHA-256 pin before extracting it into a fresh directory.
Use `Get-FileHash -Algorithm SHA256` on Windows or `sha256sum` on Ubuntu.
The [catalog JSON](https://theoutlandsdev.github.io/outlands-public-tools/tool-catalog.json)
and [install plan](../install-plan.json) expose the same pins, command
arguments, and expected exits under `project_quickstart`.

| Command | How to read the result |
| --- | --- |
| `python -B workspace.py --root PRIVATE_PARENT --name PROJECT_NAME --source INPUT` | Exit 0 returns `PLAN_ONLY`. Add `--create` only when ready to write a new workspace. Exit 2 means refusal or failure. |
| `python -B environment_check.py --contract PREREQUISITES.json --root WORKSPACE --program-dir PROGRAM_DIRECTORY` | Exit 0 means all declared prerequisites are present. Exit 1 requires review, and exit 2 indicates an error. A program candidate is evidence of presence. Check compatibility separately when needed. |
| `python -B config_check.py --contract SETTINGS_CONTRACT.json --settings WORKING_SETTINGS` | Exit 0 means the supplied settings met the declared constraints. Exit 1 requires review, and exit 2 indicates an error. |
| `python -B workflow_check.py --plan TASK_PLAN.json` | Exit 0 reports a consistent declaration. Exit 1 requires review, and exit 2 indicates an error. Read `eligible_next_ids` as a review result. |

Keep real inputs and reports private. Use the workspace plan, prerequisite
result, and configuration result to decide when to mark your preflight task
complete. Any task execution needs a separate decision.
