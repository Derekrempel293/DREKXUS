import unittest
from sqlalchemy import create_engine, select
import nexus_knowledge_exchange as exchange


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

    def test_signature_rejects_tampering(self):
        raw = b'{"x":1}'
        sig = exchange.signature("test-secret", raw)
        self.assertTrue(exchange.verify_signature("test-secret", raw, sig))
        self.assertFalse(exchange.verify_signature("test-secret", raw + b" ", sig))


if __name__ == "__main__":
    unittest.main()
