"""Triage fictional Windows hardware events and temperatures from four pinned ZIPs."""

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
    'windows-event-cursor-replay-0.1.0.zip': 'c18dbcc1e866a78a0a3ff4b506918ea30f801ee05fba7e1d6037f6a3be2efd03',
    'windows-hardware-event-payload-parser-0.1.0.zip': 'c2ad7e263c2441db75885cb65e312cdd87cd7782be9e7a2c39c05f494239d0f7',
    'hardware-event-diagnostic-assessor-0.1.0.zip': 'e0f9841029832f7f4e80be9b855446d960f21af5022b0b5ba32848d175b59f70',
    'thermal-incident-classifier-0.1.0.zip': '82cd14600e60e54f4cac581ca32363515a11dbceb993ee5c6db7c6e0af13c647',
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


# Keep the parser and assessor in their respective extracted directories.
ASSESS_EVENT = """
from dataclasses import replace
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys

from sentinel_monitor.diagnostic_engine import DiagnosticEngine
from sentinel_monitor.models import HardwareEvent, SystemSnapshot

row = json.loads(Path(sys.argv[1]).read_bytes())
start = datetime.fromisoformat(row.pop('timestamp'))
event = HardwareEvent(timestamp=start, **row)
snapshot = SystemSnapshot(
    timestamp=start, cpu_percent=10, per_cpu_percent=[10], cpu_frequency_mhz=None,
    memory_total_bytes=100, memory_used_bytes=20, memory_available_bytes=80, memory_percent=20,
    swap_total_bytes=0, swap_used_bytes=0, swap_percent=0, disks=[], disk_read_bps=0, disk_write_bps=0,
    network_receive_bps=0, network_send_bps=0, gpus=[], hardware_sensors=[], processes=[], uptime_seconds=0,
    source_status={'Windows diagnostics': 'Active: fictional'}, hardware_events=[event],
)
engine = DiagnosticEngine(auto_clear_samples=2, session_started=start)
results = [engine.evaluate(snapshot)]
for seconds in (1, 2):
    clean = replace(snapshot, timestamp=start + timedelta(seconds=seconds),
                    uptime_seconds=float(seconds), hardware_events=[])
    results.append(engine.evaluate(clean))
print(json.dumps({
    'states': [item.status for item in results],
    'severity': [item.severity for item in results],
    'resolved_after_two_clean_samples': results[-1].auto_cleared,
    'automatic_action_taken': any(item.automatic_action_taken for item in results),
}))
"""


def check_event_replay(work, cursor_tool, parser, assessor):
    source = parser / 'examples/events.json'
    saved = source.read_bytes()
    payloads = json.loads(saved)
    # Give the fictional Application event the same ID as the seen System event.
    payloads[-1]['record_id'] = 101
    payloads[1]['message'] = '  Fictional\u200b driver\t error.  '
    batch = save(work / 'fictional-event-batch.json', payloads)
    cursor = save(work / 'fictional-cursor.json', {
        'schema_version': 1, 'last_query': '2040-01-02T03:04:10Z',
        'seen': [{'channel': 'System', 'record_id': 101}],
    })
    args = ('windows_event_cursor_replay.py', '--events', batch)
    first = json.loads(run(cursor_tool, *args, '--cursor', cursor,
                           '--observed-at', '2040-01-02T03:08:00Z').stdout)
    keys = [(row['channel'], row['record_id']) for row in first['new_events']]
    require(first['cursor_loaded'] is True and first['query_since'] == '2040-01-02T03:04:08+00:00'
            and keys == [('System', 102), ('System', 103), ('Application', 101)],
            'The event cursor did not keep identities distinct by channel or preserve time order')

    next_cursor = save(work / 'next-cursor.json', first['next_cursor'])
    replay = json.loads(run(cursor_tool, *args, '--cursor', next_cursor,
                            '--observed-at', '2040-01-02T03:08:01Z').stdout)
    require(replay['cursor_loaded'] is True and replay['new_events'] == [],
            'Replaying the returned cursor emitted duplicates')

    by_key = {(row['channel'], row['record_id']): row for row in payloads}
    selected = save(work / 'new-event-payloads.json', [by_key[key] for key in keys])
    normalized = json.loads(run(parser, '-m', 'sentinel_monitor', '--input', selected).stdout)['events']
    categories = [(row['category'], row['severity']) for row in normalized]
    require([(row['channel'], row['record_id']) for row in normalized] == keys
            and categories == [('NVIDIA driver', 'critical'), ('Storage', 'warning'),
                               ('Application crash', 'critical')]
            and normalized[0]['message'] == 'Fictional driver error.',
            'The parser did not preserve the selected identities and normalize the payloads')

    driver_event = save(work / 'normalized-driver-event.json', normalized[0])
    diagnostic = json.loads(run(assessor, '-c', ASSESS_EVENT, driver_event).stdout)
    require(diagnostic == {'states': ['active', 'monitoring', 'resolved'],
                          'severity': ['critical', 'warning', 'normal'],
                          'resolved_after_two_clean_samples': True, 'automatic_action_taken': False},
            'The diagnostic engine did not resolve the normalized event after two clean samples')
    require(source.read_bytes() == saved, 'The original event fixture changed')
    return {'new_event_count': len(keys), 'replay_new_event_count': len(replay['new_events']),
            'same_id_other_channel_preserved': True, 'normalized_categories': [row[0] for row in categories],
            'driver_message_normalized': True, 'diagnostic': diagnostic}


def check_thermal(work, classifier):
    source = classifier / 'examples/thermal-snapshot.json'
    thresholds = classifier / 'examples/thresholds.json'
    args = ('thermal_incidents.py',)
    report = json.loads(run(classifier, *args, source, '--thresholds', thresholds).stdout)
    incidents = report['incidents']
    severity = {row['source']: row['severity'] for row in incidents}
    gpu_rows = [row for row in incidents if row['source'].startswith('gpu:')]
    require(len(incidents) == 3 and severity.get('sensor:demo-cpu') == 'warning'
            and severity.get('sensor:demo-storage') == 'critical' and len(gpu_rows) == 1
            and gpu_rows[0]['severity'] == 'critical' and 'sensor:demo-tjmax' not in severity,
            'The threshold readings or the static limit were classified incorrectly')

    cooler = read(source)
    for sensor in cooler['system']['hardware_sensors']:
        if sensor['identifier'] == 'demo-cpu':
            sensor['value'] = 74.9
        if sensor['identifier'] == 'demo-storage':
            sensor['value'] = 59.9
    cooler['gpus'][0]['temperature_c'] = 87.9
    cooler_path = save(work / 'just-below-thresholds.json', cooler)
    lower = json.loads(run(classifier, *args, cooler_path, '--thresholds', thresholds).stdout)
    require({row['source']: row['severity'] for row in lower['incidents']} == {
                'sensor:demo-storage': 'warning', gpu_rows[0]['source']: 'warning',
            }, 'Readings just below the thresholds did not change severity as expected')

    bad = save(work / 'invalid-thresholds.json', {'storage_warning_c': 61, 'storage_critical_c': 60})
    refused = run(classifier, *args, source, '--thresholds', bad, expected=2)
    require(not refused.stdout and 'must not exceed critical thresholds' in refused.stderr,
            'The thermal classifier accepted inverted thresholds')
    return {'cpu_at_warning': severity['sensor:demo-cpu'], 'storage_at_critical': severity['sensor:demo-storage'],
            'gpu_at_critical': gpu_rows[0]['severity'], 'static_limit_skipped': True,
            'lower_readings_verified': True, 'invalid_thresholds_exit_code': refused.returncode}


def exercise(work, archives):
    # verified_archives checks all release hashes before opening any ZIP.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    cursor, parser, assessor, thermal = (work / Path(name).stem for name in archives)
    return {'status': 'PASS', 'archive_sha256': ARCHIVES,
            'events': check_event_replay(work, cursor, parser, assessor),
            'thermal': check_thermal(work, thermal)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True,
                        help='Directory containing all four original release ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-hardware-triage-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
            results = exercise(Path(temp), archives)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(results, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
