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
PACKAGE = 'ordered-query-result-comparator'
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
    "tests/test_ordered_results.py::OriginalRowTests::test_rows_preserve_whitespace_nulls_and_both_timestamp_microseconds",
    "tests/test_ordered_results.py::OriginalRowTests::test_rows_reject_aware_timestamps_numeric_comments_wrong_shape_and_over_cap",
    "tests/test_ordered_results.py::OriginalRowTests::test_comparison_preserves_duplicates_and_distinguishes_null_empty_and_spaces",
    "tests/test_ordered_results.py::OriginalRowTests::test_each_field_contributes_to_comparison",
    "tests/test_ordered_results.py::OriginalRowTests::test_summary_contains_no_comment_or_user_values",
}
ORDER_ASSERTIONS = {
    "tests/test_ordered_results.py::OrderedResultTests::test_tied_sort_keys_allow_row_permutations",
    "tests/test_ordered_results.py::OrderedResultTests::test_sort_key_sequence_mismatch_fails_even_when_multiset_matches",
    "tests/test_ordered_results.py::OrderedResultTests::test_empty_captures_are_not_dataset_validation",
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
    assert len(identifiers) == len(ORIGINAL_TESTS | ORDER_ASSERTIONS)
    assert set(identifiers) == ORIGINAL_TESTS | ORDER_ASSERTIONS
    return identifiers, evidence['subtests']


def check_offline_cli(run, python, source, workspace):
    import copy

    script = source / 'ordered_query_result_comparator.py'
    probe = workspace / 'cli-probe'
    probe.mkdir()
    copied = probe / script.name
    copied.write_bytes(script.read_bytes())
    expected_path, actual_path = probe / 'expected.json', probe / 'actual.json'
    examples = source / 'examples'
    expected, tied, reordered = [
        json.loads((examples / name).read_bytes())
        for name in ('expected.json', 'tied-match.json', 'reordered-keys.json')
    ]

    def invoke(left=expected, right=tied, *, exit_code=0, error=None):
        for path, value in ((expected_path, left), (actual_path, right)):
            path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        before = {item.name: digest(item) for item in probe.iterdir()}
        result = run(
            [python, '-I', '-B', '-W', 'error', copied, '--expected', expected_path,
             '--actual', actual_path], cwd=probe, expected=exit_code,
        )
        assert {item.name: digest(item) for item in probe.iterdir()} == before
        assert all(value not in result.stdout + result.stderr for value in (
            'synthetic-material', 'synthetic-user', 'Synthetic comment',
            'DO-NOT-ECHO', 'Traceback', str(probe), '2020-04-02',
        ))
        if error:
            assert not result.stdout
            assert json.loads(result.stderr) == {'status': 'rejected', 'category': error}
            return
        assert not result.stderr
        return json.loads(result.stdout)

    first = invoke()
    assert first['status'] == 'matched' and first['columns_compared'] == 8
    assert first['order_check_applicable'] and first['ordered_group_keys_match']
    assert first['all_values_match'] and first['matched_rows'] == 4
    order_only = invoke(right=reordered, exit_code=1)
    assert order_only['status'] == 'mismatch'
    assert order_only['all_values_match'] and not order_only['ordered_group_keys_match']
    assert order_only['matched_rows'] == 4
    assert not order_only['expected_only_rows'] and not order_only['actual_only_rows']

    empty = invoke([], [], exit_code=1)
    assert empty['status'] == 'empty_not_validated' and empty['matched_rows'] == 0
    assert empty['all_values_match'] and empty['ordered_group_keys_match']
    assert invoke([], tied, exit_code=1)['status'] == 'mismatch'

    count_change = invoke(right=tied[:-1], exit_code=1)
    assert count_change['expected_only_rows'] == 1 and count_change['actual_only_rows'] == 0
    assert count_change['expected_only_distinct_rows'] == 1
    for value in ('', ' ', 'DO-NOT-ECHO'):
        changed = copy.deepcopy(tied)
        changed[0][5] = value
        result = invoke(right=changed, exit_code=1)
        assert not result['all_values_match'] and result['ordered_group_keys_match']
        assert result['expected_only_rows'] == result['actual_only_rows'] == 1
    null_row = [None] * 8
    assert invoke([null_row], [null_row])['status'] == 'matched'

    # Equivalent timestamp spellings must agree, and a real microsecond change must count.
    changed = copy.deepcopy(tied)
    changed[0][3] = '2020-04-02 10:20:30.123'
    assert invoke(right=changed) == first
    changed[0][3] = '2020-04-02T10:20:30.123001'
    different = invoke(right=changed, exit_code=1)
    assert not different['all_values_match'] and not different['ordered_group_keys_match']
    for invalid in ('2020-04-02', '2020-04-02T10:20:30.1230001',
                    '2020-04-02T10:20:30Z', '2020-04-02T10:20:30+00:00',
                    '2020-02-30T10:20:30', 'DO-NOT-ECHO'):
        changed[0][3] = invalid
        invoke(right=changed, exit_code=2, error='result_shape')
    changed = copy.deepcopy(tied)
    changed[0][5] = True
    invoke(right=changed, exit_code=2, error='result_shape')
    invoke(right=[tied[0][:-1]], exit_code=2, error='result_shape')

    bulk = [expected[0]] * 10_000
    cap = invoke(bulk, bulk)
    assert cap['matched_rows'] == 10_000
    invoke(right=[*bulk, bulk[0]], exit_code=2, error='result_shape')

    for raw in (b'\xff', b'[NaN]', b'{"secret":"DO-NOT-ECHO","secret":"duplicate"}'):
        invoke(right=raw, exit_code=2, error='invalid_input')
    raw = json.dumps(tied).encode()
    assert invoke(right=b'\xef\xbb\xbf' + raw) == first
    cap_bytes = raw.ljust(16 * 1024 * 1024)
    assert invoke(right=cap_bytes) == first
    invoke(right=cap_bytes + b' ', exit_code=2, error='invalid_input')
    assert invoke() == first and copied.read_bytes() == script.read_bytes()
    return [
        'exact_values_and_tied_key_permutations',
        'order_mismatch_without_value_mismatch',
        'empty_captures_withhold_validation',
        'duplicate_counts_and_null_empty_text_distinctions',
        'timestamp_precision_and_row_shapes',
        'ten_thousand_row_boundary',
        'bounded_read_only_files_and_private_diagnostics',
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
        original_test_functions=len(ORIGINAL_TESTS), original_test_cases=len(ORIGINAL_TESTS), order_assertion_tests=len(ORDER_ASSERTIONS), passed=len(test_ids), failures=0, errors=0, skipped=0,
        test_ids=test_ids, original_subtests_passed=subtests, cli_checks=cli_checks, synthetic_samples=True, live_activity_checks_used=False,
        runtime_dependencies=[], dependencies=selected, test_runner='pytest',
        dependency_wheel_lock_sha256=digest(source / 'WHEEL-LOCK.json'), pip_version=bootstrap['pip'],
        offline_wheel_install=True, fresh_extraction=True, fresh_venv=True,
        source_bytes_unchanged=True, independent_rebuild_verified=True, python_sdk=sdk,
    )
    with report.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(evidence, indent=2) + '\n')
    print('ORDERED_QUERY_RESULT_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
