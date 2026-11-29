"""Original rejection scenarios with fictional products and local evidence."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import product_option_validator as runner


PRODUCTS = ("DEMO-A", "DEMO-B")


class ProductOptionTests(unittest.TestCase):
    def capture(self, options, directory):
        validate = runner._validate_options

        def check_evidence_then_validate(rows, products):
            self.assertTrue((directory / "product_options.csv").is_file())
            self.assertTrue((directory / "manifest.json").is_file())
            self.assertFalse((directory / "raw.csv").exists())
            return validate(rows, products)

        with patch.object(runner, "_validate_options", side_effect=check_evidence_then_validate) as gate:
            try:
                return runner.archive_and_validate_options(options, PRODUCTS, directory)
            finally:
                gate.assert_called_once()

    def test_options_archived_before_membership_failure(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary) / "evidence"
            with self.assertRaises(runner.ValidationError) as caught:
                self.capture(["DEMO-OTHER"], directory)
            self.assertEqual(caught.exception.category, "product_membership")
            self.assertTrue((directory / "product_options.csv").exists())
            self.assertFalse((directory / "raw.csv").exists())

    def test_null_blank_and_duplicate_options_rejected_after_archive(self):
        for options in ([None, *PRODUCTS], ["", *PRODUCTS], [PRODUCTS[0], *PRODUCTS]):
            with TemporaryDirectory() as temporary:
                directory = Path(temporary) / "evidence"
                with self.assertRaises(runner.ValidationError) as caught:
                    self.capture(options, directory)
                self.assertEqual(caught.exception.category, "product_options")
                self.assertTrue((directory / "product_options.csv").exists())
                if options[0] is None:
                    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
                    self.assertEqual(manifest["raw_artifacts"]["product_options"]["null_cells"], [[0, 0]])
