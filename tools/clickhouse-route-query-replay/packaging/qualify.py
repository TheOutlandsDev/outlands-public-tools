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
PACKAGE = 'clickhouse-route-query-replay'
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
    'tests/test_route_repository.py::test_route_source_query_is_bounded_and_closes_client',
    'tests/test_route_repository.py::test_route_summary_query_is_ordered_and_bounded',
    'tests/test_route_repository.py::test_route_detail_query_is_parameterized_ordered_and_bounded',
}
RUNTIME_DEPENDENCIES = {
    "pydantic", "pydantic-core",
    "annotated-types", "typing-inspection", "typing-extensions",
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
    from copy import deepcopy

    probe = workspace / 'cli-probe'
    probe.mkdir()
    script = probe / 'route_query_replay.py'
    script.write_bytes((source / script.name).read_bytes())
    fixture = probe / 'recorded-route.json'
    sample = json.loads((source / 'examples/recorded-route.json').read_bytes())

    def check(raw, status=0, *, guarded=False):
        fixture.write_bytes(raw if isinstance(raw, bytes) else json.dumps(raw).encode())
        before = {path.name: digest(path) for path in probe.iterdir()}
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
        result = run([*command, script, fixture], cwd=probe, expected=status)
        assert {path.name: digest(path) for path in probe.iterdir()} == before
        assert 'PRIVATE-ROW-MARKER' not in result.stdout + result.stderr
        assert str(fixture) not in result.stdout + result.stderr
        if status == 2:
            assert not result.stdout and result.stderr.strip() == 'invalid_fixture'
            return None
        assert not result.stderr
        report = json.loads(result.stdout)
        assert all(query['client_closed'] is True for query in report['queries'])
        return report

    good = check(sample, guarded=True)
    assert good == check(sample)
    assert good['status'] == 'ok' and good['failed_query'] is None
    rows = good['result']
    assert rows['source']['total_occurrences'] == 2
    assert rows['summaries'][0]['occurrence_count'] == 2
    assert [row['step_id'] for row in rows['details']] == ['ID:1001', 'ID:1001']
    assert [row['step_correlation_id'] for row in rows['details']] == ['CID:1', 'CID:2']

    trace = good['queries']
    assert [q['operation'] for q in trace] == ['source', 'summaries', 'details']
    for query, limit in zip(trace, (1, 20, 500), strict=True):
        sql = query['sql']
        assert sql.startswith('SELECT ') and 'FROM demo_route_reference' in sql and sql.endswith(f'LIMIT {limit}')
    assert 'ORDER BY source_extracted_on DESC, source_sha256' in trace[0]['sql']
    assert 'ORDER BY requested_flow_name, requested_version' in trace[1]['sql']
    assert 'ORDER BY route_order_key, step_position, step_correlation_id' in trace[2]['sql']
    assert trace[0]['parameters'] is None and trace[1]['parameters'] is None
    assert '{requested_flow_name:String}' in trace[2]['sql'] and '{requested_version:String}' in trace[2]['sql']
    assert trace[2]['parameters'] == {'requested_flow_name': sample['flow_name'], 'requested_version': sample['version']}

    punctuated = deepcopy(sample)
    punctuated['flow_name'] = "Demo 'Assembly'"
    for row in punctuated['details']:
        row['requested_flow_name'] = punctuated['flow_name']
    scoped = check(punctuated)['queries'][2]
    assert scoped['sql'] == trace[2]['sql']
    assert scoped['parameters']['requested_flow_name'] == punctuated['flow_name']

    empty = check({**sample, 'source': [], 'summaries': [], 'details': []})
    assert empty['status'] == 'ok' and empty['result'] == {'source': None, 'summaries': [], 'details': []}
    assert empty['queries'] == trace

    for index, (operation, field) in enumerate((
        ('source', 'source_extracted_on'), ('summaries', 'occurrence_count'), ('details', 'route_order_key'),
    ), 1):
        invalid = deepcopy(sample)
        invalid[operation][0][field] = 'PRIVATE-ROW-MARKER'
        failure = check(invalid, 1)
        assert failure['status'] == 'invalid_result' and failure['failed_query'] == operation
        assert failure['result'] is None and failure['queries'] == trace[:index]

    mismatched = deepcopy(sample)
    mismatched['details'][0]['requested_version'] = 'different-version'
    failure = check(mismatched, 1)
    assert failure['status'] == 'invalid_result' and failure['failed_query'] == 'details'
    assert failure['result'] is None and failure['queries'] == trace
    for invalid in (
        b'{"flow_name":"dup","flow_name":"duplicate"}', b'\xff', b' ' * (8 * 1024 * 1024 + 1),
        {**sample, 'source': sample['source'] * 2},
        {**sample, 'summaries': sample['summaries'] * 21},
        {**sample, 'details': [sample['details'][0]] * 501},
        {**sample, 'version': ''},
    ):
        check(invalid, 2)
    return [
        'deterministic_read_only_replay_without_network',
        'ordered_parameterized_queries_with_limits',
        'repeated_route_occurrences_retained',
        'empty_source_and_result_lists_close_clients',
        'malformed_responses_close_client_and_withhold_result',
        'fixture_size_row_limits_and_safe_diagnostics',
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

    install_offline(run, python, source, prefix, wheels, selected, 'runtime', RUNTIME_DEPENDENCIES)
    verify_installs(run, python, prefix, bootstrap, selected, RUNTIME_DEPENDENCIES)
    cli_checks = check_offline_cli(run, python, source, workspace)
    install_offline(run, python, source, prefix, wheels, selected, 'test',
                    selected.keys() - RUNTIME_DEPENDENCIES)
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
        runtime_dependencies=sorted(RUNTIME_DEPENDENCIES), dependencies=selected, test_runner='pytest',
        dependency_wheel_lock_sha256=digest(source / 'WHEEL-LOCK.json'), pip_version=bootstrap['pip'],
        offline_wheel_install=True, fresh_extraction=True, fresh_venv=True,
        source_bytes_unchanged=True, independent_rebuild_verified=True, python_sdk=sdk,
    )
    with report.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(evidence, indent=2) + '\n')
    print('CLICKHOUSE_ROUTE_QUERY_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
