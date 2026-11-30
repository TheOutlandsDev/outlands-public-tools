"""Review one fictional routing plan using the four installed Model Routing wheels."""

from importlib.resources import files
import json

from outlands_fallback_chain_checker import fallbacks
from outlands_inference_receipt_reconciler import receipts
from outlands_model_capability_checker import models
from outlands_request_routing_checker import routes


def check_workflow():
    stages = {'capabilities': models, 'route': routes, 'fallback': fallbacks, 'receipts': receipts}
    samples = {stage: files(module.__package__).joinpath('examples', 'input.json').read_bytes()
               for stage, module in stages.items()}
    reports = {stage: module.check(samples[stage]) for stage, module in stages.items()}
    status = {stage: report['status'] for stage, report in reports.items()}
    if any(value != 'PASS' for value in status.values()):
        raise ValueError(f'Fictional inputs require review: {status}')

    capabilities, routing, fallback, receipt = (json.loads(raw) for raw in samples.values())
    proposal, = routing['proposals']
    first_step = next(step for step in fallback['chain']['steps']
                      if step['id'] == fallback['chain']['start'])
    same_request = routing['requests'] == [fallback['request']] == [receipt['request']]
    same_models = capabilities['models'] == routing['models'] == fallback['models'] == receipt['models']
    same_policy = routing['policy'] == fallback['policy'] == receipt['policy']
    same_primary = all(proposal[key] == first_step[key] for key in ('model', 'model_revision', 'model_sha256'))
    common_plan = reports['fallback']['plan_sha256']
    if not (same_request and same_models and same_policy and same_primary
            and fallback['chain'] == receipt['chain']
            and common_plan and common_plan == reports['receipts']['plan_sha256']):
        raise ValueError('The fictional inputs or the fallback plan digests disagree between stages')

    return {
        'status': 'PASS',
        'stages': status,
        'consistent_models': reports['capabilities']['assessment']['consistent_models'],
        'eligible_proposals': reports['route']['assessment']['eligible_proposals'],
        'maximum_attempts': reports['fallback']['assessment']['maximum_attempts'],
        'recorded_attempts': reports['receipts']['assessment']['attempts'],
        'recorded_terminal_status': reports['receipts']['assessment']['observed_terminal_status'],
        'plan_sha256': common_plan,
    }


if __name__ == '__main__':
    print(json.dumps(check_workflow(), indent=2))
