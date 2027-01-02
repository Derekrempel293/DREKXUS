import os
import re

from werkzeug.security import generate_password_hash

os.environ["APP_SECRET"] = "test-only-secret-that-is-long-enough-for-tests"
os.environ["DREKXUS_PASSWORD_HASH"] = generate_password_hash("test-owner-password")

import app as drekxus


def csrf_from_login(client):
    response = client.get("/login")
    assert response.status_code == 200
    match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
    assert match, "Login form must expose its CSRF token."
    return match.group(1).decode()


def test_login_requires_valid_csrf_and_password():
    client = drekxus.app.test_client()
    token = csrf_from_login(client)

    missing_csrf = client.post("/login", data={"password": "test-owner-password"})
    assert b"Session expired" in missing_csrf.data

    wrong_password = client.post(
        "/login",
        data={"csrf_token": token, "password": "wrong-password"},
    )
    assert b"Incorrect password" in wrong_password.data

    success = client.post(
        "/login",
        data={"csrf_token": token, "password": "test-owner-password"},
    )
    assert success.status_code == 302
    assert success.headers["Location"].endswith("/")


def test_logout_requires_authenticated_session_and_csrf():
    client = drekxus.app.test_client()

    unauthenticated = client.post("/logout")
    assert unauthenticated.status_code == 302
    assert unauthenticated.headers["Location"].endswith("/login")

    with client.session_transaction() as session:
        session["authenticated"] = True
        session["_csrf"] = "session-token"

    missing_csrf = client.post("/logout")
    assert missing_csrf.status_code == 403

    valid_logout = client.post("/logout", data={"csrf_token": "session-token"})
    assert valid_logout.status_code == 302
    assert valid_logout.headers["Location"].endswith("/login")


def test_authenticated_api_requires_csrf_for_state_changes():
    client = drekxus.app.test_client()
    with client.session_transaction() as session:
        session["authenticated"] = True
        session["_csrf"] = "session-token"

    response = client.post("/api/chat", json={"message": "hello"})
    assert response.status_code == 403

    response = client.post(
        "/api/chat",
        json={"message": "hello"},
        headers={"X-CSRF-Token": "session-token"},
    )
    # Request passes the CSRF gate and reaches the chat route.
    assert response.status_code != 403


def test_request_body_limit_is_configured():
    assert drekxus.app.config["MAX_CONTENT_LENGTH"] == 8 * 1024 * 1024
