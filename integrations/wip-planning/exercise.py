"""Run four verified WIP Planning ZIPs against one fictional scenario."""

import argparse
import csv
from copy import deepcopy
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile


ARCHIVES = {
    'wip-supply-normalizer-0.1.0.zip': '5d63c483e85dfbb8c05ef5547e103c03accd895de873c8ce57c0d150c4b6b207',
    'wip-kanban-assignment-checker-0.1.0.zip': '2d7502b7eadcc663bba806929437554c16585ae9ceac50532e62e671708a1af6',
    'multi-product-planning-coverage-checker-0.1.0.zip': '119847e03d3358098cce2df9b96d0cb3275bf0dc22493af79373184c7a7a9fdc',
    'order-demand-wip-allocation-reporter-0.1.0.zip': 'f98f24f6c7e9cc0fa31769d0fd837ecd07684b91ff25d0cb49295a178cdc168e',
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


def normalize_and_assign(work, supply, kanban, coverage_input):
    source = save(work / 'fictional-wip.json', {
        'configuration': coverage_input['wip_configuration'],
        'records': coverage_input['dataset']['wip_records'],
    })
    prepared = json.loads(run(supply, 'wip_supply.py', '--input', source).stdout)
    require((prepared['raw_wip_total'], prepared['normalized_wip_total'], prepared['yield_loss_total'])
            == (24, 19, 5), 'Unexpected WIP quantity or yield loss')

    handoff = save(work / 'fictional-assignment.json', {
        'configuration': coverage_input['assignment_configuration'],
        'records': prepared['records'],
    })
    args = ('kanban_assignment.py', handoff)
    preflight = json.loads(run(kanban, *args, '--preflight').stdout)
    assigned = json.loads(run(kanban, *args).stdout)
    assignments = [(row['canonical_product'], row['kanban'], row['quantity_in_process'])
                   for row in assigned['records']]
    require(preflight['status'] == 'PASS' and preflight['assignable_record_count'] == 2
            and assignments == [('DEMO-01', 1, 12), ('DEMO-03', 1, 7)]
            and assigned['normalized_wip_total'] == prepared['normalized_wip_total'],
            'The prepared lot records did not reconcile with the Kanban assignments')
    return source, assignments


def check_coverage(work, coverage, coverage_input):
    ready_file = save(work / 'fictional-coverage.json', coverage_input)
    args = ('multi_product_preflight.py', ready_file)
    ready = json.loads(run(coverage, *args).stdout)
    require(ready['status'] == 'PASS' and ready['open_order_count'] == 2
            and ready['open_order_quantity'] == 18 and ready['wip_assignable_count'] == 2
            and ready['plans_generated'] == 0 and json.loads(run(coverage, *args).stdout) == ready,
            'Covered demand did not produce repeatable preflight results')

    review = deepcopy(coverage_input)
    review['dataset']['panel_orders'] = [
        {'part_number': 'DEMO-05', 'quantity': 4},  # Mapped but missing a planning rule.
        {'part_number': 'DEMO-UNKNOWN', 'quantity': 3},  # No part mapping.
    ]
    review['dataset']['wip_records'][1]['step_name'] = 'UNREVIEWED-STATION'
    review_file = save(work / 'fictional-coverage-review.json', review)
    blocked = json.loads(run(coverage, 'multi_product_preflight.py', review_file, expected=1).stdout)
    require(blocked['status'] == 'FAIL' and blocked['plans_generated'] == 0
            and blocked['missing_planning_part_numbers'] == ['DEMO-05']
            and blocked['unsupported_open_order_part_numbers'] == ['DEMO-UNKNOWN']
            and blocked['wip_rejected_count'] == 1,
            'Preflight failed to report missing rules, missing mappings, or rejected WIP')
    return {
        'open_demand': ready['open_order_quantity'],
        'missing_rules': blocked['missing_planning_part_numbers'],
        'unmapped': blocked['unsupported_open_order_part_numbers'],
        'rejected_wip': blocked['wip_rejected_count'],
        'plans_generated': blocked['plans_generated'],
    }


def check_allocation(work, allocation, source, eligible, orders):
    snapshot = read(allocation / 'examples/snapshot.json')
    snapshot['orders'] = [
        {**order, 'modality': 'FAMILY-01', 'flex_ptl_commit_date': date}
        for order, date in zip(orders, ('2030-09-04', '2030-09-11'), strict=True)
    ]
    snapshot['revision']['source_row_count'] = len(orders)
    snapshot['revision']['revision_sha256'] = sha256(
        save(work / 'fictional-orders.json', snapshot['orders']).read_bytes()).hexdigest()
    source_digest = sha256(source.read_bytes()).hexdigest()
    for row in snapshot['queue']:
        row['wip_source_sha256'] = source_digest
    # In this fixture, DEMO-01's normalized in-process quantity is all the eligible WIP.
    snapshot['queue'][0].update(remaining_demand=18, eligible_wip=eligible, uncovered_demand=6)
    snapshot_file = save(work / 'fictional-allocation.json', snapshot)
    args = ('order_needs.py', snapshot_file)
    results = json.loads(run(allocation, *args).stdout)
    covered = [row['covered_by_wip'] for row in results['rows']]
    require(results['status'] == 'PASS' and results['database_writes'] is False
            and results['totals']['remaining_demand'] == 18
            and results['totals']['uncovered_after_wip'] == 6 and covered == [10, 2]
            and results['source']['wip_source_sha256'] == source_digest,
            'Allocation did not preserve quantities, due-date order, or source evidence')
    csv_rows = list(csv.DictReader(StringIO(run(allocation, *args, '--format', 'csv',
                                               '--date-from', '2030-09-11').stdout)))
    require(len(csv_rows) == 1 and csv_rows[0]['covered_by_wip'] == '2'
            and csv_rows[0]['wip_source_sha256'] == source_digest,
            'Filtering the CSV changed the allocation or source hash')

    snapshot['orders'][1]['quantity'] += 1
    mismatch = save(work / 'fictional-allocation-mismatch.json', snapshot)
    refused = run(allocation, 'order_needs.py', mismatch, expected=2)
    require(not refused.stdout and 'Order allocation refused' in refused.stderr,
            'The allocation reporter accepted inconsistent demand')
    return {'covered_by_due_date': covered, 'uncovered': 6, 'filtered_coverage': 2,
            'mismatch_exit_code': refused.returncode, 'database_writes': results['database_writes']}


def exercise(work, archives):
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    supply, kanban, coverage, allocation = (work / Path(name).stem for name in archives)
    fixture = read(coverage / 'examples/coverage.json')
    data = fixture['dataset']
    data['customer_orders'] = [
        {'part_number': 'DEMO-01', 'quantity': amount} for amount in (10, 8)
    ]
    data['panel_orders'] = []
    data['wip_records'][1]['material_name'] = 'PF0003DEMO'
    source, assignments = normalize_and_assign(work, supply, kanban, fixture)
    coverage_summary = check_coverage(work, coverage, fixture)
    allocation_summary = check_allocation(work, allocation, source,
                                          assignments[0][2], data['customer_orders'])
    return {
        'status': 'PASS', 'archive_sha256': ARCHIVES,
        'wip': {'assignments': assignments, 'normalized_total': 19},
        'coverage': coverage_summary, 'allocation': allocation_summary,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True,
                        help='Directory containing all four original release ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-wip-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
            results = exercise(Path(temp), archives)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(results, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
