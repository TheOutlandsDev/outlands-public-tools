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
PACKAGE = 'sql-bigint-capture-archive-verifier'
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
    'tests/test_bigint_archive.py::BigintArchiveTests::test_typed_rows_keep_null_empty_and_exact_signed_int64',
    'tests/test_bigint_archive.py::BigintArchiveTests::test_previous_capture_rehydrates_integer_and_nullmap_from_checked_csv',
    'tests/test_bigint_archive.py::BigintArchiveTests::test_fresh_adapter_capture_mode_is_narrowly_allowlisted',
    'tests/test_bigint_archive.py::BigintArchiveTests::test_previous_capture_rejects_tampered_provenance_and_raw_bytes',
    'tests/test_bigint_archive.py::BigintArchiveTests::test_previous_capture_rejects_noncanonical_bigint_even_when_hash_is_updated',
    'tests/test_bigint_archive.py::BigintArchiveTests::test_previous_capture_enforces_size_path_and_nullmap_gates',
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
assert proof.subtests == 5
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
    import shutil

    probe = workspace / 'cli-probe'
    probe.mkdir()
    script = probe / 'sql_bigint_capture_archive.py'
    source_bytes = (source / script.name).read_bytes()
    script.write_bytes(source_bytes)
    examples = probe / 'examples'
    shutil.copytree(source / 'examples', examples)
    contract_path = examples / 'contract.json'
    prior = examples / 'prior_capture'
    adapter = examples / 'adapter_capture'
    shutil.copytree(prior, adapter)
    manifest = json.loads((prior / 'manifest.json').read_bytes())
    contract = json.loads(contract_path.read_bytes())
    raw = (prior / 'raw.csv').read_bytes()
    guard = """
import runpy
import sys

def deny_network(event, args):
    if event.startswith("socket."):
        raise SystemExit("Unexpected network access")

sys.addaudithook(deny_network)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""

    def check(folder=prior, *, mode='prior', status=0, stage=None, guarded=False):
        snapshot = {p.relative_to(probe): digest(p) for p in probe.rglob('*') if p.is_file()}
        command = [python, '-I', '-B', '-W', 'error']
        if guarded:
            command.extend(['-c', guard])
        command.extend([script, '--contract', contract_path, '--manifest', folder / 'manifest.json', '--mode', mode])
        result = run(command, cwd=probe, expected=status)
        assert {p.relative_to(probe): digest(p) for p in probe.rglob('*') if p.is_file()} == snapshot
        assert script.read_bytes() == source_bytes
        assert not result.stderr
        assert all(value not in result.stdout for value in ('DEMO-M001', 'demo-server', 'DEMO-DATABASE', 'FICTIONAL-PRIVATE', str(probe)))
        report = json.loads(result.stdout)
        if status == 0:
            assert report == {
                'status': 'verified',
                'manifest_sha256': digest(folder / 'manifest.json').upper(),
                'raw_csv_sha256': digest(folder / 'raw.csv').upper(),
                'row_count': 9, 'columns': manifest['columns'], 'null_cell_count': 1,
                'previous_type_metadata_available': False,
            }
        elif status == 1:
            assert report == {'status': 'rejected', 'category': 'previous_evidence',
                              'stage': stage, 'reason': 'invalid'}
        else:
            assert report == {'status': 'invalid_contract'}
        return report

    def write_manifest(**fields):
        (prior / 'manifest.json').write_bytes(json.dumps({**manifest, **fields}).encode('utf-8'))

    def with_cell(row_index, column_index, value):
        rows = list(csv.reader(io.StringIO(raw.decode('utf-8'), newline='')))
        rows[row_index + 1][column_index] = value
        output = io.StringIO(newline='')
        csv.writer(output).writerows(rows)
        edited = output.getvalue().encode('utf-8')
        (prior / 'raw.csv').write_bytes(edited)
        write_manifest(raw_csv_sha256=hashlib.sha256(edited).hexdigest().upper())

    verified = check(guarded=True)
    assert check() == verified
    check(adapter, mode='adapter')
    check(adapter, status=1, stage='manifest_read')
    check(prior, mode='adapter', status=1, stage='manifest_read')

    (prior / 'raw.csv').write_bytes(raw + b'FICTIONAL-PRIVATE')
    check(status=1, stage='raw_hash')
    (prior / 'raw.csv').write_bytes(raw)

    for value in ('01', '-0', '+1', '9223372036854775808', '-9223372036854775809'):
        with_cell(0, 1, value)
        check(status=1, stage='typed_rows')
    for value in ('9223372036854775807', '-9223372036854775808'):
        with_cell(0, 1, value)
        check()
    (prior / 'raw.csv').write_bytes(raw)

    for nulls in ([[0, 2]], [[0, 3], [0, 3]], [[9, 3]], [[True, 3]]):
        write_manifest(null_cells=nulls)
        check(status=1, stage='nulls')
    with_cell(1, 3, 'FICTIONAL-PRIVATE-CHANGED-PAIR')
    check(status=1, stage='fixture_digest')
    (prior / 'raw.csv').write_bytes(raw)

    write_manifest(raw_csv_path='../raw.csv')
    check(status=1, stage='raw_path')
    write_manifest(source_sql_sha256='0' * 64)
    check(status=1, stage='source_hashes')
    write_manifest(actual_connection={'server_instance': 'FICTIONAL-PRIVATE', 'database': contract['database']})
    check(status=1, stage='identity')
    write_manifest()

    sql = examples / contract['source_sql']
    sql_bytes = sql.read_bytes()
    sql.write_bytes(sql_bytes + b'\n-- drift\n')
    check(status=2)
    sql.write_bytes(sql_bytes)
    contract_bytes = contract_path.read_bytes()
    contract_path.write_bytes(json.dumps({**contract, 'source_sql': '../query.sql'}).encode('utf-8'))
    check(status=2)
    contract_path.write_bytes(contract_bytes)
    check()

    return [
        'nine_row_archive_and_no_network_access',
        'strict_prior_and_adapter_mode',
        'noncanonical_bigint_rejected_with_updated_hash',
        'null_coordinates_and_independent_pair_digest',
        'archive_path_hash_and_identity_gates',
        'approved_source_drift_and_scope_refusal',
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
    print('SQL_BIGINT_CAPTURE_ARCHIVE_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
