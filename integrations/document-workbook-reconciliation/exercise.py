"""Compare fictional DOCX, CSV, and XLSX records using four published tools."""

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
    'docx-table-extractor-0.1.0.zip': '0b057687be53d8d5fd0de245a54debe0de1bbfb252a64c9a03c69ff3158c86eb',
    'document-intake-checker-0.1.0.zip': '3641c5e101a38c12dfcf6d7fe041b56cefbe6ae093aaf1a314f03bf685b7f2a0',
    'workbook-intake-checker-0.1.0.zip': '37ef9a5fa880b9df40261bc439dcf914067ba70fb7be0997d5b19800c67355d9',
    'tabular-reconciliation-checker-0.1.0.zip': '9c101dba46b44d9d885971974c5dbb2516b5fe5af8381e74c5483261f5a3bca3',
}
HEADER = ['Record', 'Units', 'Due', 'Active']
LATER_CSV = b'Record,Units,Due,Active\nsample-a,14,2030-01-10,true\nsample-c,5,2030-01-12,true\n'
TOTALS = {'units': {'before': '19', 'after': '19', 'delta': '0'}}
CHANGES = {'sample-a': 'CHANGED', 'sample-b': 'ONLY_IN_BEFORE', 'sample-c': 'ONLY_IN_AFTER'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verified_archives(directory):
    limit = 2 * 1024 * 1024
    archives = {}
    for name, expected in ARCHIVES.items():
        try:
            with (directory / name).open('rb') as handle:
                data = handle.read(limit + 1)
        except OSError:
            raise ValueError(f'Unable to read {name}') from None
        require(len(data) <= limit and sha256(data).hexdigest() == expected,
                f'SHA-256 mismatch for {name}')
        archives[name] = data
    return archives


def run(script, *argv, expected=0):
    result = subprocess.run(
        [sys.executable, '-E', '-s', '-B', str(script), *map(str, argv)], cwd=script.parent,
        stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', timeout=60,
    )
    require(result.returncode == expected and not result.stderr,
            f'{script.name} expected exit {expected}, got {result.returncode}: {result.stdout[:240]}')
    return json.loads(result.stdout)


def formula_fixture(plain, destination):
    sheet = 'xl/worksheets/sheet1.xml'
    cell = b'<c r="B2" t="inlineStr"><is><t>12</t></is></c>'
    formula = b'<c r="B2"><f>1+1</f><v>2</v></c>'
    with ZipFile(plain) as source, ZipFile(destination, 'x') as target:
        worksheet = source.read(sheet)
        require(worksheet.count(cell) == 1, 'The expected fictional workbook cell is missing')
        for name in source.namelist():
            target.writestr(name, worksheet.replace(cell, formula) if name == sheet else source.read(name))


def stage_records(preview, destination):
    if preview.get('status') != 'PASS' or preview.get('ready_for_explicit_review') is not True or preview['issues']:
        return False
    records = [row['record'] for row in preview['accepted']]
    with destination.open('x', encoding='utf-8') as target:
        json.dump({'format': 'outlands-record-set-v1', 'records': records}, target, sort_keys=True)
    return True


def exercise(work, archives):
    tools = work / 'tools'
    tools.mkdir()
    # Only bytes matching the pinned source releases reach extraction.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(tools)
    extractor = tools / 'docx-table-extractor-0.1.0'
    document = tools / 'document-intake-checker-0.1.0'
    workbook = tools / 'workbook-intake-checker-0.1.0'
    reconciler = tools / 'tabular-reconciliation-checker-0.1.0'
    mapping = document / 'examples/mapping.json'
    contract = reconciler / 'examples/contract.json'
    docx, conflicting = work / 'before.docx', work / 'conflicting.docx'
    xlsx, formula = work / 'baseline.xlsx', work / 'formula.xlsx'
    baseline_csv, later_csv = workbook / 'examples/records.csv', work / 'later.csv'
    run(extractor / 'fictional_docx.py', '--variant', 'before', '--out', docx)
    run(document / 'fictional_docx.py', '--variant', 'needs-review', '--out', conflicting)
    run(workbook / 'fictional_workbook.py', '--out', xlsx)
    later_csv.write_bytes(LATER_CSV)
    formula_fixture(xlsx, formula)
    retained = {path: path.read_bytes() for path in (docx, conflicting, xlsx, formula, baseline_csv,
                                                    later_csv, mapping, contract)}

    index = run(extractor / 'docx_tables.py', '--input', docx)
    require(index['status'] == 'PASS' and index['selected_tables'] == []
            and [row['id'] for row in index['table_index']] == ['table-1'],
            'The DOCX index did not identify the example table')
    table = index['table_index'][0]['id']
    selected = run(extractor / 'docx_tables.py', '--input', docx, '--table', table)
    require(selected['selected_tables'][0]['rows'][0] == HEADER, 'The selected table header changed')

    doc_cli, workbook_cli = document / 'document_intake.py', workbook / 'intake.py'
    word = run(doc_cli, '--input', docx, '--table', table, '--mapping', mapping)
    csv_preview = run(workbook_cli, '--input', baseline_csv, '--format', 'csv', '--mapping', mapping)
    sheet = run(workbook_cli, '--input', xlsx, '--format', 'xlsx', '--sheet', 'Records', '--mapping', mapping)
    later = run(workbook_cli, '--input', later_csv, '--format', 'csv', '--mapping', mapping)
    baseline = {'input_rows': 3, 'accepted_records': 2, 'duplicate_rows': 1, 'rejected_rows': 0, 'conflict_rows': 0}
    require(all(report['counts'] == baseline for report in (word, csv_preview, sheet)),
            'The baseline formats did not balance the same rows')
    staged = {}
    for name, report in [('word', word), ('csv', csv_preview), ('xlsx', sheet), ('later', later)]:
        path = work / (name + '-records.json')
        require(stage_records(report, path), 'A baseline or changed preview did not qualify for handoff')
        staged[name] = path
    require(staged['word'].read_bytes() == staged['csv'].read_bytes() == staged['xlsx'].read_bytes(),
            'DOCX, CSV, and XLSX produced different accepted records')

    reconcile = reconciler / 'reconcile.py'
    matches = {}
    for name in ('csv', 'xlsx'):
        result = run(reconcile, '--before', staged['word'], '--after', staged[name], '--contract', contract)
        require(result['status'] == 'MATCH' and result['unchanged_records'] == 2 and result['totals'] == TOTALS,
                'The matching sets did not reconcile')
        matches[name] = result['status']
    changed = run(reconcile, '--before', staged['word'], '--after', staged['later'], '--contract', contract, expected=1)
    observed = {row['identity']['record_id']: row['classification'] for row in changed['changes']}
    require(changed['status'] == 'DIFFERENCES' and changed['totals'] == TOTALS and observed == CHANGES
            and changed['changes'][0]['changed_fields'] == ['units'], 'Equal totals concealed unexpected row changes')

    conflict = run(doc_cli, '--input', conflicting, '--table', table, '--mapping', mapping, expected=1)
    unsafe = run(workbook_cli, '--input', formula, '--format', 'xlsx', '--sheet', 'Records',
                 '--mapping', mapping, expected=2)
    require(conflict['status'] == 'REVIEW_REQUIRED' and conflict['counts']['conflict_rows'] == 2
            and any(issue['code'] == 'IDENTITY_CONFLICT' for issue in conflict['issues']),
            'The conflicting DOCX identity was missed')
    require(unsafe == {'status': 'ERROR', 'code': 'XLSX_ACTIVE_OR_HIDDEN_CONTENT'},
            'The worksheet formula was missed')
    for name, report in [('conflict', conflict), ('formula', unsafe)]:
        path = work / (name + '-records.json')
        require(not stage_records(report, path) and not path.exists(), 'An invalid preview reached reconciliation')
    require(all(path.read_bytes() == data for path, data in retained.items()), 'An input file was modified')
    return {
        'status': 'PASS', 'archive_sha256': {name: sha256(data).hexdigest() for name, data in archives.items()},
        'selected_table': table, 'accepted_records': 2, 'duplicate_rows': 1, 'matches': matches,
        'changed': {'status': changed['status'], 'classifications': observed, 'totals': changed['totals']},
        'blocked': {'conflicting_identity': 'IDENTITY_CONFLICT', 'formula': unsafe['code']},
        'input_bytes_preserved': True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', required=True, type=Path, help='Directory containing the four published ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-document-workbook-',
                                dir=Path(gettempdir()).resolve(strict=True)) as folder:
            result = exercise(Path(folder), archives)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
