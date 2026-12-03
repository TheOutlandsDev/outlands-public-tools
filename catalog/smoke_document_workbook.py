"""Verify the document and workbook quickstarts against their published ZIPs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir

from manage import GENERATED, ROOT, fetch
from smoke_project_quickstarts import run, verify_example


GUIDE = 'integrations/document-workbook-reconciliation/PROJECT-QUICKSTART.md'
TOOLS = ('docx-table-extractor', 'document-intake-checker', 'workbook-intake-checker',
         'tabular-reconciliation-checker')
EXPECTED = {
    'status': 'PASS', 'selected_table': 'table-1', 'accepted_records': 2, 'duplicate_rows': 1,
    'matches': {'csv': 'MATCH', 'xlsx': 'MATCH'},
    'changed': {'status': 'DIFFERENCES', 'totals': {'units': {'before': '19', 'after': '19', 'delta': '0'}},
                'classifications': {'sample-a': 'CHANGED', 'sample-b': 'ONLY_IN_BEFORE', 'sample-c': 'ONLY_IN_AFTER'}},
    'blocked': {'conflicting_identity': 'IDENTITY_CONFLICT', 'formula': 'XLSX_ACTIVE_OR_HIDDEN_CONTENT'},
    'input_bytes_preserved': True,
}


def main():
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    cards = {tool['id']: recipe for tool in catalog['tools']
             if (recipe := tool.get('project_quickstart')) and recipe.get('workflow_guide') == GUIDE}
    installed = {tool['id']: tool.get('project_quickstart') for tool in plan['tools'] if tool['id'] in TOOLS}
    if set(cards) != set(TOOLS) or cards != installed:
        raise ValueError('Document and workbook quickstarts differ between the catalog and install plan')
    with TemporaryDirectory(prefix='outlands-workbook-review-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
        folder = Path(temp)
        archives = folder / 'archives'
        archives.mkdir()
        pins = {}
        for tool in TOOLS:
            recipe = cards[tool]
            asset = recipe['asset']
            filename, digest = asset['filename'], asset['sha256']
            sums = fetch(asset['checksums_url'], maximum=64 * 1024).decode('utf-8-sig')
            if [digest, filename] not in [line.split() for line in sums.splitlines()]:
                raise ValueError(f'Published checksums disagree with the catalog for {tool}')
            (archives / filename).write_bytes(fetch(asset['url'], maximum=2 * 1024 * 1024))
            pins[filename] = digest
            isolated = folder / tool
            isolated.mkdir()
            verify_example(tool, recipe, isolated)
            print(f'PASS {tool} source ZIP card', flush=True)

        script = ROOT / 'integrations/document-workbook-reconciliation/exercise.py'
        command = ['python', '-B', str(script), '--archives', str(archives)]
        report = json.loads(run(command, folder))
        if report != dict(EXPECTED, archive_sha256=pins):
            raise ValueError(f'Unexpected document and workbook exercise result: {report}')
        filename = next(iter(pins))
        with (archives / filename).open('ab') as archive:
            archive.write(b'changed test bytes')
        refused = json.loads(run(command, folder, expected_code=2))
        if refused != {'status': 'ERROR', 'error': f'SHA-256 mismatch for {filename}'}:
            raise ValueError('The exercise did not refuse the changed tool ZIP')
        print('PASS document and workbook reconciliation, blocked previews, and changed ZIP refusal', flush=True)


if __name__ == '__main__':
    main()
