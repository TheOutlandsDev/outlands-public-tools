"""Check the Project Setup Preflight cards and exercise against the released ZIPs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir

from manage import GENERATED, ROOT, fetch
from smoke_project_quickstarts import run, verify_example


GUIDE = 'integrations/project-setup-preflight/PROJECT-QUICKSTART.md'
TOOLS = ('project-workspace', 'environment-contract-checker', 'configuration-contract-checker', 'workflow-plan-checker')
EXPECTED = {
    'status': 'PASS',
    'workspace': {'preview_write_free': True, 'copies_verified': True, 'overwrite_refused': True},
    'environment': {'present': 3, 'missing': 'PROGRAM_NOT_FOUND'},
    'configuration': {'passed': 5, 'invalid': 'INTEGER_ORDER_VIOLATED'},
    'workflow': {'eligible': ['sample_check'], 'waiting': ['sample_package'],
                 'broken': 'PREREQUISITE_NOT_FOUND', 'broken_eligible': []},
    'tasks_executed': False, 'input_bytes_preserved': True,
}


def main():
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    cards = {tool['id']: recipe for tool in catalog['tools']
             if (recipe := tool.get('project_quickstart')) and recipe.get('workflow_guide') == GUIDE}
    installed = {tool['id']: tool.get('project_quickstart') for tool in plan['tools'] if tool['id'] in TOOLS}
    if set(cards) != set(TOOLS) or cards != installed:
        raise ValueError('Project Setup Preflight quickstarts differ between the catalog and install plan')
    with TemporaryDirectory(prefix='outlands-setup-preflight-check-', dir=Path(gettempdir()).resolve(strict=True)) as temp:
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

        script = ROOT / 'integrations/project-setup-preflight/exercise.py'
        command = ['python', '-B', str(script), '--archives', str(archives)]
        report = json.loads(run(command, folder))
        if report != dict(EXPECTED, archive_sha256=pins):
            raise ValueError(f'Unexpected Project Setup Preflight result: {report}')
        filename = next(iter(pins))
        with (archives / filename).open('ab') as archive:
            archive.write(b'changed test bytes')
        refused = json.loads(run(command, folder, expected_code=2))
        if refused != {'status': 'ERROR', 'error': f'SHA-256 mismatch for {filename}'}:
            raise ValueError('The exercise did not refuse the changed tool ZIP')
        print('PASS Project Setup Preflight exercise, review cases, and changed ZIP refusal', flush=True)


if __name__ == '__main__':
    main()
