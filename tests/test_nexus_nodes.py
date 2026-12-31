import unittest
from sqlalchemy import create_engine
import nexus_nodes


class ResourceNodeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        nexus_nodes.initialize(self.engine)
        nexus_nodes.register_node(
            self.engine, node_id="gpu-free-1", display_name="Free GPU batch node",
            node_type="gpu", provider="test-provider",
            capabilities=["inference", "batch"], gpu_count=1,
            gpu_memory_gb=16, cost_per_hour=0, status="online",
        )
        nexus_nodes.heartbeat(self.engine, node_id="gpu-free-1")

    def tearDown(self):
        self.engine.dispose()

    def test_free_fresh_gpu_node_is_eligible(self):
        found = nexus_nodes.eligible_nodes(
            self.engine, node_type="gpu", required_capabilities=["inference"],
            max_cost_per_hour=0,
        )
        self.assertEqual([item["node_id"] for item in found], ["gpu-free-1"])

    def test_paid_node_is_excluded_by_zero_cost_ceiling(self):
        nexus_nodes.register_node(
            self.engine, node_id="paid-gpu", display_name="Paid GPU",
            node_type="gpu", provider="test-provider", capabilities=["inference"],
            cost_per_hour=0.25, status="online",
        )
        nexus_nodes.heartbeat(self.engine, node_id="paid-gpu")
        found = nexus_nodes.eligible_nodes(self.engine, max_cost_per_hour=0)
        self.assertEqual([item["node_id"] for item in found], ["gpu-free-1"])

    def test_capability_mismatch_is_excluded(self):
        found = nexus_nodes.eligible_nodes(
            self.engine, required_capabilities=["training"]
        )
        self.assertEqual(found, [])

    def test_unfresh_or_offline_nodes_are_excluded(self):
        nexus_nodes.heartbeat(self.engine, node_id="gpu-free-1", status="offline")
        self.assertEqual(nexus_nodes.eligible_nodes(self.engine), [])

    def test_remote_endpoint_requires_https(self):
        with self.assertRaises(ValueError):
            nexus_nodes.register_node(
                self.engine, node_id="bad", display_name="Bad endpoint",
                node_type="cloud", provider="test", capabilities=[],
                endpoint="http://unsafe.example",
            )

    def test_negative_cost_is_rejected(self):
        with self.assertRaises(ValueError):
            nexus_nodes.register_node(
                self.engine, node_id="bad-cost", display_name="Bad cost",
                node_type="cpu", provider="test", capabilities=[],
                cost_per_hour=-1,
            )


if __name__ == "__main__":
    unittest.main()
