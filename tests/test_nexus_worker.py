import unittest
from datetime import timedelta
from unittest.mock import patch

from sqlalchemy import create_engine, select, update

import nexus_network
import nexus_worker


class NexusWorkerTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        nexus_worker.initialize(self.engine)
        nexus_network.register_agent(
            self.engine, agent_id="research", display_name="Research",
            provider="gemini_shared_runtime", capabilities=["research", "collaboration"],
        )
        self.external = [{"agent_id": "MUSE", "endpoint": "https://muse.example/a2a"}]
        self.env_patch = patch(
            "nexus_connectors.configured_external_agents",
            return_value=self.external,
        )
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.engine.dispose()

    def queue_message(self, recipient="MUSE"):
        return nexus_network.publish_message(
            self.engine, sender_id="central", recipient_id=recipient,
            message_type="peer_task",
            payload={"task": "Critique this design", "shared_context": "Context"},
            conversation_id="conversation-1",
        )

    def test_delivers_only_configured_external_messages(self):
        message_id = self.queue_message()
        self.queue_message("internal_logic")
        with patch("nexus_connectors.invoke_external_agent", return_value="Independent critique") as invoke:
            result = nexus_worker.process_one(self.engine)
        self.assertEqual(result["status"], "delivered")
        self.assertEqual(result["message_id"], message_id)
        self.assertEqual(invoke.call_args.kwargs["idempotency_key"], message_id)
        with self.engine.connect() as conn:
            rows = conn.execute(select(nexus_network.messages)).mappings().all()
        statuses = {row["recipient_id"]: row["status"] for row in rows}
        self.assertEqual(statuses["MUSE"], "delivered")
        self.assertEqual(statuses["internal_logic"], "queued")

    def test_failed_delivery_is_queued_for_retry(self):
        message_id = self.queue_message()
        with patch("nexus_connectors.invoke_external_agent", side_effect=RuntimeError("temporary")):
            result = nexus_worker.process_one(self.engine)
        self.assertEqual(result["status"], "retry_queued")
        with self.engine.connect() as conn:
            row = conn.execute(select(nexus_network.messages).where(
                nexus_network.messages.c.message_id == message_id
            )).mappings().one()
        self.assertEqual(row["status"], "queued")

    def test_stale_processing_claim_is_recovered(self):
        message_id = self.queue_message()
        now = nexus_worker.utcnow()
        attempt_id = "stale-attempt"
        with self.engine.begin() as conn:
            conn.execute(update(nexus_network.messages).where(
                nexus_network.messages.c.message_id == message_id
            ).values(status="processing"))
            conn.execute(nexus_worker.attempts.insert().values(
                attempt_id=attempt_id, message_id=message_id, agent_id="MUSE",
                attempt_number=1, status="processing", error_type=None,
                started_at=now - timedelta(minutes=10), finished_at=None,
            ))
        recovered = nexus_worker.recover_stale_claims(self.engine, stale_after_seconds=60)
        self.assertEqual(recovered, 1)
        with self.engine.connect() as conn:
            message = conn.execute(select(nexus_network.messages).where(
                nexus_network.messages.c.message_id == message_id
            )).mappings().one()
            attempt = conn.execute(select(nexus_worker.attempts).where(
                nexus_worker.attempts.c.attempt_id == attempt_id
            )).mappings().one()
        self.assertEqual(message["status"], "queued")
        self.assertEqual(attempt["status"], "abandoned")

    def test_no_external_agents_means_idle(self):
        with patch("nexus_connectors.configured_external_agents", return_value=[]):
            self.assertEqual(nexus_worker.process_one(self.engine)["status"], "idle")

    def test_safe_task_is_executed_and_result_is_persisted(self):
        task_id = nexus_network.enqueue_task(
            self.engine, title="Research plan", description="Draft a research plan",
            required_capabilities=["research"], created_by="owner",
        )
        with patch("nexus_worker._run_task_with_gemini", return_value=("A tested plan", "test-model")):
            result = nexus_worker.process_task_one(self.engine)
        self.assertEqual(result["status"], "completed")
        with self.engine.connect() as conn:
            task = conn.execute(select(nexus_network.tasks).where(
                nexus_network.tasks.c.task_id == task_id
            )).mappings().one()
        self.assertEqual(task["status"], "completed")
        self.assertEqual(task["assigned_agent_id"], "research")
        self.assertEqual(task["result"]["response"], "A tested plan")

    def test_approval_gated_task_is_never_executed(self):
        task_id = nexus_network.enqueue_task(
            self.engine, title="Publish site", description="Publish to production",
            required_capabilities=["deployment"], created_by="owner",
            requires_approval=True,
        )
        with patch("nexus_worker._run_task_with_gemini") as run_task:
            result = nexus_worker.process_task_one(self.engine)
        run_task.assert_not_called()
        self.assertEqual(result["status"], "idle")
        with self.engine.connect() as conn:
            task = conn.execute(select(nexus_network.tasks).where(
                nexus_network.tasks.c.task_id == task_id
            )).mappings().one()
        self.assertEqual(task["status"], "awaiting_approval")

    def test_stale_task_claim_is_recovered(self):
        task_id = nexus_network.enqueue_task(
            self.engine, title="Research", description="Research task",
            required_capabilities=["research"], created_by="owner",
        )
        attempt_id = "stale-task-attempt"
        now = nexus_worker.utcnow()
        with self.engine.begin() as conn:
            conn.execute(update(nexus_network.tasks).where(
                nexus_network.tasks.c.task_id == task_id
            ).values(status="processing"))
            conn.execute(nexus_worker.task_attempts.insert().values(
                attempt_id=attempt_id, task_id=task_id, attempt_number=1,
                status="processing", error_type=None,
                started_at=now - timedelta(minutes=20), finished_at=None,
            ))
        self.assertEqual(
            nexus_worker.recover_stale_task_claims(self.engine, stale_after_seconds=60),
            1,
        )
        with self.engine.connect() as conn:
            task = conn.execute(select(nexus_network.tasks).where(
                nexus_network.tasks.c.task_id == task_id
            )).mappings().one()
        self.assertEqual(task["status"], "queued")


if __name__ == "__main__":
    unittest.main()
