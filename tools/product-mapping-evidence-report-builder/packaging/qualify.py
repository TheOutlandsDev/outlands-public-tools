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
PACKAGE = 'product-mapping-evidence-report-builder'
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
    'tests/test_product_mapping_evidence_report.py::PublishV08BridgeArtifactsTests::test_publishes_summary_events_unresolved_and_manifest_from_saved_v07_outputs',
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


QUEUE_RELEASE = {
    'url': 'https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/'
           'product-mapping-review-queue-builder-v0.1.0/product-mapping-review-queue-builder-0.1.0.zip',
    'sha256': 'd21dcdef341a9cd39d788e9683990c07c639add9b159152176eef66f4395851f',
    'bytes': 60585,
}


def check_queue_compatibility(run, python, reports, workspace):
    import csv
    import io
    from urllib.request import urlopen

    with urlopen(QUEUE_RELEASE['url'], timeout=40) as response:
        raw = response.read(QUEUE_RELEASE['bytes'] + 1)
    assert len(raw) == QUEUE_RELEASE['bytes']
    assert hashlib.sha256(raw).hexdigest() == QUEUE_RELEASE['sha256']
    script = workspace / 'published_review_queue.py'
    with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
        script.write_bytes(bundle.read(
            'product-mapping-review-queue-builder-0.1.0/product_mapping_review_queue.py'
        ))
    output = workspace / 'queue-output'
    result = run([python, '-I', '-B', '-W', 'error', script, '--input-dir', reports, '--output-dir', output,
                  '--generated-at-utc', '2025-01-04T16:45:00Z'])
    assert not result.stderr
    report = json.loads(result.stdout)
    assert report['row_counts']['targets'] == 2
    with (output / 'review_queue.csv').open(encoding='utf-8', newline='') as handle:
        rows = list(csv.DictReader(handle))
    assert [(row['bridge_key'], row['target_rank'], row['target_type']) for row in rows] == [
        ('ALPHA|DEMO-UP-01|DEMO-UNKNOWN', '1', 'unresolved_backend_product_name'),
        ('BETA|DEMO-UP-03|DEMO-DOWN-03', '2', 'no_progression_in_lookback'),
    ]


def check_offline_cli(run, python, source, workspace):
    import csv
    import shutil

    probe = workspace / 'cli-probe'
    probe.mkdir()
    script = probe / 'evidence_report.py'
    script.write_bytes((source / 'product_mapping_evidence_report.py').read_bytes())
    alpha = probe / 'local-alpha-path'
    beta = probe / 'local-beta-path'
    captures = (alpha, beta)
    shutil.copytree(source / 'examples/alpha', alpha)
    shutil.copytree(source / 'examples/beta', beta)
    summary_file = '05_PRODUCT_PROGRESSION_SUMMARY.csv'
    review_file = '07_UNPROVED_OR_UNRESOLVED_PROGRESSIONS.csv'
    manifest_file = 'evidence_report_manifest.json'
    timestamp = '2025-01-04T16:45:00Z'

    def snapshot(folder):
        return {path.name: digest(path) for path in folder.iterdir()}

    def read_csv(path):
        with path.open(encoding='utf-8', newline='') as stream:
            return list(csv.DictReader(stream))

    def invoke(output, *, selected=captures, utc=timestamp, expected=0):
        before = [snapshot(capture) for capture in captures]
        previous = snapshot(output) if output.exists() else None
        arguments = [python, '-I', '-B', '-W', 'error', script, '--output-dir', output, '--generated-at-utc', utc]
        for capture in selected:
            arguments.extend(['--run-dir', capture])
        result = run(arguments, cwd=probe, expected=expected)
        assert [snapshot(capture) for capture in captures] == before
        for value in (str(probe), 'local-alpha-path', 'local-beta-path', 'Traceback'):
            assert value not in result.stderr + result.stdout
        if expected:
            assert not result.stdout
            assert result.stderr.strip() == 'Product mapping evidence inputs or destination were rejected'
            if previous is None:
                assert not output.exists()
            else:
                assert snapshot(output) == previous
            return
        assert not result.stderr
        manifest = json.loads((output / manifest_file).read_bytes())
        assert json.loads(result.stdout)['row_counts'] == manifest['row_counts']
        assert manifest['generated_at_utc'] == timestamp and manifest['no_sql_executed']
        for path in output.iterdir():
            payload = path.read_text(encoding='utf-8')
            assert str(probe) not in payload and 'local-alpha-path' not in payload and 'local-beta-path' not in payload
        return manifest

    output = probe / 'output'
    manifest = invoke(output)
    assert manifest['source_captures'] == ['capture-001', 'capture-002']
    assert manifest['row_counts'] == {
        'product_progression_summary': 3, 'product_progression_events': 2,
        'unresolved_product_names': 1, 'source_captures': 2,
    }
    assert set(snapshot(output)) == {*manifest['outputs'].values(), manifest_file}
    summary = read_csv(output / 'product_progression_summary.csv')
    assert [r['bridge_key'] for r in summary] == sorted(r['bridge_key'] for r in summary)
    for row in summary:
        assert int(row['candidate_material_rows']) == sum(int(row[k]) for k in (
            'progression_found_rows', 'not_found_rows', 'other_status_rows',
        ))
        assert int(row['candidate_material_rows']) == sum(json.loads(row['status_counts_json']).values())
    assert [r['validation_status'] for r in summary] == [
        'live_progression_found', 'live_progression_found', 'no_same_material_backend_product_in_lookback',
    ]
    assert summary[0]['first_fe_seen_min'] == '2025-01-02 08:00:00.100000'

    events = read_csv(output / 'product_progression_events.csv')
    assert [r['material_name'] for r in events] == ['ALPHA-LOT-01', 'BETA-LOT-01']
    assert [r['source_capture'] for r in events] == ['capture-001', 'capture-002']
    unresolved = read_csv(output / 'unresolved_product_names.csv')
    assert [r['be_product_name'] for r in unresolved] == ['DEMO-UNKNOWN']

    repeated = probe / 'repeated'
    invoke(repeated)
    assert snapshot(output) == snapshot(repeated)

    bad = probe / 'bad'
    invoke(output, expected=2)
    invoke(bad, selected=(alpha, alpha), expected=2)
    invoke(bad, utc='2025-01-04T16:45:00+00:00', expected=2)
    summary_path = alpha / summary_file
    raw = summary_path.read_bytes()
    for invalid in (b'bridge_key,bridge_key\nx,y\n', raw + b'bad,row\n', b'x' * (8 * 1024 * 1024 + 1)):
        summary_path.write_bytes(invalid)
        invoke(bad, expected=2)
    summary_path.write_bytes(raw)
    review_path = beta / review_file
    raw_review = review_path.read_bytes()
    review_path.unlink()
    invoke(bad, expected=2)
    review_path.write_bytes(raw_review)

    before = [snapshot(capture) for capture in captures]
    rollback = probe / 'rollback'
    code = """
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

module = runpy.run_path(sys.argv[1])
path_open = Path.open

def fail_manifest(path, mode='r', *args, **kwargs):
    if path.name == 'evidence_report_manifest.json' and mode == 'xb':
        assert len(list(path.parent.glob('*.csv'))) == 3
        raise OSError('Simulated manifest write failure')
    return path_open(path, mode, *args, **kwargs)

with patch.object(Path, 'open', fail_manifest):
    try:
        module['build_evidence_report'](Path(sys.argv[2]), [Path(p) for p in sys.argv[3:]])
    except OSError as exc:
        assert str(exc) == 'Simulated manifest write failure'
    else:
        raise AssertionError('Expected a write failure')
"""
    run([python, '-I', '-B', '-W', 'error', '-c', code, script, rollback, *captures], cwd=probe)
    assert not rollback.exists() and [snapshot(capture) for capture in captures] == before

    published_before = snapshot(output)
    check_queue_compatibility(run, python, output, workspace)
    assert snapshot(output) == published_before
    return [
        'balanced_aggregation_and_saved_statuses',
        'positive_events_and_unresolved_names',
        'explicit_capture_ids_and_repeatable_output',
        'invalid_inputs_and_existing_output_refusal',
        'rollback_after_output_failure_and_unchanged_sources',
        'released_review_queue_csv_compatibility',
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
        runtime_dependencies=[], dependencies=selected, test_runner='pytest', queue_compatibility=QUEUE_RELEASE,
        dependency_wheel_lock_sha256=digest(source / 'WHEEL-LOCK.json'), pip_version=bootstrap['pip'],
        offline_wheel_install=True, fresh_extraction=True, fresh_venv=True,
        source_bytes_unchanged=True, independent_rebuild_verified=True, python_sdk=sdk,
    )
    with report.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(evidence, indent=2) + '\n')
    print('PRODUCT_MAPPING_EVIDENCE_REPORT_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
