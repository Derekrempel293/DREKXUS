# DREKXUS background worker operations

## What the worker does

The worker is a separate long-running process. It polls the persistent Neon
Postgres queue and:

- Executes queued, non-approval tasks using the configured Gemini API.
- Delivers queued messages to internal specialist runtimes and explicitly configured external HTTPS agents.
- Stores the receiving agent's response on the original durable message so the sender can retrieve a receipt.
- Retries transient failures with bounded exponential backoff.
- Recovers tasks/messages left in a processing state after a worker interruption.
- Writes audit events and a heartbeat used by `/api/status`.

Work distribution is balanced across the two queue classes: the worker persists
a rotation cursor and alternates between internal tasks and external peer
messages, falling back to the other queue when the preferred queue is empty.
Internal tasks are routed to the best matching internal specialist and then to
the least-assigned eligible specialist. External messages prioritize peers
with fewer successful deliveries. This balances assignment counts; it does not
create separate model capacity. Internal departments can use their own `AGENT_<DEPARTMENT>_API_KEY`,
`AGENT_<DEPARTMENT>_BASE_URL`, `AGENT_<DEPARTMENT>_MODEL` and optional
`AGENT_<DEPARTMENT>_PROVIDER` settings. If a department-specific key is absent,
the legacy Gemini fallback is used and is not considered independent. Each
provider still has its own quota and concurrency limits.

The task runner is a reasoning/drafting worker only. It has no browser, shell,
GitHub, payment, deployment, or account-management tools. It does not execute
generated code. Tasks requiring approval remain in `awaiting_approval` and are
not claimed by the worker.

External delivery is at-least-once. A compatible receiver should deduplicate
requests using the supplied `idempotency_key` (the durable message ID).

## Required server-side environment

- `DATABASE_URL`: Neon Postgres connection string.
- `GEMINI_API_KEY`: Google Gemini API key.
- `GEMINI_MODEL`: optional legacy shared-fallback model.
- Per-department independent model credentials: see
  [INDEPENDENT_AGENT_RUNTIMES.md](INDEPENDENT_AGENT_RUNTIMES.md).
- `NEXUS_WORKER_ID`: optional unique worker name; defaults to `worker-1`.

For external agents only, also configure:

- `NEXUS_EXTERNAL_AGENTS=MUSE,DINGUS`
- `NEXUS_AGENT_MUSE_URL` and required `NEXUS_AGENT_MUSE_TOKEN`
- `NEXUS_AGENT_DINGUS_URL` and required `NEXUS_AGENT_DINGUS_TOKEN`

Use real HTTPS endpoints issued by the owners of those agents. Each peer must
have a unique bearer token. Redirects are rejected so authorization headers
cannot be forwarded to a different host. Never commit tokens or paste them into
source code. A configured endpoint is not proof of a live connection; test each
integration before relying on it.

### Bidirectional peer protocol

External agents can send a task/report to an internal DREKXUS department:

- `POST /api/agents/<AGENT_ID>/inbox`
- Header: `Authorization: Bearer <that agent's token>`
- JSON: `{"protocol":"nexus-a2a/1","conversation_id":"...","idempotency_key":"unique-peer-message-id","recipient":"research","message_type":"peer_task","payload":{"task":"...","shared_context":"..."}}`

The endpoint requires a stable `idempotency_key` (1-200 characters) and returns HTTP 202 with a durable `message_id`. Re-sending the same sender/key returns the original message ID rather than creating a duplicate. The peer can poll
its own response using `GET /api/agents/<AGENT_ID>/messages/<message_id>`
with the same bearer token. The result progresses from `queued` to
`processing` to `delivered`; the response is populated when the assigned
internal agent finishes. Supported message types are `peer_task`,
`peer_report` and `peer_response`. The owner can inspect delivery receipts
at `GET /api/messages/<message_id>` after signing in.

DREKXUS sends work to external peers using the same `nexus-a2a/1` protocol.
External receivers should return JSON containing a non-empty `response`,
`result` or `message` field and should deduplicate using `idempotency_key`.
The worker uses at-least-once delivery; a network timeout can occur after a
remote agent has processed a request, so idempotency handling is essential.

## Run locally or on a persistent worker host

Install the repository requirements, set the environment variables, then run:

```bash
python nexus_worker.py --poll-seconds 15
```

For a single diagnostic pass:

```bash
python nexus_worker.py --once
```

The repository includes `Dockerfile.worker` and a `worker` Procfile entry.
Configure the host to restart the process automatically after crashes and to
keep the container running. The web app can remain on Vercel; the worker must
run as a separate persistent process on a host that supports background
workers/containers. Vercel serverless functions are not a substitute for this
continuous worker.

## Health and limitations

The authenticated app's `/api/status` response reports the worker as
`online`, `stale`, or `offline` using its latest heartbeat. A heartbeat
only proves the worker loop is alive; it does not prove Gemini or an external
agent is reachable.

The worker does not self-deploy. Production deployment, publishing, payments,
permission changes, destructive tasks and external communications remain
owner-approval actions. Keep a hosting restart policy enabled and monitor
worker logs, Neon availability and Gemini API usage.


## No-cost scheduled runner option

The repository also includes `.github/workflows/nexus-worker-pulse.yml`. After
that workflow is merged into the default branch, GitHub Actions can process a
bounded batch every five minutes. This is a scheduled pulse, not a permanently
running process: work may wait between pulses, and GitHub may delay scheduled
runs.

Add these repository Actions secrets before enabling the pulse:

- `DATABASE_URL`
- `GEMINI_API_KEY`

Optional repository variables/secrets for external agents:

- Variable: `NEXUS_EXTERNAL_AGENTS` (for example `MUSE,DINGUS`)
- Secrets: `NEXUS_AGENT_MUSE_URL`, `NEXUS_AGENT_MUSE_TOKEN`
- Secrets: `NEXUS_AGENT_DINGUS_URL`, `NEXUS_AGENT_DINGUS_TOKEN`
- Optional variable: `GEMINI_MODEL`

The scheduled workflow is intentionally not active until it is merged into
the repository's default branch. Keep the PR open for review until you approve
merging. For lower latency and true continuous polling, deploy
`Dockerfile.worker` on an always-on background-worker host with automatic
restarts. Do not deploy both modes against the same queue unless you want
multiple workers competing for tasks (the database claims prevent double
claims, but a single mode is simpler to monitor).