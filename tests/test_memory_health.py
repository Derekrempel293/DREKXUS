import os

from werkzeug.security import generate_password_hash

os.environ["APP_SECRET"] = "test-only-secret-that-is-long-enough-for-tests"
os.environ["DREKXUS_PASSWORD_HASH"] = generate_password_hash("test-owner-password")

import app as drekxus


def authenticated_client():
    client = drekxus.app.test_client()
    with client.session_transaction() as session:
        session["authenticated"] = True
        session["_csrf"] = "test-token"
    return client


def test_unavailable_postgres_is_not_reported_as_persistent(monkeypatch):
    monkeypatch.setattr(drekxus, "PERSISTENT_DB", True)
    monkeypatch.setattr(drekxus, "initialize_database", lambda: False)

    client = authenticated_client()
    status = client.get("/api/status").get_json()
    memory = client.get("/api/memory").get_json()

    assert status["database_connected"] is False
    assert status["memory_persistent"] is False
    assert status["memory_count"] is None
    assert status["memory_storage_status"] == "PostgreSQL configured but unavailable"

    assert memory["database_connected"] is False
    assert memory["persistent"] is False
    assert memory["count"] is None
    assert memory["storage_status"] == "PostgreSQL configured but unavailable"


def test_sqlite_fallback_is_connected_but_not_persistent(monkeypatch):
    monkeypatch.setattr(drekxus, "PERSISTENT_DB", False)
    monkeypatch.setattr(drekxus, "initialize_database", lambda: True)
    monkeypatch.setattr(drekxus, "count_memory", lambda: 4)

    client = authenticated_client()
    status = client.get("/api/status").get_json()
    memory = client.get("/api/memory").get_json()

    assert status["database_connected"] is True
    assert status["memory_persistent"] is False
    assert status["memory_count"] == 4
    assert status["memory_storage_status"] == "SQLite /tmp fallback (not persistent)"

    assert memory["database_connected"] is True
    assert memory["persistent"] is False
    assert memory["count"] == 4
    assert memory["storage_status"] == "SQLite /tmp fallback (not persistent)"
