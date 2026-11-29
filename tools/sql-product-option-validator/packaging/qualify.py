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
PACKAGE = 'sql-product-option-validator'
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
    'tests/test_product_options.py::ProductOptionTests::test_options_archived_before_membership_failure',
    'tests/test_product_options.py::ProductOptionTests::test_null_blank_and_duplicate_options_rejected_after_archive',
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
    import csv
    import io

    probe = workspace / 'cli-probe'
    probe.mkdir()
    script = probe / 'product_option_validator.py'
    script.write_bytes((source / script.name).read_bytes())
    fixture = probe / 'options.json'
    sample = json.loads((source / 'examples/accepted.json').read_bytes())

    def snapshot(folder):
        return {path.name: digest(path) for path in folder.iterdir()}

    def check(raw, destination, status=0, *, guarded=False):
        fixture.write_bytes(raw if isinstance(raw, bytes) else json.dumps(raw).encode())
        existing = snapshot(destination) if destination.exists() else None
        input_hash = digest(fixture)
        command = [python, '-I', '-B', '-W', 'error']
        if guarded:
            command.extend(['-c', """
import runpy
import sys

def deny_network(event, args):
    if event.startswith("socket."):
        raise SystemExit("Unexpected network access")

sys.addaudithook(deny_network)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""])
        result = run([*command, script, fixture, '--output-dir', destination], cwd=probe, expected=status)
        assert digest(fixture) == input_hash and script.read_bytes() == (source / script.name).read_bytes()
        assert 'PRIVATE-OPTION-MARKER' not in result.stdout + result.stderr
        assert str(fixture) not in result.stdout + result.stderr
        if status == 2:
            assert not result.stdout and result.stderr.strip() == 'invalid_input_or_output'
            if existing is None:
                assert not destination.exists()
            else:
                assert snapshot(destination) == existing
            return None
        assert not result.stderr
        assert set(snapshot(destination)) == {'product_options.csv', 'manifest.json'}
        archive = destination / 'product_options.csv'
        manifest = json.loads((destination / 'manifest.json').read_bytes())
        options = raw['options']
        assert manifest['raw_artifacts']['product_options'] == {
            'path': archive.name, 'sha256': digest(archive), 'row_count': len(options),
            'columns': ['Product'], 'null_cells_index_base': 0,
            'null_cells_data_rows_exclude_header': True,
            'null_cells': [[index, 0] for index, value in enumerate(options) if value is None],
        }
        with io.StringIO(archive.read_bytes().decode('utf-8'), newline='') as stream:
            assert list(csv.reader(stream)) == [['Product'], *[['' if value is None else value] for value in options]]
        return json.loads(result.stdout)

    accepted = probe / 'accepted'
    assert check(sample, accepted, guarded=True) == {
        'status': 'accepted', 'option_count': 2, 'detail_allowed': True,
    }
    repeat = probe / 'repeat'
    check(sample, repeat)
    assert snapshot(accepted) == snapshot(repeat)

    valid_text = {'options': ['Demo, Part', 'Demo\rPart', 'DEMO-A', 'demo-a'], 'requested_products': ['Demo\rPart', 'demo-a']}
    assert check(valid_text, probe / 'literal-values')['option_count'] == 4
    rejected_membership = {'status': 'rejected', 'category': 'product_membership', 'detail_allowed': False}
    assert check({**sample, 'requested_products': ['demo-a']}, probe / 'wrong-case', 1) == rejected_membership
    assert check({**sample, 'options': ['PRIVATE-OPTION-MARKER']}, probe / 'missing', 1) == rejected_membership

    rejected_options = {'status': 'rejected', 'category': 'product_options', 'detail_allowed': False}
    for index, values in enumerate((
        [], [None, *sample['options']], ['', *sample['options']], [' \t', *sample['options']],
        [sample['options'][0], *sample['options']], [None, '', *sample['options']],
    )):
        assert check({**sample, 'options': values}, probe / f'invalid-options-{index}', 1) == rejected_options

    check(sample, accepted, 2)
    fresh = probe / 'fresh'
    for invalid in (
        b'{"options":[],"options":[]}', b'\xff', b' ' * (1024 * 1024 + 1),
        {**sample, 'options': ['DEMO-A'] * 1001}, {**sample, 'options': [1]},
        {**sample, 'requested_products': []}, {**sample, 'requested_products': ['DEMO-A', 'DEMO-A']},
    ):
        check(invalid, fresh, 2)

    rollback = probe / 'rollback'
    before = sorted(path.name for path in probe.iterdir())
    code = """
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

module = runpy.run_path(sys.argv[1])
path_open = Path.open

def fail_manifest(path, mode="r", *args, **kwargs):
    if path.name == "manifest.json" and mode == "xb":
        assert (path.parent / "product_options.csv").is_file()
        raise OSError("Simulated write failure")
    return path_open(path, mode, *args, **kwargs)

with patch.object(Path, "open", fail_manifest):
    try:
        module["archive_and_validate_options"](["DEMO-A"], ["DEMO-A"], Path(sys.argv[2]))
    except OSError as exc:
        assert str(exc) == "Simulated write failure"
    else:
        raise AssertionError("Expected an evidence write failure")
"""
    run([python, '-I', '-B', '-W', 'error', '-c', code, script, rollback], cwd=probe)
    assert not rollback.exists() and sorted(path.name for path in probe.iterdir()) == before
    return [
        'deterministic_evidence_with_no_network_access',
        'exact_product_membership_and_csv_round_trip',
        'evidence_retained_before_membership_rejection',
        'null_blank_empty_and_duplicate_evidence_retained',
        'bounded_input_and_existing_output_refusal',
        'partial_evidence_rolled_back_on_write_failure',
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
    print('SQL_PRODUCT_OPTION_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
