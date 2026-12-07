"""Verify the WIP Planning cards and exercise against the published source ZIPs."""

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile

from manage import GENERATED, ROOT, fetch
from smoke_project_quickstarts import run


GUIDE = 'integrations/wip-planning/PROJECT-QUICKSTART.md'
TOOLS = ('wip-supply-normalizer', 'wip-kanban-assignment-checker',
         'multi-product-planning-coverage-checker', 'order-demand-wip-allocation-reporter')
EXPECTED = {
    'status': 'PASS',
    'wip': {'assignments': [['DEMO-01', 1, 12], ['DEMO-03', 1, 7]], 'normalized_total': 19},
    'coverage': {'open_demand': 18, 'missing_rules': ['DEMO-05'], 'unmapped': ['DEMO-UNKNOWN'],
                 'rejected_wip': 1, 'plans_generated': 0},
    'allocation': {'covered_by_due_date': [10, 2], 'uncovered': 6, 'filtered_coverage': 2,
                   'mismatch_exit_code': 2, 'database_writes': False},
}


def fetch_archives(cards, work):
    archives = work / 'archives'
    archives.mkdir()
    pins = {}
    for tool in TOOLS:
        asset, setup = (cards[tool][name] for name in ('asset', 'setup'))
        filename, digest = asset['filename'], asset['sha256']
        sums = fetch(asset['checksums_url'], maximum=64 * 1024).decode('utf-8-sig')
        if [digest, filename] not in [line.split() for line in sums.splitlines()]:
            raise ValueError(f'Published checksums disagree with the catalog for {tool}')
        raw = fetch(asset['url'], maximum=2 * 1024 * 1024)
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f'Unexpected release digest for {tool}')
        (archives / filename).write_bytes(raw)
        pins[filename] = digest
        with ZipFile(BytesIO(raw)) as archive:
            archive.extractall(work)
        lock = work / setup['working_directory'] / setup['requirements_file']
        if sha256(lock.read_bytes()).hexdigest() != setup['requirements_sha256']:
            raise ValueError(f'Unexpected runtime lock for {tool}')
    return archives, pins


def install_runtime(cards, work):
    first = cards[TOOLS[0]]['setup']
    if any(cards[tool]['setup']['requirements_sha256'] != first['requirements_sha256']
           or cards[tool]['setup']['argv'] != first['argv'] for tool in TOOLS):
        raise ValueError('The four cards must share the same runtime lock and install command')
    supply = work / first['working_directory']
    wheelhouse = work / 'wheelhouse'
    run(['python', '-B', 'packaging/prepare_wheels.py', '--out', str(wheelhouse)], supply)
    env = work / 'env'
    run(['python', '-m', 'venv', str(env)], work)
    scripts = env / ('Scripts' if os.name == 'nt' else 'bin')
    run([*first['argv'], '--no-index', '--find-links', str(wheelhouse)], supply, scripts)
    return scripts


def main():
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    cards = {tool['id']: recipe for tool in catalog['tools']
             if (recipe := tool.get('project_quickstart')) and recipe.get('workflow_guide') == GUIDE}
    installed = {tool['id']: tool.get('project_quickstart') for tool in plan['tools'] if tool['id'] in TOOLS}
    if set(cards) != set(TOOLS) or cards != installed:
        raise ValueError('WIP Planning quickstarts differ between the catalog and install plan')

    with TemporaryDirectory(prefix='outlands-wip-check-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
        work = Path(temp)
        archives, pins = fetch_archives(cards, work)
        scripts = install_runtime(cards, work)
        for tool in TOOLS:
            example = cards[tool]['example']
            expected = example['expected']
            cwd = work / cards[tool]['setup']['working_directory']
            result = json.loads(run(example['argv'], cwd, scripts, expected['exit_code']))
            if any(result.get(key) != value for key, value in expected['stdout_json'].items()):
                raise ValueError(f'Unexpected example result for {tool}: {result}')
            print(f'PASS {tool} source ZIP card', flush=True)

        script = ROOT / 'integrations/wip-planning/exercise.py'
        command = ['python', '-B', str(script), '--archives', str(archives)]
        result = json.loads(run(command, work, scripts))
        if result != dict(EXPECTED, archive_sha256=pins):
            raise ValueError(f'Unexpected WIP Planning result: {result}')
        filename = next(iter(pins))
        with (archives / filename).open('ab') as archive:
            archive.write(b'changed test bytes')
        refused = json.loads(run(command, work, scripts, expected_code=2))
        if refused != {'status': 'ERROR', 'error': f'SHA-256 mismatch for {filename}'}:
            raise ValueError('The exercise did not refuse the changed tool ZIP')
        print('PASS WIP Planning exercise, review cases, and changed ZIP refusal', flush=True)


if __name__ == '__main__':
    sys.exit(main())
