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
PACKAGE = 'rdl-query-source-verifier'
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
    "tests/test_source_verification.py::SourceVerificationTests::test_source_is_exact_xml_command_and_generated_copy",
    "tests/test_source_verification.py::SourceVerificationTests::test_sql_ordinal_order_is_not_rdl_field_order",
    "tests/test_source_verification.py::SourceVerificationTests::test_changed_sql_or_rdl_is_rejected_without_echo",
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
    script = source / 'rdl_query_source_verifier.py'
    probe = workspace / 'cli-probe'
    probe.mkdir()
    copied = probe / script.name
    copied.write_bytes(script.read_bytes())
    examples = source / 'examples'
    rdl_path, sql_path = probe / 'example.rdl', probe / 'example.sql'
    copy_path, contract_path = probe / 'generated.sql', probe / 'contract.json'
    expected_rdl = (examples / 'example.rdl').read_bytes()
    expected_sql = (examples / 'example.sql').read_bytes()
    contract = json.loads((examples / 'contract.json').read_bytes())

    def hash_of(raw):
        return hashlib.sha256(raw).hexdigest().upper()

    def invoke(*, rdl=expected_rdl, sql=expected_sql, reviewed=contract,
               generated=expected_sql, error=None):
        for path, value in ((rdl_path, rdl), (sql_path, sql), (contract_path, reviewed)):
            path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        args = [python, '-I', '-B', '-W', 'error', copied, '--contract', contract_path,
                '--rdl', rdl_path, '--sql', sql_path]
        if generated is not None:
            copy_path.write_bytes(generated)
            args.extend(['--generated-copy', copy_path])
        before = {item.name: digest(item) for item in probe.iterdir()}
        result = run(args, cwd=probe, expected=2 if error else 0)
        assert {item.name: digest(item) for item in probe.iterdir()} == before
        assert all(value not in result.stdout + result.stderr for value in (
            'SELECT ', 'ExampleOperations', 'ItemName', 'DO-NOT-ECHO', 'Traceback', str(probe),
        ))
        if error:
            assert not result.stdout
            assert json.loads(result.stderr) == {'status': 'rejected', 'category': error}
            return
        assert not result.stderr
        return json.loads(result.stdout)

    first = invoke()
    prefix = b'DECLARE @StartDate datetime = ?;\nDECLARE @EndDate datetime = ?;\n\n'
    assert first == {
        'status': 'verified', 'source_rdl_sha256': hash_of(expected_rdl),
        'source_sql_sha256': hash_of(expected_sql),
        'bound_sql_sha256': hash_of(prefix + expected_sql),
    }
    assert invoke(generated=None) == first
    invoke(generated=expected_sql + b'DO-NOT-ECHO', error='source_changed')
    invoke(rdl=expected_rdl + b' ', error='source_changed')
    invoke(sql=expected_sql + b'DO-NOT-ECHO', error='source_changed')
    changed_sql = expected_sql.replace(b'ExampleOperations', b'DO-NOT-ECHO', 1)
    invoke(sql=changed_sql, reviewed={**contract, 'source_sql_sha256': hash_of(changed_sql)}, error='source_changed')
    changed_sql = expected_sql.replace(b'\n', b'\r\n')
    invoke(sql=changed_sql, reviewed={**contract, 'source_sql_sha256': hash_of(changed_sql)}, error='source_changed')

    def reviewed_xml(raw, *, error='source_changed'):
        return invoke(rdl=raw, reviewed={**contract, 'source_rdl_sha256': hash_of(raw)}, error=error)

    for before, after in (
        (b'=Parameters!StartDate.Value', b'=Parameters!EndDate.Value'),
        (b'Name="@EndDate"', b'Name="@Other"'),
        (b'</QueryParameters>', b'<QueryParameter Name="@Other"><Value>Other</Value></QueryParameter></QueryParameters>'),
        (b'<DataSet Name="DataSet1">', b'<DataSet Name="Wrong">'),
        (b'</DataSet>', b'</DataSet><DataSet Name="DataSet2"/>'),
    ):
        reviewed_xml(expected_rdl.replace(before, after, 1))

    for before, after in (
        (b'<DataField>ItemName</DataField>', b'<DataField>DO-NOT-ECHO</DataField>'),
        (b'Name="ServiceLabel"', b'Name="ItemName"'),
        (b'<rd:TypeName>System.DateTime</rd:TypeName>', b'<rd:TypeName>System.String</rd:TypeName>'),
        (b'<Fields>', b'<Fields><Field Name="extra"/>'),
        (b'</CommandText>', b'<Extra/>DO-NOT-ECHO</CommandText>'),
        (b'</CommandText>', b'</CommandText><CommandText>duplicate</CommandText>'),
    ):
        reviewed_xml(expected_rdl.replace(before, after, 1))

    doctype = b'<!DOCTYPE Report [<!ENTITY sample "DO-NOT-ECHO">]>\n'
    with_dtd = expected_rdl.replace(b'<Report ', doctype + b'<Report ', 1)
    reviewed_xml(with_dtd)
    reviewed_xml(with_dtd.decode().replace('utf-8', 'utf-16').encode('utf-16'))
    reviewed_xml(expected_rdl[:-12])
    # Teams may declare RDL fields in a different order than the SQL result.
    import xml.etree.ElementTree as ET
    root = ET.fromstring(expected_rdl)
    fields = root.find('.//{*}Fields')
    fields[:] = list(reversed(fields[:]))
    reordered = reviewed_xml(ET.tostring(root), error=None)
    assert reordered['source_sql_sha256'] == first['source_sql_sha256']
    assert reordered['bound_sql_sha256'] == first['bound_sql_sha256']

    for raw in (b'\xff', b'{"columns": [], "columns": []}', b'{"columns":[NaN]}'):
        invoke(reviewed=raw, error='invalid_contract')
    for columns in (contract['columns'][:-1], ['Example'] * 8, [True] * 8):
        invoke(reviewed={**contract, 'columns': columns}, error='invalid_contract')
    bounded_contract = json.dumps(contract).encode().ljust(65_536)
    assert invoke(reviewed=bounded_contract) == first
    invoke(reviewed=bounded_contract + b' ', error='invalid_contract')
    oversized_xml = expected_rdl.ljust(1_048_577)
    reviewed_xml(oversized_xml)
    assert invoke(reviewed=b'\xef\xbb\xbf' + json.dumps(contract).encode()) == first
    assert invoke() == first and copied.read_bytes() == script.read_bytes()
    return [
        'reviewed_source_and_adapter_prefix_digests',
        'source_pins_exact_sql_and_generated_copy',
        'dataset_and_ordered_parameter_binding',
        'field_names_types_and_scalar_xml_content',
        'doctype_refusal_and_parse_safeguards',
        'rdl_and_sql_field_order_are_independent',
        'bounded_read_only_input_and_fixed_diagnostics',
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
    print('RDL_QUERY_SOURCE_QUALIFICATION ' + json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('packages', 'workspace', 'report', 'python-receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-build', type=Path, required=True)
    args = parser.parse_args()
    qualify(args.packages, args.workspace, args.report, args.python_receipt, args.reference_build)
