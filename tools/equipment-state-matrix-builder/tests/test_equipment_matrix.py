from __future__ import annotations

import csv
import json
from pathlib import Path
import tempfile
import unittest

from equipment_state_matrix_builder import assemble_artifacts


LOADER_COLUMNS = [
    "refresh_timestamp_utc",
    "tool_family",
    "tool_id",
    "chamber_number",
    "chamber_id",
    "chamber_label",
    "lot",
    "material_name",
    "modality",
    "step_name",
    "recipe",
    "required_temp_c",
    "current_temp_c",
    "state",
    "process_start_utc",
    "process_time_hr",
    "buffer_hr",
    "planned_time_hr",
    "projected_complete_utc",
    "source_report",
    "validation_status",
]


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=LOADER_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def shell_row(tool_family: str, tool_id: str, chamber_number: str, chamber_id: str, state: str) -> dict[str, str]:
    return {
        "refresh_timestamp_utc": "2020-04-02 14:36:06.921168",
        "tool_family": tool_family,
        "tool_id": tool_id,
        "chamber_number": chamber_number,
        "chamber_id": chamber_id,
        "chamber_label": chamber_id.replace("CELL_06_Chamber_", "CELL06-").replace("CELL_", "CELL"),
        "lot": "",
        "material_name": "",
        "modality": "",
        "step_name": "",
        "recipe": "",
        "required_temp_c": "",
        "current_temp_c": "",
        "state": state,
        "process_start_utc": "",
        "process_time_hr": "",
        "buffer_hr": "1.0000",
        "planned_time_hr": "",
        "projected_complete_utc": "",
        "source_report": "STATE_SHELL: Example roster",
        "validation_status": "ok_down" if state == "down" else "state_only_shell",
    }


def active_row(chamber_id: str, lot: str, step_name: str, process_time_hr: str) -> dict[str, str]:
    is_akt = "Chamber" in chamber_id
    tool_id = "CELL06" if is_akt else chamber_id.replace("_", "")
    chamber_number = chamber_id.rsplit("_", 1)[-1] if is_akt else ""
    return {
        "refresh_timestamp_utc": "2020-04-02 14:36:05.437124",
        "tool_family": "BETA" if is_akt else "ALPHA",
        "tool_id": tool_id,
        "chamber_number": chamber_number,
        "chamber_id": chamber_id,
        "chamber_label": "CELL06-" + chamber_number if is_akt else chamber_id.replace("_", ""),
        "lot": lot,
        "material_name": lot,
        "modality": "DEMO-PRODUCT",
        "step_name": step_name,
        "recipe": "",
        "required_temp_c": "",
        "current_temp_c": "",
        "state": "running",
        "process_start_utc": "2020-04-02 14:04:28.827000",
        "process_time_hr": process_time_hr,
        "buffer_hr": "1.0000",
        "planned_time_hr": str(round(float(process_time_hr) + 1.0, 4)),
        "projected_complete_utc": "2020-04-02 17:44:28.827000",
        "source_report": "ACTIVE_ROWS: Example active records",
        "validation_status": "missing_required_temp",
    }


class EquipmentStateMatrixTests(unittest.TestCase):
    def case_root(self, prefix: str) -> Path:
        temp = tempfile.TemporaryDirectory(prefix=prefix + "-")
        self.addCleanup(temp.cleanup)
        return Path(temp.name)

    def test_assembles_overlayed_artifacts_and_manifest_with_temp_warning(self) -> None:
        root = self.case_root("overlay")
        run_dir = root / "run"
        output_dir = root / "out"

        shell_rows = [
            shell_row("ALPHA", "CELL01", "", "CELL_01", "running"),
            shell_row("ALPHA", "CELL02", "", "CELL_02", "idle"),
            shell_row("ALPHA", "CELL03", "", "CELL_03", "running"),
            shell_row("ALPHA", "CELL04", "", "CELL_04", "idle"),
            shell_row("ALPHA", "CELL05", "", "CELL_05", "idle"),
            shell_row("BETA", "CELL06", "A", "CELL_06_Chamber_A", "idle"),
            shell_row("BETA", "CELL06", "B", "CELL_06_Chamber_B", "idle"),
            shell_row("BETA", "CELL06", "C", "CELL_06_Chamber_C", "down"),
            shell_row("BETA", "CELL06", "D", "CELL_06_Chamber_D", "idle"),
        ]
        active_rows = [
            active_row("CELL_01", "DEMO-LOT-01", "Example Forming", "2.6667"),
            active_row("CELL_03", "DEMO-LOT-02", "Example Finish", "5.2167"),
        ]
        active_csv = run_dir / "01_active.csv"
        shell_csv = run_dir / "02_shell.csv"
        write_csv(active_csv, active_rows)
        write_csv(shell_csv, shell_rows)
        (run_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "result_sets": [
                        {"index": 1, "rows": len(active_rows), "csv_path": str(active_csv)},
                        {"index": 2, "rows": len(shell_rows), "csv_path": str(shell_csv)},
                    ],
                }
            ),
            encoding="utf-8",
        )

        manifest = assemble_artifacts(run_dir, output_dir)

        loader_rows = read_csv(output_dir / "loader_matrix.csv")
        alpha_rows = read_csv(output_dir / "alpha_loader_state.csv")
        beta_rows = read_csv(output_dir / "beta_loader_state.csv")
        process_rows = read_csv(output_dir / "process_time_reference.csv")

        self.assertEqual(9, len(loader_rows))
        self.assertEqual(5, len(alpha_rows))
        self.assertEqual(4, len(beta_rows))
        self.assertEqual(2, len(process_rows))
        self.assertEqual("DEMO-LOT-01", loader_rows[0]["lot"])
        self.assertEqual("Example Forming", loader_rows[0]["step_name"])
        self.assertEqual("CELL01", loader_rows[0]["chamber_id"])
        self.assertEqual("1", loader_rows[0]["chamber_number"])
        beta_c = next(row for row in loader_rows if row["chamber_id"] == "CELL06-C")
        self.assertEqual("CELL06-C", beta_c["tool_id"])
        self.assertEqual("3", beta_c["chamber_number"])
        self.assertEqual("down", beta_c["state"])
        self.assertEqual("ok_with_warnings", manifest["status"])
        self.assertEqual(2, manifest["warnings"]["missing_required_temp"])
        self.assertEqual(9, manifest["row_counts"]["loader_matrix"])

    def test_missing_state_shell_result_set_fails(self) -> None:
        root = self.case_root("missing_shell")
        run_dir = root / "run"
        output_dir = root / "out"
        active_csv = run_dir / "01_active.csv"
        write_csv(active_csv, [active_row("CELL_01", "DEMO-LOT-01", "Example Forming", "2.6667")])
        (run_dir / "manifest.json").write_text(
            json.dumps({"result_sets": [{"index": 1, "rows": 1, "csv_path": str(active_csv)}]}),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(ValueError, "state shell"):
            assemble_artifacts(run_dir, output_dir)

    def test_duplicate_shell_chamber_fails(self) -> None:
        root = self.case_root("duplicate_shell")
        run_dir = root / "run"
        output_dir = root / "out"
        active_csv = run_dir / "01_active.csv"
        shell_csv = run_dir / "02_shell.csv"
        duplicate_shell = [
            shell_row("ALPHA", "CELL01", "", "CELL_01", "idle"),
            shell_row("ALPHA", "CELL01", "", "CELL_01", "idle"),
        ]
        write_csv(active_csv, [active_row("CELL_01", "DEMO-LOT-01", "Example Forming", "2.6667")])
        write_csv(shell_csv, duplicate_shell)
        (run_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "result_sets": [
                        {"index": 1, "rows": 1, "csv_path": str(active_csv)},
                        {"index": 2, "rows": 2, "csv_path": str(shell_csv)},
                    ]
                }
            ),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(ValueError, "duplicate chamber_id"):
            assemble_artifacts(run_dir, output_dir)
