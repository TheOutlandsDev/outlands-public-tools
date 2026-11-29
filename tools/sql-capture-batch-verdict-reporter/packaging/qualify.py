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
PACKAGE = 'sql-capture-batch-verdict-reporter'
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
    'tests/test_batch_verdict.py::BatchVerdictTests::test_failed_first_capture_prevents_second_query_and_hides_error',
    'tests/test_batch_verdict.py::BatchVerdictTests::test_any_first_fixture_mismatch_stops_second_case',
    'tests/test_batch_verdict.py::BatchVerdictTests::test_boundary_distribution_failure_marks_batch_failed',
    'tests/test_batch_verdict.py::BatchVerdictTests::test_missing_first_fixture_result_does_not_pass',
    'tests/test_batch_verdict.py::BatchVerdictTests::test_summary_only_accepts_safe_aggregate_types',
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
assert proof.subtests == 3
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
    probe = workspace / 'cli-probe'
    probe.mkdir()
    script = probe / 'sql_capture_batch_verdict.py'
    source_bytes = (source / script.name).read_bytes()
    script.write_bytes(source_bytes)
    primary_path = probe / 'primary-fixture.json'
    boundary_path = probe / 'boundary-fixture.json'
    absent_path = probe / 'unopened-boundary.json'
    primary = json.loads((source / 'examples/primary.json').read_bytes())
    boundary = json.loads((source / 'examples/boundary.json').read_bytes())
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

    def payload(value):
        return value if isinstance(value, bytes) else json.dumps(value).encode('utf-8')

    def check(first, second, *, exit_code=0, guarded=False):
        first_bytes = payload(first)
        primary_path.write_bytes(first_bytes)
        if second is None:
            second_path = absent_path
        else:
            second_path = boundary_path
            second_bytes = payload(second)
            second_path.write_bytes(second_bytes)
        snapshot = {p.name: digest(p) for p in probe.iterdir()}
        command = [python, '-I', '-B', '-W', 'error']
        if guarded:
            command.extend(['-c', guard])
        result = run([*command, script, primary_path, second_path], cwd=probe, expected=exit_code)
        assert {p.name: digest(p) for p in probe.iterdir()} == snapshot
        assert script.read_bytes() == source_bytes
        combined = result.stdout + result.stderr
        assert 'FICTIONAL-PRIVATE' not in combined and str(probe) not in combined
        if exit_code == 2:
            assert not result.stdout and result.stderr.strip() == 'invalid_fixture'
            return None
        assert not result.stderr
        report = json.loads(result.stdout)
        assert set(report) == {'status', 'cases', 'parity_status'}
        assert report['status'] == ('completed' if exit_code == 0 else 'failed')
        assert report['parity_status'] == 'not_established'
        for case, label in zip(report['cases'], ('primary', 'boundary')):
            assert case['manifest_path'] == str(Path(label) / 'manifest.json')
            assert case['parity_status'] == 'not_established'
        return report['cases']

    def changed(fixture, **fields):
        return {**fixture, 'manifest': {**fixture['manifest'], **fields}}

    cases = check(primary, boundary, guarded=True)
    assert len(cases) == 2
    assert [case['fixture_projection_match'] for case in cases] == [True, None]
    assert [case['row_count'] for case in cases] == [7, 3]
    assert check(primary, boundary) == cases
    omitted_projection = {**boundary, 'manifest': {k: v for k, v in boundary['manifest'].items()
                                                  if k != 'fixture_projection_match'}}
    assert check(primary, omitted_projection) == cases

    failed = changed(primary, status='failed', error={'driver': 'FICTIONAL-PRIVATE-DRIVER'})
    assert [case['status'] for case in check(failed, None, exit_code=1)] == ['failed']
    assert len(check(failed, b'{', exit_code=1)) == 1
    check(primary, None, exit_code=2)

    for field in ('fixture_count_match', 'fixture_instance_distribution_match', 'fixture_projection_match'):
        for value in (False, None, 1, 'true'):
            assert len(check(changed(primary, **{field: value}), None, exit_code=1)) == 1

    boundary_failure = json.loads((source / 'examples/boundary-mismatch.json').read_bytes())
    assert len(check(primary, boundary_failure, exit_code=1)) == 2
    for value in (True, False):
        assert len(check(primary, changed(boundary, fixture_projection_match=value), exit_code=1)) == 2
    for value in (1, 'sha256'):
        assert check(primary, changed(boundary, fixture_projection_match=value)) == cases

    disclosed = changed(
        primary, row_count=True, instance_count='FICTIONAL-PRIVATE-COUNT',
        product_options_count=7.5, instance_row_counts=[False], elapsed_seconds=False,
        raw_rows=['FICTIONAL-PRIVATE-ROW'], username='FICTIONAL-PRIVATE-USER',
        password='FICTIONAL-PRIVATE-PASSWORD', error='FICTIONAL-PRIVATE-ERROR',
        manifest_path='FICTIONAL-PRIVATE-PATH',
    )
    report = check(disclosed, boundary)[0]
    assert set(report) == {
        'start', 'end', 'manifest_path', 'status', 'row_count', 'instance_count',
        'product_options_count', 'instance_row_counts', 'fixture_count_match',
        'fixture_instance_distribution_match', 'fixture_projection_match',
        'elapsed_seconds', 'parity_status',
    }
    for field in ('row_count', 'instance_count', 'product_options_count', 'instance_row_counts', 'elapsed_seconds'):
        assert report[field] is None

    for invalid in (b'{', b'\xff', b' ' * (1024 * 1024 + 1), {'manifest': []},
                    {**primary, 'start': '20250201'}, {**primary, 'end': '2025-01-31'},
                    changed(primary, elapsed_seconds=float('inf'))):
        check(invalid, boundary, exit_code=2)

    return [
        'two_valid_cases_and_no_network_access',
        'first_failure_skips_boundary_read',
        'primary_requires_exact_boolean_fixture_matches',
        'boundary_requires_distribution_and_no_projection',
        'allowlisted_aggregate_types_and_redaction',
        'bounded_fixtures_and_read_only_evaluation',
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
    print('SQL_CAPTURE_BATCH_VERDICT_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
