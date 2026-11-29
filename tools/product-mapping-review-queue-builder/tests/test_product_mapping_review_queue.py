from __future__ import annotations

import csv
import json
import unittest
import tempfile
from pathlib import Path


import product_mapping_review_queue as builder


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class BuildV09ProbeTargetsTests(unittest.TestCase):
    def test_builds_one_target_per_unresolved_or_no_progression_bridge(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        package_root = Path(temporary.name) / "saved"
        output_root = Path(temporary.name) / "output"

        _write_csv(
            package_root / builder.SUMMARY_INPUT,
            [
                "bridge_key",
                "bridge_family",
                "fe_product_name",
                "be_product_name",
                "candidate_material_rows",
                "progression_found_rows",
                "not_found_rows",
                "validation_status",
            ],
            [
                {
                    "bridge_key": "ALPHA|DEMO-UP-01|DEMO-DOWN-01",
                    "bridge_family": "ALPHA",
                    "fe_product_name": "DEMO-UP-01",
                    "be_product_name": "DEMO-DOWN-01",
                    "candidate_material_rows": "25",
                    "progression_found_rows": "8",
                    "not_found_rows": "17",
                    "validation_status": "live_progression_found",
                },
                {
                    "bridge_key": "BETA|DEMO-UP-02|DEMO-DOWN-02",
                    "bridge_family": "BETA",
                    "fe_product_name": "DEMO-UP-02",
                    "be_product_name": "DEMO-DOWN-02",
                    "candidate_material_rows": "25",
                    "progression_found_rows": "0",
                    "not_found_rows": "25",
                    "validation_status": "no_same_material_backend_product_in_lookback",
                },
            ],
        )
        _write_csv(
            package_root / builder.UNRESOLVED_INPUT,
            [
                "bridge_key",
                "bridge_family",
                "fe_product_name",
                "be_product_name",
                "candidate_materials",
                "backend_product_history_rows",
                "review_status",
            ],
            [
                {
                    "bridge_key": "GAMMA|DEMO-UP-03|DEMO-DOWN-03",
                    "bridge_family": "GAMMA",
                    "fe_product_name": "DEMO-UP-03",
                    "be_product_name": "DEMO-DOWN-03",
                    "candidate_materials": "0",
                    "backend_product_history_rows": "0",
                    "review_status": "unresolved_backend_product_name",
                },
                {
                    "bridge_key": "BETA|DEMO-UP-02|DEMO-DOWN-02",
                    "bridge_family": "BETA",
                    "fe_product_name": "DEMO-UP-02",
                    "be_product_name": "DEMO-DOWN-02",
                    "candidate_materials": "25",
                    "backend_product_history_rows": "0",
                    "review_status": "no_same_material_backend_product_in_lookback",
                },
            ],
        )

        result = builder.build_review_queue(
            input_dir=package_root,
            output_dir=output_root,
            generated_at_utc="2025-01-02T17:00:00Z",
        )

        rows = _read_csv(output_root / builder.TARGET_OUTPUT)
        manifest = json.loads(
            (output_root / builder.TARGET_MANIFEST_OUTPUT).read_text(encoding="utf-8")
        )

        self.assertEqual(result["row_counts"]["targets"], 2)
        self.assertEqual(manifest["source_version"], "saved_product_mapping_reviews.v1")
        self.assertTrue(manifest["no_sql_executed"])
        self.assertEqual([row["target_rank"] for row in rows], ["1", "2"])

        target_types = {row["bridge_key"]: row["target_type"] for row in rows}
        self.assertEqual(target_types["GAMMA|DEMO-UP-03|DEMO-DOWN-03"], "unresolved_backend_product_name")
        self.assertEqual(target_types["BETA|DEMO-UP-02|DEMO-DOWN-02"], "no_progression_in_lookback")
        self.assertFalse(any(row["bridge_key"] == "ALPHA|DEMO-UP-01|DEMO-DOWN-01" for row in rows))


if __name__ == "__main__":
    unittest.main()
