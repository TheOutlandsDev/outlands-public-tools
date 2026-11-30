"""Both original summary tests, using a fictional saved discovery manifest."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

import sql_discovery_verdict as runner

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class DiscoverySummaryTests(unittest.TestCase):
    def setUp(self):
        self.contract = runner.read_contract(EXAMPLES / "contract.json")
        self.result = runner.read_object(EXAMPLES / "matched.json")

    def test_summary_guards_scope_parameters_report_counts_and_nested_status(self):
        result = deepcopy(self.result)
        invalid = []
        for key, value in [('sampled_timestamp_rows', True), ('sampled_timestamp_rows', 101),
                           ('report_id', 'wrong'), ('search_window', {}), ('selected_case', {'StartDate': self.result["selected_case"]["StartDate"]})]:
            altered = deepcopy(result)
            altered[key] = value
            invalid.append(altered)
        for start, end in [('2025-01-31T00:00:00', '2025-02-01T00:00:00'),
                           ('2025-02-25T01:00:00', '2025-02-26T01:00:00')]:
            altered = deepcopy(result)
            altered['selected_case'] = {'StartDate': start, 'EndDate': end}
            invalid.append(altered)
        for key, value in [('report', 'Different demo report'), ('parameters', {}), ('status', 'mismatch'), ('status', 'empty_not_validated')]:
            altered = deepcopy(result)
            altered['comparison_summary'][key] = value
            invalid.append(altered)
        for altered in invalid:
            self.assertEqual(runner.summary(self.contract, altered)['status'], 'failed')
        result['comparison_summary']['private'] = 'SECRET_NOTE'
        self.assertNotIn('SECRET_NOTE', json.dumps(runner.summary(self.contract, result)))

    def test_empty_selected_day_and_real_mismatch_are_not_promoted(self):
        result = deepcopy(self.result)
        leaf = result['comparison_summary']
        leaf.update(expected_rows=0, actual_rows=0, matched_rows=0, status='empty_not_validated')
        self.assertEqual(runner.summary(self.contract, result)['status'], 'empty_not_validated')
        leaf.update(expected_rows=2, actual_rows=1, matched_rows=1, expected_only_rows=1, all_values_match=False, status='mismatch')
        self.assertEqual(runner.summary(self.contract, result)['status'], 'mismatch')
