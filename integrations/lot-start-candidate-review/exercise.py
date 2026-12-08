"""Review fictional lot-start candidates using four pinned ZIPs."""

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
    'last-lot-workbook-extractor-0.1.0.zip': '773e42e9ffd27e2df0ff50ef5e29ed5afc071fad89758e1363886c7575cf8b1c',
    'lot-start-identity-reconciler-0.1.0.zip': '152c7d7684bf35c1fb2146eb5390da2ed2f652c161a6d54b48d2c83c522c60d1',
    'lot-start-reservation-policy-projector-0.1.0.zip': '93107d2a4d3a74e7deaa13373ba9d2a4d030206b9e876f6be3b903b9df090dc7',
    'lot-start-candidate-calculator-0.1.0.zip': 'fd70da819613907630a823de8b61bd25acf2b13956b5df7879de6bb966e5763b',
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


def check_identity_handoff(work, extractor, reconciler):
    workbook = work / 'fictional-last-lots.xlsx'
    run(extractor, 'examples/make_workbook.py', workbook)
    queue_file = extractor / 'examples/fictional-queue.json'
    originals = {p: p.read_bytes() for p in (workbook, queue_file)}
    mapping = json.loads(run(extractor, 'last_lot_workbook.py', workbook).stdout)
    combined = read(queue_file) | mapping
    input_file = save(work / 'fictional-identity-review.json', combined)
    args = ('-I', 'lot_identity.py', '--input')
    # The reconciler is a self-contained script and supports isolated Python.
    report = json.loads(run(reconciler, *args, input_file).stdout)
    rows = report['rows']
    reference = [row for row in rows if row['queue_status'] == 'REFERENCE_ONLY']
    proposed = rows[0]['recommended_lot_ids']
    require(report['status'] == 'reconciled'
            and report['row_count'] == len(mapping['last_lots']) == len(rows) == 21
            and rows[0]['last_lot_started'] == 'DEMO-01-AAAZ'
            and rows[0]['next_lot_to_start'] == 'DEMO-01-AABA'
            and proposed == ['DEMO-01-AABA', 'DEMO-01-AABB']
            and len(reference) == 20 and all(not row['recommended_lot_ids'] for row in reference),
            'The workbook mappings and fictional queue did not produce the expected sequence')

    combined['last_lots'][0]['next_lot_to_start'] = 'DEMO-01-AABB'
    changed = save(work / 'wrong-next-lot.json', combined)
    refusal = run(reconciler, *args, changed, expected=2)
    require(not refusal.stdout and 'next-lot value does not match' in refusal.stderr,
            'The reconciler accepted an incorrect next-lot value')
    require(all(p.read_bytes() == data for p, data in originals.items()),
            'The workbook or the queue changed during reconciliation')
    return {'mappings': report['row_count'], 'reference_only': len(reference),
            'proposed_ids': proposed, 'wrong_next_id_exit_code': refusal.returncode}


def check_policy_handoff(work, projector, calculator):
    policy = projector / 'examples/candidate-policy.json'
    request = calculator / 'examples/request.json'
    originals = {p: p.read_bytes() for p in (policy, request)}
    projected = run(projector, 'reservation_policy.py', policy).stdout
    projection = json.loads(projected)
    output = work / 'projected-policy.json'
    output.write_bytes(projected.encode('utf-8'))
    gate = projection['activation_gate']
    require(projection['status'] == 'CANDIDATE_SHADOW_ONLY'
            and projection['rule_resolution']['production_authority'] is False
            and gate['production_included'] is False and gate['development_cutover_authorized'] is False,
            'The projected policy did not keep its development-only authority')

    args = ('lot_start_candidate.py', output)
    candidate = json.loads(run(calculator, *args, request).stdout)
    fields = ('uncovered_demand', 'start_factor', 'recommended_lot_count',
              'planned_capacity_circuits', 'proposed_lot_ids', 'authority')
    summary = {field: candidate[field] for field in fields}
    require(summary == {'uncovered_demand': 300, 'start_factor': '1.00',
                        'recommended_lot_count': 1, 'planned_capacity_circuits': 300,
                        'proposed_lot_ids': ['DEMO-01-AAAB'],
                        'authority': 'DEVELOPMENT_CANDIDATE_NOT_RESERVED'},
            'The calculator did not reproduce the projected policy example')

    missing = read(request)
    missing['observed_lot_ids'] = ['UNRELATED-AAAA']
    no_history = run(calculator, *args, save(work / 'no-matching-history.json', missing), expected=2)
    require(not no_history.stdout and 'No standard historical lot identity' in no_history.stderr,
            'The calculator proposed a lot without matching history')

    comparison = read(policy)
    comparison['calculation_rules']['recommendation_factor'] = '1.10'
    invalid = run(projector, 'reservation_policy.py', save(work / 'wrong-factor.json', comparison), expected=2)
    require(not invalid.stdout and 'projection schema' in invalid.stderr,
            'The projector accepted the comparison factor as the active recommendation factor')
    require(all(p.read_bytes() == data for p, data in originals.items()),
            'The source policy or request changed during calculation')
    return dict(summary, missing_history_exit_code=no_history.returncode,
                comparison_factor_exit_code=invalid.returncode)


def exercise(work, archives):
    # verified_archives checks all release hashes before opening a ZIP.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    extractor, reconciler, projector, calculator = (work / Path(name).stem for name in archives)
    return {'status': 'PASS', 'archive_sha256': ARCHIVES,
            'identity_handoff': check_identity_handoff(work, extractor, reconciler),
            'policy_handoff': check_policy_handoff(work, projector, calculator),
            'source_inputs_preserved': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True,
                        help='Directory containing all four original release ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-lot-start-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
            results = exercise(Path(temp), archives)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(results, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
