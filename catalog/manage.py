"""One public registry: coverage checks, release planning and portfolio projection."""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.request
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
OWNER = 'TheOutlandsDev/outlands-public-tools'
REGISTRY = ROOT / 'catalog/registry.json'
GENERATED = ROOT / 'catalog/generated'

def encoded(value):
    return (json.dumps(value, indent=2, ensure_ascii=True) + '\n').encode('utf-8')

def read_registry(): return json.loads(REGISTRY.read_text(encoding='utf-8'))
def read_plan(): return json.loads((ROOT / 'packages/catalog.json').read_text(encoding='utf-8'))

def inventory():
    return {p.relative_to(ROOT).as_posix() for parent in ('tools', 'systems')
            for p in (ROOT / parent).iterdir() if p.is_dir() and (p / 'README.md').is_file()}

def validate(registry, actual=None):
    if registry.get('schema') != 1 or registry.get('repository') != OWNER:
        raise ValueError('REGISTRY_IDENTITY_INVALID')
    groups = [g['id'] for g in registry['groups']]
    if len(groups) != len(set(groups)) or not all(re.fullmatch('[a-z0-9-]+', x) for x in groups):
        raise ValueError('GROUPS_INVALID')
    names = []
    for component in registry['components']:
        name = component['path']; names.append(name)
        if not re.fullmatch('(tools|systems)/[a-z0-9-]+', name) or component['id'] != name.split('/')[1]:
            raise ValueError('COMPONENT_PATH_INVALID')
        system = name.startswith('systems/')
        if component['group'] not in groups + ['systems'] or (component['group'] == 'systems') != system:
            raise ValueError('COMPONENT_GROUP_INVALID')
        if component['package'] != ('complete' if system else component['group']):
            raise ValueError('PACKAGE_ASSIGNMENT_INVALID')
        for field in ('title', 'purpose', 'requirements', 'validation'):
            if not isinstance(component.get(field), str) or not 1 <= len(component[field]) <= 1000:
                raise ValueError('COMPONENT_METADATA_REQUIRED')
        if not isinstance(component.get('examples'), list) or not component['examples']:
            raise ValueError('EXAMPLES_REQUIRED')
        for path in [component['validation'], *component['examples']]:
            if not isinstance(path, str) or '..' in path.split('/') or path.startswith('/') or '\\' in path:
                raise ValueError('DOCUMENT_PATH_INVALID')
            if not (ROOT / path.split('#')[0]).is_file(): raise ValueError('DOCUMENT_MISSING')
        focused = component.get('focused_release')
        if focused:
            if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', focused['version']) or focused['tag'] != component['id'] + '-v' + focused['version'] or focused['filename'] != component['id'] + '-' + focused['version'] + '.zip':
                raise ValueError('FOCUSED_RELEASE_INVALID')
            if focused['demo'] not in ['https://connor-oshea-outlands.thatrobotguy.chatgpt.site/#download-walkthroughs', 'https://connor-oshea-outlands.thatrobotguy.chatgpt.site/#workbench-downloads']:
                raise ValueError('FOCUSED_DEMO_INVALID')
            for key, default in [('start_guide', name+'/START-HERE.md'), ('provenance', name+'/docs/PROVENANCE.md')]:
                path=focused.get(key,default)
                if path.startswith('/') or ':' in path or '\\' in path or '..' in path.split('/') or not (ROOT/path).is_file(): raise ValueError('FOCUSED_GUIDE_REQUIRED')
        windows = component.get('windows_release')
        if windows:
            if windows.get('runtime','Python') not in ('Python','Node.js'):raise ValueError('WINDOWS_RUNTIME_INVALID')
            if (not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', windows['version'])
                or type(windows['package']) is not int or windows['package'] < 1
                or windows['tag'] != component['id']+'-windows-v'+windows['version']+'-'+str(windows['package'])
                or windows['filename'] != component['id']+'-'+windows['version']+'-windows-x64.zip'
                or not re.fullmatch('[0-9a-f]{64}', windows['sha256'])):
                raise ValueError('WINDOWS_RELEASE_INVALID')
            for field in ('start_guide','provenance'):
                path=windows[field]
                if path.startswith('/') or ':' in path or '\\' in path or '..' in path.split('/') or not (ROOT/path).is_file():
                    raise ValueError('WINDOWS_GUIDE_REQUIRED')
    if len(names) != len(set(names)): raise ValueError('DUPLICATE_COMPONENT')
    actual = inventory() if actual is None else set(actual)
    if actual != set(names):
        raise ValueError('CATALOG_DRIFT missing=' + ','.join(sorted(actual - set(names))) +
                         ' obsolete=' + ','.join(sorted(set(names) - actual)))
    bundle_ids = []
    for bundle in registry.get('source_bundles', []):
        if (not isinstance(bundle.get('title'), str) or not 1 <= len(bundle['title']) <= 80
            or not re.fullmatch(r'[a-z0-9-]+-v[0-9]+\.[0-9]+\.[0-9]+', bundle['tag'])
            or not re.fullmatch(r'[a-z0-9-]+(?:\.[0-9]+){1,3}\.zip', bundle['filename'])
            or not re.fullmatch(r'[0-9a-f]{64}', bundle['sha256'])
            or not isinstance(bundle['tools'], list) or not bundle['tools']):
            raise ValueError('SOURCE_BUNDLE_INVALID')
        bundle_ids.extend(bundle['tools'])
    tool_ids = {c['id'] for c in registry['components'] if c['kind'] == 'tool'}
    if len(bundle_ids) != len(set(bundle_ids)) or not set(bundle_ids) <= tool_ids:
        raise ValueError('SOURCE_BUNDLE_COMPONENT_INVALID')
    downloads = registry.get('standalone_downloads', {})
    if not isinstance(downloads, dict) or not downloads.keys() <= {c['id'] for c in registry['components']}:
        raise ValueError('STANDALONE_DOWNLOAD_COMPONENT_INVALID')
    for tool_id, download in downloads.items():
        version = download['version']
        if (not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version)
            or download['filename'] not in (f'{tool_id}-{version}.zip',
                                           f"{tool_id.replace('-', '_')}-{version}-py3-none-any.whl")
            or not re.fullmatch('[0-9a-f]{64}', download['sha256'])
            or download['guide'] not in {'SETUP.md', 'USAGE.md', 'START-HERE.md'}):
            raise ValueError('STANDALONE_DOWNLOAD_INVALID: ' + tool_id)
    known_bundles = {
        'modular-tools-20-v1.0.0': ('downloads/modular-source-20/plan.json', 'outlands-modular-tools-20-'),
        'grouped-reports-4-v1.0.0': ('downloads/grouped-reports-4/plan.json', 'outlands-grouped-reports-4-'),
        'unit-conversion-4-v1.0.0': ('downloads/unit-conversion-4/plan.json', 'outlands-unit-conversion-4-'),
        'service-work-orders-4-v1.0.0': ('downloads/service-work-orders-4/plan.json', 'outlands-service-work-orders-4-'),
        'ai-decision-contracts-4-v1.0.0': ('downloads/ai-decision-contracts-4/plan.json', 'outlands-ai-decision-contracts-4-'),
        'dataset-governance-4-v1.0.0': ('downloads/dataset-governance-4/plan.json', 'outlands-dataset-governance-4-'),
        'annotation-geometry-4-v1.0.0': ('downloads/annotation-geometry-4/plan.json', 'outlands-annotation-geometry-4-'),
        'model-routing-4-v1.0.0': ('downloads/model-routing-4/plan.json', 'outlands-model-routing-4-'),
    }
    for bundle in registry.get('source_bundles', []):
        if bundle['tag'] not in known_bundles:
            raise ValueError('SOURCE_BUNDLE_PLAN_REQUIRED')
        plan_path, filename_prefix = known_bundles[bundle['tag']]
        plan = json.loads((ROOT / plan_path).read_text(encoding='utf-8'))
        if (set(bundle['tools']) != {c['id'] for c in plan['tools']}
            or bundle['filename'] != filename_prefix + plan['version'] + '.zip'
            or bundle['sha256'] != plan['expected_zip_sha256']):
            raise ValueError('SOURCE_BUNDLE_PLAN_DRIFT')
    wheel_ids = []
    known_collections = {
        'model-routing-wheels-v1.0.0': {
            'title': 'Model Routing Python Wheels',
            'plan': 'integrations/model-routing/release.json',
            'collection': 'outlands_model_routing_collection',
            'tools': ('model-capability-checker', 'request-routing-checker',
                      'fallback-chain-checker', 'inference-receipt-reconciler'),
        },
        'ai-decision-contracts-wheels-v1.0.0': {
            'title': 'AI Decision Contracts Python Wheels',
            'plan': 'integrations/ai-decision-contracts/release.json',
            'collection': 'outlands_ai_decision_contracts_collection',
            'tools': ('prompt-contract-diff', 'label-mapping-contract-checker',
                      'score-abstention-policy-checker', 'candidate-evaluation-gate-planner'),
        },
    }
    known_collections['probability-integrity-wheels-v1.0.0'] = {
        'title': 'Probability Integrity Python Wheels',
        'plan': 'integrations/probability-integrity/release.json',
        'collection': 'outlands_probability_integrity_collection',
        'tools': ('probability-vector-checker', 'binary-probability-error-calculator',
                  'reliability-bin-reporter', 'calibration-map-checker'),
    }
    known_collections['cache-retry-wheels-v1.0.0'] = {
        'title': 'Cache and Retry Python Wheels',
        'plan': 'integrations/cache-retry/release.json',
        'collection': 'outlands_cache_retry_collection',
        'tools': ('cache-key-contract-checker', 'cache-freshness-planner',
                  'retry-budget-checker', 'idempotency-ledger-reconciler'),
    }
    known_collections['review-change-wheels-v1.0.0'] = {
        'title': 'Review and Change Python Wheels',
        'plan': 'integrations/review-change/release.json',
        'collection': 'outlands_review_change_collection',
        'tools': ('review-queue-contract-checker', 'correction-lineage-checker',
                  'approval-scope-checker', 'change-impact-planner'),
    }
    known_collections['test-evidence-wheels-v1.0.0'] = {
        'title': 'Test and Evidence Python Wheels',
        'plan': 'integrations/test-evidence/release.json',
        'collection': 'outlands_test_evidence_collection',
        'tools': ('test-case-manifest-checker', 'test-run-coverage-checker',
                  'regression-comparison-reporter', 'evidence-completeness-checker'),
    }
    known_collections['reliability-incident-wheels-v1.0.0'] = {
        'title': 'Reliability and Incident Python Wheels',
        'plan': 'integrations/reliability-incident/release.json',
        'collection': 'outlands_reliability_incident_collection',
        'tools': ('component-health-snapshot-checker', 'incident-timeline-checker',
                  'alert-correlation-planner', 'recovery-readiness-planner'),
    }
    known_collections['metrics-traces-wheels-v1.0.0'] = {
        'title': 'Metrics and Traces Python Wheels',
        'plan': 'integrations/metrics-traces/release.json',
        'collection': 'outlands_metrics_traces_collection',
        'tools': ('metric-definition-contract-checker', 'metric-snapshot-reconciler',
                  'trace-structure-checker', 'metric-trace-correlation-checker'),
    }
    known_collections['document-evidence-wheels-v1.0.0'] = {
        'title': 'Document and Answer Evidence Python Wheels',
        'plan': 'integrations/document-evidence/release.json',
        'collection': 'outlands_document_evidence_collection',
        'tools': ('context-manifest-checker', 'document-chunk-planner',
                  'retrieval-evaluation-calculator', 'answer-evidence-checker'),
    }
    known_collections['relational-review-wheels-v1.0.0'] = {
        'title': 'Relational Review Python Wheels',
        'plan': 'integrations/relational-review/release.json',
        'collection': 'outlands_relational_review_collection',
        'tools': ('relational-schema-diff', 'key-reference-checker',
                  'join-cardinality-analyzer', 'query-result-contract-checker'),
    }
    known_collections['ingestion-control-wheels-v1.0.0'] = {
        'title': 'Ingestion Control Python Wheels',
        'plan': 'integrations/ingestion-control/release.json',
        'collection': 'outlands_ingestion_control_collection',
        'tools': ('intake-mapping-diff', 'batch-replay-planner',
                  'checkpoint-progression-checker', 'ingestion-run-coverage-checker'),
    }
    known_collections['worker-queue-wheels-v1.0.0'] = {
        'title': 'Worker Queue Python Wheels',
        'plan': 'integrations/worker-queue/release.json',
        'collection': 'outlands_worker_queue_collection',
        'tools': ('work-item-contract-checker', 'worker-lease-history-checker',
                  'queue-acknowledgement-reconciler', 'worker-result-commit-checker'),
    }
    known_collections['configuration-review-wheels-v1.0.0'] = {
        'title': 'Configuration Review Python Wheels',
        'plan': 'integrations/configuration-review/release.json',
        'collection': 'outlands_configuration_review_collection',
        'tools': ('configuration-overlay-planner', 'configuration-contract-diff',
                  'compatibility-matrix-checker', 'configuration-migration-path-checker'),
    }
    known_collections['api-exchange-wheels-v1.0.0'] = {
        'plan': 'integrations/api-exchange/release.json',
        'title': 'API Exchange Python Wheels',
        'collection': 'outlands_api_exchange_collection',
        'tools': ('api-operation-contract-checker', 'api-request-contract-checker',
                  'api-response-contract-checker', 'api-exchange-scenario-comparator'),
    }
    known_collections['forms-interaction-wheels-v1.0.0'] = {
        'plan': 'integrations/forms-interaction/release.json',
        'title': 'Forms and Interaction Python Wheels',
        'collection': 'outlands_forms_interaction_collection',
        'tools': ('form-definition-contract-checker', 'form-submission-contract-checker',
                  'ui-transition-history-checker', 'ui-interaction-scenario-comparator'),
    }
    known_collections['annotation-geometry-wheels-v1.0.0'] = {
        'plan': 'integrations/annotation-geometry/release.json',
        'title': 'Annotation and Geometry Python Wheels',
        'collection': 'outlands_annotation_geometry_collection',
        'tools': ('annotation-manifest-checker', 'polygon-geometry-checker',
                  'bounding-box-converter', 'annotation-export-handoff-checker'),
    }
    known_collections['maintenance-service-wheels-v1.0.0'] = {
        'plan': 'integrations/maintenance-service/release.json',
        'title': 'Maintenance and Service Python Wheels',
        'collection': 'outlands_maintenance_service_collection',
        'tools': ('meter-history-checker', 'maintenance-due-planner',
                  'work-order-lifecycle-checker', 'service-completion-checker'),
    }
    known_collections['stock-fulfillment-wheels-v1.0.0'] = {
        'plan': 'integrations/stock-fulfillment/release.json',
        'title': 'Stock and Fulfillment Python Wheels',
        'collection': 'outlands_stock_fulfillment_collection',
        'tools': ('stock-movement-ledger-checker', 'inventory-position-calculator',
                  'replenishment-proposal-planner', 'shipment-coverage-reconciler'),
    }
    known_collections['material-traceability-wheels-v1.0.0'] = {
        'plan': 'integrations/material-traceability/release.json',
        'title': 'Material Traceability Python Wheels',
        'collection': 'outlands_material_traceability_collection',
        'tools': ('bom-contract-checker', 'lot-identity-checker',
                  'material-allocation-checker', 'handoff-lifecycle-checker'),
    }
    known_collections['grouped-reports-wheels-v1.0.0'] = {
        'plan': 'integrations/grouped-reports/release.json',
        'title': 'Grouped Reports Python Wheels',
        'collection': 'outlands_grouped_reports_collection',
        'tools': ('grouped-report-contract-checker', 'group-membership-coverage-checker',
                  'grouped-aggregate-reconciler', 'grouped-report-scenario-comparator'),
    }
    collection_tags = []
    for collection in registry.get('installable_collections', []):
        tag = collection.get('tag')
        if tag not in known_collections:
            raise ValueError('INSTALLABLE_COLLECTION_INVALID')
        expected_collection = known_collections[tag]
        if (collection.get('plan') != expected_collection['plan']
            or collection.get('version') != '1.0.0'
            or collection.get('runtime') != 'Python 3.12/3.13'
            or collection.get('title') != expected_collection['title']):
            raise ValueError('INSTALLABLE_COLLECTION_INVALID')
        plan = json.loads((ROOT / collection['plan']).read_text(encoding='utf-8'))
        members = {row['id']: row['filename'] for row in collection['tools']}
        expected = {tool_id: 'outlands_' + tool_id.replace('-', '_') + '-1.0.0-py3-none-any.whl'
                    for tool_id in expected_collection['tools']}
        if (len(members) != len(collection['tools']) or members != expected
            or collection['collection_filename'] != expected_collection['collection'] + '-1.0.0-py3-none-any.whl'
            or plan['tag'] != collection['tag'] or plan['version'] != collection['version']
            or not all(filename in plan['assets'] and re.fullmatch('[0-9a-f]{64}', plan['assets'][filename])
                       for filename in [*members.values(), collection['collection_filename']])):
            raise ValueError('INSTALLABLE_COLLECTION_PLAN_DRIFT')
        wheel_ids.extend(members)
        collection_tags.append(tag)
    if len(collection_tags) != len(set(collection_tags)):
        raise ValueError('DUPLICATE_INSTALLABLE_COLLECTION')
    if len(wheel_ids) != len(set(wheel_ids)) or not set(wheel_ids) <= tool_ids:
        raise ValueError('INSTALLABLE_COMPONENT_INVALID')
    bundles = registry.get('installable_bundles', [])
    if len(bundles) != 1:
        raise ValueError('INSTALLABLE_BUNDLE_REQUIRED')
    bundle = bundles[0]
    plan = json.loads((ROOT / 'integrations/public-tools-bundle-76/release.json').read_text(encoding='utf-8'))
    separate_wheels = set(known_collections['grouped-reports-wheels-v1.0.0']['tools'])
    if (bundle.get('title') != 'Seventy-six Installable Python Tools'
        or bundle.get('tag') != plan['tag'] or bundle.get('version') != plan['version']
        or bundle.get('runtime') != 'Python 3.12/3.13'
        or bundle.get('filename') != 'outlands-public-tools-76-1.17.0.zip'
        or bundle.get('sha256') != plan['assets'][bundle['filename']]
        or bundle.get('plan') != 'integrations/public-tools-bundle-76/release.json'
        or bundle.get('guide') != 'integrations/public-tools-bundle-76/START-HERE.md'
        or not (ROOT / bundle['guide']).is_file()
        or len(bundle.get('tools', [])) != 76 or len(set(bundle['tools'])) != 76
        or set(bundle['tools']) != set(wheel_ids) - separate_wheels):
        raise ValueError('INSTALLABLE_BUNDLE_PLAN_DRIFT')
    release = registry['published_toolkit']
    if not re.fullmatch('[0-9a-f]{40}', release['source_revision']) or release['tag'] != 'toolkit-v' + release['version']:
        raise ValueError('RELEASE_IDENTITY_INVALID')
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', release['version']): raise ValueError('RELEASE_VERSION_INVALID')

def at_revision(revision):
    raw = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', revision], cwd=ROOT).decode('utf-8')
    return {p.rsplit('/', 1)[0] for p in raw.splitlines() if re.fullmatch('(tools|systems)/[^/]+/README.md', p)}

def standalone_release(component, download=None):
    """Project a verified download or the latest release linked by the source guide."""
    path = ROOT / component['path'] / 'README.md'
    if not path.is_file():
        return None
    guide = path.read_text(encoding='utf-8')
    prefix = f"https://github.com/{OWNER}/releases/tag/{component['id']}-v"
    versions = re.findall(re.escape(prefix) + r'([0-9]+\.[0-9]+\.[0-9]+)(?=[)\s"<>]|$)', guide)
    if download:
        versions.append(download['version'])
    if not versions:
        return None
    latest = max(versions, key=lambda version: tuple(map(int, version.split('.'))))
    release = {'version': latest, 'url': prefix + latest}
    if download and download['version'] == latest:
        tag = f"{component['id']}-v{latest}"
        base = f'https://github.com/{OWNER}/releases/download/{tag}/'
        filename = download['filename']
        release['download'] = {
            'tag': tag,
            'filename': filename,
            'kind': 'wheel' if filename.endswith('.whl') else 'source',
            'sha256': download['sha256'],
            'url': base + filename,
            'guide_url': base + download['guide'],
            'checksums_url': base + 'SHA256SUMS.txt',
            'validation_url': base + 'VALIDATION.json',
        }
    return release


def download_label(download):
    return 'Python wheel' if download['kind'] == 'wheel' else 'Source ZIP'


def project_quickstart(record, recipe):
    """Resolve a reviewed example against the exact registered release it uses."""
    base = f'https://github.com/{OWNER}'
    wheel = record['wheel_package']
    standalone = record['standalone_release'] or {}
    download = standalone.get('download')
    tag = recipe['tag']
    if wheel and wheel['tag'] == tag:
        release_base = f'{base}/releases/download/{tag}'
        asset = {key: wheel[key] for key in ('version', 'filename', 'sha256')}
        asset.update(tag=tag, kind='wheel', url=f"{release_base}/{wheel['filename']}",
                     guide_url=f"{base}/blob/{tag}/{wheel['guide']}",
                     checksums_url=f'{release_base}/SHA256SUMS.txt',
                     validation_url=f"{base}/blob/{tag}/{record['validation']}")
    elif download and download['tag'] == tag:
        asset = dict(download, version=standalone['version'])
    else:
        raise ValueError(f"Project quickstart has no matching release for {record['id']}: {tag}")

    if asset['kind'] == 'wheel':
        distribution = recipe['distribution']
        if not re.fullmatch(r'[a-z0-9-]+', distribution) or not asset['filename'].startswith(
            f"{distribution.replace('-', '_')}-{asset['version']}-"
        ):
            raise ValueError(f"Project quickstart has the wrong distribution for {record['id']}")
        setup = {
            'requirements_file': 'requirements-outlands.txt',
            'requirement': f"{distribution} @ {asset['url']} --hash=sha256:{asset['sha256']}",
            'argv': ['python', '-m', 'pip', 'install', '--require-hashes', '--only-binary=:all:',
                     '-r', 'requirements-outlands.txt'],
        }
    else:
        setup = {'archive': 'zip', 'working_directory': asset['filename'].removesuffix('.zip')}
        if lock := recipe.get('source_requirements'):
            filename, digest = lock['filename'], lock['sha256']
            if filename != 'requirements-runtime.txt' or not re.fullmatch(r'[a-f0-9]{64}', digest):
                raise ValueError(f"Invalid source runtime lock for {record['id']}")
            setup.update(
                requirements_file=filename,
                requirements_sha256=digest,
                argv=['python', '-m', 'pip', 'install', '--require-hashes', '--only-binary=:all:', '-r', filename],
            )
    quickstart = {**recipe, 'asset': asset, 'setup': setup}
    if guide := recipe.get('workflow_guide'):
        if not re.fullmatch(r'integrations/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.md', guide) or not (ROOT / guide).is_file():
            raise ValueError(f"Project workflow guide missing or invalid for {record['id']}")
        quickstart['workflow_url'] = f'{base}/blob/main/{guide}'
    return quickstart


def has_download(component):
    return any(component.get(key) for key in (
        'released', 'standalone_release', 'source_bundle', 'focused_release',
        'windows_release', 'wheel_package',
    ))


def catalog_overview(records):
    tools = sum(c['kind'] == 'tool' for c in records)
    return {
        'tools': tools,
        'systems': len(records) - tools,
        'standalone_releases': sum(bool(c.get('standalone_release')) for c in records),
        'individual_wheels': sum(bool(c.get('wheel_package')) or
                                 (c.get('standalone_release') or {}).get('download', {}).get('kind') == 'wheel'
                                 for c in records),
        'entries_with_downloads': sum(has_download(c) for c in records),
        'recent_releases': [c['id'] for c in reversed(records) if c.get('standalone_release')][:5],
    }


def model(registry):
    validate(registry)
    release = registry['published_toolkit']; covered = at_revision(release['source_revision'])
    source_bundles = {tool_id: {key: bundle[key] for key in ('title', 'tag', 'filename', 'sha256')}
                      for bundle in registry.get('source_bundles', []) for tool_id in bundle['tools']}
    wheels = {}
    for collection in registry.get('installable_collections', []):
        assets = json.loads((ROOT / collection['plan']).read_text(encoding='utf-8'))['assets']
        for tool in collection['tools']:
            wheels[tool['id']] = dict(title=collection['title'], tag=collection['tag'],
                                      version=collection['version'], runtime=collection['runtime'],
                                      filename=tool['filename'], sha256=assets[tool['filename']],
                                      collection_filename=collection['collection_filename'],
                                      guide=collection['plan'].rsplit('/', 1)[0] + '/README.md')
    install_bundles = {tool_id: {key: registry['installable_bundles'][0][key] for key in ('title', 'tag', 'filename', 'sha256', 'guide')}
                       for tool_id in registry['installable_bundles'][0]['tools']}
    records = []
    quickstarts = registry.get('project_quickstarts', {})
    if not quickstarts.keys() <= {c['id'] for c in registry['components'] if c['kind'] == 'tool'}:
        raise ValueError('PROJECT_QUICKSTART_TOOL_UNKNOWN')
    for c in registry['components']:
        released = c['path'] in covered
        revision = c['focused_release']['tag'] if c.get('focused_release') else release['source_revision'] if released else 'main'
        standalone = standalone_release(c, registry.get('standalone_downloads', {}).get(c['id']))
        records.append(dict(c, summary=c['purpose'], family=c['group'], released=released,
                            standalone_release=standalone,
                            source_bundle=source_bundles.get(c['id']), wheel_package=wheels.get(c['id']),
                            install_bundle=install_bundles.get(c['id']),
                            guide='https://github.com/' + OWNER + '/blob/' + revision + '/' + c['path'] + '/README.md'))
        if c['id'] in quickstarts:
            records[-1]['project_quickstart'] = project_quickstart(records[-1], quickstarts[c['id']])
    groups = registry['groups']; version = release['version']
    downloads = [{'id': 'complete', 'title': 'Complete source collection', 'components': len(covered),
                  'filename': 'outlands-complete-' + version + '.zip'}]
    for g in groups:
        count = sum(c['group'] == g['id'] and c['released'] for c in records)
        downloads.append({'id': g['id'], 'title': g['title'], 'components': count,
                          'filename': 'outlands-' + g['id'] + '-' + version + '.zip'})
    base = 'https://github.com/' + OWNER + '/releases/download/' + release['tag'] + '/'
    for d in downloads: d['url'] = base + d['filename']
    return {'schema': 1, 'source_revision': release['source_revision'], 'release': release,
            'source_bundles': registry.get('source_bundles', []),
            'installable_collections': registry.get('installable_collections', []),
            'installable_bundles': registry.get('installable_bundles', []),
            'groups': groups, 'tools': records, 'projects': registry['projects'], 'downloads': downloads,
            'overview': catalog_overview(records),
            'pending_packaging': [c['path'] for c in records if not c['released']]}

def render(data):
    esc = lambda s: html.escape(str(s), quote=True)
    github = 'https://github.com/' + OWNER
    groups = [{'id': 'systems', 'title': 'Complete application workbenches'}, *data['groups']]
    blocks = []
    for group in groups:
        entries = [c for c in data['tools'] if c['group'] == group['id']]
        cards = []
        for c in entries:
            bundled = c.get('source_bundle')
            status = 'released-source' if c['released'] else 'released-source-bundle' if bundled else 'awaiting-packaging'
            label = 'Released source package' if c['released'] else 'Released source bundle' if bundled else 'Source awaiting packaging'
            if status == 'awaiting-packaging' and has_download(c):
                status, label = 'available-download', 'Published download'
            badge = '<p class="snapshot-note package-status" data-package-status="'+status+'">'+label+'</p>'
            focused = c.get('focused_release'); actions = ''
            if bundled:
                actions = '<div class="focused-links"><a href="' + github + '/releases/download/' + esc(bundled['tag']) + '/' + esc(bundled['filename']) + '">Download ' + esc(bundled['title']) + ' source ZIP ↓</a></div>'
            wheel = c.get('wheel_package')
            if wheel:
                badge = '<p class="snapshot-note package-status" data-package-status="installable-wheel">Installable Python wheel</p>' + badge
                wheel_base = github + '/releases/download/' + esc(wheel['tag']) + '/'
                actions += '<div class="focused-links"><a href="' + wheel_base + esc(wheel['filename']) + '">Download Python wheel ↓</a><a href="' + wheel_base + esc(wheel['collection_filename']) + '">Four-tool collection wheel ↓</a><a href="' + github + '/blob/main/' + esc(wheel['guide']) + '">Wheel install guide ↗</a><a href="' + wheel_base + 'SHA256SUMS.txt">SHA-256 ↗</a></div>'
            install_bundle = c.get('install_bundle')
            if install_bundle:
                actions += '<div class="focused-links"><a href="' + github + '/releases/download/' + esc(install_bundle['tag']) + '/' + esc(install_bundle['filename']) + '">76-tool install ZIP ↓</a><a href="' + github + '/blob/main/' + esc(install_bundle['guide']) + '">76-tool install guide ↗</a></div>'
            if focused:
                base = github + '/blob/' + focused['tag'] + '/' + c['path']
                start=github+'/blob/'+focused['tag']+'/'+focused.get('start_guide', c['path']+'/START-HERE.md')
                provenance=github+'/blob/'+focused['tag']+'/'+focused.get('provenance',c['path']+'/docs/PROVENANCE.md')
                actions = '<div class="focused-links"><a href="' + github + '/releases/download/' + esc(focused['tag']) + '/' + esc(focused['filename']) + '">Download v' + esc(focused['version']) + ' ↓</a><a href="' + esc(start) + '">Quick start ↗</a><a href="' + esc(focused['demo']) + '">Demo ↓</a><a href="' + esc(provenance) + '">Methodology ↗</a></div>'
            windows=c.get('windows_release')
            if windows:
                badge = '<p class="snapshot-note package-status" data-package-status="bundled-windows">Bundled Windows download</p>' + badge
                runtime=esc(windows.get('runtime','Python'))
                actions=('<p class="tool-requirements">Windows 11 x64 · bundled '+runtime+' · modern browser</p><div class="focused-links"><a href="'+github+'/releases/download/'+esc(windows['tag'])+'/'+esc(windows['filename'])+'">Windows x64 · '+runtime+' included ↓</a><a href="'+github+'/blob/'+esc(windows['tag'])+'/'+esc(windows['start_guide'])+'">Windows first run ↗</a><a href="'+github+'/blob/'+esc(windows['tag'])+'/'+esc(windows['provenance'])+'">Portable verification and limits ↗</a></div>')+actions.replace('>Download v','>Source ZIP v')
            if standalone := c.get('standalone_release'):
                links = [('Standalone release ↗', standalone['url'])]
                if download := standalone.get('download'):
                    links[0:0] = [
                        ('Download ' + download_label(download) + ' v' + standalone['version'] + ' ↓', download['url']),
                        ('Release guide ↗', download['guide_url']), ('SHA-256 ↗', download['checksums_url']),
                        ('Release validation ↗', download['validation_url']),
                    ]
                actions += '<div class="focused-links">' + ''.join(
                    '<a href="' + esc(url) + '">' + esc(label) + '</a>' for label, url in links) + '</div>'
            cards.append('<article class="tool-card" data-tool-card data-family="' + esc(group['id']) + '"><h4>' + esc(c['title']) +
                         '</h4><p>' + esc(c['purpose']) + '</p><p class="tool-requirements">' + esc(c['requirements']) + '</p>' + badge +
                         '<a href="' + esc(c['guide']) + '">Guide &amp; requirements ↗</a>' + actions + '</article>')
        blocks.append('<details class="tool-family" data-tool-family open><summary>' + esc(group['title']) + ' <span>' + str(len(entries)) +
                      ' entries</span></summary><div class="tool-grid">' + ''.join(cards) + '</div></details>')
    cards = []
    for p in data['projects']:
        repo = p['repository']
        if not re.fullmatch('[A-Za-z0-9_-]+', repo): raise ValueError('PROJECT_ID_INVALID')
        link = '' if not p['releases'] else '<a href="' + esc(p['releases']) + '">Release downloads ↗</a>'
        cards.append('<article class="tool-card" data-tool-card data-family="projects"><h4>' + esc(p['title']) + '</h4><p>' +
                     esc(p['summary']) + '</p><a href="https://github.com/TheOutlandsDev/' + repo + '">Source &amp; setup ↗</a>' + link + '</article>')
    blocks.append('<details class="tool-family" data-tool-family open><summary>More public projects <span>' + str(len(cards)) +
                  ' projects</span></summary><div class="tool-grid">' + ''.join(cards) + '</div></details>')
    packages = []
    for download in data['downloads'][1:]:
        packages.append('<div class="package-card"><a href="' + esc(download['url']) + '"><strong>' + esc(download['title']) +
                        '</strong><span>' + str(download['components']) + ' tools · source ZIP ↓</span></a><a href="' + github +
                        '/blob/main/workshops/' + download['id'] + '.md">Five-minute workshop ↗</a></div>')
    options = '<option value="all">All categories</option>' + ''.join('<option value="' + g['id'] + '">' + esc(g['title']) + '</option>' for g in groups) + '<option value="projects">More public projects</option>'
    tools = sum(c['kind'] == 'tool' for c in data['tools']); systems = len(data['tools']) - tools
    released_tools = sum(c['kind'] == 'tool' and c['released'] for c in data['tools'])
    released_systems = sum(c['kind'] == 'system' and c['released'] for c in data['tools'])
    values = {'DIRECTORY_GROUPS': ''.join(blocks), 'PACKAGE_CARDS': ''.join(packages), 'FAMILY_OPTIONS': options,
              'TOOL_COUNT': tools, 'SYSTEM_COUNT': systems, 'RELEASE_TOOL_COUNT': released_tools,
              'RELEASE_SYSTEM_COUNT': released_systems, 'ENTRY_COUNT': len(data['tools']) + len(data['projects']),
              'PROJECT_COUNT': len(data['projects']), 'TAG': data['release']['tag'], 'VERSION': data['release']['version'],
              'VERSION_DIGITS': data['release']['version'].replace('.', ''),
              'SNAPSHOT_SHORT': data['source_revision'][:8]}
    text = (ROOT / 'catalog/directory.template.html').read_text(encoding='utf-8')
    for key, value in values.items(): text = text.replace('{{' + key + '}}', str(value))
    if re.search(r'{{[A-Z_]+}}', text): raise ValueError('TEMPLATE_VARIABLE_MISSING')
    return text

def projections(registry):
    data = model(registry); github = 'https://github.com/' + OWNER
    markdown = ['# Public tools and release coverage', '',
                'Generated from [the shared registry](../registry.json). Update metadata there, then run `python -B catalog/manage.py generate`.', '',
                '| Component | Requirements | Package state | Examples and validation |', '| --- | --- | --- | --- |']
    for c in data['tools']:
        options = []
        if c['released']:
            archive = next(d for d in data['downloads'] if d['id'] == c['package'])
            options.append('[Toolkit source ZIP](' + archive['url'] + ')')
        if bundle := c.get('source_bundle'):
            options.append('[' + bundle['title'] + ' source ZIP](' + github + '/releases/download/' + bundle['tag'] + '/' + bundle['filename'] + ')')
        if standalone := c.get('standalone_release'):
            if download := standalone.get('download'):
                options.extend('[' + label + '](' + url + ')' for label, url in (
                    (download_label(download) + ' v' + standalone['version'], download['url']),
                    ('Release guide', download['guide_url']), ('SHA-256', download['checksums_url']),
                    ('Release validation', download['validation_url'])))
            options.append('[Standalone release](' + standalone['url'] + ')')
        if focused := c.get('focused_release'):
            options.append('[Tool source ZIP](' + github + '/releases/download/' + focused['tag'] + '/' + focused['filename'] + ')')
        if w := c.get('windows_release'):
            options.append('[Windows x64 · ' + w.get('runtime', 'Python') + ' included](' + github + '/releases/download/' + w['tag'] + '/' + w['filename'] + ')')
        if wheel := c.get('wheel_package'):
            base = github + '/releases/download/' + wheel['tag'] + '/'
            options.extend(['[Individual Python wheel](' + base + wheel['filename'] + ')', '[Four-tool collection wheel](' + base + wheel['collection_filename'] + ')'])
        if bundle := c.get('install_bundle'):
            options.append('[76-tool install ZIP](' + github + '/releases/download/' + bundle['tag'] + '/' + bundle['filename'] + ')')
        state = ' · '.join(options) or 'Public source'
        examples = github + '/blob/main/' + c['examples'][0]; validation = github + '/blob/main/' + c['validation']
        markdown.append('| [' + c['title'].replace('|', '/') + '](' + c['guide'] + ') | ' + c['requirements'].replace('|', '/') +
                        ' | ' + state + ' | [Examples](' + examples + ') · [Validation](' + validation + ') |')
    return {'directory.html': render(data).encode('utf-8'), 'site-data.json': encoded(data),
            'INDEX.md': ('\n'.join(markdown) + '\n').encode('utf-8')}

def readme_overview(data):
    overview = data['overview']
    by_id = {c['id']: c for c in data['tools']}
    tools = overview['tools']
    systems = overview['systems']
    total = tools + systems
    available = overview['entries_with_downloads']
    recent = [by_id[tool_id] for tool_id in overview['recent_releases']]
    return '\n'.join([
        f"**{tools} tools and {systems} application systems** in the public catalog. "
        f"{available} of {total} entries have a download, including "
        f"{overview['standalone_releases']} standalone releases and "
        f"{overview['individual_wheels']} individual Python wheels.",
        '',
        '### Recent standalone releases',
        '',
        *[f"- [{c['title']}]({c['standalone_release']['url']})" for c in recent],
    ])


def generate(check=False):
    registry = read_registry()
    data = model(registry)
    expected = projections(registry)
    readme = ROOT / 'README.md'
    original = readme.read_bytes()
    begin = b'<!-- CATALOG-OVERVIEW:BEGIN -->'
    end = b'<!-- CATALOG-OVERVIEW:END -->'
    if original.count(begin) == original.count(end) == 1:
        left, section = original.split(begin)
        _, right = section.split(end)
        newline = b'\r\n' if section.startswith(b'\r\n') else b'\n'
        overview = readme_overview(data).encode('utf-8').replace(b'\n', newline)
        updated = left + begin + newline + overview + newline + end + right
    else:
        raise ValueError('CATALOG_OVERVIEW_MARKERS_MISSING')
    if check:
        if updated != original or any(not (GENERATED / p).is_file() or (GENERATED / p).read_bytes() != b for p, b in expected.items()):
            raise ValueError('GENERATED_CATALOG_STALE run=python_catalog/manage.py_generate')
    else:
        GENERATED.mkdir(exist_ok=True)
        for p, b in expected.items():
            (GENERATED / p).write_bytes(b)
        if updated != original:
            readme.write_bytes(updated)
    print(json.dumps({'status': 'PASS', 'components': len(data['tools']), 'pending_packaging': data['pending_packaging']}))


def fetch(url, maximum=16 * 1024 * 1024):
    request = urllib.request.Request(url, headers={'User-Agent': 'Outlands-Catalog-Verification'})
    selected = urllib.parse.urlsplit(url)
    token = os.environ.get('OUTLANDS_CATALOG_READ_TOKEN')
    if token and selected.scheme == 'https' and selected.netloc == 'api.github.com' and selected.path.startswith('/repos/' + OWNER + '/'):
        # The existing read-only CI credential is never attached to asset hosts or redirects.
        request.add_unredirected_header('Authorization', 'Bearer ' + token)
    with urllib.request.urlopen(request, timeout=40) as response:
        body = response.read(maximum + 1)
    if len(body) > maximum: raise ValueError('REMOTE_ASSET_BOUND_EXCEEDED')
    return body

def verify_release(tag):
    if not re.fullmatch(r'toolkit-v[0-9]+\.[0-9]+\.[0-9]+', tag): raise ValueError('TAG_INVALID')
    release = json.loads(fetch('https://api.github.com/repos/' + OWNER + '/releases/tags/' + tag))
    if release['draft'] or release['tag_name'] != tag: raise ValueError('PUBLISHED_RELEASE_REQUIRED')
    index = json.loads(fetch('https://github.com/' + OWNER + '/releases/download/' + tag + '/catalog.json'))
    if index['tag'] != tag: raise ValueError('RELEASE_CATALOG_MISMATCH')
    assets = {a['name']: a for a in release['assets']}
    for d in index['downloads']:
        filename = d['filename']
        if not re.fullmatch('outlands-[a-z-]+-[0-9.]+[.]zip', filename): raise ValueError('ASSET_NAME_INVALID')
        expected_url = 'https://github.com/' + OWNER + '/releases/download/' + tag + '/' + filename
        if d['url'] != expected_url or filename not in assets or assets[filename]['size'] != d['bytes']:
            raise ValueError('RELEASE_ASSET_MISSING')
        digest = assets[filename].get('digest')
        if not digest:
            digest = 'sha256:' + hashlib.sha256(fetch(expected_url)).hexdigest()
        if digest != 'sha256:' + d['sha256']: raise ValueError('RELEASE_ASSET_DIGEST_MISMATCH')
    return index

def apply(site):
    registry = read_registry(); generate(check=True)
    verify_release(registry['published_toolkit']['tag'])
    for component in registry['components']:
        focused = component.get('focused_release')
        if not focused: continue
        release = json.loads(fetch('https://api.github.com/repos/' + OWNER + '/releases/tags/' + focused['tag']))
        if release['draft'] or release['tag_name'] != focused['tag'] or not any(a['name'] == focused['filename'] for a in release['assets']):
            raise ValueError('PUBLISHED_FOCUSED_DOWNLOAD_REQUIRED')
    for component in registry['components']:
        windows=component.get('windows_release')
        if not windows:continue
        release=json.loads(fetch('https://api.github.com/repos/'+OWNER+'/releases/tags/'+windows['tag']))
        assets={a['name']:a for a in release['assets']}
        if release['draft'] or release['tag_name']!=windows['tag'] or not {windows['filename'],'acceptance.json','release-receipt.json','SHA256SUMS.txt'}<=set(assets):
            raise ValueError('PUBLISHED_WINDOWS_DOWNLOAD_REQUIRED')
        if assets[windows['filename']].get('digest')!='sha256:'+windows['sha256']:
            raise ValueError('WINDOWS_DOWNLOAD_DIGEST_MISMATCH')
        accepted=json.loads(fetch('https://github.com/'+OWNER+'/releases/download/'+windows['tag']+'/acceptance.json'))
        if accepted['status']!='PASS' or accepted['browser'] is not True or accepted['package_sha256']!=windows['sha256']:
            raise ValueError('WINDOWS_ACCEPTANCE_REQUIRED')
    folder = Path(site).resolve(); page = folder / 'dist/index.html'
    if not (folder / '.openai/hosting.json').is_file(): raise ValueError('EXISTING_SITE_REQUIRED')
    text = page.read_text(encoding='utf-8'); start = text.index('<section class="toolkit shell"'); end = text.index('<section class="approach"', start)
    page.write_text(text[:start] + projections(registry)['directory.html'].decode('utf-8') + text[end:], encoding='utf-8', newline='\n')
    (folder / 'dist/tool-catalog.json').write_bytes(projections(registry)['site-data.json'])
    print(json.dumps({'status': 'APPLIED', 'tag': registry['published_toolkit']['tag']}))

def check_site(site):
    folder = Path(site).resolve(); registry = read_registry(); expected = projections(registry)
    text = (folder / 'dist/index.html').read_text(encoding='utf-8')
    start = text.index('<section class="toolkit shell"'); end = text.index('<section class="approach"', start)
    if text[start:end].encode('utf-8') != expected['directory.html'] or (folder / 'dist/tool-catalog.json').read_bytes() != expected['site-data.json']:
        raise ValueError('PORTFOLIO_PROJECTION_STALE')
    print(json.dumps({'status': 'PASS', 'projection': 'portfolio', 'tag': registry['published_toolkit']['tag']}))

def activate(tag):
    index = verify_release(tag); registry = read_registry()
    registry['published_toolkit'] = {k: index[k] for k in ('version', 'tag', 'source_revision')}
    REGISTRY.write_bytes(encoded(registry)); generate()

def scaffold(options):
    registry = read_registry(); name = options.path
    if name not in inventory(): raise ValueError('PUBLISHED_SOURCE_FOLDER_REQUIRED')
    if any(c['path'] == name for c in registry['components']): raise ValueError('ALREADY_REGISTERED')
    system = name.startswith('systems/')
    entry = {'id': name.split('/')[1], 'path': name, 'title': options.title, 'purpose': options.purpose,
             'kind': 'system' if system else 'tool', 'group': options.group,
             'package': 'complete' if system else options.group, 'requirements': options.requirements,
             'examples': [name + '/README.md'], 'validation': name + '/README.md'}
    registry['components'].append(entry); validate(registry); REGISTRY.write_bytes(encoded(registry)); generate()

def release_plan(version, revision):
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version) or not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('EXACT_RELEASE_PLAN_REQUIRED')
    registry = read_registry(); validate(registry); covered = at_revision(revision)
    known = {c['path'] for c in registry['components']}
    if covered - known: raise ValueError('UNREGISTERED_RELEASE_SOURCE')
    plan = {'schema': 1, 'version': version, 'tag': 'toolkit-v' + version, 'source_revision': revision,
            'repository': OWNER, 'groups': [], 'systems': []}
    for group in registry['groups']:
        plan['groups'].append(dict(group, tools=[c['id'] for c in registry['components'] if c['path'] in covered and c['group'] == group['id']]))
    plan['systems'] = [c['id'] for c in registry['components'] if c['path'] in covered and c['kind'] == 'system']
    (ROOT / 'packages/catalog.json').write_bytes(encoded(plan))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('check'); sub.add_parser('generate')
    use = sub.add_parser('apply'); use.add_argument('--site', required=True)
    site_check = sub.add_parser('check-site'); site_check.add_argument('--site', required=True)
    promote = sub.add_parser('activate'); promote.add_argument('--tag', required=True)
    verify = sub.add_parser('verify-release'); verify.add_argument('--tag', required=True)
    add = sub.add_parser('scaffold')
    planned = sub.add_parser('release-plan'); planned.add_argument('--version', required=True); planned.add_argument('--source-revision', required=True)
    for field in ('path', 'group', 'title', 'purpose', 'requirements'): add.add_argument('--' + field, required=True)
    options = parser.parse_args()
    if options.command == 'check': generate(check=True)
    elif options.command == 'generate': generate()
    elif options.command == 'apply': apply(options.site)
    elif options.command == 'check-site': check_site(options.site)
    elif options.command == 'activate': activate(options.tag)
    elif options.command == 'scaffold': scaffold(options)
    elif options.command == 'release-plan': release_plan(options.version, options.source_revision)
    else:
        result = verify_release(options.tag); print(json.dumps({'status': 'VERIFIED', 'tag': result['tag'], 'assets': len(result['downloads'])}))
