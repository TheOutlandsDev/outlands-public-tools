"""Qualify a fictional workspace, its prerequisites, settings, and task plan offline."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile


ARCHIVES = {
    'project-workspace-0.1.0.zip': 'ea50039b29aacf0f9af76c616dae37a92d6ee62d447455960c59991d82a10998',
    'environment-contract-checker-0.1.0.zip': '90f2a9dade3e18dc6858e73d720c0ecfe1e93c03156c869bcd9862e6b8aaedcb',
    'configuration-contract-checker-0.1.0.zip': 'd84a1ca77b6bc9d2ef56a316692c3907ac97bd39eaea16738fe11bad931135b3',
    'workflow-plan-checker-0.1.0.zip': 'a9b438403dd562913e6d79a5a8ec81abec1ac560473ea3744692716466e41e6e',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verified_archives(directory):
    limit = 2 * 1024 * 1024
    verified = {}
    for name, digest in ARCHIVES.items():
        try:
            with (directory / name).open('rb') as source:
                data = source.read(limit + 1)
        except OSError:
            raise ValueError(f'Unable to read {name}') from None
        require(len(data) <= limit and sha256(data).hexdigest() == digest,
                f'SHA-256 mismatch for {name}')
        verified[name] = data
    return verified


def run(folder, *argv, expected=0):
    proc = subprocess.run([sys.executable, '-B', *map(str, argv)], cwd=folder,
                          stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', timeout=60)
    require(proc.returncode == expected and not proc.stderr,
            f'{argv[0]} expected exit {expected}, got {proc.returncode}: {proc.stdout[:240]}')
    return json.loads(proc.stdout)


def exercise(work, archives):
    # All bytes matched the fixed release hashes before extraction.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    workspace = work / 'project-workspace-0.1.0'
    environment = work / 'environment-contract-checker-0.1.0'
    configuration = work / 'configuration-contract-checker-0.1.0'
    workflow = work / 'workflow-plan-checker-0.1.0'
    inputs = {path: path.read_bytes() for tool in (environment, configuration, workflow)
              for path in (tool / 'examples').glob('*.json')}

    source = configuration / 'examples/valid-settings.json'
    staged = work / 'fictional-project'
    workspace_args = ('workspace.py', '--root', work, '--name', staged.name, '--source', source)
    plan = run(workspace, *workspace_args)
    require(plan['status'] == 'PLAN_ONLY' and plan['source_selected'] is True and not staged.exists(),
            'The workspace preview wrote a destination')
    created = run(workspace, *workspace_args, '--create')
    require(created == {'status': 'WORKSPACE_CREATED', 'source_verified': True},
            'Workspace did not create a verified intake copy')
    original, working = staged / 'original/intake.bin', staged / 'working/intake.bin'
    metadata_path = staged / 'original/SOURCE.json'
    metadata = json.loads(metadata_path.read_bytes())
    require(original.read_bytes() == working.read_bytes() == inputs[source]
            and metadata == {'size': len(inputs[source]), 'sha256': sha256(inputs[source]).hexdigest()},
            'Intake bytes or source manifest differ')
    replacement = configuration / 'examples/invalid-settings.json'
    blocked = run(workspace, *workspace_args[:-1], replacement, '--create', expected=2)
    require(blocked == {'status': 'ERROR', 'code': 'WORKSPACE_INPUT_OR_OUTPUT_ERROR'},
            'The existing workspace was not refused')
    inputs.update({original: inputs[source], working: inputs[source], metadata_path: metadata_path.read_bytes()})

    fixture = work / 'environment-fixture'
    generated = run(environment, 'examples/make_fixture.py', '--destination', fixture)
    require(generated['fixture_executed'] is False, 'The environment fixture was executed')
    contract = work / 'project-prerequisites.json'
    contract.write_text(json.dumps({'schema_version': 1, 'requirements': [
        {'id': 'intake_copy', 'kind': 'file', 'path': 'original/intake.bin'},
        {'id': 'working_folder', 'kind': 'directory', 'path': 'working'},
        {'id': 'sample_program', 'kind': 'program', 'name': 'fictional-tool'},
    ]}), encoding='utf-8')
    inputs[contract] = contract.read_bytes()
    env_args = ('environment_check.py', '--contract', contract, '--root', staged, '--program-dir')
    present = run(environment, *env_args, fixture / 'programs')
    missing = run(environment, *env_args, fixture / 'workspace', expected=1)
    require(present['status'] == 'ALL_PRESENT' and present['counts']['present'] == 3
            and missing['status'] == 'REVIEW_REQUIRED' and missing['counts']['missing'] == 1
            and any(row['id'] == 'sample_program' and row['evidence'] == 'PROGRAM_NOT_FOUND'
                    for row in missing['checks'])
            and present['programs_executed'] is missing['programs_executed'] is False,
            'The environment did not distinguish present and missing prerequisites')

    config_args = ('config_check.py', '--contract', 'examples/contract.json', '--settings')
    valid = run(configuration, *config_args, working)
    invalid = run(configuration, *config_args, 'examples/invalid-settings.json', expected=1)
    require(valid['status'] == 'NO_DECLARED_VIOLATIONS' and valid['counts']['passed'] == 5
            and invalid['status'] == 'REVIEW_REQUIRED' and invalid['counts']['failed'] == 3
            and any(row['id'] == 'sample_order' and row['evidence'] == 'INTEGER_ORDER_VIOLATED'
                    for row in invalid['checks']),
            'The configuration checks did not distinguish valid and inverted settings')

    steps = run(workflow, 'workflow_check.py', '--plan', 'examples/valid-plan.json')
    broken = run(workflow, 'workflow_check.py', '--plan', 'examples/missing-prerequisite.json', expected=1)
    require(steps['status'] == 'DECLARED_PLAN_CONSISTENT'
            and steps['eligible_next_ids'] == ['sample_check'] and steps['waiting_ids'] == ['sample_package']
            and broken['status'] == 'REVIEW_REQUIRED'
            and broken['declared_order'] == broken['eligible_next_ids'] == broken['waiting_ids'] == []
            and any('PREREQUISITE_NOT_FOUND' in row['issues'] for row in broken['tasks'])
            and steps['execution_performed'] is broken['execution_performed'] is False,
            'The workflow did not distinguish eligible and broken task plans')
    require(all(path.read_bytes() == data for path, data in inputs.items()), 'An input or retained copy changed')

    return {
        'status': 'PASS',
        'archive_sha256': {name: sha256(data).hexdigest() for name, data in archives.items()},
        'workspace': {'preview_write_free': True, 'copies_verified': True, 'overwrite_refused': True},
        'environment': {'present': present['counts']['present'], 'missing': 'PROGRAM_NOT_FOUND'},
        'configuration': {'passed': valid['counts']['passed'], 'invalid': 'INTEGER_ORDER_VIOLATED'},
        'workflow': {'eligible': steps['eligible_next_ids'], 'waiting': steps['waiting_ids'],
                     'broken': 'PREREQUISITE_NOT_FOUND', 'broken_eligible': broken['eligible_next_ids']},
        'tasks_executed': False, 'input_bytes_preserved': True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', required=True, type=Path, help='Directory containing the four published ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-project-setup-',
                                dir=Path(gettempdir()).resolve(strict=True)) as folder:
            report = exercise(Path(folder), archives)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
