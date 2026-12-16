import unittest
from aiw_worker.worker.process_worker import _completion_report

class CodingDeliveryTest(unittest.TestCase):
    def test_delivery_honors_explicit_repair(self):
        for report in ('{"verdict":"REPAIR_REQUIRED"}', 'Status: REPAIR_REQUIRED\nTests failed.', 'Changes incomplete.\nAIW_VERDICT: REPAIR_REQUIRED'):
            self.assertEqual(_completion_report("DELIVERY", report)["verdict"], "REPAIR_REQUIRED")

    def test_delivery_rejects_contradictory_pass(self):
        with self.assertRaisesRegex(RuntimeError, "COMPLETION_REPORT_CONFLICT"):
            _completion_report("DELIVERY", '{"verdict":"PASS","completed":false}')

    def test_no_false_positive_on_example(self):
        self.assertEqual(_completion_report("DELIVERY", "Prior status was REPAIR_REQUIRED. Now fixed.")["verdict"], "PASS")

    def test_duplicate_report_fields_cannot_override_failure(self):
        for report in ('{"verdict":"REPAIR_REQUIRED","verdict":"PASS"}', 'Notes.\n```json\n{"completed":false,"completed":true}\n```'):
            with self.assertRaisesRegex(RuntimeError, "DUPLICATE_FIELD"):
                _completion_report("DELIVERY", report)

    def test_terminal_json_verdict_and_missing_input(self):
        for report in ('Notes.\n```json\n{"verdict":"REPAIR_REQUIRED"}\n```', '{"requiresInput":true}'):
            self.assertEqual(_completion_report("DELIVERY", report)["verdict"], "REPAIR_REQUIRED")

    def test_contradictory_terminal_marker_is_rejected(self):
        for report in ('{"verdict":"REPAIR_REQUIRED"}\nAIW_VERDICT: PASS', '{"completed":false}\nAIW_VERDICT: PASS', 'Status: BLOCKED\nAIW_VERDICT: PASS'):
            with self.assertRaisesRegex(RuntimeError, "COMPLETION_REPORT_CONFLICT"):
                _completion_report("DELIVERY", report)
