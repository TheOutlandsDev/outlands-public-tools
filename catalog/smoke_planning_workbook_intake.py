"""Verify Planning Workbook Intake against the four existing source ZIPs."""

from smoke_project_quickstarts import PLANNING_WORKBOOK_INTAKE_GUIDE
from smoke_source_zip_quickstarts import verify_source_zip_workflow


TOOLS = (
    'workbook-snapshot-manifest-validator',
    'order-and-part-mapping-workbook-extractor',
    'repeated-block-wip-workbook-extractor',
    'manifest-backed-planning-snapshot-loader',
)
EXPECTED = {
    'status': 'PASS',
    'tabular_manifest': {'verified_rows': {'inventory': 3, 'scrap': 5}, 'wrong_count_exit_code': 2},
    'planning_snapshot': {
        'counts': {'customer_order_count': 118, 'panel_order_count': 2,
                   'mapping_count': 9, 'wip_record_count': 130},
        'typed_records_and_hashes_match': True,
        'original_inputs_preserved': True,
        'wrong_count_exit_code': 2,
        'changed_workbook_loader_exit_code': 2,
        'changed_workbook_extractor_exit_code': 2,
    },
}


if __name__ == '__main__':
    verify_source_zip_workflow(
        'Planning Workbook Intake', PLANNING_WORKBOOK_INTAKE_GUIDE, TOOLS, EXPECTED,
        exercise_tool='manifest-backed-planning-snapshot-loader',
    )
