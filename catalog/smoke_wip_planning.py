"""Verify the WIP Planning cards and exercise against the published source ZIPs."""

from smoke_project_quickstarts import WIP_PLANNING_GUIDE
from smoke_source_zip_quickstarts import verify_source_zip_workflow


TOOLS = ('wip-supply-normalizer', 'wip-kanban-assignment-checker',
         'multi-product-planning-coverage-checker', 'order-demand-wip-allocation-reporter')
EXPECTED = {
    'status': 'PASS',
    'wip': {'assignments': [['DEMO-01', 1, 12], ['DEMO-03', 1, 7]], 'normalized_total': 19},
    'coverage': {'open_demand': 18, 'missing_rules': ['DEMO-05'], 'unmapped': ['DEMO-UNKNOWN'],
                 'rejected_wip': 1, 'plans_generated': 0},
    'allocation': {'covered_by_due_date': [10, 2], 'uncovered': 6, 'filtered_coverage': 2,
                   'mismatch_exit_code': 2, 'database_writes': False},
}


if __name__ == '__main__':
    verify_source_zip_workflow('WIP Planning', WIP_PLANNING_GUIDE, TOOLS, EXPECTED)
