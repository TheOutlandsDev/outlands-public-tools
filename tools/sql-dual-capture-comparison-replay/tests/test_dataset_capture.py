"""Four original paired capture tests adapted to a fictional report and driver."""

from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import capture_core as core
import capture_fixture as helper
from capture_fixture import Connection, metadata, row


@contextmanager
def scratch():
    with tempfile.TemporaryDirectory() as directory:
        yield Path(directory)


class DatasetCaptureTests(unittest.TestCase):
    def test_two_fresh_readonly_connections_archive_before_exact_multiset_comparison(self):
        first = row()
        second = row(email="", schedule=2, activity="Another activity")
        events = []
        connections = [Connection("adapter", events, rows=[first, second, first]),
                       Connection("baseline", events, rows=[second, first, first])]
        connect = Mock(side_effect=connections)
        with scratch() as directory:
            manifest = core.base_manifest(helper, directory, core.prepare(helper, start=helper.START, end=helper.END),
                                          {"encrypt": "mandatory"}, start=helper.START, end=helper.END)
            original_compare = helper.compare_rows

            def inspect_archives(expected, actual):
                self.assertEqual(len(expected), 3)
                self.assertEqual(len(actual), 3)
                saved = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(set(saved["raw_artifacts"]), {"adapter", "baseline"})
                for kind in ("adapter", "baseline"):
                    artifact = saved["raw_artifacts"][kind]
                    path = directory / f"{kind}.csv"
                    self.assertTrue(path.is_file())
                    self.assertEqual(artifact["sha256"], core._sha256(path.read_bytes()))
                    self.assertEqual(artifact["columns"], list(helper.COLUMNS))
                    self.assertEqual(artifact["null_cells_index_base"], 0)
                    self.assertEqual([field["name"] for field in saved["result_metadata"][kind]], list(helper.COLUMNS))
                    self.assertEqual(saved["result_metadata"][kind][8]["system_type_name"], "int")
                self.assertNotIn("synthetic@example.invalid", json.dumps(saved))
                events.append("compare")
                return original_compare(expected, actual)

            with patch.object(helper, "compare_rows", side_effect=inspect_archives):
                result = core.capture(helper, connect, "SECRET-CONNECTION", directory, manifest,
                                      start=helper.START, end=helper.END)

            self.assertEqual(connect.call_count, 2)
            self.assertEqual(len({id(connection) for connection in connections}), 2)
            for connection in connections:
                self.assertTrue(connection.closed)
                self.assertEqual(connection.timeout, core.QUERY_TIMEOUT_SECONDS)
                self.assertEqual(connection.cursors[0].calls, [(core.METADATA_SQL,)])
                self.assertEqual(connection.cursors[1].calls[0][0], helper.METADATA_SQL)
                self.assertEqual(connection.cursors[1].fetch_sizes, [len(helper.COLUMNS) + 1])
            self.assertEqual(connect.call_args_list[0].kwargs,
                             {"readonly": True, "autocommit": True, "timeout": core.CONNECTION_TIMEOUT_SECONDS})
            self.assertEqual(events, ["adapter.identity", "adapter.metadata", "adapter.detail", "adapter.close",
                                      "baseline.identity", "baseline.metadata", "baseline.detail", "baseline.close", "compare"])
            adapter_sql, adapter_params, _ = helper.prepare_adapter()
            _, statement, definitions, execute_sql, baseline_params = helper.prepare_baseline()
            self.assertEqual(connections[0].cursors[2].calls, [(adapter_sql, *adapter_params)])
            self.assertEqual(connections[1].cursors[2].calls, [(execute_sql, *baseline_params)])
            self.assertNotEqual(adapter_sql, execute_sql)
            self.assertEqual(connections[0].cursors[1].calls[0][1:], (statement, definitions))
            self.assertEqual(connections[1].cursors[1].calls[0][1:], (statement, definitions))
            comparison = result["comparison"]
            self.assertEqual(comparison["columns_compared"], 9)
            self.assertEqual(comparison["matched_rows"], 3)
            self.assertTrue(comparison["all_values_match"])
            self.assertIsNone(comparison["ordered_group_keys_match"])
            self.assertFalse(comparison["order_check_applicable"])
            self.assertTrue(comparison["sql_metadata_match"])
            self.assertEqual(result["parity_status"], "not_established")
            self.assertNotIn("SECRET-CONNECTION", json.dumps(result))

    def test_null_email_differs_from_empty_and_null_coordinates_are_reversible(self):
        events = []
        connect = Mock(side_effect=[Connection("adapter", events, rows=[row(email=None)]),
                                    Connection("baseline", events, rows=[row(email="")])])
        with scratch() as directory:
            manifest = core.base_manifest(helper, directory, core.prepare(helper, start=helper.START, end=helper.END),
                                          {}, start=helper.START, end=helper.END)
            result = core.capture(helper, connect, "PRIVATE", directory, manifest,
                                  start=helper.START, end=helper.END)
            self.assertEqual(result["raw_artifacts"]["adapter"]["null_cells"], [[0, 2], [0, 7]])
            self.assertEqual(result["raw_artifacts"]["baseline"]["null_cells"], [[0, 7]])
            self.assertFalse(result["comparison"]["all_values_match"])
            self.assertEqual(core.summary(helper, directory, result, start=helper.START, end=helper.END)["status"], "mismatch")

    def test_changed_manifest_hash_blocks_connection_and_archive(self):
        with scratch() as directory:
            hashes = core.prepare(helper, start=helper.START, end=helper.END)
            manifest = core.base_manifest(helper, directory, {**hashes, "source_sql_sha256": "WRONG"}, {},
                                          start=helper.START, end=helper.END)
            connect = Mock()
            with self.assertRaises(core.ValidationError) as caught:
                core.capture(helper, connect, "PRIVATE", directory, manifest, start=helper.START, end=helper.END)
            self.assertEqual(caught.exception.category, "source_changed")
            connect.assert_not_called()
            self.assertFalse((directory / "adapter.csv").exists())

    def test_wrong_identity_or_integer_metadata_stops_before_detail_sql(self):
        bad_metadata = metadata()
        bad_metadata[8] = (9, "ScheduleType", "nvarchar(255)", 510, 0, 0, True, "Synthetic_CI_AS", None, None)
        cases = [
            (Connection("adapter", [], rows=[row()], identity=("OTHER", core.EXPECTED_DATABASE, "SQL", "ip", 3433)),
             "connection_identity", ["adapter.identity", "adapter.close"]),
            (Connection("adapter", [], rows=[row()], metadata_rows=bad_metadata),
             "result_shape", ["adapter.identity", "adapter.metadata", "adapter.close"]),
        ]
        for connection, category, expected_events in cases:
            with self.subTest(category=category), scratch() as directory:
                manifest = core.base_manifest(helper, directory, core.prepare(helper, start=helper.START, end=helper.END),
                                              {}, start=helper.START, end=helper.END)
                with self.assertRaises(core.ValidationError) as caught:
                    core.capture(helper, lambda *args, **kwargs: connection, "PRIVATE", directory, manifest,
                                 start=helper.START, end=helper.END)
                self.assertEqual(caught.exception.category, category)
                self.assertEqual(connection.events, expected_events)
                self.assertTrue(connection.closed)
                self.assertFalse((directory / "adapter.csv").exists())
