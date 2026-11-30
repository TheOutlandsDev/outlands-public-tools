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
PACKAGE = 'sql-discovery-capture-replay'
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
    'tests/test_discovery_capture.py::DiscoveryCaptureTests::test_empty_discovery_never_runs_report_comparison_or_expands_scope',
    'tests/test_discovery_capture.py::DiscoveryCaptureTests::test_archive_precedes_selection_and_all_three_connections_use_expected_guards',
    'tests/test_discovery_capture.py::DiscoveryCaptureTests::test_identity_metadata_and_candidate_shape_fail_before_full_comparison',
    'tests/test_discovery_capture.py::DiscoveryCaptureTests::test_changed_source_or_search_scope_blocks_connection',
    'tests/test_discovery_capture.py::DiscoveryCaptureTests::test_leaf_failure_preserves_candidate_and_completed_adapter_archives',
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
    import shutil

    probe = workspace / 'cli-probe'
    probe.mkdir()
    script = probe / 'sql_discovery_capture_replay.py'
    modules = (script.name, 'capture_core.py', 'compare_fixture.py',
               'discovery_fixture.py', 'discovery_capture.py', 'fake_driver.py')
    for name in modules:
        shutil.copyfile(source / name, probe / name)
    shutil.copytree(source / 'examples', probe / 'examples')
    contract = json.loads((probe / 'examples/contract.json').read_bytes())
    guard = """
from pathlib import Path
import runpy
import sys

def deny_external_actions(event, args):
    if event.startswith(("socket.", "subprocess.")) or event == "os.system":
        raise SystemExit("Unexpected network or process action")

sys.addaudithook(deny_external_actions)
sys.argv = sys.argv[1:]
sys.path.insert(0, str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0], run_name="__main__")
"""

    def check(scenario, *, status=0, folder=None):
        folder = probe / (folder or scenario)
        result = run([python, '-I', '-B', '-W', 'error', '-c', guard, script, scenario,
                      '--output-dir', folder], cwd=probe, expected=status)
        assert not result.stderr and str(probe) not in result.stdout
        assert 'Synthetic comment' not in result.stdout
        report = json.loads(result.stdout)
        if status == 2:
            assert report == {'status': 'output_unavailable'}
        else:
            assert report['mode'] == 'offline_replay' and report['scenario'] == scenario
            assert report['parity_status'] == 'not_established'
            assert folder.is_dir()
        return report, folder

    def archive(folder, manifest, role):
        record = manifest['raw_artifacts'][role]
        file = folder / f'{role}.csv'
        assert record['sha256'] == digest(file).upper() and record['path'] == file.name
        assert record['null_cells_index_base'] == 0 and record['null_cells_data_rows_exclude_header'] is True
        parsed = list(csv.reader(io.StringIO(file.read_bytes().decode('utf-8'), newline='')))
        assert parsed[0] == record['columns']
        assert len(parsed) - 1 == record['row_count']
        return record

    report, folder = check('matched')
    assert report['connection_attempts'] == ['discovery', 'adapter', 'baseline']
    assert report['status'] == 'completed' and report['comparison_status'] == 'matched'
    assert report['sampled_timestamp_rows'] == 1
    assert report['selected_case'] == {'StartDate': '2025-02-28T00:00:00', 'EndDate': '2025-03-01T00:00:00'}
    matched_dir = folder
    matched = json.loads((folder / 'manifest.json').read_bytes())
    assert matched['report_id'] == contract['report_id'] and matched['search_window'] == contract['search_window']
    assert archive(folder, matched, 'candidates')['row_count'] == 1
    assert matched['comparison_manifest_path'] == 'comparison/manifest.json'
    assert matched['comparison_summary']['ordered_group_keys_match'] is True
    assert matched['comparison_summary']['matched_rows'] == 2
    leaf = json.loads((folder / 'comparison/manifest.json').read_bytes())
    for role in ('adapter', 'baseline'):
        assert archive(folder / 'comparison', leaf, role)['row_count'] == 2

    empty, folder = check('empty')
    assert empty['connection_attempts'] == ['discovery']
    assert empty['status'] == 'no_candidate_in_window' and empty['selected_case'] is None
    assert not (folder / 'comparison').exists()
    assert archive(folder, json.loads((folder / 'manifest.json').read_bytes()), 'candidates')['row_count'] == 0

    failed, folder = check('source-changed', status=1)
    assert failed['error_category'] == 'source_changed' and failed['connection_attempts'] == []
    assert not list(folder.iterdir())
    source_sql = probe / 'examples/discover.sql'
    prior = source_sql.read_bytes()
    source_sql.write_bytes(prior + b'\n-- changed\n')
    failed, folder = check('matched', status=1, folder='changed-pinned-source')
    assert failed['error_category'] == 'source_changed' and failed['connection_attempts'] == []
    assert not list(folder.iterdir())
    source_sql.write_bytes(prior)

    for scenario, reason in (('bad-candidate', 'result_shape'), ('over-cap', 'detail_row_cap')):
        failed, folder = check(scenario, status=1)
        assert failed['error_category'] == reason and failed['connection_attempts'] == ['discovery']
        assert {path.name for path in folder.iterdir()} == {'manifest.json'}

    failed, folder = check('leaf-failed', status=1)
    assert failed['error_category'] == 'result_shape' and failed['connection_attempts'] == ['discovery', 'adapter', 'baseline']
    saved = json.loads((folder / 'manifest.json').read_bytes())
    assert saved['status'] == 'failed' and archive(folder, saved, 'candidates')['row_count'] == 1
    leaf_dir = folder / 'comparison'
    leaf = json.loads((leaf_dir / 'manifest.json').read_bytes())
    assert leaf['status'] == 'failed' and leaf['error']['category'] == 'result_shape'
    assert set(leaf['raw_artifacts']) == {'adapter'} and archive(leaf_dir, leaf, 'adapter')['row_count'] == 2
    assert not (leaf_dir / 'baseline.csv').exists()

    original = {p.relative_to(matched_dir): digest(p) for p in matched_dir.rglob('*') if p.is_file()}
    check('matched', status=2)
    assert {p.relative_to(matched_dir): digest(p) for p in matched_dir.rglob('*') if p.is_file()} == original

    return [
        'archived_sample_before_selected_day_comparison',
        'empty_sample_skips_comparison',
        'source_hash_gate_before_connection',
        'candidate_scope_and_cap_gates',
        'leaf_failure_preserves_completed_evidence',
        'offline_cli_no_overwrite',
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
    print('SQL_DISCOVERY_CAPTURE_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
