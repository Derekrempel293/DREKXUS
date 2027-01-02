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

    def test_internal_peer_message_is_processed_and_response_persisted(self):
        message_id = self.queue_message("research")
        with patch("nexus_worker._run_internal_peer_message", return_value="Independent specialist response") as invoke:
            result = nexus_worker.process_one(self.engine)
        self.assertEqual(result["status"], "delivered")
        self.assertEqual(result["recipient_id"], "research")
        invoke.assert_called_once()
        with self.engine.connect() as conn:
            row = conn.execute(select(nexus_network.messages).where(
                nexus_network.messages.c.message_id == message_id
            )).mappings().one()
        self.assertEqual(row["status"], "delivered")
        self.assertEqual(row["payload"]["agent_response"], "Independent specialist response")
        self.assertIn("response_received_at", row["payload"])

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

    def test_external_delivery_favors_least_served_peer(self):
        self.external = [
            {"agent_id": "MUSE", "endpoint": "https://muse.example/a2a"},
            {"agent_id": "DINGUS", "endpoint": "https://dingus.example/a2a"},
        ]
        with patch("nexus_connectors.configured_external_agents", return_value=self.external):
            self.queue_message("MUSE")
            self.queue_message("DINGUS")
            with patch("nexus_connectors.invoke_external_agent", return_value="peer reply") as invoke:
                first = nexus_worker.process_one(self.engine)
                second = nexus_worker.process_one(self.engine)
        self.assertEqual(first["recipient_id"], "MUSE")
        self.assertEqual(second["recipient_id"], "DINGUS")
        self.assertEqual(invoke.call_count, 2)

    def test_worker_alternates_between_task_and_message_queues(self):
        with patch.object(nexus_worker, "process_task_one", return_value={"status": "completed", "kind": "task"}) as task_run, \
             patch.object(nexus_worker, "process_one", return_value={"status": "delivered", "kind": "message"}) as message_run:
            first = nexus_worker.process_next_work(self.engine)
            second = nexus_worker.process_next_work(self.engine)
        self.assertEqual(first["kind"], "task")
        self.assertEqual(second["kind"], "message")
        self.assertEqual(task_run.call_count, 1)
        self.assertEqual(message_run.call_count, 1)

    def test_queue_rotation_is_shared_across_distinct_worker_ids(self):
        with patch.object(nexus_worker, "process_task_one", return_value={"status": "completed", "kind": "task"}) as task_run:
            with patch.object(nexus_worker, "process_one", return_value={"status": "delivered", "kind": "message"}) as message_run:
                with patch.dict("os.environ", {"NEXUS_WORKER_ID": "worker-a"}):
                    first = nexus_worker.process_next_work(self.engine)
                with patch.dict("os.environ", {"NEXUS_WORKER_ID": "worker-b"}):
                    second = nexus_worker.process_next_work(self.engine)
        self.assertEqual(first["kind"], "task")
        self.assertEqual(second["kind"], "message")
        self.assertEqual(task_run.call_count, 1)
        self.assertEqual(message_run.call_count, 1)

    def test_concurrent_workers_reserve_alternating_queue_turns(self):
        from concurrent.futures import ThreadPoolExecutor
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            engine = create_engine(
                "sqlite:///" + os.path.join(directory, "rotation.db"),
                connect_args={"timeout": 15},
            )
            nexus_worker.initialize(engine)
            try:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    turns = list(pool.map(
                        lambda _: nexus_worker._reserve_next_queue(engine),
                        range(12),
                    ))
                self.assertEqual(turns.count("task"), 6)
                self.assertEqual(turns.count("message"), 6)
            finally:
                engine.dispose()

    def test_worker_fallback_rotates_from_idle_queue(self):
        with patch.object(nexus_worker, "process_task_one", return_value={"status": "idle"}) as task_run, \
             patch.object(nexus_worker, "process_one", return_value={"status": "delivered", "kind": "message"}) as message_run:
            result = nexus_worker.process_next_work(self.engine)
        self.assertEqual(result["kind"], "message")
        self.assertEqual(task_run.call_count, 1)
        self.assertEqual(message_run.call_count, 1)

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

    def test_fair_agent_selection_runs_inside_task_claim_transaction(self):
        nexus_network.enqueue_task(
            self.engine, title="Serialized assignment", description="Assign fairly",
            required_capabilities=["research"], created_by="owner",
        )
        with patch.object(
            nexus_network, "select_fair_agent", wraps=nexus_network.select_fair_agent
        ) as choose_agent:
            with patch.object(
                nexus_worker, "_run_task_with_gemini",
                return_value=("Assigned safely", "test-model"),
            ):
                result = nexus_worker.process_task_one(self.engine)
        self.assertEqual(result["status"], "completed")
        self.assertIsNotNone(choose_agent.call_args.kwargs.get("connection"))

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



    def test_stale_message_attempt_does_not_report_recovery_after_message_is_delivered(self):
        message_id = self.queue_message()
        now = nexus_worker.utcnow()
        attempt_id = "superseded-message-attempt"
        with self.engine.begin() as conn:
            conn.execute(update(nexus_network.messages).where(
                nexus_network.messages.c.message_id == message_id
            ).values(status="delivered"))
            conn.execute(nexus_worker.attempts.insert().values(
                attempt_id=attempt_id, message_id=message_id, agent_id="MUSE",
                attempt_number=1, status="processing", error_type=None,
                started_at=now - timedelta(minutes=10), finished_at=None,
            ))
        recovered = nexus_worker.recover_stale_claims(self.engine, stale_after_seconds=60)
        self.assertEqual(recovered, 0)
        with self.engine.connect() as conn:
            attempt = conn.execute(select(nexus_worker.attempts).where(
                nexus_worker.attempts.c.attempt_id == attempt_id
            )).mappings().one()
        self.assertEqual(attempt["status"], "abandoned")

    def test_stale_task_attempt_does_not_report_recovery_after_task_is_completed(self):
        task_id = nexus_network.enqueue_task(
            self.engine, title="Already complete", description="Completed elsewhere",
            required_capabilities=["research"], created_by="owner",
        )
        attempt_id = "superseded-task-attempt"
        now = nexus_worker.utcnow()
        with self.engine.begin() as conn:
            conn.execute(update(nexus_network.tasks).where(
                nexus_network.tasks.c.task_id == task_id
            ).values(status="completed"))
            conn.execute(nexus_worker.task_attempts.insert().values(
                attempt_id=attempt_id, task_id=task_id, attempt_number=1,
                status="processing", error_type=None,
                started_at=now - timedelta(minutes=20), finished_at=None,
            ))
        recovered = nexus_worker.recover_stale_task_claims(self.engine, stale_after_seconds=60)
        self.assertEqual(recovered, 0)
        with self.engine.connect() as conn:
            attempt = conn.execute(select(nexus_worker.task_attempts).where(
                nexus_worker.task_attempts.c.attempt_id == attempt_id
            )).mappings().one()
        self.assertEqual(attempt["status"], "abandoned")


    def test_stale_recovery_does_not_overwrite_terminal_message_attempt(self):
        message_id = self.queue_message()
        attempt_id = "already-succeeded-message-attempt"
        with self.engine.begin() as conn:
            conn.execute(update(nexus_network.messages).where(
                nexus_network.messages.c.message_id == message_id
            ).values(status="delivered"))
            conn.execute(nexus_worker.attempts.insert().values(
                attempt_id=attempt_id, message_id=message_id, agent_id="MUSE",
                attempt_number=1, status="succeeded", error_type=None,
                started_at=nexus_worker.utcnow() - timedelta(minutes=10),
                finished_at=nexus_worker.utcnow(),
            ))
        self.assertEqual(nexus_worker.recover_stale_claims(self.engine, stale_after_seconds=60), 0)
        with self.engine.connect() as conn:
            attempt = conn.execute(select(nexus_worker.attempts).where(
                nexus_worker.attempts.c.attempt_id == attempt_id
            )).mappings().one()
        self.assertEqual(attempt["status"], "succeeded")

    def test_stale_recovery_does_not_overwrite_terminal_task_attempt(self):
        task_id = nexus_network.enqueue_task(
            self.engine, title="Already complete", description="Completed elsewhere",
            required_capabilities=["research"], created_by="owner",
        )
        attempt_id = "already-succeeded-task-attempt"
        with self.engine.begin() as conn:
            conn.execute(update(nexus_network.tasks).where(
                nexus_network.tasks.c.task_id == task_id
            ).values(status="completed"))
            conn.execute(nexus_worker.task_attempts.insert().values(
                attempt_id=attempt_id, task_id=task_id, attempt_number=1,
                status="succeeded", error_type=None,
                started_at=nexus_worker.utcnow() - timedelta(minutes=20),
                finished_at=nexus_worker.utcnow(),
            ))
        self.assertEqual(nexus_worker.recover_stale_task_claims(self.engine, stale_after_seconds=60), 0)
        with self.engine.connect() as conn:
            attempt = conn.execute(select(nexus_worker.task_attempts).where(
                nexus_worker.task_attempts.c.attempt_id == attempt_id
            )).mappings().one()
        self.assertEqual(attempt["status"], "succeeded")

    def test_late_message_result_cannot_overwrite_recovered_claim(self):
        message_id = self.queue_message()
        def slow_peer(*args, **kwargs):
            with self.engine.begin() as conn:
                conn.execute(update(nexus_worker.attempts).where(
                    nexus_worker.attempts.c.message_id == message_id
                ).values(started_at=nexus_worker.utcnow() - timedelta(minutes=10)))
            self.assertEqual(nexus_worker.recover_stale_claims(self.engine, stale_after_seconds=60), 1)
            return "late response"
        with patch("nexus_connectors.invoke_external_agent", side_effect=slow_peer):
            result = nexus_worker.process_one(self.engine)
        self.assertEqual(result["status"], "lease_lost")
        with self.engine.connect() as conn:
            row = conn.execute(select(nexus_network.messages).where(
                nexus_network.messages.c.message_id == message_id
            )).mappings().one()
        self.assertEqual(row["status"], "queued")

    def test_late_task_result_cannot_overwrite_recovered_claim(self):
        task_id = nexus_network.enqueue_task(
            self.engine, title="Slow research", description="Research",
            required_capabilities=["research"], created_by="owner",
        )
        def slow_task(task):
            with self.engine.begin() as conn:
                conn.execute(update(nexus_worker.task_attempts).where(
                    nexus_worker.task_attempts.c.task_id == task_id
                ).values(started_at=nexus_worker.utcnow() - timedelta(minutes=10)))
            self.assertEqual(nexus_worker.recover_stale_task_claims(self.engine, stale_after_seconds=60), 1)
            return "late result", "test-model"
        with patch("nexus_worker._run_task_with_gemini", side_effect=slow_task):
            result = nexus_worker.process_task_one(self.engine)
        self.assertEqual(result["status"], "lease_lost")
        with self.engine.connect() as conn:
            row = conn.execute(select(nexus_network.tasks).where(
                nexus_network.tasks.c.task_id == task_id
            )).mappings().one()
        self.assertEqual(row["status"], "queued")

if __name__ == "__main__":
    unittest.main()