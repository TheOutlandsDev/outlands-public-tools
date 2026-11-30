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
PACKAGE = 'sql-discovery-verdict-verifier'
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
    'tests/test_discovery_summary.py::DiscoverySummaryTests::test_summary_guards_scope_parameters_report_counts_and_nested_status',
    'tests/test_discovery_summary.py::DiscoverySummaryTests::test_empty_selected_day_and_real_mismatch_are_not_promoted',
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
    script = probe / 'sql_discovery_verdict.py'
    source_bytes = (source / script.name).read_bytes()
    script.write_bytes(source_bytes)
    contract_path = probe / 'contract.json'
    manifest_path = probe / 'manifest.json'
    trusted = json.loads((source / 'examples/contract.json').read_bytes())
    matched = json.loads((source / 'examples/matched.json').read_bytes())
    no_candidate = json.loads((source / 'examples/no-candidate.json').read_bytes())
    guard = """
import runpy
import sys

def deny_external_actions(event, args):
    if event.startswith(("socket.", "subprocess.")) or event == "os.system":
        raise SystemExit("Unexpected network or process action")

sys.addaudithook(deny_external_actions)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""

    def payload(value):
        return value if isinstance(value, bytes) else json.dumps(value).encode('utf-8')

    def check(manifest, *, contract=trusted, exit_code=0):
        expected = {script.name: source_bytes, contract_path.name: payload(contract), manifest_path.name: payload(manifest)}
        for path in (contract_path, manifest_path):
            path.write_bytes(expected[path.name])
        result = run([python, '-I', '-B', '-W', 'error', '-c', guard, script,
                      '--contract', contract_path, '--manifest', manifest_path], cwd=probe, expected=exit_code)
        assert not result.stderr and 'PRIVATE-MARKER' not in result.stdout and str(probe) not in result.stdout
        assert {path.name: path.read_bytes() for path in probe.iterdir()} == expected
        output = json.loads(result.stdout)
        if exit_code == 2:
            assert output == {'status': 'invalid_input'}
        else:
            assert output['report'] == trusted['report']
            assert output['search_window'] == trusted['search_window']
            assert output['parity_status'] == 'not_established'
        return output

    success = check(matched)
    assert success['status'] == 'matched' and success['comparison']['matched_rows'] == 2
    assert success['selected_case']['EndDate'] == trusted['search_window']['end_exclusive']
    assert check(matched) == success
    accepted = deepcopy(matched)
    accepted['sampled_timestamp_rows'] = 100
    assert check(accepted)['status'] == 'matched'

    assert check(no_candidate, exit_code=1)['status'] == 'no_candidate_in_window'
    assert check({**no_candidate, 'sampled_timestamp_rows': 1}, exit_code=1)['status'] == 'failed'
    assert check({**no_candidate, 'selected_case': matched['selected_case']}, exit_code=1)['status'] == 'failed'

    for changed in ({'report_id': 'wrong'}, {'search_window': {}}, {'sampled_timestamp_rows': 101}, {'sampled_timestamp_rows': True}):
        assert check({**matched, **changed}, exit_code=1)['status'] == 'failed'
    for start, end in (
        ('2025-01-31T00:00:00', '2025-02-01T00:00:00'),
        ('2025-02-28T01:00:00', '2025-03-01T01:00:00'),
        ('2025-02-28T00:00:00', '2025-02-28T23:59:59'),
    ):
        changed = {'StartDate': start, 'EndDate': end}
        value = deepcopy(matched)
        value['selected_case'] = value['comparison_summary']['parameters'] = changed
        assert check(value, exit_code=1)['status'] == 'failed'

    for field, wrong in (
        ('columns_compared', 7), ('matched_rows', 1), ('expected_only_rows', 1),
        ('sql_metadata_match', False), ('ordered_group_keys_match', False),
        ('order_check_applicable', False), ('status', 'mismatch'),
    ):
        value = deepcopy(matched)
        value['comparison_summary'][field] = wrong
        assert check(value, exit_code=1)['status'] == 'failed'

    value = deepcopy(matched)
    value['comparison_summary'].update(expected_rows=0, actual_rows=0, matched_rows=0, status='empty_not_validated')
    assert check(value, exit_code=1)['status'] == 'empty_not_validated'
    value['comparison_summary'].update(expected_rows=2, actual_rows=1, matched_rows=1, expected_only_rows=1,
                                       all_values_match=False, status='mismatch')
    assert check(value, exit_code=1)['status'] == 'mismatch'

    redacted = deepcopy(matched)
    redacted['private'] = 'PRIVATE-MARKER'
    redacted['comparison_summary'].update(private='PRIVATE-MARKER', manifest_path='PRIVATE-MARKER')
    assert check(redacted) == success
    for invalid in (b'{', b'{"status":1,"status":2}', b' ' * (1_048_576 + 1), [], b'\xff'):
        check(invalid, exit_code=2)
    check(matched, contract={**trusted, 'search_window': {'start_inclusive': '2025-03-01', 'end_exclusive': '2025-02-01'}},
          exit_code=2)

    return [
        'matching_verdict_at_approved_window_edge',
        'no_candidate_requires_zero_rows_and_no_selection',
        'report_identity_and_selected_day_scope',
        'nested_verdict_recomputed_from_evidence',
        'empty_and_mismatch_outcomes_preserved',
        'bounded_inputs_and_redacted_read_only_output',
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
    print('SQL_DISCOVERY_VERDICT_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
