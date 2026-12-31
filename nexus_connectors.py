"""Secure adapters for owner-configured external NEXUS agents.

Wire contract: nexus-a2a/1 over HTTPS. Configuration alone never proves a
live connection; verify_agent performs a protocol health handshake.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

AGENT_ENV = {
    "muse": ("MUSE_AGENT_URL", "MUSE_AGENT_TOKEN"),
    "dingus": ("DINGUS_AGENT_URL", "DINGUS_AGENT_TOKEN"),
}
MESSAGE_PROTOCOL = "nexus-a2a/1"
MAX_MESSAGE_CHARS = 12_000
MAX_CONTEXT_CHARS = 16_000
DEFAULT_TIMEOUT_SECONDS = 12


class ConnectorError(Exception):
    """Safe-to-display connector error; never includes credentials."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ConnectorError("Remote agent redirected the request; redirects are disabled.")


def _configuration(agent_id: str) -> tuple[str, str]:
    if agent_id not in AGENT_ENV:
        raise ConnectorError("Unknown external agent.")
    url_key, token_key = AGENT_ENV[agent_id]
    base_url = os.getenv(url_key, "").strip().rstrip("/")
    token = os.getenv(token_key, "").strip()
    if not base_url or not token:
        raise ConnectorError("Agent is not configured.")
    parsed = urlparse(base_url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ConnectorError("Agent URL must be a valid HTTPS URL without embedded credentials.")
    if parsed.query or parsed.fragment:
        raise ConnectorError("Agent base URL cannot contain a query string or fragment.")
    return base_url, token


def connection_status() -> dict[str, dict[str, Any]]:
    """Return configuration state only; does not claim a live connection."""
    statuses = {}
    for agent_id, (url_key, token_key) in AGENT_ENV.items():
        configured = bool(os.getenv(url_key, "").strip() and os.getenv(token_key, "").strip())
        try:
            if configured:
                _configuration(agent_id)
                state = "configured_unverified"
            else:
                state = "not_configured"
        except ConnectorError:
            state = "invalid_configuration"
        statuses[agent_id] = {
            "configured": configured,
            "status": state,
            "protocol": MESSAGE_PROTOCOL,
            "last_verified": None,
        }
    return statuses


def _request(agent_id: str, method: str, path: str, payload: dict | None = None,
             timeout: int = DEFAULT_TIMEOUT_SECONDS) -> dict:
    base_url, token = _configuration(agent_id)
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "DREKXUS-NEXUS-Bridge/1.0",
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
        headers["X-NEXUS-Signature"] = "sha256=" + hmac.new(token.encode("utf-8"), body, hashlib.sha256).hexdigest()
    request = urllib.request.Request(base_url + path, data=body, headers=headers, method=method)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=max(3, min(int(timeout), 30))) as response:
            raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ConnectorError("Remote agent response exceeded the 1 MB limit.")
            if not raw:
                return {}
            result = json.loads(raw.decode("utf-8"))
            if not isinstance(result, dict):
                raise ConnectorError("Remote agent returned an invalid response.")
            return result
    except ConnectorError:
        raise
    except urllib.error.HTTPError as exc:
        raise ConnectorError(f"Remote agent returned HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ConnectorError("Could not reach the remote agent. Check its URL and availability.") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ConnectorError("Remote agent returned invalid JSON.") from None


def verify_agent(agent_id: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    result = _request(agent_id, "GET", "/health", timeout=timeout)
    if result.get("protocol") != MESSAGE_PROTOCOL or result.get("status") not in {"ok", "healthy"}:
        raise ConnectorError("Remote agent health response did not match the NEXUS protocol.")
    return {
        "agent": agent_id,
        "status": "connected",
        "protocol": MESSAGE_PROTOCOL,
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }


def send_message(agent_id: str, message: str, timeout: int = DEFAULT_TIMEOUT_SECONDS,
                 *, conversation_id: str | None = None,
                 idempotency_key: str | None = None) -> dict[str, Any]:
    """Send a nexus-a2a/1 peer task; stable keys make retries deduplicable."""
    if not isinstance(message, str) or not message.strip():
        raise ConnectorError("Message must not be empty.")
    if len(message) > MAX_MESSAGE_CHARS:
        raise ConnectorError("Message exceeds the 12,000-character limit.")
    key = idempotency_key or str(uuid.uuid4())
    if not isinstance(key, str) or not key.strip() or len(key) > 200:
        raise ConnectorError("Idempotency key must contain 1-200 characters.")
    payload = {
        "protocol": MESSAGE_PROTOCOL,
        "conversation_id": conversation_id or str(uuid.uuid4()),
        "idempotency_key": key,
        "sender": "DREKXUS",
        "recipient": agent_id,
        "message_type": "peer_task",
        "task": message,
        "shared_context": "",
    }
    result = _request(agent_id, "POST", "/v1/nexus/messages", payload, timeout=timeout)
    reply = result.get("response") or result.get("result") or result.get("message") or result.get("reply")
    if isinstance(reply, dict):
        reply = json.dumps(reply, ensure_ascii=False)
    if not isinstance(reply, str) or not reply.strip():
        raise ConnectorError("Remote agent did not return a text response.")
    return {
        "agent": agent_id,
        "status": "message_delivered",
        "protocol": MESSAGE_PROTOCOL,
        "idempotency_key": key,
        "reply": reply[:MAX_MESSAGE_CHARS],
    }
