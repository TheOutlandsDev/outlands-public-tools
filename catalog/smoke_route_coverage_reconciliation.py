"""Verify Route Coverage and Reconciliation against the existing source ZIPs."""

from smoke_project_quickstarts import ROUTE_COVERAGE_RECONCILIATION_GUIDE
from smoke_source_zip_quickstarts import verify_source_zip_workflow


TOOLS = (
    'route-reference-validator',
    'route-occurrence-reconciler',
    'route-selection-detail-reporter',
    'route-kanban-coverage-validator',
)
EXPECTED = {
    'status': 'PASS',
    'reconciliation': {
        'reference_rows': 239, 'route_versions': 5, 'complete_matches': 239,
        'partial_matches': 238, 'partial_missing': 1, 'missing_position': 26,
        'changed_csv_exit_code': 2,
    },
    'route_detail': {
        'selected_steps': 42, 'repeated_positions': [15, 26, 28], 'distinct_repeat_correlations': 3,
    },
    'kanban': {
        'grading_kanban_by_step_count': {'38': 2, '40': 4},
        'both_preserve_repeated_station': True, 'missing_mapping_exit_code': 2,
    },
}


if __name__ == '__main__':
    verify_source_zip_workflow(
        'Route Coverage and Reconciliation', ROUTE_COVERAGE_RECONCILIATION_GUIDE, TOOLS, EXPECTED,
    )
