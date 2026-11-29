from __future__ import annotations

from datetime import datetime, timezone
import json
import unittest

import ordered_query_result_comparator as helper


def row(*, entered=datetime(2020, 4, 2, 10, 20, 30, 123000), notes='Synthetic comment\nwith a comma, and "quotes"'):
    return ("001-synthetic-material", "Synthetic service", datetime(2020, 4, 2, 12, 30, 40, 456000),
            entered, "QA", notes, "Synthetic product", "synthetic-user")


class OriginalRowTests(unittest.TestCase):
    def test_rows_preserve_whitespace_nulls_and_both_timestamp_microseconds(self):
        data = row(notes='  001\n\t')
        self.assertEqual(helper.validate_rows([data]), [data])
        self.assertEqual(helper.validate_rows([(None,) * 8]), [(None,) * 8])
        for index in helper.DATE_INDICES:
            changed = list(data)
            changed[index] = changed[index].replace(microsecond=123456)
            self.assertEqual(helper.validate_rows([changed])[0][index].microsecond, 123456)

    def test_rows_reject_aware_timestamps_numeric_comments_wrong_shape_and_over_cap(self):
        cases = [row()[:-1], row() + ('extra',)]
        for index, value in [(2, datetime(2020, 4, 2, tzinfo=timezone.utc)), (3, '2020-04-02'), (5, 123), (7, True)]:
            changed = list(row())
            changed[index] = value
            cases.append(changed)
        for case in cases:
            with self.assertRaises(helper.ValidationError):
                helper.validate_rows([case])
        with self.assertRaises(helper.ValidationError):
            helper.validate_rows([row()] * 10001)

    def test_comparison_preserves_duplicates_and_distinguishes_null_empty_and_spaces(self):
        first, second = row(notes=None), row(notes='')
        self.assertEqual(helper.compare_rows([first, second, first], [first, first, second])['matched_rows'], 3)
        result = helper.compare_rows([first, first], [first])
        self.assertEqual(result['expected_only_rows'], 1)
        for changed in (row(notes=''), row(notes=' ')):
            self.assertFalse(helper.compare_rows([first], [changed])['all_values_match'])

    def test_each_field_contributes_to_comparison(self):
        for index in range(8):
            changed = list(row())
            changed[index] = None
            result = helper.compare_rows([row()], [changed])
            self.assertFalse(result['all_values_match'])
            self.assertEqual(result['columns_compared'], 8)

    def test_summary_contains_no_comment_or_user_values(self):
        result = helper.compare_rows([row()], [row(notes='another private synthetic note')])
        rendered = json.dumps(result)
        self.assertNotIn('synthetic-user', rendered)
        self.assertNotIn('private synthetic note', rendered)
        self.assertNotIn(row()[5], rendered)


class OrderedResultTests(unittest.TestCase):
    def test_tied_sort_keys_allow_row_permutations(self):
        a, b = row(), row(notes=None)
        result = helper.compare_rows([a, b, a], [b, a, a], check_order=True)
        self.assertEqual(result["status"], "matched")
        self.assertTrue(result["ordered_group_keys_match"])
        self.assertEqual(result["columns_compared"], 8)

    def test_sort_key_sequence_mismatch_fails_even_when_multiset_matches(self):
        a, b = row(), row(entered=datetime(2020, 4, 2, 13))
        result = helper.compare_rows([a, b], [b, a], check_order=True)
        self.assertTrue(result["all_values_match"])
        self.assertFalse(result["ordered_group_keys_match"])
        self.assertEqual(result["status"], "mismatch")

    def test_empty_captures_are_not_dataset_validation(self):
        result = helper.compare_rows([], [], check_order=True)
        self.assertEqual(result["status"], "empty_not_validated")
