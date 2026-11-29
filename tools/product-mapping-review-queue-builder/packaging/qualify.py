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
PACKAGE = 'product-mapping-review-queue-builder'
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
    'tests/test_product_mapping_review_queue.py::BuildV09ProbeTargetsTests::test_builds_one_target_per_unresolved_or_no_progression_bridge',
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
    script = probe / 'product_mapping_review_queue.py'
    script.write_bytes((source / script.name).read_bytes())
    summary_file = 'product_progression_summary.csv'
    unresolved_file = 'unresolved_product_names.csv'
    queue_file = 'review_queue.csv'
    manifest_file = 'review_queue_manifest.json'
    timestamp = '2025-01-02T17:00:00Z'
    inputs = probe / 'inputs'
    inputs.mkdir()
    saved = source / 'examples/saved'

    def decode(data):
        with io.StringIO(data.decode('utf-8'), newline='') as handle:
            reader = csv.DictReader(handle)
            return reader.fieldnames, list(reader)

    def encode(fields, rows):
        with io.StringIO(newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
            return handle.getvalue().encode()

    original_summary = (saved / summary_file).read_bytes()
    original_unresolved = (saved / unresolved_file).read_bytes()
    summary_fields, summary_rows = decode(original_summary)
    unresolved_fields, unresolved_rows = decode(original_unresolved)

    def snapshot(folder):
        return {path.name: digest(path) for path in folder.iterdir()}

    serial = 0

    def invoke(*, summary=original_summary, unresolved=original_unresolved, dest=None, expected=0, utc=timestamp):
        nonlocal serial
        serial += 1
        dest = dest if dest is not None else probe / f'output-{serial}'
        before_dest = snapshot(dest) if dest.is_dir() else None
        for name, raw in ((summary_file, summary), (unresolved_file, unresolved)):
            path = inputs / name
            if raw is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(raw)
        before_inputs = snapshot(inputs)
        result = run([python, '-I', '-B', '-W', 'error', script, '--input-dir', inputs,
                      '--output-dir', dest, '--generated-at-utc', utc], cwd=probe, expected=expected)
        assert snapshot(inputs) == before_inputs
        assert str(inputs) not in result.stdout + result.stderr
        assert 'DEMO-DOWN' not in result.stdout + result.stderr
        if expected:
            assert not result.stdout
            assert result.stderr.strip() == 'Product mapping review inputs or destination were rejected'
            if before_dest is None:
                assert not dest.exists()
            else:
                assert snapshot(dest) == before_dest
            return
        assert not result.stderr
        assert set(snapshot(dest)) == {queue_file, manifest_file}
        raw = (dest / queue_file).read_bytes()
        manifest = json.loads((dest / manifest_file).read_bytes())
        assert json.loads(result.stdout) == manifest
        assert manifest['generated_at_utc'] == timestamp and manifest['no_sql_executed']
        return decode(raw)[1], manifest, dest

    rows, report, output = invoke()
    assert [r['target_rank'] for r in rows] == ['1', '2']
    assert [r['bridge_family'] for r in rows] == ['GAMMA', 'BETA']
    assert [r['target_type'] for r in rows] == ['unresolved_backend_product_name', 'no_progression_in_lookback']
    assert report['row_counts'] == {'targets': 2, 'target_type_counts': {
        'unresolved_backend_product_name': 1, 'no_progression_in_lookback': 1,
    }}

    key = summary_rows[1]['bridge_key']
    replacement = {**unresolved_rows[0], 'bridge_key': key, 'bridge_family': 'BETA'}
    later = {**replacement, 'candidate_materials': '7', 'review_status': 'open: unresolved_backend_product_name'}
    mixed = encode(unresolved_fields, [*unresolved_rows, replacement, later])
    rows, report, _ = invoke(unresolved=mixed)
    selected = [row for row in rows if row['bridge_key'] == key]
    assert len(selected) == 1 and selected[0]['target_type'] == 'unresolved_backend_product_name'
    assert selected[0]['candidate_materials'] == '7' and selected[0]['progression_found_rows'] == ''
    assert report['row_counts'] == {'targets': 2, 'target_type_counts': {'unresolved_backend_product_name': 2}}

    extra_summary = [*summary_rows, {**summary_rows[1], 'candidate_material_rows': '38'}]
    extras = [
        {**unresolved_rows[0], 'bridge_key': 'A|2', 'bridge_family': 'ALPHA'},
        {**unresolved_rows[0], 'bridge_key': 'A|1', 'bridge_family': 'ALPHA', 'be_product_name': 'Demo\rPart, X'},
    ]
    changed_summary = encode(summary_fields, extra_summary)
    changed_unresolved = [*unresolved_rows, *extras]
    rows, _, first = invoke(summary=changed_summary, unresolved=encode(unresolved_fields, changed_unresolved))
    assert [r['bridge_key'] for r in rows[:2]] == ['A|1', 'A|2']
    assert rows[0]['be_product_name'] == 'Demo\rPart, X'
    assert rows[-1]['candidate_material_rows'] == '38'
    _, _, second = invoke(summary=changed_summary, unresolved=encode(unresolved_fields, reversed(changed_unresolved)))
    assert snapshot(first) == snapshot(second)

    rows, report, _ = invoke(
        summary=encode(summary_fields, []),
        unresolved=encode(unresolved_fields, [{**unresolved_rows[0], 'bridge_key': ''}]),
    )
    assert rows == [] and report['row_counts'] == {'targets': 0, 'target_type_counts': {}}

    invoke(summary=None, expected=2)
    invoke(unresolved=b'bridge_key,bridge_key\na,b\n', expected=2)
    invoke(summary=original_summary + b'one-column\n', expected=2)
    invoke(summary=b' ' * (8 * 1024 * 1024 + 1), expected=2)
    invoke(utc='2025-01-02T17:00:00+00:00', expected=2)
    invoke(dest=output, expected=2)

    input_state = snapshot(inputs)
    rollback = probe / 'rollback'
    code = """
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

module = runpy.run_path(sys.argv[1])
path_open = Path.open

def fail_manifest(path, mode='r', *args, **kwargs):
    if path.name == 'review_queue_manifest.json' and mode == 'xb':
        assert (path.parent / 'review_queue.csv').is_file()
        raise OSError('Simulated manifest write failure')
    return path_open(path, mode, *args, **kwargs)

with patch.object(Path, 'open', fail_manifest):
    try:
        module['build_review_queue'](Path(sys.argv[2]), Path(sys.argv[3]), '2025-01-02T17:00:00Z')
    except OSError as exc:
        assert str(exc) == 'Simulated manifest write failure'
    else:
        raise AssertionError('Expected a write failure')
"""
    run([python, '-I', '-B', '-W', 'error', '-c', code, script, inputs, rollback], cwd=probe)
    assert not rollback.exists() and snapshot(inputs) == input_state
    return [
        'fictional_queue_and_counts',
        'unresolved_precedence_and_duplicate_keys',
        'stable_ties_repeatability_and_csv_round_trip',
        'empty_keys_and_header_only_inputs',
        'invalid_inputs_and_existing_output_refusal',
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
    print('PRODUCT_MAPPING_REVIEW_QUEUE_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
