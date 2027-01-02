import json
import os
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, func, select
from werkzeug.security import generate_password_hash

os.environ["APP_SECRET"] = "test-only-secret-that-is-long-enough-for-tests"
os.environ["DREKXUS_PASSWORD_HASH"] = generate_password_hash("test-owner-password")

import app as drekxus
import nexus_knowledge_exchange as exchange
import nexus_network


class KnowledgeExchangeRouteTests(unittest.TestCase):
    def test_knowledge_inbox_has_one_get_route(self):
        matching = [
            rule for rule in drekxus.app.url_map.iter_rules()
            if rule.rule == "/api/knowledge/inbox" and "GET" in rule.methods
        ]
        self.assertEqual(len(matching), 1)

    def test_internal_agents_are_registered_during_startup(self):
        with drekxus.engine.connect() as connection:
            registered = connection.execute(
                select(func.count()).select_from(nexus_network.agents)
            ).scalar_one()
        self.assertEqual(registered, len(drekxus.AGENTS))

    def test_signed_machine_ingress_does_not_require_owner_browser_session(self):
        engine = create_engine("sqlite:///:memory:")
        exchange.initialize(engine)

        batch = {
            "protocol": "nexus-knowledge/1",
            "batch_id": "ci-batch-1",
            "source_system": "NEXUS_AI",
            "items": [{
                "source_id": "ci-memory-1",
                "title": "CI knowledge",
                "content": "This item is quarantined for owner review.",
                "tags": ["test"],
                "source_verified": True,
            }],
        }
        raw = json.dumps(batch, separators=(",", ":")).encode("utf-8")
        signature = exchange.signature("test-shared-secret", raw)

        with patch.dict(os.environ, {
            "DREKXUS_KNOWLEDGE_TOKEN": "test-inbound-token",
            "NEXUS_KNOWLEDGE_SHARED_SECRET": "test-shared-secret",
        }), patch.object(drekxus, "engine", engine):
            response = drekxus.app.test_client().post(
                "/api/knowledge/inbox",
                data=raw,
                content_type="application/json",
                headers={
                    "Authorization": "Bearer test-inbound-token",
                    "X-Knowledge-Signature": signature,
                },
            )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.get_json()["accepted"], 1)
        self.assertEqual(response.get_json()["activated"], 0)
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
