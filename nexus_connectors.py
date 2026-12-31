"""Owner-configured HTTPS bridge for external NEXUS-compatible agents.

No credentials are stored in this module or database. Each external agent must
be explicitly listed and configured with server-side environment variables.
"""
from __future__ import annotations

import json
import os
import secrets
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler


def _env_prefix(agent_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9]", "_", agent_id).upper()
    if not safe or not safe.replace("_", "").isalnum():
        raise ValueError("Invalid external agent identifier")
    return f"NEXUS_AGENT_{safe}"


def configured_external_agents() -> list[dict[str, str]]:
    """Return only explicitly enabled agents with valid HTTPS endpoints."""
    configured = []
    for raw_id in os.getenv("NEXUS_EXTERNAL_AGENTS", "").split(","):
        agent_id = raw_id.strip()
        if not agent_id:
            continue
        prefix = _env_prefix(agent_id)
        endpoint = os.getenv(f"{prefix}_URL", "").strip()
        token = os.getenv(f"{prefix}_TOKEN", "").strip()
        parsed = urlparse(endpoint)
        if (
            parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password or not token
        ):
            continue
        configured.append({"agent_id": agent_id, "endpoint": endpoint})
    return configured


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def verify_external_agent_token(agent_id: str, supplied_token: str) -> bool:
    """Constant-time verification for an explicitly configured peer identity."""
    try:
        expected = os.getenv(f"{_env_prefix(agent_id)}_TOKEN", "").strip()
    except ValueError:
        return False
    return bool(expected and supplied_token and secrets.compare_digest(expected, supplied_token))


def invoke_external_agent(
    agent_id: str, *, task: str, shared_context: str, conversation_id: str,
    timeout_seconds: int = 25, idempotency_key: str | None = None,
    message_type: str = "peer_task",
) -> str:
    """Send a bounded NEXUS A2A-style JSON task to an owner-configured HTTPS endpoint."""
    matches = [item for item in configured_external_agents() if item["agent_id"] == agent_id]
    if not matches:
        raise ValueError("External agent is not configured")
    endpoint = matches[0]["endpoint"]
    prefix = _env_prefix(agent_id)
    token = os.getenv(f"{prefix}_TOKEN", "").strip()
    if not token:
        raise ValueError(f"External agent {agent_id} has no authentication token configured")
    payload = {
        "protocol": "nexus-a2a/1",
        "conversation_id": conversation_id,
        "sender": "DREKXUS",
        "recipient": agent_id,
        "message_type": message_type if message_type in {"peer_task", "peer_report", "peer_response"} else "peer_task",
        "idempotency_key": idempotency_key,
        "task": task[:12000],
        "shared_context": shared_context[:16000],
        "response_format": {"response": "string", "evidence": "array", "uncertainties": "array"},
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(
        endpoint, data=json.dumps(payload).encode("utf-8"),
        headers=headers, method="POST",
    )
    opener = build_opener(_NoRedirect())
    raw = None
    last_error = None
    # Stable idempotency_key lets a receiver deduplicate if a timeout happens
    # after it has already completed the request.
    for attempt in range(2):
        try:
            with opener.open(request, timeout=max(3, min(int(timeout_seconds), 30))) as response:
                raw = response.read(512_000).decode("utf-8", errors="replace")
            break
        except HTTPError as error:
            if error.code not in {408, 425, 429, 500, 502, 503, 504} or attempt == 1:
                raise RuntimeError(
                    f"External agent {agent_id} returned HTTP {error.code}; redirects are not followed"
                ) from None
            last_error = error
        except (URLError, TimeoutError) as error:
            last_error = error
            if attempt == 1:
                raise RuntimeError(
                    f"External agent {agent_id} request failed: {type(error).__name__}"
                ) from None
        time.sleep(1.5 * (attempt + 1))
    if raw is None:
        raise RuntimeError(
            f"External agent {agent_id} request failed: {type(last_error).__name__ if last_error else 'UnknownError'}"
        )
    try:
        data = json.loads(raw)
        result = data.get("response") or data.get("result") or data.get("message")
        if isinstance(result, dict):
            result = json.dumps(result, ensure_ascii=False)
        if not isinstance(result, str) or not result.strip():
            raise ValueError("External agent returned no response field")
        return result[:16000]
    except (json.JSONDecodeError, AttributeError, TypeError):
        raise ValueError("External agent must return JSON with response, result, or message") from None