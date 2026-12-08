"""Exercise all three download paths in desktop and mobile Chromium."""

import argparse
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from build_library import release_url


def check_paths(page, url, data):
    tools = {tool['id']: tool for tool in data['tools']}
    page.goto(url, wait_until='domcontentloaded')
    navigation = page.get_by_role('navigation', name='Download options')
    expect(navigation.get_by_role('link')).to_have_count(3)
    navigation.get_by_role('link', name=re.compile('^Run a system')).click()
    expect(page.get_by_role('heading', name='Run a system')).to_be_in_viewport()
    systems = [tool for tool in tools.values() if tool['kind'] == 'system']
    expect(page.locator('#system-grid > li')).to_have_count(len(systems))
    for system in systems:
        card = page.locator('#system-grid > li').filter(
            has=page.get_by_role('heading', name=system['title'], exact=True))
        expect(card.get_by_role('link', name='Source setup')).to_have_count(1)
        if windows := system.get('windows_release'):
            expect(card.get_by_role('link', name='Download Windows x64 ZIP')).to_have_attribute(
                'href', release_url(windows))
    hub = tools['program-data-hub']
    hub_card = page.locator('#system-grid > li').filter(
        has=page.get_by_role('heading', name=hub['title'], exact=True))
    expect(hub_card.get_by_role('link', name='Download source ZIP')).to_have_attribute(
        'href', hub['standalone_release']['download']['url'])

    navigation.get_by_role('link', name=re.compile('^Download one tool')).click()
    expect(page.get_by_role('heading', name='Tool catalog')).to_be_in_viewport()
    search = page.get_by_role('searchbox', name='Search tools')
    formats = page.get_by_label('Download type')
    workspace = tools['developer-workspace']
    search.fill('developer workspace')
    for fmt, asset_key in (('windows', 'windows_release'), ('source-zip', 'focused_release')):
        formats.select_option(fmt)
        primary = page.locator('#tool-developer-workspace .tool-actions .button-primary')
        expect(primary).to_have_attribute('href', release_url(workspace[asset_key]))
    formats.select_option('wheel')
    search.fill('safe file mover')
    mover = page.locator('#tool-safe-file-mover')
    expect(mover.get_by_role('link', name='Download Python wheel')).to_have_attribute(
        'href', tools['safe-file-mover']['standalone_release']['download']['url'])
    expect(mover.get_by_role('button', name=re.compile('Add .* to bundle'))).to_have_count(0)
    expect(page.locator('#project-quickstart-list > li')).to_have_count(
        sum('project_quickstart' in tool for tool in tools.values()))
    for tool_id in ('request-routing-checker', 'query-result-contract-checker',
                    'checkpoint-progression-checker', 'worker-result-commit-checker',
                    'configuration-migration-path-checker', 'api-exchange-scenario-comparator',
                    'answer-evidence-checker', 'evidence-completeness-checker',
                    'idempotency-ledger-reconciler', 'ui-interaction-scenario-comparator',
                    'metric-trace-correlation-checker', 'recovery-readiness-planner',
                    'candidate-evaluation-gate-planner', 'calibration-map-checker', 'approval-scope-checker',
                    'grouped-report-scenario-comparator', 'shipment-coverage-reconciler',
                    'handoff-lifecycle-checker', 'service-completion-checker',
                    'annotation-manifest-checker', 'polygon-geometry-checker',
                    'bounding-box-converter', 'annotation-export-handoff-checker',
                    'source-inventory', 'documentation-check', 'package-layout-checker', 'public-release-audit',
                    'source-inventory-diff', 'dependency-lock-tools', 'dependency-lock-diff', 'zip-package-policy',
                    'docx-table-extractor', 'document-intake-checker', 'workbook-intake-checker',
                    'tabular-reconciliation-checker', 'query-capture-archive-verifier',
                    'query-capture-result-verifier', 'ordered-query-result-comparator', 'query-result-csv-comparator',
                    'sqlite-integrity-backup', 'verified-transfers', 'backup-chain-checker',
                    'backup-retention-planner', 'project-workspace', 'environment-contract-checker',
                    'configuration-contract-checker', 'workflow-plan-checker',
                    'wip-supply-normalizer', 'wip-kanban-assignment-checker',
                    'multi-product-planning-coverage-checker', 'order-demand-wip-allocation-reporter',
                    'order-workbook-preflight-inspector', 'order-revision-comparator',
                    'order-revision-review-ledger-verifier', 'order-revision-archive-verifier',
                    'workbook-snapshot-manifest-validator', 'order-and-part-mapping-workbook-extractor',
                    'repeated-block-wip-workbook-extractor', 'manifest-backed-planning-snapshot-loader',
                    'last-lot-workbook-extractor', 'lot-start-identity-reconciler',
                    'lot-start-reservation-policy-projector', 'lot-start-candidate-calculator',
                    'shipment-readiness-reporter', 'shipment-event-handoff-validator',
                    'outbound-event-identity-allocation-checker', 'outbound-event-projection-reporter',
                    'route-reference-validator', 'route-occurrence-reconciler',
                    'route-selection-detail-reporter', 'route-kanban-coverage-validator',
                    'telemetry-refresh-recovery-preview', 'telemetry-source-freshness-classifier',
                    'telemetry-incident-lifecycle-replay', 'availability-evidence-exporter',
                    'windows-event-cursor-replay', 'windows-hardware-event-payload-parser',
                    'hardware-event-diagnostic-assessor', 'thermal-incident-classifier'):
        quickstart = tools[tool_id]
        page.locator('#project-quickstart-list').get_by_role('link', name=quickstart['title'], exact=True).click()
        card = page.locator(f'#tool-{tool_id} .project-quickstart')
        recipe = quickstart['project_quickstart']
        expect(card.get_by_role('link', name='Project workflow guide')).to_have_attribute(
            'href', recipe['workflow_url'])
        if recipe['asset']['kind'] == 'source':
            expect(card.get_by_role('link', name='Download source ZIP')).to_have_attribute(
                'href', recipe['asset']['url'])
            expect(card.get_by_text(recipe['asset']['sha256'], exact=True)).to_be_visible()
            if recipe['setup'].get('argv'):
                expect(card.get_by_role('button', name='Copy install command')).to_be_visible()
                expect(card.get_by_text(' '.join(recipe['setup']['argv']), exact=True)).to_be_visible()

    navigation.get_by_role('link', name=re.compile('^Build a bundle')).click()
    expect(page.get_by_role('heading', name='Build a bundle')).to_be_in_viewport()
    for bundle in data['installable_bundles']:
        reviewed = page.locator('.reviewed-bundle').filter(
            has=page.get_by_role('link', name='Download reviewed ZIP', exact=True)
            .and_(page.locator(f'a[href="{release_url(bundle)}"]')))
        expect(reviewed).to_contain_text(bundle['runtime'])
        reviewed.locator('summary').click()
        expect(reviewed.get_by_role('listitem')).to_have_text(
            [tools[tool_id]['title'] for tool_id in bundle['tools']])
        reviewed.locator('summary').click()
    search.fill('model capability checker')
    tool = tools['model-capability-checker']['wheel_package']
    page.locator('#tool-model-capability-checker .bundle-toggle').click()
    with page.expect_download() as downloaded:
        page.get_by_role('button', name='Download custom ZIP').click()
    with ZipFile(downloaded.value.path()) as archive:
        manifest = json.loads(archive.read('MANIFEST.json'))['components']
        assert [item['id'] for item in manifest] == ['model-capability-checker']
        assert hashlib.sha256(archive.read(f"wheels/{tool['filename']}")).hexdigest() == tool['sha256']
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'page overflow'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site', type=Path, help='directory produced by catalog/build_library.py')
    args = parser.parse_args()
    data = json.loads((args.site / 'tool-catalog.json').read_bytes())
    handler = partial(SimpleHTTPRequestHandler, directory=args.site)
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                for name, viewport, is_mobile in (
                    ('desktop', {'width': 1440, 'height': 960}, False),
                    ('mobile', {'width': 390, 'height': 844}, True),
                ):
                    page = browser.new_page(viewport=viewport, is_mobile=is_mobile, has_touch=is_mobile)
                    check_paths(page, f'http://127.0.0.1:{server.server_port}/', data)
                    page.close()
                    print(f'PASS Chromium {name} download paths', flush=True)
                browser.close()
        finally:
            server.shutdown()


if __name__ == '__main__':
    main()
