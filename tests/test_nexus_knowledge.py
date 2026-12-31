import unittest
from sqlalchemy import create_engine
import nexus_knowledge as store

class SharedKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        store.initialize(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def submit(self, **overrides):
        args = {
            "title": "Reliable worker retries",
            "content": "Use bounded retries with backoff and idempotency.",
            "source_agent": "coding",
            "provenance": {"references": ["tests/test_worker.py"], "kind": "test"},
            "scope": "global",
            "confidence": 0.9,
        }
        args.update(overrides)
        return store.submit_knowledge(self.engine, **args)

    def test_drafts_are_not_retrieved_until_verified(self):
        item = self.submit()
        self.assertEqual(item["status"], "draft")
        self.assertEqual(store.retrieve_knowledge(self.engine), [])
        self.assertTrue(store.verify_knowledge(
            self.engine, knowledge_id=item["knowledge_id"],
            reviewer_id="owner", verification_note="Confirmed against passing regression test.",
        ))
        self.assertEqual(len(store.retrieve_knowledge(self.engine, query="bounded retries")), 1)

    def test_duplicate_submission_is_idempotent_within_scope(self):
        first = self.submit()
        second = self.submit(title=" RELIABLE WORKER RETRIES ")
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(first["knowledge_id"], second["knowledge_id"])

    def test_department_scope_is_not_leaked_to_other_departments(self):
        item = self.submit(scope="coding")
        store.verify_knowledge(self.engine, knowledge_id=item["knowledge_id"],
                               reviewer_id="owner", verification_note="Checked.")
        self.assertEqual(store.retrieve_knowledge(self.engine, department="research"), [])
        self.assertEqual(len(store.retrieve_knowledge(self.engine, department="coding")), 1)

    def test_rejected_entries_are_never_retrieved(self):
        item = self.submit()
        self.assertTrue(store.reject_knowledge(
            self.engine, knowledge_id=item["knowledge_id"],
            reviewer_id="owner", reason="Evidence insufficient.",
        ))
        self.assertEqual(store.retrieve_knowledge(self.engine), [])

    def test_invalid_confidence_is_rejected(self):
        with self.assertRaises(ValueError):
            self.submit(confidence=1.5)

if __name__ == "__main__":
    unittest.main()
