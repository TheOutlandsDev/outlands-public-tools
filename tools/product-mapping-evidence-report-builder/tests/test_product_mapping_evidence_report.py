from __future__ import annotations

import csv
import json
import unittest
import tempfile
from pathlib import Path


import product_mapping_evidence_report as publisher


SUMMARY_COLUMNS = [
    "result_set",
    "bridge_key",
    "bridge_family",
    "fe_product_name",
    "be_product_name",
    "material_id",
    "material_name",
    "current_product_name",
    "current_step",
    "system_state",
    "universal_state",
    "first_fe_modified_on",
    "first_fe_service_history_id",
    "first_fe_operation_history_seq",
    "first_be_product_name",
    "first_be_step_name",
    "first_be_modified_on",
    "first_be_service_history_id",
    "first_be_operation_history_seq",
    "history_rows",
    "distinct_products_seen",
    "progression_status",
]

UNPROVED_COLUMNS = [
    "result_set",
    "bridge_key",
    "bridge_family",
    "fe_product_name",
    "be_product_name",
    "fe_definition_id",
    "be_definition_id",
    "candidate_materials",
    "backend_product_history_rows",
    "review_status",
]


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class PublishV08BridgeArtifactsTests(unittest.TestCase):
    def test_publishes_summary_events_unresolved_and_manifest_from_saved_v07_outputs(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        output_root = root / "report"
        alpha_run = root / "alpha"
        beta_run = root / "beta"

        _write_csv(
                alpha_run / "05_PRODUCT_PROGRESSION_SUMMARY.csv",
                SUMMARY_COLUMNS,
                [
                    {
                        "result_set": "PRODUCT_PROGRESSION_SUMMARY",
                        "bridge_key": "ALPHA|DEMO-UP-01|DEMO-DOWN-01",
                        "bridge_family": "ALPHA",
                        "fe_product_name": "DEMO-UP-01",
                        "be_product_name": "DEMO-DOWN-01",
                        "material_id": "DEMO-M-001",
                        "material_name": "ALPHA-LOT-01",
                        "current_product_name": "DEMO-DOWN-01",
                        "current_step": "Final Assembly",
                        "first_fe_modified_on": "2025-01-02 08:00:00.100000",
                        "first_be_product_name": "DEMO-DOWN-01",
                        "first_be_step_name": "Final Assembly",
                        "first_be_modified_on": "2025-01-03 10:00:00.200000",
                        "history_rows": "5",
                        "distinct_products_seen": "4",
                        "progression_status": "same_material_fe_to_be_product_progression_found",
                    },
                    {
                        "result_set": "PRODUCT_PROGRESSION_SUMMARY",
                        "bridge_key": "ALPHA|DEMO-UP-01|DEMO-DOWN-01",
                        "bridge_family": "ALPHA",
                        "fe_product_name": "DEMO-UP-01",
                        "be_product_name": "DEMO-DOWN-01",
                        "material_id": "DEMO-M-002",
                        "material_name": "ALPHA-LOT-02",
                        "current_product_name": "DEMO-UP-01",
                        "current_step": "Incoming Check",
                        "progression_status": "same_material_fe_seen_no_backend_product_in_lookback",
                    },
                ],
        )
        _write_csv(
                alpha_run / "07_UNPROVED_OR_UNRESOLVED_PROGRESSIONS.csv",
                UNPROVED_COLUMNS,
                [
                    {
                        "result_set": "UNPROVED_OR_UNRESOLVED_PROGRESSIONS",
                        "bridge_key": "ALPHA|DEMO-UP-01|DEMO-UNKNOWN",
                        "bridge_family": "ALPHA",
                        "fe_product_name": "DEMO-UP-01",
                        "be_product_name": "DEMO-UNKNOWN",
                        "candidate_materials": "0",
                        "backend_product_history_rows": "0",
                        "review_status": "unresolved_backend_product_name",
                    }
                ],
        )

        _write_csv(
                beta_run / "05_PRODUCT_PROGRESSION_SUMMARY.csv",
                SUMMARY_COLUMNS,
                [
                    {
                        "result_set": "PRODUCT_PROGRESSION_SUMMARY",
                        "bridge_key": "BETA|DEMO-UP-02|DEMO-DOWN-02",
                        "bridge_family": "BETA",
                        "fe_product_name": "DEMO-UP-02",
                        "be_product_name": "DEMO-DOWN-02",
                        "material_id": "DEMO-M-003",
                        "material_name": "BETA-LOT-01",
                        "current_product_name": "DEMO-DOWN-02",
                        "current_step": "Pack",
                        "first_fe_modified_on": "2025-01-02 07:00:00.300000",
                        "first_be_product_name": "DEMO-DOWN-02",
                        "first_be_step_name": "Final Assembly",
                        "first_be_modified_on": "2025-01-03 09:00:00.400000",
                        "history_rows": "9",
                        "distinct_products_seen": "4",
                        "progression_status": "same_material_fe_to_be_product_progression_found",
                    }
                ],
        )
        _write_csv(beta_run / "07_UNPROVED_OR_UNRESOLVED_PROGRESSIONS.csv", UNPROVED_COLUMNS, [])

        result = publisher.build_evidence_report(
                output_dir=output_root,
                run_dirs=[alpha_run, beta_run],
                generated_at_utc="2025-01-04T16:45:00Z",
        )

        summary_rows = _read_csv(output_root / publisher.SUMMARY_OUTPUT)
        event_rows = _read_csv(output_root / publisher.EVENTS_OUTPUT)
        unresolved_rows = _read_csv(output_root / publisher.UNRESOLVED_OUTPUT)
        manifest = json.loads(
                (output_root / publisher.VALIDATION_MANIFEST_OUTPUT).read_text(encoding="utf-8")
        )

        self.assertEqual(result["row_counts"]["product_progression_summary"], 2)
        self.assertEqual(result["row_counts"]["product_progression_events"], 2)
        self.assertEqual(result["row_counts"]["unresolved_product_names"], 1)
        self.assertEqual(manifest["source_version"], "saved_product_mapping_evidence.v1")
        self.assertTrue(manifest["no_sql_executed"])
        self.assertEqual(manifest["row_counts"], result["row_counts"])

        alpha_summary = next(row for row in summary_rows if row["bridge_family"] == "ALPHA")
        self.assertEqual(alpha_summary["progression_found_rows"], "1")
        self.assertEqual(alpha_summary["not_found_rows"], "1")
        self.assertEqual(alpha_summary["validation_status"], "live_progression_found")
        self.assertIn("ALPHA-LOT-01", alpha_summary["positive_materials"])

        self.assertEqual({row["material_name"] for row in event_rows}, {"ALPHA-LOT-01", "BETA-LOT-01"})
        self.assertEqual(unresolved_rows[0]["be_product_name"], "DEMO-UNKNOWN")


if __name__ == "__main__":
    unittest.main()
