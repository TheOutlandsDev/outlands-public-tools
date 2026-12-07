"""Back up, transfer, and restore a fictional database using published tools."""

import argparse
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile


ARCHIVES = {
    'sqlite-integrity-backup-0.1.0.zip': 'b5b5752006ebcab0da67406a1f9f7a030106f5e2c5ef7b9b622739da79c4d1c1',
    'verified-transfers-0.1.0.zip': '8b279341ce0ab4e676abb705e546c25b65ede48703ea5c30199ea6e67925b83f',
    'backup-chain-checker-0.1.0.zip': '47d529af73f67a8aa3802fae1c8737f4cd325d21b094ba58645779275d8f75e4',
    'backup-retention-planner-0.1.0.zip': '8122b4c27f9bffcd69a7fa7c339b46e70090828b5e12e3aacee4393e1aa163ce',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verified_archives(directory):
    limit = 2 * 1024 * 1024
    verified = {}
    for name, digest in ARCHIVES.items():
        try:
            with (directory / name).open('rb') as source:
                data = source.read(limit + 1)
        except OSError:
            raise ValueError(f'Unable to read {name}') from None
        require(len(data) <= limit and sha256(data).hexdigest() == digest,
                f'SHA-256 mismatch for {name}')
        verified[name] = data
    return verified


def run(folder, *argv, expected=0, error=''):
    proc = subprocess.run([sys.executable, '-B', *map(str, argv)], cwd=folder,
                          stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', timeout=60)
    require(proc.returncode == expected and proc.stderr.strip() == error,
            f'{argv[0]} expected exit {expected}, got {proc.returncode}: {proc.stderr.strip()}')
    return json.loads(proc.stdout) if proc.stdout else None


def sample_rows(database):
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
        return connection.execute('SELECT id, value FROM sample ORDER BY id').fetchall()


def exercise(work, archives):
    # The four fixed release pins were checked before extraction.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    sqlite = work / 'sqlite-integrity-backup-0.1.0'
    transfer = work / 'verified-transfers-0.1.0'
    chain = work / 'backup-chain-checker-0.1.0'
    retention = work / 'backup-retention-planner-0.1.0'
    originals = {path: path.read_bytes() for tool in (chain, retention)
                 for path in (tool / 'examples').glob('*.json')}

    source = work / 'fictional.sqlite'
    closed = work / 'closed-backup'
    closed.mkdir()
    backup = closed / 'backup.sqlite'
    run(sqlite, 'examples/create_sample.py', source)
    source_bytes = source.read_bytes()
    check_args = ('-m', 'opskit', 'sqlite', 'check')
    backup_args = ('-m', 'opskit', 'sqlite', 'backup', source, backup)
    check = run(sqlite, *check_args, source, '--full')
    require(check['ok'] is True and check['read_only'] is True and not check['foreign_key_violations'],
            'The fictional source database failed its integrity check')
    created = run(sqlite, *backup_args)
    backup_bytes = backup.read_bytes()
    digest = sha256(backup_bytes).hexdigest()
    require(created['validated'] is True and created['replaced_existing'] is False
            and created['sha256'] == digest and created['bytes'] == len(backup_bytes),
            'The backup did not match its reported size and hash')
    run(sqlite, *backup_args, expected=2, error='Could not complete the supplied SQLite operation.')

    # The SQLite backup command has closed its connections. The state directory holds only the backup.
    bundle = work / 'bundle'
    restored_dir = work / 'restored'
    run(transfer, 'transfer.py', 'backup', '--source', closed, '--destination', bundle, '--confirm-stopped')
    inventory = [{'path': backup.name, 'size': len(backup_bytes), 'sha256': digest}]
    reviewed = {'schema_version': 1, 'format': 'opaque-data-handoff-v1', 'inventory': inventory}
    manifest_path = bundle / 'MANIFEST.json'
    manifest = manifest_path.read_bytes()
    require(json.loads(manifest) == reviewed, 'The bundle manifest differs from the verified backup')
    pin = sha256(manifest).hexdigest()
    verify_args = ('transfer.py', 'verify', '--bundle', bundle, '--expected-manifest-sha')
    verified = run(transfer, *verify_args, pin)
    bad_pin = '0' * 64
    wrong = run(transfer, *verify_args, bad_pin, expected=2)
    require(verified['status'] == 'VERIFIED' and verified['files'] == 1 and verified['manifest_sha256'] == pin
            and wrong['status'] == 'ERROR', 'The bundle did not enforce the reviewed manifest pin')
    restore_args = ('transfer.py', 'restore', '--bundle', bundle, '--destination', restored_dir,
                    '--expected-manifest-sha', pin)
    unconfirmed = run(transfer, *restore_args, expected=2)
    require(unconfirmed['status'] == 'ERROR' and not restored_dir.exists(), 'Unconfirmed restore made a destination')
    restored = run(transfer, *restore_args, '--confirm-stopped')
    require(restored['status'] == 'VERIFIED' and restored['manifest_sha256'] == pin,
            'The confirmed restore did not verify')
    repeated = run(transfer, *restore_args, '--confirm-stopped', expected=2)
    restored_db = restored_dir / backup.name
    require(repeated['status'] == 'ERROR' and restored_db.read_bytes() == backup_bytes,
            'Restore changed the verified backup bytes or replaced an existing destination')

    restored_check = run(sqlite, *check_args, restored_db, '--full')
    rows = sample_rows(restored_db)
    require(restored_check['ok'] is True and not restored_check['foreign_key_violations']
            and rows == sample_rows(source) == [(1, 'fictional sample')], 'Restored SQLite data did not match')

    complete = run(chain, 'chain_check.py', '--plan', 'examples/valid-chain.json')
    missing = run(chain, 'chain_check.py', '--plan', 'examples/missing-parent.json', expected=1)
    require(complete['status'] == 'DECLARED_CHAIN_CONSISTENT'
            and complete['target']['declared_order'] == ['sample_full', 'sample_first', 'sample_second']
            and missing['status'] == 'REVIEW_REQUIRED' and missing['target']['declared_order'] == []
            and 'PARENT_NOT_FOUND' in missing['snapshots'][0]['issues'], 'The declared chain checks did not agree')
    mixed = run(retention, 'retention_plan.py', '--plan', 'examples/plan.json', expected=1)
    kept = run(retention, 'retention_plan.py', '--plan', 'examples/keep-only-plan.json')
    require(mixed['status'] == 'REVIEW_REQUIRED' and mixed['counts']['keep'] == 5 and mixed['counts']['review'] == 1
            and kept['status'] == 'KEEP_ONLY_PLAN' and kept['counts']['keep'] == 3
            and all(report['deletion_performed'] is False and report['deletion_authorized'] is False
                    for report in (complete, missing, mixed, kept)), 'The declared retention checks did not agree')
    originals.update({source: source_bytes, backup: backup_bytes, manifest_path: manifest})
    require(all(path.read_bytes() == data for path, data in originals.items()), 'Input evidence changed')

    return {
        'status': 'PASS',
        'archive_sha256': {name: sha256(data).hexdigest() for name, data in archives.items()},
        'database': {'backup_hash_verified': True, 'restored_integrity': True, 'matching_rows': len(rows)},
        'transfer': {'verified_files': verified['files'], 'wrong_pin_refused': True,
                     'unconfirmed_restore_refused': True, 'existing_destination_preserved': True},
        'chain': {'consistent_snapshots': len(complete['target']['declared_order']), 'missing': 'PARENT_NOT_FOUND'},
        'retention': {'protected': mixed['counts']['keep'], 'review': mixed['counts']['review'],
                      'keep_only': kept['counts']['keep']},
        'input_bytes_preserved': True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', required=True, type=Path, help='Directory containing the four published ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-backup-restore-',
                                dir=Path(gettempdir()).resolve(strict=True)) as folder:
            report = exercise(Path(folder), archives)
    except (OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
