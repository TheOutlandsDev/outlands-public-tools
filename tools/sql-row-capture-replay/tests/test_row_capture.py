"""Original bounded-reader tests with fictional cursor rows."""

from datetime import date, datetime, timezone
import unittest

import sql_row_capture_replay as runner


def detail_row():
    return (
        "DEMO-MATERIAL", "demo-instance", datetime(2025, 1, 15, 1, 2, 3, 456789),
        "demo-user", "DEMO-PART", "Demo parameter", "0001 Demo sample", "Yes",
    )


class FakeCursor:
    def __init__(self, columns, rows):
        self.description = [(name,) for name in columns] if columns is not None else None
        self.rows = list(rows)
        self.fetch_sizes = []

    def fetchmany(self, count):
        self.fetch_sizes.append(count)
        result, self.rows = self.rows[:count], self.rows[count:]
        return result


class RowCaptureTests(unittest.TestCase):
    def test_row_caps_fetch_only_cap_plus_one(self):
        for detail, columns, rows in ((False, ("Product",), [("A",)] * 4), (True, runner.EXPECTED_COLUMNS, [detail_row()] * 4)):
            cursor = FakeCursor(columns, rows)
            with self.assertRaises(runner.ValidationError) as caught:
                runner._fetch_rows(cursor, columns, 2, detail=detail)
            self.assertEqual(caught.exception.category, "detail_row_cap" if detail else "options_row_cap")
            self.assertEqual(cursor.fetch_sizes, [3])
            self.assertEqual(len(cursor.rows), 1)

    def test_shape_and_datetime_type_validation(self):
        with self.assertRaises(runner.ValidationError):
            runner._fetch_rows(FakeCursor(("Wrong",), []), ("Product",), 2, detail=False)
        for bad in ("2025-01-15", date(2025, 1, 15), datetime(2025, 1, 15, tzinfo=timezone.utc)):
            row = list(detail_row())
            row[2] = bad
            with self.assertRaises(runner.ValidationError):
                runner._fetch_rows(FakeCursor(runner.EXPECTED_COLUMNS, [row]), runner.EXPECTED_COLUMNS, 2, detail=True)
