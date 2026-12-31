import json
import os
import unittest
from unittest.mock import patch, MagicMock

import nexus_connectors as nc


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "MUSE_AGENT_URL": "https://muse.example",
            "MUSE_AGENT_TOKEN": "test-token",
            "DINGUS_AGENT_URL": "",
            "DINGUS_AGENT_TOKEN": "",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_status_does_not_claim_configured_agent_is_connected(self):
        status = nc.connection_status()
        self.assertEqual(status["muse"]["status"], "configured_unverified")
        self.assertEqual(status["dingus"]["status"], "not_configured")
        self.assertIsNone(status["muse"]["last_verified"])

    def test_rejects_non_https_endpoint(self):
        with patch.dict(os.environ, {"MUSE_AGENT_URL": "http://muse.example"}):
            with self.assertRaises(nc.ConnectorError):
                nc._configuration("muse")

    def test_rejects_unknown_agent(self):
        with self.assertRaises(nc.ConnectorError):
            nc.send_message("unknown", "hello")

    def test_rejects_empty_and_oversized_messages(self):
        with self.assertRaises(nc.ConnectorError):
            nc.send_message("muse", " ")
        with self.assertRaises(nc.ConnectorError):
            nc.send_message("muse", "x" * (nc.MAX_MESSAGE_CHARS + 1))

    def test_sends_signed_message_and_returns_reply(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({"reply": "Hello from Muse"}).encode()
        with patch("urllib.request.OpenerDirector.open", return_value=response) as opened:
            result = nc.send_message("muse", "hello")
        self.assertEqual(result["reply"], "Hello from Muse")
        request = opened.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
        self.assertTrue(request.headers.get("X-NEXUS-Signature").startswith("sha256="))
        sent = json.loads(request.data.decode())
        self.assertEqual(sent["protocol"], nc.MESSAGE_PROTOCOL)
        self.assertEqual(sent["recipient"], "muse")

    def test_health_requires_matching_protocol(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "protocol": nc.MESSAGE_PROTOCOL, "status": "healthy"
        }).encode()
        with patch("urllib.request.OpenerDirector.open", return_value=response):
            result = nc.verify_agent("muse")
        self.assertEqual(result["status"], "connected")


if __name__ == "__main__":
    unittest.main()
