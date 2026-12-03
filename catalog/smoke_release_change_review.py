"""Check the Release Change Review cards and exercise against public releases."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir

from manage import GENERATED, ROOT, fetch
from smoke_project_quickstarts import run, verify_example


GUIDE = 'integrations/release-change-review/PROJECT-QUICKSTART.md'
TOOLS = ('source-inventory-diff', 'dependency-lock-tools', 'dependency-lock-diff', 'zip-package-policy')
EXPECTED = {
    'status': 'PASS', 'powershell': '7.6.10',
    'inventory': {'matching': 'MATCHING_SELECTED_RECORDS', 'changed_content': 1,
                  'coverage_drift': 'DIRECTORY_EXCLUSIONS_DIFFER'},
    'locks': {'validated': 2, 'matching': 'MATCHING_LOCK_RECORDS', 'change': 'HASH_ONLY_CHANGED',
              'overwrite_refused': True},
    'zip_policy': {'approved': 'pass', 'changed': 'archive_sha256_mismatch'},
    'inputs_preserved': True,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pwsh', required=True, type=Path)
    pwsh = parser.parse_args().pwsh.resolve(strict=True)
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    cards = {tool['id']: recipe for tool in catalog['tools']
             if (recipe := tool.get('project_quickstart')) and recipe.get('workflow_guide') == GUIDE}
    installed = {tool['id']: tool.get('project_quickstart') for tool in plan['tools'] if tool['id'] in TOOLS}
    if set(cards) != set(TOOLS) or cards != installed:
        raise ValueError('Release Change Review quickstarts differ between the catalog and install plan')
    with TemporaryDirectory(prefix='outlands-change-review-check-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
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
            verify_example(tool, recipe, isolated, pwsh=pwsh)
            print(f'PASS {tool} source ZIP card', flush=True)

        script = ROOT / 'integrations/release-change-review/exercise.py'
        command = ['python', '-B', str(script), '--archives', str(archives), '--pwsh', str(pwsh)]
        report = json.loads(run(command, folder))
        if report != dict(EXPECTED, archive_sha256=pins):
            raise ValueError(f'Unexpected Release Change Review exercise result: {report}')
        filename = next(iter(pins))
        with (archives / filename).open('ab') as archive:
            archive.write(b'changed test bytes')
        refused = json.loads(run(command, folder, expected_code=2))
        if refused != {'status': 'ERROR', 'error': f'SHA-256 mismatch for {filename}'}:
            raise ValueError('The exercise did not refuse the changed tool ZIP')
        print('PASS Release Change Review exercise, review findings, and changed ZIP refusal', flush=True)


if __name__ == '__main__':
    main()
