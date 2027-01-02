import unittest
from sqlalchemy import create_engine, select
import nexus_knowledge_exchange as exchange
import nexus_error_memory as error_memory


class SharedKnowledgeExchangeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        exchange.initialize(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_incoming_knowledge_is_quarantined_and_deduplicated(self):
        batch = {"protocol":"nexus-knowledge/1", "batch_id":"batch-1",
                 "source_system":"NEXUS_AI", "items":[{
                     "source_id":"memory-1", "title":"External note",
                     "content":"Untrusted external knowledge", "tags":["shareable"],
                     "source_verified":True, "verification_ref":"tests/test.py"
                 }]}
        first = exchange.receive_batch(self.engine, batch)
        second = exchange.receive_batch(self.engine, batch)
        self.assertEqual(first["accepted"], 1)
        self.assertEqual(first["activated"], 0)
        self.assertEqual(second["duplicates"], 1)
        with self.engine.connect() as conn:
            row = conn.execute(select(exchange.shared_inbox)).mappings().one()
        self.assertEqual(row["local_status"], "pending_review")
        self.assertEqual(row["source_verified"], "true")



    def test_review_requires_pending_item_and_never_activates(self):
        batch = {"protocol":"nexus-knowledge/1", "batch_id":"review-batch",
                 "source_system":"NEXUS_AI", "items":[{
                     "source_id":"review-source", "title":"Review item",
                     "content":"Incoming knowledge", "tags":[],
                 }]}
        exchange.receive_batch(self.engine, batch)
        with self.engine.connect() as conn:
            row = conn.execute(select(exchange.shared_inbox)).mappings().one()
        result = exchange.review_item(
            self.engine, inbox_id=row["inbox_id"], decision="approved",
            reviewer="owner", note="Reviewed provenance"
        )
        self.assertEqual(result["local_status"], "approved")
        self.assertFalse(result["activated"])
        with self.assertRaises(ValueError):
            exchange.review_item(self.engine, inbox_id=row["inbox_id"],
                                 decision="rejected", reviewer="owner")

    def test_only_verified_local_lessons_are_exported(self):
        error_memory.initialize(self.engine)
        incident = error_memory.record_error(
            self.engine, component="worker", error_type="TimeoutError",
            message="transient timeout"
        )
        error_memory.resolve_error(
            self.engine, incident_id=incident["incident_id"],
            title="Bound retries", root_cause="Transient network delay",
            verified_fix="Added retry cap", prevention_rule="Use a bounded retry cap",
            regression_test_ref="tests/test_worker.py::test_retry_cap",
            verified=True,
        )
        batch = exchange.verified_lesson_batch(self.engine)
        self.assertEqual(batch["protocol"], "nexus-knowledge/1")
        self.assertEqual(batch["source_system"], "DREKXUS")
        self.assertEqual(len(batch["items"]), 1)
        self.assertTrue(batch["items"][0]["source_verified"])
        self.assertIn("bounded retry cap", batch["items"][0]["content"])

    def test_signature_rejects_tampering(self):
        raw = b'{"x":1}'
        sig = exchange.signature("test-secret", raw)
        self.assertTrue(exchange.verify_signature("test-secret", raw, sig))
        self.assertFalse(exchange.verify_signature("test-secret", raw + b" ", sig))


if __name__ == "__main__":
    unittest.main()
