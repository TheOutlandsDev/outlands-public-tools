"""Verify fictional route occurrences and Kanban coverage using four pinned ZIPs."""

import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile


ARCHIVES = {
    'route-reference-validator-0.1.0.zip': '85a567b9fde6817de1096591cabba054341af95a1536fc87e4106eec89209a31',
    'route-occurrence-reconciler-0.1.0.zip': '94ae894fef5e3c6ef30ebae8600645e8f07166830c871f8e009797397121b43e',
    'route-selection-detail-reporter-0.1.0.zip': '1f0e5a8de592a25a61170cec5a8a2231b4b99a001d26f19942740975ca5e4a41',
    'route-kanban-coverage-validator-0.1.0.zip': 'f885b48aa472038a6927e796a5287626285c8bd8f3e065678ddd9d8403a5e7f1',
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


# Run the released API in its own Python process and return only fixture data.
VALIDATE_REFERENCE = """
import json
from pathlib import Path
import sys

from production_planning.route_reference import (
    RouteValidationError, route_occurrence_key, source_row_sha256, validate_route_dataset,
)

try:
    dataset = validate_route_dataset(Path(sys.argv[1]), Path(sys.argv[2]))
except RouteValidationError as error:
    print(str(error), file=sys.stderr)
    raise SystemExit(2)

inventory = {
    'source_workbook_sha256': dataset.metadata.source_workbook_sha256,
    'occurrences': [
        {'route_occurrence_key': route_occurrence_key(row), 'source_row_sha256': source_row_sha256(row)}
        for row in dataset.rows
    ],
}
print(json.dumps({'rows': dataset.rows, 'inventory': inventory}))
"""


def check_reference(work, validator, reconciler):
    source = validator / 'data/route_reference'
    csv_path = source / 'demo_routes.csv'
    metadata = source / 'metadata.json'
    args = ('-c', VALIDATE_REFERENCE)
    verified = json.loads(run(validator, *args, csv_path, metadata).stdout)
    require(len(verified['rows']) == 239, 'The reference CSV did not contain 239 verified rows')

    modified = work / csv_path.name
    modified.write_bytes(csv_path.read_bytes() + b'\n')
    invalid = run(validator, *args, modified, metadata, expected=2)
    require(not invalid.stdout and 'CSV checksum does not match' in invalid.stderr,
            'The reference API accepted a changed CSV')

    inventory = verified['inventory']
    complete_file = save(work / 'complete-inventory.json', inventory)
    args = ('route_occurrence.py', csv_path, metadata)
    complete = json.loads(run(reconciler, *args, complete_file).stdout)
    require((complete['expected_count'], complete['matched_count'], complete['missing_count']) == (239, 239, 0)
            and len(complete['routes']) == 5, 'The complete inventory did not reconcile')

    target = next(i for i, row in enumerate(verified['rows'])
                  if row['RequestedFlowName'] == 'Demo Circuit' and row['RequestedVersion'] == '6'
                  and row['StepName'] == 'Repeated_Check' and row['StepPosition'] == '26')
    removed = inventory['occurrences'].pop(target)
    partial_file = save(work / 'partial-inventory.json', inventory)
    partial = json.loads(run(reconciler, *args, partial_file, expected=1).stdout)
    require((partial['matched_count'], partial['missing_count']) == (238, 1)
            and partial['missing_occurrences'] == [dict(removed, source_row_number=target + 2)],
            'Removing a repeated step did not identify its exact missing occurrence')
    return verified['rows'], {'reference_rows': len(verified['rows']),
                              'route_versions': len(complete['routes']),
                              'complete_matches': complete['matched_count'],
                              'partial_matches': partial['matched_count'],
                              'partial_missing': partial['missing_count'],
                              'missing_position': 26, 'changed_csv_exit_code': invalid.returncode}


def check_selected_route(work, reporter, source_rows):
    occurrences = [{
        'requested_flow_name': row['RequestedFlowName'],
        'requested_version': row['RequestedVersion'],
        'route_order_key': row['RouteOrderKey'],
        'step_position': int(row['StepPosition']),
        'step_name': row['StepName'],
        'step_id': row['StepId'],
        'step_correlation_id': row['StepCorrelationId'],
    } for row in source_rows]
    counts = Counter((row['requested_flow_name'], row['requested_version']) for row in occurrences)
    summaries = [{'requested_flow_name': flow, 'requested_version': version, 'occurrence_count': count}
                 for (flow, version), count in sorted(counts.items())]
    contract = save(work / 'route-count-contract.json', {'routes': summaries})
    snapshot = save(work / 'route-details.json', {
        'total_occurrences': len(occurrences), 'summaries': summaries, 'occurrences': occurrences,
    })
    args = ('route_detail.py', contract, snapshot, '--flow', 'Demo Circuit', '--version', '6')
    result = json.loads(run(reporter, *args).stdout)
    repeats = [row for row in result['occurrences'] if row['step_name'] == 'Repeated_Check']
    positions = [row['step_position'] for row in repeats]
    require(result['total_occurrences'] == 239 and result['selected_route'] == {
                'requested_flow_name': 'Demo Circuit', 'requested_version': '6', 'occurrence_count': 42,
            } and positions == [15, 26, 28] and len({row['step_id'] for row in repeats}) == 1
            and len({row['step_correlation_id'] for row in repeats}) == 3,
            'The selected route did not preserve all three repeated occurrences')
    return {'selected_steps': len(result['occurrences']), 'repeated_positions': positions,
            'distinct_repeat_correlations': 3}


def check_kanban(work, validator):
    source = validator / 'examples'
    rules = source / 'assignment-rules.json'
    cli = 'route_kanban_coverage.py'
    grading_buckets = {}
    for steps, kanban in ((38, 2), (40, 4)):
        flow = source / f'flow-{steps}.xml'
        product = source / f'product-{steps}.json'
        report = json.loads(run(validator, cli, flow, product, rules).stdout)
        grading = [row for row in report['steps'] if row['operation'] == 'Fictional Grading']
        stations = [row['position'] for row in report['steps'] if row['operation'] == 'Station 01']
        require(report['status'] == 'PASS' and report['step_count'] == steps
                and len(stations) == 2 and len(set(stations)) == 2 and len(grading) == 1
                and grading[0]['kanban'] == kanban and grading[0]['rule'] == 'ALTERNATE_PRODUCT',
                'Kanban coverage did not preserve a repeated operation or the product-specific bucket')
        grading_buckets[str(steps)] = grading[0]['kanban']

    incomplete = read(source / 'product-38.json')
    del incomplete['operation_to_kanban']['Fictional Grading']
    wrong_mapping = save(work / 'incomplete-kanban.json', incomplete)
    invalid = run(validator, cli, source / 'flow-38.xml', wrong_mapping, rules, expected=2)
    require(not invalid.stdout and '1 missing and 0 extra operations' in invalid.stderr,
            'The coverage validator accepted an incomplete mapping')
    return {'grading_kanban_by_step_count': grading_buckets,
            'both_preserve_repeated_station': True, 'missing_mapping_exit_code': invalid.returncode}


def exercise(work, archives):
    # verified_archives checks all four release hashes before opening any ZIP.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    reference, reconciler, detail, coverage = (work / Path(name).stem for name in archives)
    rows, inventory_summary = check_reference(work, reference, reconciler)
    return {'status': 'PASS', 'archive_sha256': ARCHIVES, 'reconciliation': inventory_summary,
            'route_detail': check_selected_route(work, detail, rows), 'kanban': check_kanban(work, coverage)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True,
                        help='Directory containing all four original release ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-route-coverage-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
            results = exercise(Path(temp), archives)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(results, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
