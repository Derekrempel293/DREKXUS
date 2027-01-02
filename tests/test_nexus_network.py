import unittest
from sqlalchemy import create_engine
import nexus_network


class NexusNetworkTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        nexus_network.initialize(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_agents_can_register_and_exchange_persisted_messages(self):
        nexus_network.register_agent(
            self.engine, agent_id="research", display_name="Research",
            provider="test", capabilities=["research"]
        )
        nexus_network.register_agent(
            self.engine, agent_id="logic", display_name="Logic",
            provider="test", capabilities=["logic"]
        )
        message_id = nexus_network.publish_message(
            self.engine, sender_id="research", recipient_id="logic",
            message_type="peer_report", payload={"finding": "test result"}
        )
        agents = nexus_network.list_agents(self.engine)
        self.assertEqual({item["agent_id"] for item in agents}, {"research", "logic"})
        self.assertTrue(message_id)

    def test_general_tasks_rotate_to_the_least_assigned_internal_agent(self):
        nexus_network.register_agent(
            self.engine, agent_id="research", display_name="Research",
            provider="gemini_shared_runtime", capabilities=["research"],
        )
        nexus_network.register_agent(
            self.engine, agent_id="logic", display_name="Logic",
            provider="gemini_shared_runtime", capabilities=["logic"],
        )
        first = nexus_network.select_fair_agent(self.engine, ["general"])
        self.assertEqual(first["agent_id"], "research")
        nexus_network.enqueue_task(
            self.engine, title="First", description="First task",
            required_capabilities=["general"], created_by="owner",
        )
        with self.engine.begin() as conn:
            conn.execute(nexus_network.tasks.update().where(
                nexus_network.tasks.c.title == "First"
            ).values(assigned_agent_id=first["agent_id"]))
        second = nexus_network.select_fair_agent(self.engine, ["general"])
        self.assertEqual(second["agent_id"], "logic")

    def test_independent_provider_agents_are_eligible_for_fair_assignment(self):
        nexus_network.register_agent(
            self.engine, agent_id="creator", display_name="Creator",
            provider="openai_compatible", capabilities=["creator", "collaboration"],
        )
        selected = nexus_network.select_fair_agent(self.engine, ["creator"])
        self.assertEqual(selected["agent_id"], "creator")

    def test_inbound_peer_idempotency_prevents_duplicate_messages(self):
        args = {
            "sender_id": "MUSE",
            "recipient_id": "research",
            "message_type": "peer_task",
            "payload": {"task": "Review this"},
            "conversation_id": "conversation-9",
            "idempotency_key": "muse-message-123",
        }
        first_id, first_created = nexus_network.publish_idempotent_message(self.engine, **args)
        second_id, second_created = nexus_network.publish_idempotent_message(self.engine, **args)
        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(first_id, second_id)
        with self.engine.connect() as conn:
            count = conn.execute(
                nexus_network.messages.select().where(
                    nexus_network.messages.c.sender_id == "MUSE"
                )
            ).all()
        self.assertEqual(len(count), 1)

    def test_approval_required_tasks_are_not_queued_for_execution(self):
        task_id = nexus_network.enqueue_task(
            self.engine, title="Publish", description="Publish content",
            required_capabilities=["publishing"], created_by="owner",
            requires_approval=True,
        )
        pending = nexus_network.queued_tasks(self.engine)
        self.assertNotIn(task_id, {item["task_id"] for item in pending})


if __name__ == "__main__":
    unittest.main()