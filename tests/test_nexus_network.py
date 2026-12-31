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
