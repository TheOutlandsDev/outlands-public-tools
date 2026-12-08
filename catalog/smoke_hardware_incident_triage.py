"""Verify Offline Hardware Incident Triage against the existing source ZIPs."""

from smoke_project_quickstarts import HARDWARE_INCIDENT_TRIAGE_GUIDE
from smoke_source_zip_quickstarts import verify_source_zip_workflow


TOOLS = (
    'windows-event-cursor-replay',
    'windows-hardware-event-payload-parser',
    'hardware-event-diagnostic-assessor',
    'thermal-incident-classifier',
)
EXPECTED = {
    'status': 'PASS',
    'events': {
        'new_event_count': 3, 'replay_new_event_count': 0, 'same_id_other_channel_preserved': True,
        'normalized_categories': ['NVIDIA driver', 'Storage', 'Application crash'],
        'driver_message_normalized': True,
        'diagnostic': {
            'states': ['active', 'monitoring', 'resolved'],
            'severity': ['critical', 'warning', 'normal'],
            'resolved_after_two_clean_samples': True, 'automatic_action_taken': False,
        },
    },
    'thermal': {
        'cpu_at_warning': 'warning', 'storage_at_critical': 'critical', 'gpu_at_critical': 'critical',
        'static_limit_skipped': True, 'lower_readings_verified': True, 'invalid_thresholds_exit_code': 2,
    },
}


if __name__ == '__main__':
    verify_source_zip_workflow(
        'Offline Hardware Incident Triage', HARDWARE_INCIDENT_TRIAGE_GUIDE, TOOLS, EXPECTED,
    )
