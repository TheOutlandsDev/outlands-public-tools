"""Original window validation tests with fictional example dates."""

import unittest
from datetime import datetime

import sql_query_window as helper


START = "2040-05-15T00:00:00"
END = "2040-05-16T00:00:00"


class TestObservationComparisonTests(unittest.TestCase):
    def test_window_accepts_canonical_nonzero_spans_up_to_one_day(self):
        cases = ((START, END),
                 ("2040-05-14T12:34:56", "2040-05-14T12:34:57"),
                 ("1753-01-01T00:00:00", "1753-01-02T00:00:00"),
                 ("9999-12-31T23:59:58", "9999-12-31T23:59:59"))
        for start, end in cases:
            self.assertEqual(helper.validate_window(start, end),
                             (datetime.fromisoformat(start), datetime.fromisoformat(end)))

    def test_window_rejects_noncanonical_invalid_and_aware_timestamps(self):
        invalid = (None, datetime(2040, 5, 15), "2040-05-15", "2040-05-15 00:00:00",
                   "2040-05-15T00:00", "2040-5-15T00:00:00", "2040-05-15T00:00:00.000000",
                   "2040-05-15T00:00:00Z", "2040-05-15T00:00:00+00:00",
                   "2040-05-15T00:00:00-04:00", "2040-05-15T00:00:00\n",
                   "2040-02-30T00:00:00", "2040-05-15T24:00:00", "2040-05-15T00:00:60",
                   "1752-12-31T23:59:59", "0000-01-01T00:00:00", "10000-01-01T00:00:00")
        for value in invalid:
            for kwargs in ({"start": value, "end": END}, {"start": START, "end": value}):
                with self.subTest(kwargs=kwargs), self.assertRaises(helper.ValidationError) as caught:
                    helper.validate_window(**kwargs)
                self.assertEqual(caught.exception.category, "invalid_window")

    def test_window_rejects_zero_reversed_and_over_one_day(self):
        for start, end in ((START, START), (END, START),
                           (START, "2040-05-16T00:00:01"),
                           (START, "2040-06-15T00:00:00")):
            with self.assertRaises(helper.ValidationError) as caught:
                helper.validate_window(start, end)
            self.assertEqual(caught.exception.category, "invalid_window")
