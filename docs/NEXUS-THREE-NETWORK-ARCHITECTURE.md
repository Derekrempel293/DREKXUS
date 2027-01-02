# DREKXUS NEXUS — Three-Network Architecture

Status: proposed implementation foundation. This document describes intended capabilities; integrations are not active until credentials, endpoints, workers and deployment configuration are supplied.

## Ownership and authority
The human owner retains ultimate control of accounts, data, budgets, deployments and permission grants. Agents receive scoped identities and least-privilege capabilities. No agent may grant itself broader permissions, conceal logs, export credentials, or change production policy.

## Three cooperating networks
1. **Intelligence Network** — specialist agents research, reason, create, code, calculate and preserve independent workspaces and memory.
2. **Automation Network** — discovers registered capabilities, routes messages, schedules tasks, monitors health, runs approved workflows and records outcomes.
3. **Evolution Network** — evaluates performance, proposes new agents/tools/languages and code changes, runs isolated experiments, and submits reviewed changes for promotion.

## Core services
- Agent Registry: stable agent ID, owner, endpoint/provider, capability manifest, status, version, permissions and health.
- Message Bus: durable agent-to-agent messages, correlation IDs, delivery state, retries, expiry and provenance.
- Task Orchestrator: queued tasks, dependency graph, idempotency key, priority, deadline, budget ceiling, assigned agent and execution state.
- Memory Service: private per-agent memory plus explicitly shared, provenance-tagged knowledge. Agents can export their own work.
- Connector Gateway: provider adapters, MCP tools, A2A-compatible agent endpoints, webhooks and ordinary REST APIs.
- Code Foundry: isolated branches/workspaces, Python-first execution, language toolchains, tests, code review and rollback.
- Compute Manager: inventory and allocation for approved CPU/GPU hosts, quotas, job isolation and cost reporting.
- Observability: append-only audit events, structured logs, metrics, traces, health checks and failure alerts.
- Guardian: permission checks, secret isolation, rate limits, data classification, approval gates and emergency pause.

## Communication protocols
Use A2A for agent discovery/delegation where supported; MCP for tool and data access; HTTPS APIs/webhooks for integrations; a durable queue/event bus for internal events. Do not assume every GPT, account, server or agent exposes an API. Each external system must be explicitly connected by its owner.

## Continuous collaboration loop
1. An event, schedule or owner goal creates a task.
2. Orchestrator selects agents by declared capability, health, policy, latency and budget.
3. Agents exchange correlated messages and may independently investigate.
4. A critic/verification role checks evidence, calculations and tests.
5. Results are saved to private memory; approved findings may be shared with provenance.
6. Automation schedules follow-up work only when novelty, value and resource limits justify it.

## Autonomy policy
- Autonomous by default: research, planning, internal discussion, drafting, local tests, reversible sandbox work and private memory updates.
- Approval required: spending, external communications, publishing, production deployment, account changes, access to sensitive data, destructive operations, permission changes and modifications to owner/security controls.
- Prohibited: credential disclosure, bypassing access controls, hiding activity, persistence outside owner-controlled infrastructure, self-granting privileges, or unreviewed production self-modification.

## NEXUS Native Language
Develop a versioned, formally specified message/command schema with a parser, validator, type system, capability declarations and Python SDK. It is a structured interoperability language, not a replacement for natural language or binary protocols. Every command must map to an authenticated identity and permission check.

## Delivery phases
1. Registry, durable message/task tables, audit trail and owner-scoped API.
2. Worker service, retries, scheduling, health checks and dashboard.
3. Provider adapters (Gemini, OpenAI, Anthropic, compatible endpoints), then user-owned agents such as MUSE and DINGUS when endpoints are provided.
4. MCP/A2A connectors, tool catalogue and credential vault integration.
5. Isolated Python/code execution, tests, artifact storage and Git workflows.
6. Compute/GPU inventory, quotas and cost-aware scheduling.
7. Memory retrieval, knowledge provenance, evaluations and controlled evolution experiments.

## Operational requirements
Use Neon/Postgres for durable state, migrations for schema changes, Redis or a managed queue only when needed, object storage for artifacts, and separate worker processes for long-running jobs. Never run untrusted generated code inside the web request process. Keep provider keys in server-side secrets; do not store raw passwords or tokens in agent memory or logs.

## Current repository facts
The current app is a Flask application in `app.py`, uses a single Gemini OpenAI-compatible client, stores memories/activity in Neon Postgres when configured, and protects routes with a single-owner password session. This foundation must be preserved while services are introduced incrementally.


## Implemented internal collaboration and external bridge

The Flask central-chat path now runs every internal specialist in sequence. Each specialist receives the original task plus reports from earlier peers, can challenge or extend them, and saves its report into shared persistent memory. Central Intelligence synthesizes the complete report set. Peer reports are also written to the durable NEXUS message table with a shared conversation ID. This is synchronous request-time collaboration, not a background always-on agent swarm.

The generic external bridge is implemented in `nexus_connectors.py`. It calls only owner-configured HTTPS endpoints and uses an optional bearer token stored in environment variables. An external agent must accept POST JSON using protocol `nexus-a2a/1` and return JSON containing `response`, `result`, or `message`. An endpoint is not considered connected merely because a name is listed.

Configure external agents on the server (never in browser code):
- `NEXUS_EXTERNAL_AGENTS=MUSE,DINGUS`
- `NEXUS_AGENT_MUSE_URL=https://... `
- `NEXUS_AGENT_MUSE_TOKEN=...`
- `NEXUS_AGENT_DINGUS_URL=https://...`
- `NEXUS_AGENT_DINGUS_TOKEN=...`

Use the real HTTPS API endpoints and tokens issued by each agent owner. Do not put secrets in GitHub source, chat messages, memory, or client-side settings. MUSE and DINGUS remain disconnected until their actual compatible endpoints and credentials are configured.

Every internal specialist currently uses the same configured Gemini runtime; the department personas are not independent model providers. Other model providers and apps require their own adapters, API access, and owner-approved credentials.
