"""Six original archive and BIGINT tests adapted to a fictional capture."""

import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sql_bigint_capture_archive as helper


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def sample_rows():
    rows = [("Demo record", index, f"DEMO-M{index:03d}", f"000{index}") for index in range(1, 10)]
    rows[0] = ("Demo record", 1, "DEMO-M001", None)
    rows[1] = ("Demo record", 2, "DEMO-M002", "")
    return rows


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(helper.COLUMNS)
        writer.writerows(rows)


def write_manifest(path, manifest):
    path.write_text(json.dumps(manifest), encoding="utf-8")


def write_previous(directory, rows, *, run_name=helper.PREVIOUS_RUN):
    prior = Path(directory) / run_name
    prior.mkdir()
    raw = prior / "raw.csv"
    write_csv(raw, rows)
    contract = helper.read_contract(EXAMPLES / "contract.json")
    manifest = json.loads((EXAMPLES / helper.PREVIOUS_RUN / "manifest.json").read_bytes())
    manifest["raw_csv_sha256"] = helper._sha256(raw.read_bytes())
    path = prior / "manifest.json"
    write_manifest(path, manifest)
    return path, contract, manifest


class BigintArchiveTests(unittest.TestCase):
    def test_typed_rows_keep_null_empty_and_exact_signed_int64(self):
        good = [("Demo record", helper.MIN_INT64, "M000", "007"),
                (None, helper.MAX_INT64, "", None), ("", None, None, "")]
        self.assertEqual(helper.validate_rows(good), good)
        for invalid in (True, 1.0, helper.MIN_INT64 - 1, helper.MAX_INT64 + 1, "1"):
            with self.subTest(value=invalid), self.assertRaises(helper.ValidationError):
                helper.validate_rows([("Demo record", invalid, "M000", "007")])
        with self.assertRaises(helper.ValidationError):
            helper.validate_rows([("Demo record", 1, b"bytes", "007")])
        with self.assertRaises(helper.ValidationError):
            helper.validate_rows([("Demo record", 1, "M000")])

    def test_previous_capture_rehydrates_integer_and_nullmap_from_checked_csv(self):
        rows = sample_rows()
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, contract, manifest = write_previous(directory, rows)
            restored, provenance = helper.load_previous(manifest_path, contract)
            self.assertEqual(restored, rows)
            self.assertEqual(type(restored[0][1]), int)
            self.assertIsNone(restored[0][3])
            self.assertEqual(restored[1][3], "")
            self.assertEqual(restored[2][3], "0003")
            self.assertEqual(provenance["null_cell_count"], 1)
            self.assertEqual(provenance["row_count"], 9)
            self.assertEqual(provenance["raw_csv_sha256"], manifest["raw_csv_sha256"])
            self.assertNotIn("DEMO-M001", json.dumps(provenance))

    def test_fresh_adapter_capture_mode_is_narrowly_allowlisted(self):
        rows = sample_rows()
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, contract, _ = write_previous(directory, rows, run_name="adapter_capture")
            restored, provenance = helper.load_previous(
                manifest_path, contract, expected_run_name="adapter_capture")
            self.assertEqual(restored, rows)
            self.assertEqual(provenance["row_count"], 9)
            with self.assertRaises(helper.ValidationError) as caught:
                helper.load_previous(manifest_path, contract)
            self.assertEqual((caught.exception.evidence_stage, caught.exception.evidence_failure),
                             ("manifest_read", "invalid"))
            with self.assertRaises(helper.ValidationError):
                helper.load_previous(manifest_path, contract, expected_run_name="arbitrary")

    def test_previous_capture_rejects_tampered_provenance_and_raw_bytes(self):
        rows = sample_rows()
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, contract, manifest = write_previous(directory, rows)
            raw = manifest_path.parent / "raw.csv"
            raw.write_bytes(raw.read_bytes() + b"tamper")
            with self.assertRaises(helper.ValidationError) as caught:
                helper.load_previous(manifest_path, contract)
            self.assertEqual(caught.exception.category, "previous_evidence")
            write_csv(raw, rows)
            manifest["actual_connection"]["database"] = "WRONG"
            write_manifest(manifest_path, manifest)
            with self.assertRaises(helper.ValidationError):
                helper.load_previous(manifest_path, contract)
            manifest["actual_connection"]["database"] = contract["database"]
            manifest["source_sql_sha256"] = "WRONG"
            write_manifest(manifest_path, manifest)
            with self.assertRaises(helper.ValidationError):
                helper.load_previous(manifest_path, contract)

    def test_previous_capture_rejects_noncanonical_bigint_even_when_hash_is_updated(self):
        rows = sample_rows()
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, contract, manifest = write_previous(directory, rows)
            bad_rows = list(rows)
            bad_rows[0] = (bad_rows[0][0], "01", bad_rows[0][2], bad_rows[0][3])
            raw = manifest_path.parent / "raw.csv"
            raw.unlink()
            write_csv(raw, bad_rows)
            manifest["raw_csv_sha256"] = helper._sha256(raw.read_bytes())
            write_manifest(manifest_path, manifest)
            with self.assertRaises(helper.ValidationError) as caught:
                helper.load_previous(manifest_path, contract)
            self.assertEqual(caught.exception.category, "previous_evidence")

    def test_previous_capture_enforces_size_path_and_nullmap_gates(self):
        rows = sample_rows()
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, contract, manifest = write_previous(directory, rows)
            with patch.object(helper, "MAX_MANIFEST_BYTES", 10), self.assertRaises(helper.ValidationError):
                helper.load_previous(manifest_path, contract)
            with patch.object(helper, "MAX_CSV_BYTES", 10), self.assertRaises(helper.ValidationError):
                helper.load_previous(manifest_path, contract)
            manifest["raw_csv_path"] = "other.csv"
            write_manifest(manifest_path, manifest)
            with self.assertRaises(helper.ValidationError):
                helper.load_previous(manifest_path, contract)
            manifest["raw_csv_path"] = "raw.csv"
            manifest["null_cells"] = [[0, 2]]  # nonempty MaterialName cell
            write_manifest(manifest_path, manifest)
            with self.assertRaises(helper.ValidationError):
                helper.load_previous(manifest_path, contract)
