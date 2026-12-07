"""Check the Saved Query Evidence cards and exercise against the released ZIPs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir

from manage import GENERATED, ROOT, fetch
from smoke_project_quickstarts import run, verify_example


GUIDE = 'integrations/saved-query-evidence/PROJECT-QUICKSTART.md'
TOOLS = ('query-capture-archive-verifier', 'query-capture-result-verifier',
         'ordered-query-result-comparator', 'query-result-csv-comparator')
EXPECTED = {
    'status': 'PASS',
    'archive': {'primary_rows': 36, 'primary_nulls': 3, 'boundary_rows': 13, 'boundary_nulls': 2,
                'changed_bytes_refused': True},
    'result': {'matching': 'matched', 'metadata_mismatch': 'mismatch', 'mismatch_exit': 0,
               'parity_status': 'not_established'},
    'ordering': {'tied_keys': 'matched', 'reordered_keys': 'mismatch', 'reordered_values_match': True},
    'csv': {'mapped_matched_rows': 3, 'changed_matched_rows': 2, 'left_only_rows': 1, 'right_only_rows': 1},
    'input_bytes_preserved': True,
}


def main():
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    cards = {tool['id']: recipe for tool in catalog['tools']
             if (recipe := tool.get('project_quickstart')) and recipe.get('workflow_guide') == GUIDE}
    installed = {tool['id']: tool.get('project_quickstart') for tool in plan['tools'] if tool['id'] in TOOLS}
    if set(cards) != set(TOOLS) or cards != installed:
        raise ValueError('Saved Query Evidence quickstarts differ between the catalog and install plan')
    with TemporaryDirectory(prefix='outlands-query-evidence-check-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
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

        script = ROOT / 'integrations/saved-query-evidence/exercise.py'
        command = ['python', '-B', str(script), '--archives', str(archives)]
        report = json.loads(run(command, folder))
        if report != dict(EXPECTED, archive_sha256=pins):
            raise ValueError(f'Unexpected Saved Query Evidence result: {report}')
        filename = next(iter(pins))
        with (archives / filename).open('ab') as archive:
            archive.write(b'changed test bytes')
        refused = json.loads(run(command, folder, expected_code=2))
        if refused != {'status': 'ERROR', 'error': f'SHA-256 mismatch for {filename}'}:
            raise ValueError('The exercise did not refuse the changed tool ZIP')
        print('PASS Saved Query Evidence exercise, mismatches, and changed ZIP refusal', flush=True)


if __name__ == '__main__':
    main()
