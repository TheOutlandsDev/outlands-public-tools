"""Replay fictional telemetry degradation and recovery from four pinned ZIPs."""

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
    'telemetry-refresh-recovery-preview-0.1.0.zip': 'db3b9631ffeab7cee97ccb8a95ca51a7bb5870366f14f7e34b0cc0509db50a07',
    'telemetry-source-freshness-classifier-0.1.0.zip': 'f401b97a8281fcf62bcd542c44271f24df479bc75f87a48d82cd445707204357',
    'telemetry-incident-lifecycle-replay-0.1.0.zip': '55bed3bc9fd02e708e5dc91225fc6ec075239dbb539dc128f68e377b8153c943',
    'availability-evidence-exporter-0.1.0.zip': '8e395a6bdeb9ed18d32ae2fd15fbfc6944854b2de05684c2d587f58eb6a3491e',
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


def check_preview(work, tool, last_good):
    args = ('telemetry_refresh_recovery.py',)
    failure = read(tool / 'examples/refresh-timeout.json')
    failure['last_snapshot'] = last_good
    preview_file = save(work / 'fictional-timeout.json', failure)
    timeout = json.loads(run(tool, *args, preview_file).stdout)
    first = json.loads(run(tool, *args, 'examples/first-failure.json').stdout)
    closed = json.loads(run(tool, *args, save(work / 'closed-preview.json', dict(failure, closed=True))).stdout)
    require(timeout['last_sample'] == last_good['generated']
            and timeout['last_sample_available'] is True and timeout['severity'] == 'warning'
            and timeout['retry_delay_ms'] == 10_000 and 'Get-FictionalTasks' not in timeout['status_text']
            and first['last_sample_available'] is False and first['severity'] == 'critical'
            and closed['retry_delay_ms'] is None, 'Unexpected retained-sample or retry decision')
    return {'timeout_severity': timeout['severity'], 'last_sample_retained': timeout['last_sample_available'],
            'retry_delay_ms': timeout['retry_delay_ms'], 'first_failure_severity': first['severity'],
            'closed_retry_delay_ms': closed['retry_delay_ms']}


def check_lifecycle(work, classifier, replay_tool, snapshot):
    classify = ('telemetry_source_freshness.py',)
    stale = save(work / 'fictional-degraded.json', snapshot)
    classified = json.loads(run(classifier, *classify, stale).stdout)['incidents']
    warnings = {row['source']: row for row in classified}
    require(set(warnings) == {'collector:system', 'collector:demo_storage'}
            and all(row['severity'] == 'warning' for row in classified)
            and warnings['collector:system']['evidence']['used_fallback'] is True
            and warnings['collector:demo_storage']['evidence']['used_fallback'] is False,
            'The classifier did not distinguish cached and unavailable collectors')

    recovered = {**snapshot, 'source_health': {**snapshot['source_health'], 'system': {'state': 'fresh'}}}
    recovered_file = save(work / 'fictional-recovered.json', recovered)
    remaining = json.loads(run(classifier, *classify, recovered_file).stdout)['incidents']
    require(remaining == [warnings['collector:demo_storage']],
            'Recovery did not clear the warning for just the system collector')

    target = warnings['collector:system']['fingerprint']
    unrelated = warnings['collector:demo_storage']['fingerprint']
    # Replay takes the five saved candidate fields and recomputes each fingerprint.
    observations = [
        {'action': 'snapshot', 'snapshot': {'generated': f'2030-01-12T18:{minute:02}:00+00:00',
                                           'overall_status': 'warning'},
         'incidents': [{key: value for key, value in row.items() if key != 'fingerprint'} for row in rows]}
        for minute, rows in enumerate((classified, remaining, remaining), start=1)
    ]
    recording = {'clean_samples': 2, 'steps': [
        observations[0], {'action': 'acknowledge', 'fingerprint': target},
        {'action': 'clear_resolved'}, observations[1], observations[2], {'action': 'clear_resolved'},
    ]}
    recording_file = save(work / 'recovery-recording.json', recording)
    args = ('telemetry_incident_replay.py',)
    result = json.loads(run(replay_tool, *args, recording_file).stdout)
    opened, acknowledge, early_clear, first_clean, second_clean, final_clear = result['steps']
    timeline = [next(row for row in step['incidents'] if row['fingerprint'] == target)
                for step in (opened, first_clean, second_clean)]
    states = [row['state'] for row in timeline]
    require(result['integrity_check'] == 'ok' and acknowledge['acknowledged'] is True
            and early_clear['cleared'] == 0 and final_clear['cleared'] == 1
            and states == ['active', 'monitoring', 'resolved']
            and [row['clean_count'] for row in timeline] == [0, 1, 2]
            and [(row['fingerprint'], row['state']) for row in result['final_incidents']] == [(unrelated, 'active')],
            'Replay did not preserve the fingerprint, recover after two samples, and clear only resolved data')

    observations[2]['snapshot']['generated'] = observations[1]['snapshot']['generated']
    invalid = run(replay_tool, *args, save(work / 'invalid-time-recording.json', recording), expected=2)
    require(not invalid.stdout and 'times must strictly increase' in invalid.stderr,
            'Replay accepted non-increasing observation times')
    return {'freshness_warning_count': len(classified), 'fingerprint_acknowledged': acknowledge['acknowledged'],
            'states': states, 'early_clear_count': early_clear['cleared'],
            'resolved_clear_count': final_clear['cleared'], 'unrelated_active_preserved': True,
            'invalid_time_exit_code': invalid.returncode}


def check_export(work, exporter, fresh_evidence, degraded):
    args = ('-m', 'availability_evidence', '--input')
    fresh = json.loads(run(exporter, *args, save(work / 'fresh-evidence.json', fresh_evidence)).stdout)
    stale_evidence = dict(fresh_evidence, snapshot=degraded)
    stale_file = save(work / 'stale-evidence.json', stale_evidence)
    stale = json.loads(run(exporter, *args, stale_file).stdout)
    require(fresh['safety']['maximumCpuTemperatureC'] == 61.0
            and stale['safety'] == {'diskFreePercent': None, 'maximumCpuTemperatureC': None,
                                    'maximumGpuTemperatureC': None, 'hardwareQuarantine': 'unavailable',
                                    'criticalHardwareEvents': []},
            'The stale export retained readings or lost the expected fresh fixture')
    signal = stale_evidence['signals'][0]
    original = signal['result']
    signal['result'] = {'metrics': dict(reversed(original['metrics'].items())), 'check': original['check']}
    reordered_file = save(work / 'reordered-evidence.json', stale_evidence)
    reordered = json.loads(run(exporter, *args, reordered_file).stdout)
    require(stale_file.read_bytes() != reordered_file.read_bytes()
            and stale['signals'] == reordered['signals'] and 'result' not in stale['signals'][0],
            'Reordering the evidence changed the digest or exposed the check result')
    digest = stale['signals'][0]['resultSha256']
    require(len(digest) == 64, 'The availability signal did not include a SHA-256 digest')
    signal['result']['metrics']['score'] += 1
    changed = json.loads(run(exporter, *args, save(work / 'changed-evidence.json', stale_evidence)).stdout)
    require(changed['signals'][0]['resultSha256'] != digest, 'An evidence value change did not affect the digest')
    return {'stale_measurements_suppressed': True, 'reordered_digest_matches': True,
            'changed_value_changes_digest': True}


def exercise(work, archives):
    # verified_archives checks all release hashes before opening any ZIP.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    preview, classifier, lifecycle, exporter = (work / Path(name).stem for name in archives)
    evidence = read(exporter / 'examples/availability.json')
    last_good = evidence['snapshot']
    last_good['generated'] = '2030-01-12T18:00:00+00:00'
    degraded = {**last_good, 'source_health': {
        'system': {'state': 'stale', 'used_fallback': True},
        'demo_storage': {'state': 'unavailable', 'used_fallback': False},
        'demo_temperature': {'state': 'fresh'},
    }}
    return {'status': 'PASS', 'archive_sha256': ARCHIVES,
            'preview': check_preview(work, preview, last_good),
            'lifecycle': check_lifecycle(work, classifier, lifecycle, degraded),
            'availability': check_export(work, exporter, evidence, degraded)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True,
                        help='Directory containing all four original release ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-telemetry-recovery-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
            results = exercise(Path(temp), archives)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(results, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
