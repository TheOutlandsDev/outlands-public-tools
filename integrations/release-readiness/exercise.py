"""Verify existing release ZIPs and exercise their CLIs on fictional files offline."""

import argparse
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile


ARCHIVES = {
    'source-inventory-0.1.0.zip': '0892468512f452bd45c75ba8c0ec7c14bb3fed038c9403b85d0d0bf6171b13ab',
    'documentation-check-0.1.0.zip': 'a30de9af829e121c81257a00875b43f4d34ce1d3c6ba03cf371a22bc21e80c7e',
    'package-layout-checker-0.1.0.zip': '959065e5fa0760c7bfe1efc85dbaca77b4475417403c3a07bd67850aee817f8c',
    'public-release-audit-0.1.0.zip': '39d0870e8b43df189a5474109fb85127c53ec5c7d099e1cd7497dafa11740fd1',
}
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024
FILES = {
    'README.md': b'# Fictional release\n\n[Usage](docs/usage.md)\n',
    'docs/usage.md': b'# Usage\n\nSee the fictional example.\n',
    'metadata.json': b'{"name":"fictional-release","version":"0.1.0"}\n',
    'src/demo.py': b'"""Fictional release example."""\n\nRESULT = "demo"\n',
}
PRIVATE_MARKER = 'fictional-hold-marker'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_archives(directory):
    verified = {}
    for filename, expected in ARCHIVES.items():
        try:
            with (directory / filename).open('rb') as archive:
                data = archive.read(MAX_ARCHIVE_BYTES + 1)
        except OSError:
            raise ValueError(f'Unable to read {filename}') from None
        require(len(data) <= MAX_ARCHIVE_BYTES and sha256(data).hexdigest() == expected,
                f'SHA-256 mismatch for {filename}')
        verified[filename] = data
    return verified


def write_tree(root, files):
    root.mkdir()
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def read_tree(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


def run(script, root, *options, expected=0):
    proc = subprocess.run(
        [sys.executable, '-B', str(script), '--root', str(root), *map(str, options)],
        cwd=script.parent, stdin=subprocess.DEVNULL, capture_output=True,
        encoding='utf-8', timeout=60,
    )
    require(proc.returncode == expected and not proc.stderr,
            f'{script.name} expected exit {expected}, got {proc.returncode}')
    result = json.loads(proc.stdout)
    require(isinstance(result, dict), f'{script.name} did not report a JSON object')
    return result


def exercise(work, archives):
    runtimes = work / 'tools'
    runtimes.mkdir()
    # All four byte strings have already matched the fixed, reviewed release digests.
    for data in archives.values():
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(runtimes)
    inventory = runtimes / 'source-inventory-0.1.0/source_inventory.py'
    docs = runtimes / 'documentation-check-0.1.0/docs_check.py'
    layout = runtimes / 'package-layout-checker-0.1.0/layout_check.py'
    audit = runtimes / 'public-release-audit-0.1.0/release_audit.py'
    clean = work / 'candidate'
    write_tree(clean, FILES)

    evidence = work / 'evidence'
    evidence.mkdir()
    layout_file = evidence / 'layout.json'
    layout_file.write_text(json.dumps({
        'schema_version': 1,
        'files': [{'path': name, **({'python_syntax': True} if name.endswith('.py') else {})}
                  for name in FILES],
    }), encoding='utf-8')
    markers = evidence / 'markers.json'
    markers.write_text(json.dumps([PRIVATE_MARKER]), encoding='utf-8')

    snapshot = run(inventory, clean, '--output-dir', evidence, '--label', 'release-audit', '--tree')
    require(snapshot['result'] == 'COMPLETE_WITH_EXCLUSIONS'
            and snapshot['file_count'] == len(FILES)
            and re.fullmatch(r'[0-9]{8}T[0-9]{6}Z_release-audit_[0-9a-f]{6}', snapshot['snapshot']),
            'Source Inventory did not complete the selected snapshot')
    snapshot_dir = evidence / snapshot['snapshot']
    csv_bytes = (snapshot_dir / 'files.csv').read_bytes()
    summary = json.loads((snapshot_dir / 'summary.json').read_bytes())
    require(summary['files_csv_sha256'].lower() == sha256(csv_bytes).hexdigest()
            and (snapshot_dir / 'tree.txt').is_file(), 'Snapshot evidence is incomplete')
    rows = list(csv.DictReader(StringIO(csv_bytes.decode('utf-8'))))
    expected_hashes = {name: sha256(data).hexdigest() for name, data in FILES.items()}
    inventoried = {row['path']: row['sha256'].lower() for row in rows}
    require(len(rows) == len(FILES) and inventoried == expected_hashes,
            'Inventoried hashes differ from the fictional release files')
    require(run(docs, clean)['status'] == 'PASS', 'Documentation Check did not pass')
    layout_result = run(layout, clean, '--manifest', layout_file)
    require(layout_result['status'] == 'PASS' and layout_result['checked_files'] == len(FILES),
            'Package Layout Checker did not pass')

    manifest = evidence / 'reviewed-manifest.json'
    audit_result = run(audit, clean, '--deny-file', markers, '--write-manifest', manifest)
    require(audit_result['status'] == 'NO_PATTERN_FINDINGS', 'Public Release Audit flagged the clean fixture')
    manifest_bytes = manifest.read_bytes()
    audit_rows = json.loads(manifest_bytes)['inventory']
    require(len(audit_rows) == len(FILES)
            and {row['path']: row['sha256'].lower() for row in audit_rows} == inventoried,
            'Release audit manifest hashes differ from the source inventory')
    require(run(audit, clean, '--manifest', manifest)['status'] == 'NO_PATTERN_FINDINGS',
            'The audit manifest did not match the clean candidate')

    broken_docs = {**FILES, 'README.md': b'[Usage](docs/missing.md)\n'}
    missing_source = {name: data for name, data in FILES.items() if name != 'src/demo.py'}
    marked = {**FILES, 'note.txt': (PRIVATE_MARKER + '\n').encode('utf-8')}
    changed = {**FILES, 'metadata.json': b'{"name":"fictional-release","version":"9.9.9"}\n'}
    cases = {'broken-docs': broken_docs, 'missing-source': missing_source,
             'marked-release': marked, 'changed-release': changed}
    for name, files in cases.items():
        write_tree(work / name, files)

    broken = run(docs, work / 'broken-docs', expected=1)
    require(broken['status'] == 'FAIL'
            and any(row['rule'] == 'MISSING_OR_LINKED_TARGET' for row in broken['findings']),
            'The broken Markdown link was missed')
    missing = run(layout, work / 'missing-source', '--manifest', layout_file, expected=1)
    require(missing['status'] == 'FAIL' and missing['failed_files'] == 1
            and any(row['path'] == 'src/demo.py' and row['codes'] == ['MISSING']
                    for row in missing['results']), 'The missing package file was missed')

    review_path = evidence / 'blocked-report.json'
    review = run(audit, work / 'marked-release', '--deny-file', markers, '--report', review_path, expected=1)
    require(review['status'] == 'REVIEW_REQUIRED' and review['findings'] == {'PRIVATE_LITERAL': 1}
            and PRIVATE_MARKER not in review_path.read_text(encoding='utf-8'),
            'The fictional marker was missed or exposed in the report')
    drift = run(audit, work / 'changed-release', '--manifest', manifest, expected=1)
    require(drift['status'] == 'REVIEW_REQUIRED' and 'MANIFEST_MISMATCH' in drift['errors'],
            'The approved manifest did not detect changed bytes')
    refusal = run(audit, clean, '--write-manifest', manifest, expected=2)
    require(refusal['status'] == 'ERROR' and manifest.read_bytes() == manifest_bytes,
            'The audit did not preserve the existing manifest')
    require(read_tree(clean) == FILES and all(read_tree(work / name) == files for name, files in cases.items()),
            'A checked input tree was modified')
    return {
        'status': 'PASS',
        'archive_sha256': {name: sha256(data).hexdigest() for name, data in archives.items()},
        'clean': {'source_inventory': snapshot['result'], 'documentation': 'PASS',
                  'package_layout': layout_result['status'], 'audit': audit_result['status'],
                  'manifest_matches': True},
        'review': {'broken_link': 'MISSING_OR_LINKED_TARGET', 'missing_file': 'MISSING',
                   'private_marker': 'PRIVATE_LITERAL', 'changed_bytes': 'MANIFEST_MISMATCH'},
        'inventory_hashes_match': True, 'existing_manifest_preserved': True,
        'input_trees_preserved': True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives', type=Path, required=True, help='Directory containing the four release ZIPs')
    args = parser.parse_args()
    try:
        archives = verify_archives(args.archives)
        with TemporaryDirectory(prefix='outlands-release-readiness-',
                                dir=Path(gettempdir()).resolve(strict=True)) as directory:
            result = exercise(Path(directory), archives)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'status': 'ERROR', 'error': str(error)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
