"""Verify the Release Readiness cards and exercise using public release ZIPs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir

from manage import GENERATED, ROOT, fetch
from smoke_project_quickstarts import run, verify_example


GUIDE = 'integrations/release-readiness/PROJECT-QUICKSTART.md'
TOOLS = ('source-inventory', 'documentation-check', 'package-layout-checker', 'public-release-audit')
EXPECTED = {
    'status': 'PASS',
    'clean': {'source_inventory': 'COMPLETE_WITH_EXCLUSIONS', 'documentation': 'PASS',
              'package_layout': 'PASS', 'audit': 'NO_PATTERN_FINDINGS', 'manifest_matches': True},
    'review': {'broken_link': 'MISSING_OR_LINKED_TARGET', 'missing_file': 'MISSING',
               'private_marker': 'PRIVATE_LITERAL', 'changed_bytes': 'MANIFEST_MISMATCH'},
    'inventory_hashes_match': True, 'existing_manifest_preserved': True, 'input_trees_preserved': True,
}


def main():
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    cards = {tool['id']: recipe for tool in catalog['tools']
             if (recipe := tool.get('project_quickstart')) and recipe.get('workflow_guide') == GUIDE}
    installed = {tool['id']: tool.get('project_quickstart') for tool in plan['tools'] if tool['id'] in TOOLS}
    if set(cards) != set(TOOLS) or cards != installed:
        raise ValueError('Release Readiness quickstarts differ between the catalog and install plan')
    work_root = Path(gettempdir()).resolve(strict=True)
    with TemporaryDirectory(prefix='outlands-release-readiness-check-', dir=work_root) as temporary:
        folder = Path(temporary)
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

        script = ROOT / 'integrations/release-readiness/exercise.py'
        command = ['python', '-B', str(script), '--archives', str(archives)]
        report = json.loads(run(command, folder))
        if report != dict(EXPECTED, archive_sha256=pins):
            raise ValueError(f'Unexpected Release Readiness exercise result: {report}')
        filename = next(iter(pins))
        with (archives / filename).open('ab') as archive:
            archive.write(b'changed test bytes')
        refused = json.loads(run(command, folder, expected_code=2))
        if refused != {'status': 'ERROR', 'error': f'SHA-256 mismatch for {filename}'}:
            raise ValueError('The exercise did not refuse the changed source ZIP')
        print('PASS Release Readiness exercise, four review cases, and changed ZIP refusal', flush=True)


if __name__ == '__main__':
    main()
