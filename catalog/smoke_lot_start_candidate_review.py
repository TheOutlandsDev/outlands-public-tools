"""Verify Lot-Start Candidate Review against the four existing source ZIPs."""

from smoke_project_quickstarts import LOT_START_CANDIDATE_REVIEW_GUIDE
from smoke_source_zip_quickstarts import verify_source_zip_workflow


TOOLS = (
    'last-lot-workbook-extractor',
    'lot-start-identity-reconciler',
    'lot-start-reservation-policy-projector',
    'lot-start-candidate-calculator',
)
EXPECTED = {
    'status': 'PASS',
    'identity_handoff': {
        'mappings': 21, 'reference_only': 20, 'proposed_ids': ['DEMO-01-AABA', 'DEMO-01-AABB'],
        'wrong_next_id_exit_code': 2,
    },
    'policy_handoff': {
        'uncovered_demand': 300, 'start_factor': '1.00', 'recommended_lot_count': 1,
        'planned_capacity_circuits': 300, 'proposed_lot_ids': ['DEMO-01-AAAB'],
        'authority': 'DEVELOPMENT_CANDIDATE_NOT_RESERVED',
        'missing_history_exit_code': 2, 'comparison_factor_exit_code': 2,
    },
    'source_inputs_preserved': True,
}


if __name__ == '__main__':
    verify_source_zip_workflow(
        'Lot-Start Candidate Review', LOT_START_CANDIDATE_REVIEW_GUIDE, TOOLS, EXPECTED,
        exercise_tool='last-lot-workbook-extractor',
    )
