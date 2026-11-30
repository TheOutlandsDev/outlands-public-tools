"""Five original discovery capture tests adapted for fictional data."""

from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import capture_core as runtime
import compare_fixture as compare
import discovery_fixture as discovery
import discovery_capture as runner
from fake_driver import CANDIDATE, Connection, candidate_connection, row

SELECTED = {"StartDate": compare.START, "EndDate": compare.END}


@contextmanager
def scratch():
    with tempfile.TemporaryDirectory() as directory:
        yield Path(directory)


def capture_found(directory):
    data = row(entered=CANDIDATE)
    connections = [candidate_connection([(CANDIDATE,)]), Connection([data, data]), Connection([data, data])]
    connect = Mock(side_effect=connections)
    manifest = runner.base_manifest(directory, runner.preflight(), {})
    result = runner.capture(connect, 'SYNTHETIC_SETTINGS', directory, manifest)
    return result, connections, connect


class DiscoveryCaptureTests(unittest.TestCase):
    def test_empty_discovery_never_runs_report_comparison_or_expands_scope(self):
        with scratch() as directory:
            connection = candidate_connection([])
            connect = Mock(return_value=connection)
            manifest = runner.base_manifest(directory, runner.preflight(), {})
            with patch.object(runner.core, 'capture') as full_capture:
                result = runner.capture(connect, 'synthetic', directory, manifest)
            full_capture.assert_not_called()
            self.assertEqual(connect.call_count, 1)
            self.assertEqual(result['sampled_timestamp_rows'], 0)
            self.assertEqual(result['status'], 'no_candidate_in_window')
            self.assertTrue((directory / 'candidates.csv').exists())
            self.assertFalse((directory / 'comparison').exists())
            self.assertEqual(json.loads((directory / 'manifest.json').read_bytes())['status'], 'no_candidate_in_window')
            self.assertEqual(connection.cursors[2].calls[0][1:], (datetime(2025, 2, 1), datetime(2025, 3, 1)))

    def test_archive_precedes_selection_and_all_three_connections_use_expected_guards(self):
        original = discovery.select_case
        with scratch() as directory:
            def select_after_archive(rows):
                archived = json.loads((directory / 'manifest.json').read_text())['raw_artifacts']['candidates']
                self.assertEqual(archived['row_count'], 1)
                self.assertEqual(archived['sha256'], runtime._sha256((directory / 'candidates.csv').read_bytes()))
                return original(rows)

            with patch.object(discovery, 'select_case', side_effect=select_after_archive):
                result, connections, connect = capture_found(directory)
            summary = result['comparison_summary']
            self.assertEqual(summary['status'], 'matched')
            self.assertEqual(result['selected_case'], SELECTED)
            self.assertEqual(summary['columns_compared'], 8)
            self.assertEqual(summary['matched_rows'], 2)
            self.assertTrue(summary['ordered_group_keys_match'])
            self.assertEqual(connect.call_count, 3)
            for call, connection in zip(connect.call_args_list, connections):
                self.assertEqual(call.kwargs, {'readonly': True, 'autocommit': True, 'timeout': 10})
                self.assertEqual(connection.timeout, 60)
                self.assertTrue(connection.closed)
                self.assertEqual(connection.cursors[0].calls[0][0], runtime.METADATA_SQL)
                self.assertEqual(connection.cursors[1].calls[0][0], compare.METADATA_SQL)
            self.assertEqual(connections[1].cursors[2].calls[0][-2:], (datetime(2025, 2, 28), datetime(2025, 3, 1)))
            self.assertEqual(connections[2].cursors[2].calls[0][-2:], (datetime(2025, 2, 28), datetime(2025, 3, 1)))
            self.assertTrue((directory / 'comparison/adapter.csv').exists())
            self.assertTrue((directory / 'comparison/baseline.csv').exists())

    def test_identity_metadata_and_candidate_shape_fail_before_full_comparison(self):
        for failure in ('identity', 'metadata', 'columns', 'cap'):
            with scratch() as directory:
                connection = candidate_connection([(CANDIDATE,)] * (101 if failure == 'cap' else 1),
                    identity=('wrong', 'wrong', 'SQL', 'synthetic', 1) if failure == 'identity' else None)
                if failure == 'metadata':
                    connection.cursors[1].rows = []
                if failure == 'columns':
                    connection.cursors[2].description = [('wrong',)]
                with patch.object(runner.core, 'capture') as full_capture:
                    with self.assertRaises(runtime.ValidationError):
                        runner.capture(Mock(return_value=connection), 'synthetic', directory,
                                       runner.base_manifest(directory, runner.preflight(), {}))
                full_capture.assert_not_called()
                self.assertTrue(connection.closed)
                if failure in ('identity', 'metadata'):
                    self.assertEqual(connection.cursors[2].calls, [])

    def test_changed_source_or_search_scope_blocks_connection(self):
        with scratch() as directory:
            for key in ('source_hashes', 'search_window', 'report_id'):
                manifest = runner.base_manifest(directory, runner.preflight(), {})
                manifest[key] = {}
                connect = Mock()
                with self.assertRaises(runtime.ValidationError):
                    runner.capture(connect, 'synthetic', directory, manifest)
                connect.assert_not_called()

    def test_leaf_failure_preserves_candidate_and_completed_adapter_archives(self):
        with scratch() as directory:
            good = row(entered=CANDIDATE)
            bad = Connection([good], meta=[])
            connect = Mock(side_effect=[candidate_connection([(CANDIDATE,)]), Connection([good]), bad])
            with self.assertRaises(runtime.ValidationError):
                runner.capture(connect, 'synthetic', directory, runner.base_manifest(directory, runner.preflight(), {}))
            self.assertTrue((directory / 'candidates.csv').exists())
            self.assertTrue((directory / 'comparison/adapter.csv').exists())
            self.assertFalse((directory / 'comparison/baseline.csv').exists())
            leaf = json.loads((directory / 'comparison/manifest.json').read_text())
            self.assertEqual(leaf['status'], 'failed')
            self.assertEqual(leaf['error']['category'], 'result_shape')
