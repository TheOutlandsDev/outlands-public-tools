"""Validate the released source ZIP on a verified interpreter and a fresh test environment."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import stat
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = 'equipment-state-matrix-builder'
VERSION = '0.1.0'
ARCHIVE = f'{PACKAGE}-{VERSION}.zip'
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unpack(packages, workspace, reference):
    archive = packages / ARCHIVE
    build = json.loads((packages / 'build-manifest.json').read_bytes())
    assert build['schema'] == 1 and build['package'] == PACKAGE
    assert build['filename'] == ARCHIVE and build['version'] == VERSION
    assert isinstance(build['source_revision'], str)
    assert re.fullmatch('[0-9a-f]{40}', build['source_revision'])
    assert build['sha256'] == digest(archive) and build['bytes'] == archive.stat().st_size
    line = f"{build['sha256']}  {ARCHIVE}\n"
    assert (packages / 'SHA256SUMS.txt').read_bytes() == line.encode('ascii')
    assert packages.resolve() != reference.resolve(), 'Independent rebuild must use a separate directory'
    for filename in (ARCHIVE, 'build-manifest.json', 'SHA256SUMS.txt'):
        assert (packages / filename).read_bytes() == (reference / filename).read_bytes()

    workspace.mkdir()
    source = workspace / ARCHIVE.removesuffix('.zip')
    with zipfile.ZipFile(archive) as bundle:
        members = bundle.infolist()
        assert len({item.filename.casefold() for item in members}) == len(members) == build['files']
        assert 0 < len(members) < 100
        names = set()
        for item in members:
            name = item.filename
            parts = name.split('/')
            assert len(parts) > 1 and parts[0] == source.name
            assert str(PurePosixPath(name)) == name and all(part not in ('', '.', '..') for part in parts)
            assert ':' not in name and '\\' not in name and item.file_size < 1024 * 1024
            assert stat.S_ISREG(item.external_attr >> 16)
            names.add('/'.join(parts[1:]))
        assert bundle.testzip() is None
        bundle.extractall(workspace)
    return build, source, names


def check_interpreter(receipt):
    sdk = json.loads(receipt.read_bytes())
    lock = json.loads((ROOT / 'PYTHON-LOCK.json').read_bytes())
    minor = f'{sys.version_info.major}.{sys.version_info.minor}'
    pin = lock['python_archives'][sys.platform][minor]
    assert sdk['status'] == 'PASS' and sdk['archive'] == pin
    assert sdk['platform'] == sys.platform and sdk['python_version'] == platform.python_version() == pin['python']
    assert sdk['python_lock_sha256'] == digest(ROOT / 'PYTHON-LOCK.json')
    assert sdk['preparation_helper_sha256'] == digest(ROOT / 'packaging/prepare_python.py')
    assert sdk['executable_sha256'] == digest(Path(sys._base_executable))
    return sdk



ORIGINAL_TESTS = {
    "tests/test_equipment_matrix.py::EquipmentStateMatrixTests::test_assembles_overlayed_artifacts_and_manifest_with_temp_warning",
    "tests/test_equipment_matrix.py::EquipmentStateMatrixTests::test_missing_state_shell_result_set_fails",
    "tests/test_equipment_matrix.py::EquipmentStateMatrixTests::test_duplicate_shell_chamber_fails",
}


def installed_versions(run, python, prefix):
    code = """
from importlib.metadata import distributions
import json
from pathlib import Path
import sys

assert Path(sys.prefix).resolve() == Path(sys.argv[1]).resolve()
assert sys.prefix != sys.base_prefix
print(json.dumps({d.metadata['Name'].lower().replace('_', '-'): d.version for d in distributions()}))
"""
    result = run([python, '-I', '-B', '-W', 'error', '-c', code, prefix])
    assert not result.stderr
    return json.loads(result.stdout)


def install_offline(run, python, source, prefix, wheels, selected, requirement, expected):
    report = prefix / f'{requirement}-pip-private.json'
    run([python, '-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check', 'install',
         '--no-index', '--find-links', wheels, '--only-binary=:all:', '--require-hashes',
         '--no-deps', '--no-cache-dir', '--report', report, '-r', source / f'requirements-{requirement}.txt'])
    from urllib.parse import urlsplit
    from urllib.request import url2pathname

    receipt = json.loads(report.read_bytes())
    added = set()
    for item in receipt['install']:
        name = item['metadata']['name'].lower().replace('_', '-')
        pin = selected[name]
        download = item['download_info']
        uri = urlsplit(download['url'])
        assert name not in added and item['metadata']['version'] == pin['version']
        assert uri.scheme == 'file' and not uri.netloc and not uri.query and not uri.fragment
        assert Path(url2pathname(uri.path)).resolve() == (wheels / pin['filename']).resolve()
        assert download['archive_info']['hashes']['sha256'] == pin['sha256']
        added.add(name)
    assert added == set(expected)
    run([python, '-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check', 'check'])


def verify_installs(run, python, prefix, bootstrap, selected, names):
    expected = dict(bootstrap)
    expected.update({name: selected[name]['version'] for name in names})
    assert installed_versions(run, python, prefix) == expected


def run_tests(run, python, source):
    code = """
import json
from pathlib import Path
import sys

import pytest


class Evidence:
    def __init__(self):
        self.collected = []
        self.passed = []
        self.subtests = 0
        self.problem = False

    def pytest_collection_finish(self, session):
        self.collected = [item.nodeid for item in session.items]

    def pytest_runtest_logreport(self, report):
        if report.failed or report.skipped or hasattr(report, 'wasxfail'):
            self.problem = True
        elif report.when == 'call' and report.passed:
            if isinstance(report, pytest.SubtestReport):
                self.subtests += 1
            else:
                self.passed.append(report.nodeid)


source = Path(sys.argv[1])
sys.path.insert(0, str(source))
proof = Evidence()
exit_code = pytest.main(['-q', '-p', 'no:cacheprovider', 'tests'], plugins=[proof])
assert exit_code == 0 and not proof.problem
assert sorted(proof.collected) == sorted(proof.passed)
assert proof.subtests == 0
print(json.dumps({'test_ids': sorted(proof.passed), 'subtests': proof.subtests}))
"""
    result = run([python, '-I', '-B', '-W', 'error', '-c', code, source], cwd=source)
    assert not result.stderr
    evidence = json.loads(result.stdout.strip().splitlines()[-1])
    identifiers = evidence['test_ids']
    assert len(identifiers) == len(ORIGINAL_TESTS)
    assert set(identifiers) == ORIGINAL_TESTS
    return identifiers, evidence['subtests']


def check_offline_cli(run, python, source, workspace):
    import copy
    import csv
    import io

    script = source / 'equipment_state_matrix_builder.py'
    probe = workspace / 'cli-probe'
    probe.mkdir()
    copied = probe / script.name
    copied.write_bytes(script.read_bytes())
    saved = source / 'examples/run'
    inputs = probe / 'saved'
    inputs.mkdir()
    manifest_file = inputs / 'manifest.json'
    active_name, shell_name = '01_active.csv', '02_shell.csv'
    active_csv = (saved / active_name).read_bytes()
    shell_csv = (saved / shell_name).read_bytes()
    source_manifest = json.loads((saved / 'manifest.json').read_bytes())

    def snapshot(folder):
        return {file.name: digest(file) for file in folder.iterdir()}

    def parse_csv(raw):
        with io.StringIO(raw.decode('utf-8-sig'), newline='') as stream:
            return list(csv.DictReader(stream))

    def encode_csv(rows):
        headers = list(parse_csv(active_csv)[0])
        with io.StringIO(newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=headers, lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)
            return stream.getvalue().encode()

    serial = 0
    def invoke(*, manifest=source_manifest, active=active_csv, shell=shell_csv,
               run_dir=inputs, dest=None, expected=0):
        nonlocal serial
        serial += 1
        dest = dest if dest is not None else probe / f'output-{serial}'
        before_dest = snapshot(dest) if dest.is_dir() else None
        manifest_file.write_bytes(manifest if isinstance(manifest, bytes) else json.dumps(manifest).encode())
        (inputs / active_name).write_bytes(active)
        (inputs / shell_name).write_bytes(shell)
        before_inputs = snapshot(inputs)
        result = run([python, '-I', '-B', '-W', 'error', copied, '--run-dir', run_dir,
                      '--output-dir', dest], cwd=probe, expected=expected)
        assert snapshot(inputs) == before_inputs and copied.read_bytes() == script.read_bytes()
        assert all(value not in result.stdout + result.stderr for value in (
            'Traceback', 'DO-NOT-ECHO', 'DEMO-LOT-01', str(inputs), str(dest),
        ))
        if expected:
            assert not result.stdout
            assert result.stderr.strip() == 'Equipment matrix inputs or destination were rejected'
            if before_dest is None:
                assert not dest.exists()
            else:
                assert snapshot(dest) == before_dest
            return
        assert not result.stderr
        report = json.loads(result.stdout)
        assert report == json.loads((dest / 'refresh_manifest.json').read_bytes())
        assert set(snapshot(dest)) == set(report['processed_artifacts'].values())
        assert report['raw_artifacts'] == {'probe_manifest': 'manifest.json', 'active_rows': active_name, 'state_shell': shell_name}
        return dest, report

    output, report = invoke()
    assert report['status'] == 'ok_with_warnings'
    assert report['warnings'] == {'missing_required_temp': 2, 'missing_process_time': 0}
    assert report['row_counts'] == {
        'active_rows': 2, 'state_shell': 9, 'loader_matrix': 9, 'alpha_loader_state': 5,
        'beta_loader_state': 4, 'process_time_reference': 2,
    }
    matrix = parse_csv((output / 'loader_matrix.csv').read_bytes())
    assert [row['chamber_id'] for row in matrix] == [
        'CELL01', 'CELL02', 'CELL03', 'CELL04', 'CELL05', 'CELL06-A', 'CELL06-B', 'CELL06-C', 'CELL06-D',
    ]
    assert matrix[0]['lot'] == 'DEMO-LOT-01' and matrix[2]['lot'] == 'DEMO-LOT-02'
    assert matrix[7]['state'] == 'down' and matrix[7]['chamber_number'] == '3'

    active = parse_csv(active_csv)
    shell = parse_csv(shell_csv)
    replacement = {**active[0], 'lot': 'Example replacement'}
    identical_process = {**active[1], **{key: active[0][key] for key in (
        'tool_family', 'modality', 'step_name', 'recipe', 'required_temp_c', 'process_time_hr',
    )}}
    changed, changed_report = invoke(active=encode_csv([*active, replacement, identical_process]))
    assert parse_csv((changed / 'loader_matrix.csv').read_bytes())[0]['lot'] == 'Example replacement'
    assert changed_report['row_counts']['process_time_reference'] == 1
    _, shell_only = invoke(active=encode_csv([]))
    assert shell_only['status'] == 'ok' and shell_only['row_counts']['loader_matrix'] == 9
    assert not shell_only['row_counts']['process_time_reference']

    invoke(manifest={'result_sets': [source_manifest['result_sets'][0]]}, expected=2)
    invoke(shell=encode_csv([*shell, shell[0]]), expected=2)
    invoke(shell=encode_csv([*shell, {**shell[0], 'chamber_id': 'CELL01'}]), expected=2)
    invoke(active=encode_csv([*active, {**active[0], 'chamber_id': 'DO-NOT-ECHO'}]), expected=2)
    invoke(shell=encode_csv([{**shell[0], 'chamber_id': ''}, *shell[1:]]), expected=2)

    labeled = {'result_sets': [{'csv_path': shell_name}, {'csv_path': active_name}]}
    assert invoke(manifest=labeled)[1]['row_counts'] == report['row_counts']
    spelled_inputs = inputs / '..' / inputs.name
    absolute_manifest = {'result_sets': [
        {'csv_path': str(spelled_inputs / name)} for name in (shell_name, active_name)
    ]}
    assert invoke(manifest=absolute_manifest, run_dir=spelled_inputs)[1]['row_counts'] == report['row_counts']
    invoke(manifest=absolute_manifest, expected=2)
    outside = probe / 'DO-NOT-ECHO.csv'
    outside.write_bytes(shell_csv)
    for relative in ('../DO-NOT-ECHO.csv', str(outside), 'nested/02_shell.csv'):
        altered = copy.deepcopy(source_manifest)
        altered['result_sets'][1]['csv_path'] = relative
        invoke(manifest=altered, expected=2)
    assert outside.read_bytes() == shell_csv

    for invalid in (b'{"result_sets":[],"result_sets":[]}', b'\xff', b' ' * 65_537):
        invoke(manifest=invalid, expected=2)
    invoke(active=b'chamber_id,chamber_id\nCELL_01,CELL_02\n', expected=2)
    invoke(active=b'chamber_id,state\nCELL_01,idle,extra\n', expected=2)
    invoke(active=b'chamber_id,state\nCELL_01\n', expected=2)
    existing = probe / 'existing'
    existing.mkdir()
    (existing / 'keep.txt').write_text('leave this unchanged', encoding='utf-8')
    invoke(dest=existing, expected=2)
    invoke(dest=probe / 'missing-parent' / 'output', expected=2)
    invoke()

    # Simulate an output I/O failure after earlier files have been opened.
    failure_code = """
import importlib.util
from pathlib import Path
import sys
from unittest.mock import patch

script, input_dir, output_dir = map(Path, sys.argv[1:])
spec = importlib.util.spec_from_file_location('matrix_builder', script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
original_open = Path.open

def open_with_failure(self, *args, **kwargs):
    if self.name == 'process_time_reference.csv' and self.parent == output_dir:
        raise OSError('simulated output error')
    return original_open(self, *args, **kwargs)

with patch.object(Path, 'open', open_with_failure):
    try:
        module.assemble_artifacts(input_dir, output_dir)
    except OSError:
        assert not output_dir.exists()
    else:
        raise AssertionError('expected OSError')
"""
    before_inputs = snapshot(inputs)
    failed_output = probe / 'failed-output'
    failure = run([python, '-I', '-B', '-W', 'error', '-c', failure_code, copied, inputs, failed_output], cwd=probe)
    assert not failure.stdout and not failure.stderr
    assert not failed_output.exists() and snapshot(inputs) == before_inputs
    return [
        'nine_chamber_matrix_roster_order_and_family_exports',
        'active_overlay_last_row_and_process_time_deduplication',
        'missing_temperature_warnings_and_inactive_roster',
        'missing_roster_duplicate_and_unknown_chamber_refusal',
        'manifest_role_classification_and_sibling_paths',
        'malformed_inputs_and_existing_output_refusal',
        'rollback_after_output_failure_and_unchanged_sources',
    ]



def qualify(packages, workspace, report, receipt, reference):
    if not __debug__:
        raise RuntimeError('Qualification requires assertions')
    workspace = workspace.resolve()
    sdk = check_interpreter(receipt)
    build, source, names = unpack(packages, workspace, reference)
    before_source = {name: digest(source / name) for name in names}
    env = {name: value for name, value in os.environ.items()
           if not name.upper().startswith(('PYTHON', 'PYTEST_', 'PIP_', 'LD_', 'DYLD_'))}
    env.update(PYTHONUTF8='1', PYTHON_COLORS='0', NO_COLOR='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')

    def run(args, *, cwd=workspace, expected=0):
        result = subprocess.run(list(map(str, args)), cwd=cwd, env=env,
                                capture_output=True, encoding='utf-8', timeout=180)
        if result.returncode != expected:
            (workspace / 'qualification-private.log').write_text(result.stdout + result.stderr, encoding='utf-8')
            raise RuntimeError(f'Qualification command exited {result.returncode}, expected {expected}')
        return result

    wheels = workspace / 'wheels'
    selected = json.loads(run([sys.executable, '-I', '-B', source / 'packaging/prepare_wheels.py',
                               '--out', wheels]).stdout)
    assert {path.name for path in wheels.iterdir()} == {pin['filename'] for pin in selected.values()}
    assert all(digest(wheels / pin['filename']) == pin['sha256'] for pin in selected.values())
    prefix = workspace / 'venv'
    run([sys.executable, '-I', '-B', '-m', 'venv', prefix])
    python = prefix / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    bootstrap = installed_versions(run, python, prefix)
    assert 'pip' in bootstrap and bootstrap.keys() <= {'pip', 'setuptools'}

    verify_installs(run, python, prefix, bootstrap, selected, ())
    cli_checks = check_offline_cli(run, python, source, workspace)
    install_offline(run, python, source, prefix, wheels, selected, 'test', selected.keys())
    verify_installs(run, python, prefix, bootstrap, selected, selected.keys())
    test_ids, subtests = run_tests(run, python, source)

    run([sys.executable, '-I', '-B', source / 'source_check.py'])
    assert {p.relative_to(source).as_posix() for p in source.rglob('*') if p.is_file()} == names
    assert {name: digest(source / name) for name in names} == before_source
    assert all(digest(wheels / pin['filename']) == pin['sha256'] for pin in selected.values())
    evidence = dict(
        status='PASS', package=PACKAGE, version=VERSION, platform=sys.platform, python=platform.python_version(),
        source_revision=build['source_revision'], zip_sha256=build['sha256'], zip_bytes=build['bytes'],
        archive_members=build['files'], source_manifest_sha256=digest(source / 'SOURCE-MANIFEST.json'),
        original_test_functions=len(ORIGINAL_TESTS), original_test_cases=len(ORIGINAL_TESTS), passed=len(test_ids), failures=0, errors=0, skipped=0,
        test_ids=test_ids, original_subtests_passed=subtests, cli_checks=cli_checks, synthetic_samples=True, live_activity_checks_used=False,
        runtime_dependencies=[], dependencies=selected, test_runner='pytest',
        dependency_wheel_lock_sha256=digest(source / 'WHEEL-LOCK.json'), pip_version=bootstrap['pip'],
        offline_wheel_install=True, fresh_extraction=True, fresh_venv=True,
        source_bytes_unchanged=True, independent_rebuild_verified=True, python_sdk=sdk,
    )
    with report.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(evidence, indent=2) + '\n')
    print('EQUIPMENT_STATE_MATRIX_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
