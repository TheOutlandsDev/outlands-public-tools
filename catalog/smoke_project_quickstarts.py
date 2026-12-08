"""Run the catalog's reviewed project examples against their pinned releases."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
from zipfile import ZipFile

from manage import GENERATED, ROOT, fetch


MODEL_ROUTING_TAG = 'model-routing-wheels-v1.0.0'
WORKFLOWS = {
    MODEL_ROUTING_TAG: {
        'directory': 'model-routing',
        'script': 'workflow_example.py',
        'expected': {
            'status': 'PASS',
            'stages': dict.fromkeys(('capabilities', 'route', 'fallback', 'receipts'), 'PASS'),
            'consistent_models': 2,
            'eligible_proposals': 1,
            'maximum_attempts': 2,
            'recorded_attempts': 2,
            'recorded_terminal_status': 'succeeded',
            'plan_sha256': '163715c5b2ffb54fed520ff02e1f63feea0988beec67f9845b3eb25c0179b3cb',
        },
    },
    'relational-review-wheels-v1.0.0': {
        'directory': 'relational-review',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'shared_inner_rows': 2,
            'duplicate_key_check': 'REVIEW_REQUIRED',
            'duplicate_join_rows': 4,
            'required_truncation': 'summary withheld',
            'allowed_truncation': 'incomplete PASS',
            'sql_executed': False,
        },
    },
    'ingestion-control-wheels-v1.0.0': {
        'directory': 'ingestion-control',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'replay': ['skip declared match', 'manual review missing receipt'],
            'suggested_ordinal': 2,
            'declared_input_rows': 6,
            'declared_accepted_records': 4,
            'checkpoint_gap': 'suggestion withheld',
            'selected_coverage': 'PASS',
            'execution_authorized': False,
            'exactly_once_verified': False,
        },
    },
    'worker-queue-wheels-v1.0.0': {
        'directory': 'worker-queue',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'current_owner': 'worker-beta',
            'shared_item_lease_delivery_pins': 'matched',
            'expiry': 'acknowledgement and commit unqualified',
            'late_old_owner': 'finding retained beside current claim',
            'execution_authorized': False,
            'ownership_enforced': False,
            'results_committed': False,
        },
    },
    'configuration-review-wheels-v1.0.0': {
        'directory': 'configuration-review',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'effective_fields': 3,
            'shared_contract_pins': 'matched',
            'pair_states': ['supported', 'unsupported', 'unlisted'],
            'migration': ['short reviewed', 'no-op passed', 'gap/cycle withheld'],
            'adapter_bytes_verified': False,
            'settings_values_validated': False,
            'migration_executed': False,
            'configuration_changed': False,
        },
    },
    'api-exchange-wheels-v1.0.0': {
        'directory': 'api-exchange',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'shared_pins': 'matched',
            'invalid_request': 'review required',
            'declared_error_response': 'valid',
            'tightened_rule': 'validation changed',
            'changed_payload': 'incomparable',
            'missing_observations': 'review required',
            'network_requests_performed': False,
            'service_behavior_verified': False,
        },
    },
    'document-evidence-wheels-v1.0.0': {
        'directory': 'document-evidence',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'windows': [[0, 5], [3, 8], [6, 11]],
            'precision_at_2': {'numerator': '1', 'denominator': '2'},
            'citation_pin_matches_chunk': True,
            'unrelated_answer': 'structural PASS only',
            'wrong_quote': 'evidence withheld',
            'stale_revision': 'evidence withheld',
            'missing_judgments': 'metrics withheld',
            'dependency_cycle': 'manifest withheld',
            'offset_unit': 'UNICODE_CODE_POINT',
            'factual_truth_verified': False,
        },
    },
    'test-evidence-wheels-v1.0.0': {
        'directory': 'test-evidence',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'manifest': 'PASS',
            'baseline': 'PASS',
            'candidate': 'REVIEW_REQUIRED',
            'regressions': 1,
            'complete_failure_evidence': 'PASS',
            'missing_evidence': 'REVIEW_REQUIRED',
            'changed_contract': 'incomparable_contract',
            'stale_binding': 'assessment withheld',
        },
    },
    'cache-retry-wheels-v1.0.0': {
        'directory': 'cache-retry',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'cache_bindings': 'consistent',
            'freshness': 'invalidated_and_expired',
            'retry_deadline': 15,
            'ledger_claim': 'failed',
            'unknown_outcomes': 'unresolved',
            'execution_performed': False,
        },
    },
    'forms-interaction-wheels-v1.0.0': {
        'directory': 'forms-interaction',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'source_examples': 4,
            'review_examples': 4,
            'version_change': 'REVIEW_REQUIRED',
            'equal_negative': 'PASS',
            'browser_started': False,
        },
    },
    'metrics-traces-wheels-v1.0.0': {
        'directory': 'metrics-traces',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'metric_points': 3,
            'spans': 3,
            'required_links': 1,
            'link_start': 'included',
            'link_end': 'excluded',
            'missing_metric': 'correlation withheld',
            'missing_span': 'REVIEW_REQUIRED',
            'bucket_count_mismatch': 'REVIEW_REQUIRED',
            'stale_pin': 'assessment withheld',
            'causation_inferred': False,
        },
    },
    'reliability-incident-wheels-v1.0.0': {
        'directory': 'reliability-incident',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'health': 'PASS',
            'timeline': 'PASS',
            'alert_groups': 2,
            'recovery': 'PASS',
            'valid_unresolved_timeline': 'PASS',
            'unresolved_recovery': 'REVIEW_REQUIRED',
            'freshness_boundary': 'inclusive',
            'stale_binding': 'assessment withheld',
        },
    },
    'ai-decision-contracts-wheels-v1.0.0': {
        'directory': 'ai-decision-contracts',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'prompt_change': 'REVIEW_REQUIRED',
            'taxonomy_mapping': 'PASS',
            'ambiguous_mapping': 'REVIEW_REQUIRED',
            'score_policy': 'PASS',
            'wrong_saved_decision': 'REVIEW_REQUIRED',
            'baseline_accuracy': '1/3',
            'candidate_accuracy': '2/3',
            'abstentions_per_run': 1,
            'eligible_for_manual_review': True,
            'stricter_threshold': 'REVIEW_REQUIRED',
            'stale_prompt_pin': 'metrics withheld',
            'deploy_authorized': False,
        },
    },
    'probability-integrity-wheels-v1.0.0': {
        'directory': 'probability-integrity',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'fictional_cases': 4,
            'total_squared_error': '3/8',
            'mean_squared_error': '3/32',
            'weighted_absolute_bin_gap': '1/4',
            'map_change': 'REVIEW_REQUIRED',
            'missing_outcome_metrics': None,
        },
    },
    'review-change-wheels-v1.0.0': {
        'directory': 'review-change',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'declared_revisions': 2,
            'covered_roles': 2,
            'recheck_nodes': 3,
            'revoked_role': 'quality',
            'revocation_requires_queue_review': True,
            'invalid_graph_assessment': None,
            'records_changed': False,
        },
    },
    'grouped-reports-wheels-v1.0.0': {
        'directory': 'grouped-reports',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'groups': 2,
            'north_jobs': 2,
            'north_known_hours': 1,
            'north_hours_sum': '2.50',
            'duplicate_contributor': 'REVIEW_REQUIRED',
            'scenario': 'REVIEW_REQUIRED',
            'scenario_issue': 'GROUPED_OUTCOME_CHANGED',
        },
    },
    'stock-fulfillment-wheels-v1.0.0': {
        'directory': 'stock-fulfillment',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'positive_examples': 4,
            'review_examples': 4,
            'closing_quantity': 10,
            'inventory_position': 8,
            'proposed_quantity': 12,
            'declared_received_quantity': 4,
            'operational_changes': False,
        },
    },
    'material-traceability-wheels-v1.0.0': {
        'directory': 'material-traceability',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'positive_examples': 4,
            'review_examples': 4,
            'leaf_quantities': {'blower-motor': 2, 'panel-filter': 4},
            'accepted_quantity': 2,
            'operational_changes': False,
        },
    },
    'maintenance-service-wheels-v1.0.0': {
        'directory': 'maintenance-service',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'positive_examples': 4,
            'review_examples': 4,
            'declared_meter_total': 'MATCH',
            'order_pin': 'MATCH',
            'operational_changes': False,
        },
    },
    'annotation-geometry-wheels-v1.0.0': {
        'directory': 'annotation-geometry',
        'script': 'exercise.py',
        'expected': {
            'status': 'PASS',
            'positive_examples': 4,
            'review_examples': 4,
            'shared_pins': 'PASS',
            'artifact_bytes_verified': False,
            'dataset_export_performed': False,
        },
    },
}


WIP_PLANNING_GUIDE = 'integrations/wip-planning/PROJECT-QUICKSTART.md'
ORDER_REVISION_REVIEW_GUIDE = 'integrations/order-revision-review/PROJECT-QUICKSTART.md'
PLANNING_WORKBOOK_INTAKE_GUIDE = 'integrations/planning-workbook-intake/PROJECT-QUICKSTART.md'
LOT_START_CANDIDATE_REVIEW_GUIDE = 'integrations/lot-start-candidate-review/PROJECT-QUICKSTART.md'
SHIPMENT_HANDOFF_REPLAY_GUIDE = 'integrations/shipment-handoff-replay/PROJECT-QUICKSTART.md'
ROUTE_COVERAGE_RECONCILIATION_GUIDE = 'integrations/route-coverage-reconciliation/PROJECT-QUICKSTART.md'
TELEMETRY_DEGRADATION_RECOVERY_GUIDE = 'integrations/telemetry-degradation-recovery/PROJECT-QUICKSTART.md'
HARDWARE_INCIDENT_TRIAGE_GUIDE = 'integrations/hardware-incident-triage/PROJECT-QUICKSTART.md'
PINNED_SOURCE_WORKFLOWS = (
    WIP_PLANNING_GUIDE, ORDER_REVISION_REVIEW_GUIDE,
    PLANNING_WORKBOOK_INTAKE_GUIDE, LOT_START_CANDIDATE_REVIEW_GUIDE,
    SHIPMENT_HANDOFF_REPLAY_GUIDE, ROUTE_COVERAGE_RECONCILIATION_GUIDE,
    TELEMETRY_DEGRADATION_RECOVERY_GUIDE, HARDWARE_INCIDENT_TRIAGE_GUIDE,
)


def run(argv, folder, scripts=None, expected_code=0):
    command, *args = argv
    if scripts:
        suffix = '.exe' if os.name == 'nt' else ''
        command = scripts / (command + suffix)
    elif command == 'python':
        command = sys.executable
    result = subprocess.run(
        [command, *args], cwd=folder, capture_output=True, encoding='utf-8',
        timeout=90, env={**os.environ, 'PYTHONUTF8': '1', 'PIP_NO_INDEX': '1',
                         'PIP_DISABLE_PIP_VERSION_CHECK': '1', 'PIP_CONFIG_FILE': os.devnull},
    )
    if result.returncode != expected_code:
        raise ValueError(f'{argv[0]} exited {result.returncode}: {result.stderr or result.stdout}')
    return result.stdout


def install_wheels(argv, folder, scripts):
    # A fresh download must still pass the exact hash check before pip installs it.
    download = [*argv, '--no-cache-dir']
    for attempt in range(3):
        try:
            return run(argv if attempt == 0 else download, folder, scripts)
        except ValueError as error:
            if attempt == 2 or 'THESE PACKAGES DO NOT MATCH THE HASHES' not in str(error):
                raise
            print('Wheel download failed hash verification. Retrying without the pip cache.',
                  flush=True)


def verify_example(tool_id, quickstart, folder, *, pwsh=None):
    asset, setup, example = (quickstart[key] for key in ('asset', 'setup', 'example'))
    scripts = None
    if asset['kind'] == 'wheel':
        run(['python', '-m', 'venv', '.venv'], folder)
        scripts = folder / '.venv' / ('Scripts' if os.name == 'nt' else 'bin')
        (folder / setup['requirements_file']).write_text(setup['requirement'] + '\n', encoding='utf-8')
        install_wheels(setup['argv'], folder, scripts)
    else:
        raw = fetch(asset['url'])
        if hashlib.sha256(raw).hexdigest() != asset['sha256']:
            raise ValueError(f'Unexpected release digest for {tool_id}')
        with ZipFile(io.BytesIO(raw)) as archive:
            archive.extractall(folder)
        folder = folder / setup['working_directory']

    def run_example(argv, expected_code=0):
        if argv[0] == 'pwsh' and pwsh is not None:
            argv = [str(pwsh), *argv[1:]]
        return run(argv, folder, scripts, expected_code)

    if prepare := example.get('prepare_argv'):
        run_example(prepare)
    expected = example['expected']
    stdout = run_example(example['argv'], expected['exit_code'])
    if 'stdout_json' in expected:
        data = json.loads(stdout)
        if any(data.get(key) != value for key, value in expected['stdout_json'].items()):
            raise ValueError(f'Unexpected JSON from {tool_id}: {stdout}')
    elif expected['stdout_contains'] not in stdout:
        raise ValueError(f'Expected preview message from {tool_id}')

    if asset['tag'] in WORKFLOWS:
        api = quickstart['interface']['python_api']
        module, function = api.split('(', 1)[0].rsplit('.', 1)
        package = module.rsplit('.', 1)[0]
        check = ('from importlib.resources import files; from pathlib import Path; import json; '
                 f'from {module} import {function}; '
                 f"raw = files('{package}').joinpath('examples', 'input.json').read_bytes(); "
                 f"Path('input.json').write_bytes(raw); print(json.dumps({function}(raw)))")
        api_output = run(['python', '-c', check], folder, scripts)
        cli_output = run(['python', '-m', module, '--input', 'input.json'], folder, scripts,
                         expected_code=expected['exit_code'])
        if json.loads(api_output) != data or json.loads(cli_output) != data:
            raise ValueError(f'The installed demo, API and CLI reports differ for {tool_id}')
    elif tool_id == 'safe-file-mover':
        demo = folder / 'mover-demo'
        if ((demo / 'fictional.txt').read_bytes() != b'Fictional sample'
            or list((demo / 'destination').iterdir()) or (demo / 'state').exists()):
            raise ValueError('Safe File Mover preview changed the fictional fixture')
    elif tool_id == 'sql-discovery-capture-replay':
        command = example['argv'][:3]
        failed = run([*command, 'leaf-failed', '--output-dir', 'failed-evidence'], folder,
                     expected_code=1)
        reused = run(example['argv'], folder, expected_code=2)
        if (json.loads(failed)['status'] != 'failed'
            or json.loads(reused)['status'] != 'output_unavailable'
            or not (folder / 'matched-evidence' / 'manifest.json').is_file()):
            raise ValueError('SQL Discovery replay did not preserve its reported exit behavior')


def verify_workflow(workflow, quickstarts, folder):
    source = ROOT / 'integrations' / workflow['directory']
    requirements = 'requirements-project.txt'
    script = workflow['script']
    pins = (source / requirements).read_text(encoding='utf-8').splitlines()
    reviewed_pins = {entry['setup']['requirement'] for entry in quickstarts.values()}
    if len(pins) != 4 or set(pins) != reviewed_pins:
        raise ValueError(f"{workflow['directory']} project pins differ from the four catalog quickstarts")
    for filename in (requirements, script):
        shutil.copyfile(source / filename, folder / filename)
    run(['python', '-m', 'venv', '.venv'], folder)
    scripts = folder / '.venv' / ('Scripts' if os.name == 'nt' else 'bin')
    install_wheels(['python', '-m', 'pip', 'install', '--require-hashes', '--only-binary=:all:',
                    '-r', requirements], folder, scripts)
    result = json.loads(run(['python', '-B', script], folder, scripts))
    if any(result.get(key) != value for key, value in workflow['expected'].items()):
        raise ValueError(f"Unexpected {workflow['directory']} workflow report: {result}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--model-routing-only', action='store_true')
    scope.add_argument('--workflows-only', action='store_true')
    opts = parser.parse_args()
    catalog = json.loads((GENERATED / 'site-data.json').read_bytes())
    install_plan = json.loads((ROOT / 'integrations/install-plan.json').read_bytes())
    quickstarts = {tool['id']: tool['project_quickstart'] for tool in catalog['tools']
                   if 'project_quickstart' in tool}
    plan_quickstarts = {tool['id']: tool['project_quickstart'] for tool in install_plan['tools']
                        if 'project_quickstart' in tool}
    if not quickstarts or quickstarts != plan_quickstarts:
        raise ValueError('Install plan and catalog quickstarts differ')
    tags = (MODEL_ROUTING_TAG,) if opts.model_routing_only else WORKFLOWS
    # Release Change Review covers the pinned PowerShell example.
    # The source ZIP matrix covers these cards with their runtime locks.
    selected = {
        tool_id: entry for tool_id, entry in quickstarts.items()
        if entry['example']['argv'][0] == 'python'
        and entry.get('workflow_guide') not in PINNED_SOURCE_WORKFLOWS
    }
    if opts.workflows_only or opts.model_routing_only:
        selected = {tool_id: entry for tool_id, entry in selected.items() if entry['asset']['tag'] in tags}
    # The mover refuses Windows short-name aliases and redirected path components.
    work_root = Path(gettempdir()).resolve(strict=True)
    for tool_id, quickstart in selected.items():
        with TemporaryDirectory(prefix='outlands-quickstart-', dir=work_root) as directory:
            verify_example(tool_id, quickstart, Path(directory))
        print(f'PASS {tool_id}', flush=True)
    for tag in tags:
        members = {tool_id: entry for tool_id, entry in selected.items() if entry['asset']['tag'] == tag}
        with TemporaryDirectory(prefix='outlands-workflow-', dir=work_root) as directory:
            verify_workflow(WORKFLOWS[tag], members, Path(directory))
        print(f"PASS {WORKFLOWS[tag]['directory']} project workflow", flush=True)


if __name__ == '__main__':
    main()
