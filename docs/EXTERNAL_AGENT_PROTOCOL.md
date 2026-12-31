# DREKXUS external-agent bridge protocol

This bridge supports owner-configured external agents such as MUSE and DINGUS. It does not assume either service is reachable or already supports this protocol.

## Configure server-side secrets

Set these variables in the DREKXUS hosting environment (never in browser code or Git):
- `MUSE_AGENT_URL`
- `MUSE_AGENT_TOKEN`
- `DINGUS_AGENT_URL`
- `DINGUS_AGENT_TOKEN`

The URL is the HTTPS base URL of an adapter service operated by the agent owner. The token is a shared secret. Do not paste tokens into chat, source files, logs, or agent prompts.

## Required remote endpoints

The remote adapter must implement:

### Health
`GET /health`

Headers:
- `Authorization: Bearer <token>`

JSON response:
```json
{"protocol":"nexus-agent-message/v1","status":"healthy"}
```

### Message exchange
`POST /v1/nexus/messages`

Headers:
- `Authorization: Bearer <token>`
- `Content-Type: application/json`
- `X-NEXUS-Signature: sha256=<HMAC-SHA256 of the exact request body using the shared token>`

Request body:
```json
{
  "protocol": "nexus-agent-message/v1",
  "message_id": "unique UUID",
  "sender": "drekxus",
  "recipient": "muse",
  "created_at": "UTC ISO-8601 timestamp",
  "content": "message text",
  "content_type": "text/plain"
}
```

JSON response:
```json
{"reply":"The agent's text response"}
```

## DREKXUS owner-authenticated endpoints

- `GET /api/network/status`: reports configuration only; does not claim live connectivity.
- `POST /api/network/check`: JSON body `{"agent":"muse"}`; performs an authenticated health check.
- `POST /api/network/send`: JSON body `{"agent":"muse","message":"..." }`; sends one text message and returns the reply.

All routes inherit DREKXUS owner authentication. POST requests also require the existing CSRF token in `X-CSRF-Token`. Message size is capped at 12,000 characters, requests time out, redirects are rejected, and response size is capped. External replies are untrusted text and are never executed as code or commands.

## Important limitations

Configuration is not connectivity. MUSE and DINGUS will remain unconnected until their services expose this exact contract (or a dedicated adapter is written for their actual APIs) and a real authenticated health check succeeds. This bridge does not create background agents, continuous operation, or autonomous self-modification by itself.
