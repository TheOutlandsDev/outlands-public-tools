"""Carry over the source-verification assertions with a fictional report."""

import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

import rdl_query_source_verifier as helper


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SOURCE_RDL = EXAMPLES / "example.rdl"
SOURCE_SQL = EXAMPLES / "example.sql"
CONTRACT = json.loads((EXAMPLES / "contract.json").read_bytes())
GENERATED_COPY = EXAMPLES / "generated" / "example-report" / "001_DataSet1.sql"


class SourceVerificationTests(unittest.TestCase):
    def test_source_is_exact_xml_command_and_generated_copy(self):
        raw, sql = SOURCE_RDL.read_bytes(), SOURCE_SQL.read_bytes()
        command = ET.fromstring(raw).findtext("./{*}DataSets/{*}DataSet/{*}Query/{*}CommandText")
        self.assertEqual(sql, command.encode("utf-8"))
        self.assertEqual(sql, GENERATED_COPY.read_bytes())
        self.assertEqual(len(sql), 214)
        self.assertEqual(helper._sha256(raw), CONTRACT["source_rdl_sha256"])
        self.assertEqual(helper._sha256(sql), CONTRACT["source_sql_sha256"])
        pins, reviewed = helper._reviewed_sources(SOURCE_RDL, SOURCE_SQL, CONTRACT, generated_copy=GENERATED_COPY)
        self.assertEqual(reviewed.encode("utf-8"), sql)
        self.assertEqual(pins["source_sql_sha256"], CONTRACT["source_sql_sha256"])

    def test_sql_ordinal_order_is_not_rdl_field_order(self):
        rdl = ET.fromstring(SOURCE_RDL.read_bytes())
        fields = [field.get("Name") for field in rdl.findall("./{*}DataSets/{*}DataSet/{*}Fields/{*}Field")]
        self.assertEqual(fields[2:4], ["StepEnteredAt", "ServiceEndedAt"])
        self.assertEqual(CONTRACT["columns"][2:4], ["ServiceEndedAt", "StepEnteredAt"])
        self.assertEqual((CONTRACT["columns"].index("StepEnteredAt"),), (3,))
        self.assertIn(b"ORDER BY StepEnteredAt", SOURCE_SQL.read_bytes())
        self.assertEqual(GENERATED_COPY.parent.name, "example-report")
        helper._reviewed_sources(SOURCE_RDL, SOURCE_SQL, CONTRACT)

    def test_changed_sql_or_rdl_is_rejected_without_echo(self):
        with tempfile.TemporaryDirectory() as folder:
            altered = Path(folder) / "changed.txt"
            altered.write_bytes(b"synthetic secret should not be printed")
            for rdl, sql in ((SOURCE_RDL, altered), (altered, SOURCE_SQL)):
                with self.assertRaises(helper.ValidationError) as caught:
                    helper._reviewed_sources(rdl, sql, CONTRACT)
                self.assertEqual(caught.exception.category, "source_changed")
                self.assertNotIn("synthetic secret", str(caught.exception))
