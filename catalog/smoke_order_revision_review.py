"""Verify the Order Revision Review cards and exercise against four release ZIPs."""

from smoke_project_quickstarts import ORDER_REVISION_REVIEW_GUIDE
from smoke_source_zip_quickstarts import verify_source_zip_workflow


TOOLS = (
    'order-workbook-preflight-inspector',
    'order-revision-comparator',
    'order-revision-review-ledger-verifier',
    'order-revision-archive-verifier',
)
EXPECTED = {
    'status': 'PASS',
    'workbook': {
        'clean': {'external_link_count': 0, 'formula_error_count': 0},
        'diagnostic': {'external_link_count': 2, 'formula_error_count': 2},
    },
    'comparison': {'added': 2, 'removed': 2, 'changed': 2, 'details_per_category': 1,
                   'row_moves_ignored': True},
    'ledger': {'verified_events': 2, 'displayed_events': 1, 'latest_decision': 'AWAITING_REVIEW',
               'candidate_link_verified': True, 'older_event_tamper_exit_code': 2},
    'archive': {'verified_revisions': 2, 'displayed_revisions': 1,
                'active_verified_outside_limit': True, 'hidden_workbook_tamper_exit_code': 2},
    'original_archive_preserved': True,
}


if __name__ == '__main__':
    verify_source_zip_workflow('Order Revision Review', ORDER_REVISION_REVIEW_GUIDE, TOOLS, EXPECTED)
