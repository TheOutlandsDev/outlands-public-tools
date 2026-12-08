"""Verify Shipment Handoff and Replay against the existing source ZIPs."""

from smoke_project_quickstarts import SHIPMENT_HANDOFF_REPLAY_GUIDE
from smoke_source_zip_quickstarts import verify_source_zip_workflow


TOOLS = (
    'shipment-readiness-reporter',
    'shipment-event-handoff-validator',
    'outbound-event-identity-allocation-checker',
    'outbound-event-projection-reporter',
)
EXPECTED = {
    'status': 'PASS',
    'readiness': {
        'ready_before_return': 180, 'ready_after_return': 0,
        'production_remaining_after_return': 300, 'shipment_recorded': False,
    },
    'event_records': {
        'verified_records': 4, 'dock_identity_matches': True, 'changed_quantity_exit_code': 2,
    },
    'outbound': {
        'lot_count': 2, 'initial_new_rows': 1, 'replay_new_rows': 0, 'replayed_events': 1,
        'source_only_fields_omitted': True, 'ambiguous_lots_exit_code': 2,
    },
    'source_inputs_preserved': True,
}


if __name__ == '__main__':
    verify_source_zip_workflow('Shipment Handoff and Replay', SHIPMENT_HANDOFF_REPLAY_GUIDE, TOOLS, EXPECTED)
