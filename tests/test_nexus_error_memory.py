import unittest
from sqlalchemy import create_engine, inspect
import nexus_error_memory as errors


class ErrorMemoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        errors.initialize(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_fingerprint_is_stable_for_line_number_variants(self):
        first = errors.fingerprint_error("api", "ValueError", "failed at file.py:123")
        second = errors.fingerprint_error("api", "ValueError", "failed at file.py:456")
        self.assertEqual(first, second)

    def test_redacts_common_secret_patterns(self):
        cleaned = errors._redact("api_key=abc123 Bearer abc.def")
        self.assertNotIn("abc123", cleaned)
        self.assertNotIn("abc.def", cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_only_verified_fix_activates_prevention_rule(self):
        incident = errors.record_error(
            self.engine, component="worker", error_type="ValueError",
            message="bad input"
        )
        errors.resolve_error(
            self.engine, incident_id=incident["incident_id"],
            title="Validate input", root_cause="Missing validation",
            verified_fix="Added validation", prevention_rule="Validate before dispatch",
            regression_test_ref="tests/test_worker.py::test_validation",
            verified=False,
        )
        self.assertEqual(errors.active_rules_for(self.engine, component="worker"), [])

    def test_verified_fix_is_returned_for_repeat_incident(self):
        incident = errors.record_error(
            self.engine, component="worker", error_type="ValueError",
            message="bad input"
        )
        errors.resolve_error(
            self.engine, incident_id=incident["incident_id"],
            title="Validate input", root_cause="Missing validation",
            verified_fix="Added validation", prevention_rule="Validate before dispatch",
            regression_test_ref="tests/test_worker.py::test_validation",
            verified=True,
        )
        repeat = errors.record_error(
            self.engine, component="worker", error_type="ValueError",
            message="bad input"
        )
        self.assertTrue(repeat["repeat_incident"])
        self.assertEqual(len(repeat["active_prevention_rules"]), 1)


if __name__ == "__main__":
    unittest.main()
