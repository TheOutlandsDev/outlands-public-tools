"""Review a fictional order revision with four verified release ZIPs."""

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
    'order-workbook-preflight-inspector-0.1.0.zip': 'd5a792ad8b594e7c26a7a0798c2b02445ce7058af82f769480498274bf10bf70',
    'order-revision-comparator-0.1.0.zip': 'f0bf99a80da19f3c656c6432e13a2b49c8ebda6d229abd27be050dfa79358575',
    'order-revision-review-ledger-verifier-0.1.0.zip': '8b922df993060f41fb9e0b00beae066d5b9422103c06deb0baf93c4a1872b812',
    'order-revision-archive-verifier-0.1.0.zip': 'c52d8b0c00b813ee070bd428d0ac04e1f2a9a3a5bf237c1003d0a24ab776680f',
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


def check_workbook(work, inspector, candidate):
    args = ('workbook_preflight.py',)
    clean = json.loads(run(inspector, *args, candidate).stdout)
    example = work / 'workbook-with-findings.xlsx'
    run(inspector, 'examples/make_workbook.py', example)
    findings = json.loads(run(inspector, *args, example).stdout)
    require(clean == {'external_link_count': 0, 'formula_error_count': 0}
            and findings == {'external_link_count': 2, 'formula_error_count': 2},
            'Unexpected preflight counts for the clean and diagnostic workbooks')
    return {'clean': clean, 'diagnostic': findings}


def check_comparison(work, comparator):
    active = comparator / 'examples/active.json'
    candidate = comparator / 'examples/candidate.json'
    args = ('order_revisions.py', active)
    result = json.loads(run(comparator, *args, candidate, '--limit', '1').stdout)
    counts = {kind: result[f'{kind}_count'] for kind in ('added', 'removed', 'changed')}
    require(counts == {'added': 2, 'removed': 2, 'changed': 2}
            and result['truncated'] and all(len(result[kind]) == 1 for kind in counts),
            'The comparison did not preserve full counts with limited details')
    relocated = read(active)
    for row in relocated['orders']:
        row['source_row'] += 100
    moved = save(work / 'row-moves.json', relocated)
    unchanged = json.loads(run(comparator, *args, moved).stdout)
    require(not any(unchanged[f'{kind}_count'] for kind in counts),
            'Moving physical source rows changed the comparison')
    return dict(counts, details_per_category=1, row_moves_ignored=True)


def check_ledger(work, verifier, candidate_hash):
    ledger = read(verifier / 'examples/ledger.json')
    ledger['revision_sha256'] = candidate_hash
    for event in ledger['events']:
        event.pop('event_id')
        event['revision_sha256'] = candidate_hash
        # The fixture supplies UTC timestamps and uses the documented canonical JSON encoding.
        canonical = json.dumps(event, sort_keys=True, separators=(',', ':'))
        event['event_id'] = sha256(canonical.encode('utf-8')).hexdigest()
    ledger_file = save(work / 'fictional-ledger.json', ledger)
    args = ('review_ledger.py',)
    before = ledger_file.read_bytes()
    clean = json.loads(run(verifier, *args, ledger_file, '--limit', '1').stdout)
    require(clean['revision_sha256'] == candidate_hash and clean['verified_event_count'] == 2
            and clean['latest_decision'] == 'AWAITING_REVIEW'
            and clean['events'] == [ledger['events'][1]] and ledger_file.read_bytes() == before,
            'Review verification did not preserve the candidate, latest event, and saved input')

    # Change the older event while keeping its recorded digest.
    ledger['events'][0]['decision'] = 'ACCEPTED_FOR_ACTIVATION'
    changed = save(work / 'changed-ledger.json', ledger)
    refused = run(verifier, *args, changed, '--limit', '1', expected=2)
    require(not refused.stdout and 'failed integrity validation' in refused.stderr,
            'A tampered event outside the display limit was not refused')
    return {'verified_events': clean['verified_event_count'], 'displayed_events': len(clean['events']),
            'latest_decision': clean['latest_decision'], 'candidate_link_verified': True,
            'older_event_tamper_exit_code': refused.returncode}


def check_archive(work, verifier, archive, active_hash, candidate_hash):
    args = ('revision_archive.py',)
    clean = json.loads(run(verifier, *args, archive, '--limit', '1').stdout)
    require(clean['verified_revision_count'] == 2 and clean['active_revision_sha256'] == active_hash
            and [row['sha256'] for row in clean['revisions']] == [candidate_hash],
            'Archive verification did not resolve the active revision outside the display limit')

    tampered = work / 'changed-archive'
    copytree(archive, tampered)
    hidden_workbook = tampered / 'candidates' / f'{active_hash}.xlsx'
    original_bytes = hidden_workbook.read_bytes()
    hidden_workbook.write_bytes(bytes([original_bytes[0] ^ 1]) + original_bytes[1:])
    refused = run(verifier, *args, tampered, '--limit', '1', expected=2)
    require(not refused.stdout and 'failed checksum validation' in refused.stderr,
            'A tampered workbook outside the display limit was not refused')
    return {'verified_revisions': clean['verified_revision_count'],
            'displayed_revisions': len(clean['revisions']), 'active_verified_outside_limit': True,
            'hidden_workbook_tamper_exit_code': refused.returncode}


def exercise(work, archives):
    # verified_archives checks the exact release bytes before any ZIP is opened.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    inspector, comparator, ledger, verifier = (work / Path(name).stem for name in archives)
    archive = work / 'fictional-archive'
    run(verifier, 'examples/make_demo_archive.py', archive)
    active_hash = read(archive / 'active.json')['sha256']
    active_workbook = archive / 'candidates' / f'{active_hash}.xlsx'
    candidate, = (p for p in (archive / 'candidates').glob('*.xlsx') if p != active_workbook)
    candidate_hash = sha256(candidate.read_bytes()).hexdigest()
    require(candidate.stem == candidate_hash, 'The fictional candidate fingerprint differs')
    original_archive = {path: path.read_bytes() for path in archive.rglob('*') if path.is_file()}

    workbook_result = check_workbook(work, inspector, candidate)
    comparison_result = check_comparison(work, comparator)
    ledger_result = check_ledger(work, ledger, candidate_hash)
    archive_result = check_archive(work, verifier, archive, active_hash, candidate_hash)
    require(original_archive == {path: path.read_bytes() for path in archive.rglob('*') if path.is_file()},
            'The original archive changed during review')
    return {'status': 'PASS', 'archive_sha256': ARCHIVES, 'workbook': workbook_result,
            'comparison': comparison_result, 'ledger': ledger_result, 'archive': archive_result,
            'original_archive_preserved': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True,
                        help='Directory containing all four original release ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-order-review-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
            results = exercise(Path(temp), archives)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(results, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
