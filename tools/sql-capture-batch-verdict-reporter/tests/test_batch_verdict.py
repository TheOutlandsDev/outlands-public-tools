"""Original verdict and disclosure tests adapted to fictional saved manifests."""

from datetime import date
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, call

import sql_capture_batch_verdict as batch


START = date(2025, 2, 1)
END = date(2025, 2, 2)


def captured(index=0, **overrides):
    manifest = {
        "status": "captured_not_validated",
        "row_count": 7 if index == 0 else 3,
        "instance_count": 2 if index == 0 else 1,
        "instance_row_counts": [3, 4] if index == 0 else [3],
        "product_options_count": 5,
        "fixture_count_match": True,
        "fixture_instance_distribution_match": True,
        "fixture_projection_match": True if index == 0 else None,
        "elapsed_seconds": 1.25,
    }
    manifest.update(overrides)
    return manifest, START, END


class BatchVerdictTests(unittest.TestCase):
    def invoke(self, *results):
        reader = Mock(side_effect=results)
        verdict = batch.evaluate_batch(reader)
        return verdict, reader

    def test_failed_first_capture_prevents_second_query_and_hides_error(self):
        result = captured(0, status="failed", error={"guidance": "PASSWORD-SENTINEL CONNECTION-SENTINEL"})
        verdict, reader = self.invoke(result)
        self.assertEqual(verdict["status"], "failed")
        reader.assert_called_once_with(0)
        self.assertEqual(len(verdict["cases"]), 1)
        self.assertNotIn("PASSWORD-SENTINEL", json.dumps(verdict))
        self.assertNotIn("CONNECTION-SENTINEL", str(verdict))

    def test_any_first_fixture_mismatch_stops_second_case(self):
        for field in ("fixture_count_match", "fixture_instance_distribution_match", "fixture_projection_match"):
            with self.subTest(field=field):
                verdict, reader = self.invoke(captured(0, **{field: False}))
                self.assertEqual(verdict["status"], "failed")
                reader.assert_called_once_with(0)
                self.assertEqual(len(verdict["cases"]), 1)

    def test_boundary_distribution_failure_marks_batch_failed(self):
        verdict, reader = self.invoke(captured(0), captured(1, fixture_instance_distribution_match=False))
        self.assertEqual(verdict["status"], "failed")
        self.assertEqual(reader.call_args_list, [call(0), call(1)])
        self.assertEqual(len(verdict["cases"]), 2)

    def test_missing_first_fixture_result_does_not_pass(self):
        verdict, reader = self.invoke(captured(0, fixture_projection_match=None))
        self.assertEqual(verdict["status"], "failed")
        reader.assert_called_once_with(0)
        self.assertEqual(len(verdict["cases"]), 1)

    def test_summary_only_accepts_safe_aggregate_types(self):
        manifest, start, end = captured(
            0, row_count="PASSWORD-SENTINEL", instance_row_counts=["PASSWORD-SENTINEL"],
            raw_rows=["PASSWORD-SENTINEL"], username="DEMO-USER", password="PASSWORD-SENTINEL",
            actual_connection="CONNECTION-SENTINEL", error={"guidance": "PASSWORD-SENTINEL"},
        )
        summary = batch._summary(Path("fictional"), manifest, start, end)
        self.assertIsNone(summary["row_count"])
        self.assertIsNone(summary["instance_row_counts"])
        self.assertNotIn("PASSWORD-SENTINEL", str(summary))
        self.assertNotIn("DEMO-USER", str(summary))
        self.assertNotIn("CONNECTION-SENTINEL", str(summary))
