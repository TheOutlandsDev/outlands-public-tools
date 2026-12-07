"""Verify and compare four sets of fictional saved query evidence offline."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile


ARCHIVES = {
    'query-capture-archive-verifier-0.1.0.zip': '58ccb8c9b3dc194d1f5abfa285b68915b6ba8cf0cc8f4d471cbcb5fd6107f182',
    'query-capture-result-verifier-0.1.0.zip': '027d2c17b73a9b457a508ca2ab86012cf7d2d41c22e83a8b0cf875c812d7a808',
    'ordered-query-result-comparator-0.1.0.zip': '70446220aa51d30e8daa5a8d540534fafa386b0fed818080059d40085d0e8f11',
    'query-result-csv-comparator-0.1.0.zip': 'f028db7fe0830b82f6bbe2c2ca78b55a48cac3b8f7e1045162b37cc9b46a430c',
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
    proc = subprocess.run([sys.executable, '-E', '-s', '-B', *map(str, argv)], cwd=folder,
                          stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', timeout=60)
    require(proc.returncode == expected and proc.stderr.strip() == error,
            f'{argv[0]} expected exit {expected}, got {proc.returncode}: {proc.stderr.strip()}')
    if error:
        require(not proc.stdout, f'{argv[0]} unexpectedly reported a result')
        return None
    return json.loads(proc.stdout)


def exercise(work, archives):
    # All four byte strings matched their published SHA-256 pins before extraction.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(work)
    capture = work / 'query-capture-archive-verifier-0.1.0'
    result = work / 'query-capture-result-verifier-0.1.0'
    ordered = work / 'ordered-query-result-comparator-0.1.0'
    csv = work / 'query-result-csv-comparator-0.1.0'
    originals = {path: path.read_bytes() for directory in (capture, result, ordered, csv)
                 for path in (directory / 'examples').rglob('*') if path.is_file()}

    archive_args = ('query_capture_archive_verifier.py', '--contract', 'examples/contract.json',
                    '--template', 'examples/detail-template.sql', '--manifest')
    primary = run(capture, *archive_args, 'examples/primary/manifest.json')
    boundary = run(capture, *archive_args, 'examples/boundary/manifest.json', '--case', 'boundary')
    require(primary['status'] == boundary['status'] == 'verified'
            and (primary['row_count'], primary['null_cell_count']) == (36, 3)
            and (boundary['row_count'], boundary['null_cell_count']) == (13, 2)
            and primary['historical_projection_digest_available'] is True
            and boundary['historical_projection_digest_available'] is False,
            'The archive checks did not report the expected counts and projection evidence')
    changed_archive = shutil.copytree(capture / 'examples/primary', work / 'changed-archive')
    with (changed_archive / 'raw.csv').open('ab') as stream:
        stream.write(b'\n')
    run(capture, *archive_args, changed_archive / 'manifest.json', expected=2,
        error='Capture archive or reviewed contract failed verification')

    result_args = ('query_capture_result_verifier.py', '--contract', 'examples/contract.json', '--manifest')
    good_result = run(result, *result_args, 'examples/manifest.json')
    bad_manifest = json.loads(originals[result / 'examples/manifest.json'])
    bad_manifest['comparison']['sql_metadata_match'] = False
    bad_result_path = work / 'metadata-mismatch.json'
    bad_result_path.write_text(json.dumps(bad_manifest), encoding='utf-8')
    bad_result = run(result, *result_args, bad_result_path)
    require(good_result['status'] == 'matched' and good_result['matched_rows'] == 2
            and good_result['columns_compared'] == 9 and good_result['parity_status'] == 'not_established'
            and bad_result['status'] == 'mismatch' and bad_result['sql_metadata_match'] is False
            and bad_result['all_values_match'] is True, 'The saved result metadata check did not distinguish the cases')

    order_args = ('ordered_query_result_comparator.py', '--expected', 'examples/expected.json', '--actual')
    tied = run(ordered, *order_args, 'examples/tied-match.json')
    out_of_order = run(ordered, *order_args, 'examples/reordered-keys.json', expected=1)
    require(tied['status'] == 'matched' and tied['matched_rows'] == 4
            and tied['ordered_group_keys_match'] is True
            and out_of_order['status'] == 'mismatch' and out_of_order['all_values_match'] is True
            and out_of_order['matched_rows'] == 4 and out_of_order['ordered_group_keys_match'] is False,
            'The ordered comparator did not distinguish key order from row values')

    csv_args = ('-m', 'rdl_query_lab.compare_results', 'examples/left.csv')
    mapped = run(csv, *csv_args, 'examples/renamed.csv', '--mapping', 'examples/columns.json', '--max-examples', '0')
    changed = run(csv, *csv_args, 'examples/changed.csv', '--max-examples', '0', expected=1)
    require(mapped['status'] == 'match' and mapped['column_mapping_used'] is True and mapped['matched_rows'] == 3
            and changed['status'] == 'mismatch' and changed['matched_rows'] == 2
            and changed['left_only_rows'] == changed['right_only_rows'] == 1
            and changed['left_only_examples'] == changed['right_only_examples'] == [],
            'The saved CSV comparison did not report the expected row counts')
    require(all(path.read_bytes() == data for path, data in originals.items()), 'Original evidence bytes changed')

    return {
        'status': 'PASS',
        'archive_sha256': {name: sha256(data).hexdigest() for name, data in archives.items()},
        'archive': {'primary_rows': primary['row_count'], 'primary_nulls': primary['null_cell_count'],
                    'boundary_rows': boundary['row_count'], 'boundary_nulls': boundary['null_cell_count'],
                    'changed_bytes_refused': True},
        'result': {'matching': good_result['status'], 'metadata_mismatch': bad_result['status'],
                   'mismatch_exit': 0, 'parity_status': good_result['parity_status']},
        'ordering': {'tied_keys': tied['status'], 'reordered_keys': out_of_order['status'],
                     'reordered_values_match': out_of_order['all_values_match']},
        'csv': {'mapped_matched_rows': mapped['matched_rows'], 'changed_matched_rows': changed['matched_rows'],
                'left_only_rows': changed['left_only_rows'], 'right_only_rows': changed['right_only_rows']},
        'input_bytes_preserved': True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', required=True, type=Path, help='Directory containing the four published ZIPs')
    args = parser.parse_args()
    try:
        archives = verified_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-saved-query-evidence-',
                                dir=Path(gettempdir()).resolve(strict=True)) as folder:
            report = exercise(Path(folder), archives)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
