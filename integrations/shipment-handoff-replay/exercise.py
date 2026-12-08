"""Review saved fictional handoffs and outbound replay using four pinned ZIPs."""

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
    'shipment-readiness-reporter-0.1.0.zip': 'fc8674a788426494a9cb824a0033313d1d2c4051f77b756d84db338234a36f38',
    'shipment-event-handoff-validator-0.1.0.zip': 'dac038f893f6473945e896f0cb6889e40994d6c94298f5ad9bbad771caffdbd3',
    'outbound-event-identity-allocation-checker-0.1.0.zip': '9b9e68c0f79a42cbddb20358b1fcb8ddd975f9a0c5a8311f56129ab7ce4e2974',
    'outbound-event-projection-reporter-0.1.0.zip': 'fc9e948e550775029e7d75dc48efa730bf9108910130ec45b91ab9b92720b882',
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


def check_readiness(work, reporter):
    source = reporter / 'examples/snapshot.json'
    original = source.read_bytes()
    snapshot = json.loads(original)
    order_id = snapshot['orders'][0]['row_id']
    args = ('shipment_readiness.py',)
    initial = json.loads(run(reporter, *args, source).stdout)
    before = next(row for row in initial['rows'] if row['row_id'] == order_id)
    require(before['readiness_state'] == 'PARTIALLY_READY_FOR_LOGISTICS'
            and before['ready_for_logistics_quantity'] == 180
            and before['production_remaining_quantity'] == 120,
            'The fictional docked order did not show the expected partial readiness')

    snapshot['handoff_states'][0]['lifecycle_state'] = 'RETURNED_TO_FLEX'
    returned = save(work / 'returned-lot-snapshot.json', snapshot)
    rerun = json.loads(run(reporter, *args, returned).stdout)
    after = next(row for row in rerun['rows'] if row['row_id'] == order_id)
    require(after['readiness_state'] == 'DOCKED_AWAITING_FLEX_CLEARANCE'
            and after['ready_for_logistics_quantity'] == 0
            and after['production_remaining_quantity'] == 300
            and all(report['database_writes'] is False and report['shipment_recorded'] is False
                    for report in (initial, rerun)),
            'A saved return did not remove the ready quantity without recording a shipment')
    require(source.read_bytes() == original, 'The original readiness snapshot changed')
    return {'ready_before_return': before['ready_for_logistics_quantity'],
            'ready_after_return': after['ready_for_logistics_quantity'],
            'production_remaining_after_return': after['production_remaining_quantity'],
            'shipment_recorded': rerun['shipment_recorded']}


def check_event_records(work, validator, checked_id):
    source = work / 'fictional-handoff-records.json'
    run(validator, 'examples/make_records.py', source)
    original = source.read_bytes()
    args = ('shipment_events.py',)
    report = json.loads(run(validator, *args, source).stdout)
    require(report['status'] == 'PASS' and report['record_count'] == 4
            and report['records'][0]['kind'] == 'dock-event'
            and report['records'][0]['event_id'] == checked_id,
            'The verified dock ID differed from the identity checker result')

    changed = json.loads(original)
    changed['records'][1]['quantity'] += 1
    changed_file = save(work / 'changed-handoff-records.json', changed)
    bad = run(validator, *args, changed_file, expected=2)
    require(not bad.stdout and 'Event ID mismatch in record 2' in bad.stderr,
            'The validator accepted a changed quantity with the old handoff event ID')
    require(source.read_bytes() == original, 'The original handoff records changed')
    return {'verified_records': report['record_count'], 'dock_identity_matches': True,
            'changed_quantity_exit_code': bad.returncode}


def check_outbound(work, checker, validator, projector):
    source = checker / 'examples/outbound-event.json'
    projection_source = projector / 'examples/fictional-shipments.json'
    originals = {path: path.read_bytes() for path in (source, projection_source)}
    identity_input = json.loads(originals[source])
    checked = json.loads(run(checker, 'outbound_event_identity_checker.py', source).stdout)
    event_id = checked['event_identity']
    require(checked['status'] == 'PASS' and checked['lot_count'] == 2
            and [lot['quantity'] for lot in checked['lot_allocations']] == [180, 120],
            'The recorded lot IDs and quantities were not paired correctly')
    event_summary = check_event_records(work, validator, event_id)

    snapshot = json.loads(originals[projection_source])
    event = snapshot['events'][0]
    # Use the identity and lot fields checked above with the separate saved outbound evidence.
    event.update(identity_input, event_identity=event_id)
    new_file = save(work / 'new-outbound.json', snapshot)
    args = ('outbound_event_projection.py',)
    new = json.loads(run(projector, *args, new_file).stdout)
    require(new['new_event_count'] == 1 and new['replayed_event_count'] == 0
            and len(new['rows']) == 1, 'The unseen event did not project exactly once')
    row = new['rows'][0]
    require(row['event_identity'] == event_id and row['lot_count'] == 2
            and row['transacted_quantity'] == 300
            and not {'carrier', 'tracking_number', 'transacted_by', 'transaction_comment',
                     'lot_ids', 'lot_quantities'}.intersection(row),
            'Projection did not retain the verified identity and lot count within its output fields')

    snapshot['seen_event_ids'] = [event_id]
    replay_file = save(work / 'seen-outbound.json', snapshot)
    replay = json.loads(run(projector, *args, replay_file).stdout)
    require(replay['new_event_count'] == 0 and replay['replayed_event_count'] == 1 and replay['rows'] == [],
            'Replay emitted a row for a seen event')

    snapshot['seen_event_ids'] = []
    event['lot_quantities'] = '300'
    malformed = save(work / 'ambiguous-outbound.json', snapshot)
    refused = run(projector, *args, malformed, expected=2)
    require(not refused.stdout and 'same non-zero number' in refused.stderr,
            'An unseen event with unpaired lot quantities was accepted')
    require(all(path.read_bytes() == data for path, data in originals.items()),
            'The original outbound evidence changed')
    return event_summary, {'lot_count': row['lot_count'], 'initial_new_rows': len(new['rows']),
                           'replay_new_rows': len(replay['rows']), 'replayed_events': replay['replayed_event_count'],
                           'source_only_fields_omitted': True, 'ambiguous_lots_exit_code': refused.returncode}


def exercise(work, archives):
    # verified_archives checks the exact release hashes before opening a ZIP.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    readiness, validator, checker, projector = (work / Path(name).stem for name in archives)
    readiness_summary = check_readiness(work, readiness)
    records_summary, outbound_summary = check_outbound(work, checker, validator, projector)
    return {'status': 'PASS', 'archive_sha256': ARCHIVES,
            'readiness': readiness_summary, 'event_records': records_summary,
            'outbound': outbound_summary, 'source_inputs_preserved': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True,
                        help='Directory containing all four original release ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-shipment-replay-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
            results = exercise(Path(temp), archives)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(results, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
