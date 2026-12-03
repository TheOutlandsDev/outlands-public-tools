"""Verify four published ZIPs and review a fictional release offline."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile


ARCHIVES = {
    'source-inventory-diff-0.1.0.zip': '96660698811dc4bee7b0c0ea1b6b0883f086d3a4b52e785b604404f5a059e386',
    'dependency-lock-tools-0.1.0.zip': 'eab3555e0cabd65a96f3d52e057d124249c89ada816ae53f2d7f2335d0e323dd',
    'dependency-lock-diff-0.1.0.zip': '6f6911272bd43bdad5f7077ba2cafd57cd11223ca4171a6d8bab30a914884414',
    'zip-package-policy-0.1.0.zip': 'a036f9d393b8290560c603a6e5ef327f7889c8c0cacca3bce7bfb1f650837a54',
}
POWERSHELL_VERSION = '7.6.10'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_archives(directory):
    reviewed = {}
    limit = 2 * 1024 * 1024
    for filename, digest in ARCHIVES.items():
        try:
            with (directory / filename).open('rb') as archive:
                data = archive.read(limit + 1)
        except OSError:
            raise ValueError(f'Unable to read {filename}') from None
        require(len(data) <= limit and sha256(data).hexdigest() == digest,
                f'SHA-256 mismatch for {filename}')
        reviewed[filename] = data
    return reviewed


def checked_output(command, expected=0):
    proc = subprocess.run(list(map(str, command)), stdin=subprocess.DEVNULL,
                          capture_output=True, encoding='utf-8', timeout=60)
    require(proc.returncode == expected and not proc.stderr,
            f'{Path(command[0]).name} expected exit {expected}, got {proc.returncode}')
    return proc.stdout


def python_report(script, *args, expected=0):
    return json.loads(checked_output([sys.executable, '-B', script, *args], expected))


def fictional_pip_report(path, label):
    digest = sha256(label.encode('ascii')).hexdigest()
    path.write_text(json.dumps({'version': '1', 'install': [{
        'metadata': {'name': 'Fictional_Package', 'version': '1.2.3'},
        'download_info': {'archive_info': {'hashes': {'sha256': digest}}},
    }]}), encoding='utf-8')


def create_candidate(path, lock_bytes):
    with ZipFile(path, 'x') as archive:
        archive.writestr('README.txt', b'Fictional release candidate.\n')
        archive.writestr('requirements.lock', lock_bytes)


def exercise(work, archives, pwsh):
    version = checked_output([pwsh, '-NoLogo', '-NoProfile', '-Command',
                              '$PSVersionTable.PSVersion.ToString()']).strip()
    require(version == POWERSHELL_VERSION, f'PowerShell {POWERSHELL_VERSION} is required, found {version}')
    runtimes = work / 'tools'
    runtimes.mkdir()
    # Every archive matched a fixed digest before any extraction.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(runtimes)
    inventory = runtimes / 'source-inventory-diff-0.1.0'
    lock_tools = runtimes / 'dependency-lock-tools-0.1.0'
    lock_diff = runtimes / 'dependency-lock-diff-0.1.0/lock_diff.py'
    zip_policy = runtimes / 'zip-package-policy-0.1.0/Test-ZipPackagePolicy.ps1'

    before = inventory / 'examples/before'
    inv_cli = inventory / 'inventory_diff.py'
    matched = python_report(inv_cli, '--before', before, '--after', before)
    changed = python_report(inv_cli, '--before', before, '--after', inventory / 'examples/after', expected=1)
    coverage = python_report(inv_cli, '--before', before, '--after',
                             inventory / 'examples/coverage-changed', expected=1)
    require(matched['status'] == 'MATCHING_SELECTED_RECORDS' and matched['counts']['unchanged'] == 4
            and changed['counts']['hash_or_size_changed'] == 1
            and changed['counts']['mtime_only_changed'] == 1
            and changed['counts']['only_in_after'] == 2 and changed['counts']['only_in_before'] == 1
            and changed['renames_verified'] is False
            and coverage['status'] == 'REVIEW_REQUIRED'
            and 'DIRECTORY_EXCLUSIONS_DIFFER' in coverage['coverage']['issues'],
            'Unexpected inventory or coverage result')

    reports, locks = [], []
    for label in ('previous', 'candidate'):
        report = work / f'{label}.json'
        lock = work / f'{label}.lock'
        fictional_pip_report(report, label)
        result = python_report(lock_tools / 'report_to_lock.py', '--report', report, '--output', lock)
        require(result == {'result': 'LOCK_WRITTEN', 'packages': 1}, 'Fictional lock was not written')
        reports.append(report)
        locks.append(lock)
    retained = {path: path.read_bytes() for path in (*reports, *locks)}
    valid = python_report(lock_tools / 'verify_locks.py', *locks)
    require(valid == {'result': 'PASS', 'locks': 2, 'package_records': 2}, 'Generated locks failed validation')
    same_lock = python_report(lock_diff, '--before', locks[0], '--after', locks[0])
    lock_change = python_report(lock_diff, '--before', locks[0], '--after', locks[1], expected=1)
    require(same_lock['status'] == 'MATCHING_LOCK_RECORDS'
            and lock_change['status'] == 'LOCK_DIFFERENCES_REPORTED'
            and lock_change['counts']['hash_only_changed'] == 1
            and lock_change['counts']['version_text_changed'] == 0
            and lock_change['rows'][0]['classification'] == 'HASH_ONLY_CHANGED',
            'The generated locks did not yield a hash-only finding')
    python_report(lock_tools / 'report_to_lock.py', '--report', reports[0], '--output', locks[0], expected=2)

    approved, candidate = work / 'approved.zip', work / 'candidate.zip'
    create_candidate(approved, retained[locks[0]])
    create_candidate(candidate, retained[locks[1]])
    retained.update({path: path.read_bytes() for path in (approved, candidate)})
    policy = work / 'policy.json'
    members = ['README.txt', 'requirements.lock']
    policy.write_text(json.dumps({'schemaVersion': 1, 'requiredMembers': members, 'allowedMembers': members,
                                  'expectedSha256': sha256(retained[approved]).hexdigest()}), encoding='utf-8')
    retained[policy] = policy.read_bytes()
    command = [pwsh, '-NoLogo', '-NoProfile', '-File', zip_policy]
    clean = json.loads(checked_output([*command, '-ArchivePath', approved, '-PolicyPath', policy]))
    drift = json.loads(checked_output([*command, '-ArchivePath', candidate, '-PolicyPath', policy], 1))
    require(clean['status'] == 'pass' and clean['archive']['files'] == 2 and not clean['findings']
            and drift['status'] == 'findings' and drift['archive']['files'] == 2
            and [finding['code'] for finding in drift['findings']] == ['archive_sha256_mismatch'],
            'The archive policy failed to distinguish the approved and changed ZIPs')
    require(all(path.read_bytes() == data for path, data in retained.items()), 'An input or existing lock was modified')
    return {
        'status': 'PASS', 'powershell': version,
        'archive_sha256': {name: sha256(data).hexdigest() for name, data in archives.items()},
        'inventory': {'matching': matched['status'], 'changed_content': changed['counts']['hash_or_size_changed'],
                      'coverage_drift': 'DIRECTORY_EXCLUSIONS_DIFFER'},
        'locks': {'validated': valid['locks'], 'matching': same_lock['status'],
                  'change': lock_change['rows'][0]['classification'], 'overwrite_refused': True},
        'zip_policy': {'approved': clean['status'], 'changed': drift['findings'][0]['code']},
        'inputs_preserved': True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True, help='Directory containing the four release ZIPs')
    parser.add_argument('--pwsh', default='pwsh', help='PowerShell 7.6.10 executable or its absolute path')
    args = parser.parse_args()
    try:
        archives = verify_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-release-change-', dir=Path(gettempdir()).resolve(strict=True)) as folder:
            result = exercise(Path(folder), archives, args.pwsh)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
