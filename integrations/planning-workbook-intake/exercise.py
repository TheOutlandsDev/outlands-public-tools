"""Verify and load fictional planning workbooks using four pinned ZIPs."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile


ARCHIVES = {
    'workbook-snapshot-manifest-validator-0.1.0.zip': 'a254f9b5be4a93c83cd5a71cd1e83c519b923e89cd43c109daefe3dd32b56b0e',
    'order-and-part-mapping-workbook-extractor-0.1.0.zip': '1b9d0378601a45b55dcce7a6d2ab823e16d4411ab737476103dc73bb7a9db6b5',
    'repeated-block-wip-workbook-extractor-0.1.0.zip': '0926a0dcd23453b16c20a584a6e96ab97b0fe391d386d58fa247966d9582981b',
    'manifest-backed-planning-snapshot-loader-0.1.0.zip': '2083fb92f74feffd2fb5221e895b5678ba4078b8f6c42c6ec98153b8ab0dbfe6',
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
                raw = source.read(limit + 1)
        except OSError:
            raise ValueError(f'Unable to read {name}') from None
        require(len(raw) <= limit and sha256(raw).hexdigest() == digest,
                f'SHA-256 mismatch for {name}')
        verified[name] = raw
    return verified


def run(folder, *argv, expected=0):
    proc = subprocess.run([sys.executable, '-B', *map(str, argv)], cwd=folder,
                          stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', timeout=60)
    require(proc.returncode == expected,
            f'{argv[0]} expected exit {expected}, got {proc.returncode}: {proc.stderr[:240]}')
    return proc


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    path.write_bytes((json.dumps(value, indent=2) + '\n').encode('utf-8'))
    return path


def check_manifest(work, validator):
    snapshot = work / 'tabular-snapshots'
    run(validator, 'examples/make_snapshots.py', snapshot)
    manifest = snapshot / 'manifest.json'
    args = ('snapshot_manifest.py',)
    clean = json.loads(run(validator, *args, manifest).stdout)
    counts = {source['kind']: source['data_rows'] for source in clean['sources']}
    require(counts == {'inventory': 3, 'scrap': 5}, 'Unexpected tabular source counts')

    contract = read(manifest)
    contract['sources'][0]['data_rows'] += 1
    wrong_count = save(snapshot / 'wrong-count.json', contract)
    refused = run(validator, *args, wrong_count, expected=2)
    require(not refused.stdout and 'data_rows gate' in refused.stderr,
            'The tabular validator accepted a wrong row count for a matching workbook')
    return {'verified_rows': counts, 'wrong_count_exit_code': refused.returncode}


def check_planning(work, order_tool, wip_tool, loader):
    snapshot = work / 'planning-snapshot'
    run(loader, 'examples/make_snapshot.py', snapshot)
    manifest = snapshot / 'manifest.json'
    originals = {p: p.read_bytes() for p in snapshot.rglob('*') if p.is_file()}
    contract = read(manifest)
    order_pin, inventory_pin = contract['orders'], contract['sources'][0]
    order_args = ('order_mapping_workbook.py', snapshot / order_pin['path'],
                  '--sha256', order_pin['sha256'])
    orders = json.loads(run(order_tool, *order_args).stdout)
    wip_args = ('wip_workbook.py', snapshot / inventory_pin['path'],
                '--sha256', inventory_pin['sha256'], '--expected-count',
                inventory_pin['expected_normalized_rows'])
    inventory = json.loads(run(wip_tool, *wip_args).stdout)
    args = ('planning_snapshot.py',)
    loaded = json.loads(run(loader, *args, snapshot, manifest).stdout)
    counts = {
        'customer_order_count': len(orders['customer_orders']), 'panel_order_count': len(orders['panel_orders']),
        'mapping_count': len(orders['mappings']), 'wip_record_count': len(inventory['records']),
    }
    require(counts == {'customer_order_count': 118, 'panel_order_count': 2,
                       'mapping_count': 9, 'wip_record_count': 130}
            and inventory['record_count'] == counts['wip_record_count']
            and all(loaded['summary'][key] == value for key, value in counts.items()),
            'The extractors and snapshot loader did not agree on counts')
    require(all(loaded[key] == orders[key] for key in ('customer_orders', 'panel_orders', 'mappings'))
            and loaded['wip_records'] == inventory['records'],
            'The loader changed extracted records or source row positions')
    require(orders['source_sha256'] == order_pin['sha256'] == loaded['summary']['orders_source_sha256'].lower()
            and inventory['source_sha256'] == inventory_pin['sha256']
            == loaded['summary']['inventory_source_sha256'].lower(),
            'The loader and extractors reported different source checksums')

    wrong_counts = read(manifest)
    wrong_counts['orders']['panel_order_count'] += 1
    invalid = save(work / 'wrong-planning-count.json', wrong_counts)
    count_failure = run(loader, *args, snapshot, invalid, expected=2)
    require(not count_failure.stdout and 'extracted order and mapping counts changed' in count_failure.stderr,
            'The loader accepted an incorrect count for matching workbook bytes')

    changed = work / 'changed-planning-snapshot'
    copytree(snapshot, changed)
    changed_inventory = changed / inventory_pin['path']
    original = changed_inventory.read_bytes()
    changed_inventory.write_bytes(bytes([original[0] ^ 1]) + original[1:])
    loader_failure = run(loader, *args, changed, changed / 'manifest.json', expected=2)
    extractor_failure = run(wip_tool, wip_args[0], changed_inventory, *wip_args[2:], expected=2)
    require(not loader_failure.stdout and 'inventory workbook failed its checksum gate' in loader_failure.stderr
            and not extractor_failure.stdout and 'checksum' in extractor_failure.stderr.lower(),
            'A changed inventory workbook was not refused at the checksum gate')
    require(originals == {p: p.read_bytes() for p in snapshot.rglob('*') if p.is_file()},
            'The original snapshot files changed during intake')
    return {'counts': counts, 'typed_records_and_hashes_match': True, 'original_inputs_preserved': True,
            'wrong_count_exit_code': count_failure.returncode,
            'changed_workbook_loader_exit_code': loader_failure.returncode,
            'changed_workbook_extractor_exit_code': extractor_failure.returncode}


def exercise(work, archives):
    # verified_archives checks all release hashes before any ZIP is opened.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    validator, orders, inventory, loader = (work / Path(name).stem for name in archives)
    return {'status': 'PASS', 'archive_sha256': ARCHIVES,
            'tabular_manifest': check_manifest(work, validator),
            'planning_snapshot': check_planning(work, orders, inventory, loader)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True,
                        help='Directory containing all four original release ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-workbook-intake-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
            results = exercise(Path(temp), archives)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(results, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
