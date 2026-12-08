"""Verify Telemetry Degradation and Recovery against the existing source ZIPs."""

from smoke_project_quickstarts import TELEMETRY_DEGRADATION_RECOVERY_GUIDE
from smoke_source_zip_quickstarts import verify_source_zip_workflow


TOOLS = (
    'telemetry-refresh-recovery-preview',
    'telemetry-source-freshness-classifier',
    'telemetry-incident-lifecycle-replay',
    'availability-evidence-exporter',
)
EXPECTED = {
    'status': 'PASS',
    'preview': {
        'timeout_severity': 'warning', 'last_sample_retained': True, 'retry_delay_ms': 10_000,
        'first_failure_severity': 'critical', 'closed_retry_delay_ms': None,
    },
    'lifecycle': {
        'freshness_warning_count': 2, 'fingerprint_acknowledged': True,
        'states': ['active', 'monitoring', 'resolved'], 'early_clear_count': 0,
        'resolved_clear_count': 1, 'unrelated_active_preserved': True, 'invalid_time_exit_code': 2,
    },
    'availability': {
        'stale_measurements_suppressed': True, 'reordered_digest_matches': True,
        'changed_value_changes_digest': True,
    },
}


if __name__ == '__main__':
    verify_source_zip_workflow(
        'Telemetry Degradation and Recovery', TELEMETRY_DEGRADATION_RECOVERY_GUIDE, TOOLS, EXPECTED,
    )
