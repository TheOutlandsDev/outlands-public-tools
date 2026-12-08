"""Exercise pinned source ZIP cards and their workflow in a fresh environment."""

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile

from manage import GENERATED, ROOT, fetch
from smoke_project_quickstarts import run


def fetch_archives(cards, tools, work):
    archives = work / 'archives'
    archives.mkdir()
    pins = {}
    for tool in tools:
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
        if filename := setup.get('requirements_file'):
            lock = work / setup['working_directory'] / filename
            if sha256(lock.read_bytes()).hexdigest() != setup['requirements_sha256']:
                raise ValueError(f'Unexpected runtime lock for {tool}')
    return archives, pins


def install_runtimes(cards, work):
    runtimes = {}
    for recipe in cards.values():
        setup = recipe['setup']
        digest = setup.get('requirements_sha256')
        if digest is None or digest in runtimes:
            continue
        source = work / setup['working_directory']
        wheelhouse = work / f'wheels-{len(runtimes)}'
        run(['python', '-B', 'packaging/prepare_wheels.py', '--out', str(wheelhouse)], source)
        env = work / f'env-{len(runtimes)}'
        run(['python', '-m', 'venv', str(env)], work)
        scripts = env / ('Scripts' if os.name == 'nt' else 'bin')
        run([*setup['argv'], '--no-index', '--find-links', str(wheelhouse)], source, scripts)
        runtimes[digest] = scripts
    return runtimes


def verify_source_zip_workflow(name, guide, tools, expected_report, *, exercise_tool=None):
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    cards = {tool['id']: recipe for tool in catalog['tools']
             if (recipe := tool.get('project_quickstart')) and recipe.get('workflow_guide') == guide}
    installed = {tool['id']: tool.get('project_quickstart') for tool in plan['tools'] if tool['id'] in tools}
    if set(cards) != set(tools) or cards != installed:
        raise ValueError(f'{name} quickstarts differ between the catalog and install plan')

    with TemporaryDirectory(prefix='outlands-source-check-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
        work = Path(temp)
        archives, pins = fetch_archives(cards, tools, work)
        runtimes = install_runtimes(cards, work)
        for tool in tools:
            recipe = cards[tool]
            example = recipe['example']
            expected = example['expected']
            setup = recipe['setup']
            scripts = runtimes.get(setup.get('requirements_sha256'))
            cwd = work / setup['working_directory']
            if prepare := example.get('prepare_argv'):
                run(prepare, cwd, scripts)
            stdout = run(example['argv'], cwd, scripts, expected['exit_code'])
            if 'stdout_json' in expected:
                result = json.loads(stdout)
                if any(result.get(key) != value for key, value in expected['stdout_json'].items()):
                    raise ValueError(f'Unexpected JSON from {tool}: {stdout}')
            elif expected['stdout_contains'] not in stdout:
                raise ValueError(f'Expected output missing from {tool}')
            print(f'PASS {tool} source ZIP card', flush=True)

        if exercise_tool is None:
            scripts = next(iter(runtimes.values()), None)
        else:
            scripts = runtimes[cards[exercise_tool]['setup']['requirements_sha256']]
        script = (ROOT / guide).with_name('exercise.py')
        command = ['python', '-B', str(script), '--archives', str(archives)]
        result = json.loads(run(command, work, scripts))
        if result != dict(expected_report, archive_sha256=pins):
            raise ValueError(f'Unexpected {name} result: {result}')
        filename = next(iter(pins))
        with (archives / filename).open('ab') as archive:
            archive.write(b'changed test bytes')
        refused = json.loads(run(command, work, scripts, expected_code=2))
        if refused != {'status': 'ERROR', 'error': f'SHA-256 mismatch for {filename}'}:
            raise ValueError('The exercise did not refuse the changed tool ZIP')
        print(f'PASS {name} exercise, review cases, and changed ZIP refusal', flush=True)
