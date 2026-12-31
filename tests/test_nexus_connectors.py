import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import nexus_connectors


class NexusConnectorTests(unittest.TestCase):
    def test_only_owner_configured_https_endpoints_are_listed(self):
        env = {
            "NEXUS_EXTERNAL_AGENTS": "MUSE,DINGUS,UNSAFE",
            "NEXUS_AGENT_MUSE_URL": "https://muse.example/agent",
            "NEXUS_AGENT_MUSE_TOKEN": "muse-secret",
            "NEXUS_AGENT_DINGUS_URL": "https://dingus.example/a2a",
            "NEXUS_AGENT_DINGUS_TOKEN": "dingus-secret",
            "NEXUS_AGENT_UNSAFE_URL": "http://unsafe.example/agent",
        }
        with patch.dict(os.environ, env, clear=True):
            configured = nexus_connectors.configured_external_agents()
        self.assertEqual([item["agent_id"] for item in configured], ["MUSE", "DINGUS"])

    def test_unconfigured_agent_cannot_be_invoked(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                nexus_connectors.invoke_external_agent(
                    "MUSE", task="test", shared_context="", conversation_id="test"
                )

    def test_external_agent_receives_scoped_authenticated_task(self):
        env = {
            "NEXUS_EXTERNAL_AGENTS": "MUSE",
            "NEXUS_AGENT_MUSE_URL": "https://muse.example/a2a",
            "NEXUS_AGENT_MUSE_TOKEN": "test-only-token",
        }
        response = io.BytesIO(b'{"response":"MUSE completed the research"}')
        opener = unittest.mock.Mock()
        opener.open.return_value = response
        with patch.dict(os.environ, env, clear=True):
            with patch("nexus_connectors.build_opener", return_value=opener):
                result = nexus_connectors.invoke_external_agent(
                    "MUSE", task="Research this", shared_context="Prior findings",
                    conversation_id="conversation-123",
                )
        self.assertEqual(result, "MUSE completed the research")
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer test-only-token")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["protocol"], "nexus-a2a/1")
        self.assertEqual(payload["sender"], "DREKXUS")
        self.assertEqual(payload["message_type"], "peer_task")
        self.assertEqual(payload["conversation_id"], "conversation-123")
        self.assertEqual(payload["task"], "Research this")

    def test_transient_peer_failure_retries_with_same_idempotency_key(self):
        env = {
            "NEXUS_EXTERNAL_AGENTS": "MUSE",
            "NEXUS_AGENT_MUSE_URL": "https://muse.example/a2a",
            "NEXUS_AGENT_MUSE_TOKEN": "test-token",
        }
        transient = HTTPError("https://muse.example/a2a", 503, "busy", {}, io.BytesIO())
        response = io.BytesIO(b'{"response":"recovered"}')
        opener = unittest.mock.Mock()
        opener.open.side_effect = [transient, response]
        with patch.dict(os.environ, env, clear=True):
            with patch("nexus_connectors.build_opener", return_value=opener):
                with patch("nexus_connectors.time.sleep"):
                    result = nexus_connectors.invoke_external_agent(
                        "MUSE", task="retry me", shared_context="",
                        conversation_id="retry-conversation", idempotency_key="stable-id",
                    )
        self.assertEqual(result, "recovered")
        self.assertEqual(opener.open.call_count, 2)
        first = opener.open.call_args_list[0].args[0]
        second = opener.open.call_args_list[1].args[0]
        self.assertEqual(first.data, second.data)
        self.assertEqual(json.loads(first.data)["idempotency_key"], "stable-id")

    def test_missing_peer_token_is_not_advertised_or_invokable(self):
        env = {
            "NEXUS_EXTERNAL_AGENTS": "MUSE",
            "NEXUS_AGENT_MUSE_URL": "https://muse.example/a2a",
        }
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(nexus_connectors.configured_external_agents(), [])
            with self.assertRaises(ValueError):
                nexus_connectors.invoke_external_agent(
                    "MUSE", task="test", shared_context="", conversation_id="c1"
                )

    def test_peer_token_verification(self):
        with patch.dict(os.environ, {"NEXUS_AGENT_MUSE_TOKEN": "correct"}, clear=True):
            self.assertTrue(nexus_connectors.verify_external_agent_token("MUSE", "correct"))
            self.assertFalse(nexus_connectors.verify_external_agent_token("MUSE", "wrong"))
            self.assertFalse(nexus_connectors.verify_external_agent_token("DINGUS", "correct"))


if __name__ == "__main__":
    unittest.main()