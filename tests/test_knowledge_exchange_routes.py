import json
import os

from sqlalchemy import create_engine
from werkzeug.security import generate_password_hash

os.environ["APP_SECRET"] = "test-only-secret-that-is-long-enough-for-tests"
os.environ["DREKXUS_PASSWORD_HASH"] = generate_password_hash("test-owner-password")

import app as drekxus
import nexus_knowledge_exchange as exchange


def test_knowledge_inbox_has_one_get_route():
    matching = [
        rule for rule in drekxus.app.url_map.iter_rules()
        if rule.rule == "/api/knowledge/inbox" and "GET" in rule.methods
    ]
    assert len(matching) == 1


def test_signed_machine_ingress_does_not_require_owner_browser_session(monkeypatch):
    monkeypatch.setenv("DREKXUS_KNOWLEDGE_TOKEN", "test-inbound-token")
    monkeypatch.setenv("NEXUS_KNOWLEDGE_SHARED_SECRET", "test-shared-secret")

    engine = create_engine("sqlite:///:memory:")
    exchange.initialize(engine)
    monkeypatch.setattr(drekxus, "engine", engine)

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

    response = drekxus.app.test_client().post(
        "/api/knowledge/inbox",
        data=raw,
        content_type="application/json",
        headers={
            "Authorization": "Bearer test-inbound-token",
            "X-Knowledge-Signature": signature,
        },
    )

    assert response.status_code == 202
    assert response.get_json()["accepted"] == 1
    assert response.get_json()["activated"] == 0
