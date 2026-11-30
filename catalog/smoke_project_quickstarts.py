"""Run the catalog's reviewed project examples against their pinned releases."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile

from manage import GENERATED, ROOT, fetch


MODEL_ROUTING_TAG = 'model-routing-wheels-v1.0.0'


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

    if asset['tag'] == MODEL_ROUTING_TAG:
        api = quickstart['interface']['python_api']
        module, function = api.split('(', 1)[0].rsplit('.', 1)
        package = module.rsplit('.', 1)[0]
        check = ('from importlib.resources import files; from pathlib import Path; import json; '
                 f'from {module} import {function}; '
                 f"raw = files('{package}').joinpath('examples', 'input.json').read_bytes(); "
                 f"Path('input.json').write_bytes(raw); print(json.dumps({function}(raw)))")
        api_output = run(['python', '-c', check], folder, scripts)
        cli_output = run(['python', '-m', module, '--input', 'input.json'], folder, scripts)
        if json.loads(api_output) != data or json.loads(cli_output) != data:
            raise ValueError(f'The installed demo, API and CLI reports differ for {tool_id}')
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


def verify_model_routing_workflow(quickstarts, folder):
    source = ROOT / 'integrations/model-routing'
    requirements = 'requirements-project.txt'
    script = 'workflow_example.py'
    pins = (source / requirements).read_text(encoding='utf-8').splitlines()
    reviewed_pins = {entry['setup']['requirement'] for entry in quickstarts.values()}
    if len(pins) != 4 or set(pins) != reviewed_pins:
        raise ValueError('Model Routing project pins differ from the four catalog quickstarts')
    for filename in (requirements, script):
        shutil.copyfile(source / filename, folder / filename)
    run(['python', '-m', 'venv', '.venv'], folder)
    scripts = folder / '.venv' / ('Scripts' if os.name == 'nt' else 'bin')
    run(['python', '-m', 'pip', 'install', '--require-hashes', '--only-binary=:all:',
         '-r', requirements], folder, scripts)
    result = json.loads(run(['python', script], folder, scripts))
    expected = dict(status='PASS', stages=dict.fromkeys(('capabilities', 'route', 'fallback', 'receipts'), 'PASS'),
                    consistent_models=2, eligible_proposals=1, maximum_attempts=2,
                    recorded_attempts=2, recorded_terminal_status='succeeded')
    if any(result.get(key) != value for key, value in expected.items()) or len(result['plan_sha256']) != 64:
        raise ValueError(f'Unexpected Model Routing workflow report: {result}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-routing-only', action='store_true')
    opts = parser.parse_args()
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    install_plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    quickstarts = {tool['id']: tool['project_quickstart'] for tool in catalog['tools']
                   if 'project_quickstart' in tool}
    plan_quickstarts = {tool['id']: tool['project_quickstart'] for tool in install_plan['tools']
                        if 'project_quickstart' in tool}
    if not quickstarts or quickstarts != plan_quickstarts:
        raise ValueError('Install plan and catalog quickstarts differ')
    model_routing = {tool_id: entry for tool_id, entry in quickstarts.items()
                     if entry['asset']['tag'] == MODEL_ROUTING_TAG}
    selected = model_routing if opts.model_routing_only else quickstarts
    # The mover refuses Windows short-name aliases and redirected path components.
    work_root = Path(gettempdir()).resolve(strict=True)
    for tool_id, quickstart in selected.items():
        with TemporaryDirectory(prefix='outlands-quickstart-', dir=work_root) as directory:
            verify_example(tool_id, quickstart, Path(directory))
        print(f'PASS {tool_id}', flush=True)
    with TemporaryDirectory(prefix='outlands-routing-project-', dir=work_root) as directory:
        verify_model_routing_workflow(model_routing, Path(directory))
    print('PASS Model Routing project workflow', flush=True)


if __name__ == '__main__':
    main()
