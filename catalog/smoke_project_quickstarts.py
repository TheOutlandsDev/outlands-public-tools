"""Run the catalog's reviewed project examples against their pinned releases."""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile

from manage import GENERATED, ROOT, fetch


def run(argv, folder, scripts=None, expected_code=0):
    command, *args = argv
    if scripts:
        suffix = '.exe' if os.name == 'nt' else ''
        command = scripts / (command + suffix)
    elif command == 'python':
        command = sys.executable
    result = subprocess.run(
        [command, *args], cwd=folder, capture_output=True, encoding='utf-8',
        timeout=90, env={**os.environ, 'PYTHONUTF8': '1', 'PIP_NO_INDEX': '1',
                         'PIP_DISABLE_PIP_VERSION_CHECK': '1', 'PIP_CONFIG_FILE': os.devnull},
    )
    if result.returncode != expected_code:
        raise ValueError(f'{argv[0]} exited {result.returncode}: {result.stderr or result.stdout}')
    return result.stdout


def verify_example(tool_id, quickstart, folder):
    asset, setup, example = (quickstart[key] for key in ('asset', 'setup', 'example'))
    scripts = None
    if asset['kind'] == 'wheel':
        run(['python', '-m', 'venv', '.venv'], folder)
        scripts = folder / '.venv' / ('Scripts' if os.name == 'nt' else 'bin')
        (folder / setup['requirements_file']).write_text(setup['requirement'] + '\n', encoding='utf-8')
        run(setup['argv'], folder, scripts)
    else:
        raw = fetch(asset['url'])
        if hashlib.sha256(raw).hexdigest() != asset['sha256']:
            raise ValueError(f'Unexpected release digest for {tool_id}')
        with ZipFile(io.BytesIO(raw)) as archive:
            archive.extractall(folder)
        folder = folder / setup['working_directory']

    if prepare := example.get('prepare_argv'):
        run(prepare, folder, scripts)
    expected = example['expected']
    stdout = run(example['argv'], folder, scripts, expected['exit_code'])
    if 'stdout_json' in expected:
        data = json.loads(stdout)
        if any(data.get(key) != value for key, value in expected['stdout_json'].items()):
            raise ValueError(f'Unexpected JSON from {tool_id}: {stdout}')
    elif expected['stdout_contains'] not in stdout:
        raise ValueError(f'Expected preview message from {tool_id}')

    if tool_id == 'model-capability-checker':
        fixture_path = ROOT / 'tools/model-capability-checker/examples/input.json'
        api = quickstart['interface']['python_api']
        module, function = api.split('(', 1)[0].rsplit('.', 1)
        check = (f'from {module} import {function}; from pathlib import Path; import sys; '
                 f'print({function}(Path(sys.argv[1]).read_bytes())["status"])')
        if run(['python', '-c', check, str(fixture_path)], folder, scripts).strip() != 'PASS':
            raise ValueError('The installed Python API did not pass its fictional example')
    elif tool_id == 'safe-file-mover':
        demo = folder / 'mover-demo'
        if ((demo / 'fictional.txt').read_bytes() != b'Fictional sample'
            or list((demo / 'destination').iterdir()) or (demo / 'state').exists()):
            raise ValueError('Safe File Mover preview changed the fictional fixture')
    elif tool_id == 'sql-discovery-capture-replay':
        command = example['argv'][:3]
        failed = run([*command, 'leaf-failed', '--output-dir', 'failed-evidence'], folder,
                     expected_code=1)
        reused = run(example['argv'], folder, expected_code=2)
        if (json.loads(failed)['status'] != 'failed'
            or json.loads(reused)['status'] != 'output_unavailable'
            or not (folder / 'matched-evidence' / 'manifest.json').is_file()):
            raise ValueError('SQL Discovery replay did not preserve its reported exit behavior')


def main():
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    install_plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    quickstarts = {tool['id']: tool['project_quickstart'] for tool in catalog['tools']
                   if 'project_quickstart' in tool}
    plan_quickstarts = {tool['id']: tool['project_quickstart'] for tool in install_plan['tools']
                        if 'project_quickstart' in tool}
    if not quickstarts or quickstarts != plan_quickstarts:
        raise ValueError('Install plan and catalog quickstarts differ')
    # The mover refuses Windows short-name aliases and redirected path components.
    work_root = Path(gettempdir()).resolve(strict=True)
    for tool_id, quickstart in quickstarts.items():
        with TemporaryDirectory(prefix='outlands-quickstart-', dir=work_root) as directory:
            verify_example(tool_id, quickstart, Path(directory))
        print(f'PASS {tool_id}', flush=True)


if __name__ == '__main__':
    main()
