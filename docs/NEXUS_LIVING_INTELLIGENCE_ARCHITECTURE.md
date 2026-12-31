# DREKXUS NEXUS — Living Intelligence Network Foundation

## Purpose

Evolve DREKXUS from a single-provider assistant into a modular, owner-governed, continuously operating multi-agent research and engineering network. This document defines the target architecture; it does not claim that external providers, accounts, agents, servers, GPUs, or tools are already connected.

## Core principles

1. **Owner sovereignty:** The owner retains ultimate control over identity, data, infrastructure, budgets, permissions, and shutdown.
2. **Agent independence:** Each agent has a stable identity, role, private workspace, memory namespace, project history, and configurable objectives.
3. **Interoperability:** Providers and tools are replaceable adapters. No single model owns the network's memory or orchestration format.
4. **Continuous collaboration:** Agents can initiate bounded conversations, request peer review, delegate permitted subtasks, publish findings, and subscribe to research topics without a human prompt for every exchange.
5. **Evidence before promotion:** Shared knowledge and production code require provenance, tests, review, and confidence labels.
6. **Reversibility:** Work is versioned, backed up, exportable, and recoverable.
7. **Least privilege:** Agents receive only the credentials, data, tools, and compute needed for their assigned tasks.

## Logical architecture

- **Owner Console:** identity, approval queue, policy controls, budget limits, audit access, emergency pause, export and restore.
- **Orchestrator:** objective decomposition, task routing, scheduling, retries, deadlines, dependency tracking and agent lifecycle.
- **Agent Runtime:** isolated execution per agent with identity, system instructions, tool allowlist, resource quota, workspace and memory namespace.
- **Provider Gateway:** adapters for OpenAI, Gemini, Anthropic, xAI, DeepSeek, Mistral, Cohere, hosted Llama/Qwen models, Hugging Face inference, and local OpenAI-compatible endpoints. Availability depends on account access, API support, region and credentials.
- **External Agent Gateway:** documented API/webhook adapters for owner-controlled agents such as MUSE and DINGUS. Never assume connectivity until a health check succeeds.
- **Tool Registry:** MCP servers, plugins/connectors, APIs, GPT actions where supported, webhooks, databases, source control, observability and compute services.
- **Memory Fabric:** private agent memory, project memory and curated shared knowledge, with provenance, timestamps, access policy, retention and export.
- **Conversation Bus:** durable message queue with topic subscriptions, correlation IDs, deduplication, rate limits, expiry and replay.
- **Knowledge & Evaluation:** source capture, claim extraction, contradiction detection, benchmark suites, experiment records and verified knowledge promotion.
- **Code Foundry:** isolated branches/worktrees, generated patches, linting, unit/integration/security tests, review and pull-request workflow.
- **Compute Scheduler:** local CPU/GPU and authorized cloud compute discovery, queueing, quotas, cost estimates and shutdown of idle jobs.
- **Observability:** structured logs, traces, metrics, provider health, token/cost accounting, task outcomes and immutable security audit events.

## Independent agent contract

Every agent record should include:
- stable agent ID and version;
- declared purpose, capabilities and owner;
- private workspace and memory namespace;
- approved tools and data scopes;
- compute, time, concurrency and spending limits;
- communication subscriptions and publication permissions;
- current objectives, tasks, outcomes and unresolved questions;
- versioned instructions and reproducible evaluation results.

Agents may propose new goals, experiments, collaborators, tools, language features and code improvements. They may autonomously execute low-risk, reversible work inside their sandbox and assigned budget. They must request approval for external spending, credential access, publication under the owner's identity, production deployment, destructive operations, changes to security policy, or changes to the owner-control plane.

## Continuous conversation protocol

Use event-driven conversations rather than unbounded loops:
1. A new finding, task, scheduled research window or peer request emits an event.
2. The router selects agents based on capability, workload, permission and cost.
3. Agents produce structured proposals with evidence and uncertainty.
4. A critic or independent reviewer attempts to falsify important claims.
5. A verifier runs relevant tests, calculations or source checks.
6. Results are stored in the originating agent's memory; approved summaries enter shared memory.
7. Novelty detection and deduplication prevent repeated conversations.
8. A follow-up task is scheduled only when it has a measurable objective and resource budget.

Messages should carry: message ID, sender, recipient/topic, task ID, timestamp, content type, payload, source references, sensitivity label, requested action, expiry and trace ID.

## Memory design

Separate:
- **Private episodic memory:** what one agent did, observed, decided and learned.
- **Project memory:** files, requirements, decisions, code and experiments for a project.
- **Shared semantic memory:** reviewed facts, methods, reusable skills and validated discoveries.
- **Audit history:** append-only records of consequential actions and permission decisions.

Memory must support search, versioning, correction, provenance, retention controls, export and deletion workflows. Never treat an unverified agent statement as fact merely because it is stored.

## Code and self-improvement lifecycle

Agents can write and refactor code in isolated branches. The standard lifecycle is:
1. create a scoped task and branch;
2. inspect relevant files and tests;
3. propose a minimal patch;
4. run formatting, static analysis, unit tests, integration tests and security checks;
5. obtain independent review for consequential changes;
6. open a pull request with evidence and rollback notes;
7. require owner approval for production, security, authentication, billing, data migration or core orchestrator changes;
8. record results and update the agent's own development memory.

No agent may silently rewrite its live runtime, disable audit controls, widen its permissions, erase logs, or bypass owner approval.

## NEXUS Native Language

Develop a versioned, documented, machine-readable protocol and optional domain-specific language. It should have:
- a formal grammar and parser;
- typed messages and schemas;
- mathematical expression support with units and precision;
- explicit uncertainty and provenance fields;
- safe interoperability with Python, JSON, SQL and common programming languages;
- conformance tests, compiler/interpreter tests and backwards compatibility.

Binary is a transport/encoding layer, not a replacement for semantic meaning. Keep human-readable English and inspectable structured representations available for debugging and owner oversight.

## Scientific and mathematical capabilities

Use tested Python libraries and isolated execution for numerical work, symbolic algebra, statistics, optimization, simulation and reproducible notebooks. Record units, assumptions, precision, random seeds, input datasets and verification methods. Cross-check high-impact calculations with an independent implementation or method.

## Security and owner control

- Store credentials in a dedicated secret manager; never in prompts, source code, logs or agent memory.
- Use short-lived scoped credentials where possible and rotate/revoke them.
- Enforce per-agent permissions server-side, not only in prompts.
- Require explicit approval for money movement, purchases, external account changes, destructive actions, sensitive data access and production deployment.
- Maintain encrypted backups, restore drills, audit logs and a global pause/revoke control.
- Treat tool output, retrieved documents and external agent messages as untrusted input.
- Use network egress allowlists, sandboxing, resource limits and malware/dependency scanning.

## Incremental implementation plan

### Phase 0 — Inventory and safety baseline
Map current application routes, data model, authentication, deployment, secrets, dependencies and tests. Preserve the existing owner login and Gemini integration.

### Phase 1 — Core contracts
Add provider-neutral interfaces, agent registry schema, task/message schemas, audit event schema and capability registry. Keep Gemini as the initial working adapter.

### Phase 2 — Persistent collaboration
Add durable conversation queue, independent agent workspaces, private/project/shared memory boundaries, scheduling, deduplication and bounded conversation budgets.

### Phase 3 — Multi-provider and external agents
Add and test provider adapters one at a time; add MUSE/DINGUS only through documented authorized endpoints. Show connection status and last successful health check.

### Phase 4 — Code Foundry and compute
Add sandboxed Python execution, repository branches, automated tests, GPU/CPU inventory and budget-aware job scheduling.

### Phase 5 — Knowledge and language lab
Add evidence-based knowledge promotion, evaluation suites, NEXUS protocol parser, language test suite and scientific calculation tools.

### Phase 6 — Controlled autonomy
Enable continuous scheduled research, agent-proposed objectives, bounded recruitment proposals and self-improvement loops after operational metrics and rollback controls are proven.

## Minimum success criteria

- Existing authentication and current app behavior remain intact.
- No provider is shown as connected until a real authenticated health check passes.
- Each agent can save and retrieve its own memory without leaking another agent's private memory.
- Messages are durable, traceable, deduplicated and budget-limited.
- Agents can collaborate without infinite loops or uncontrolled resource consumption.
- Code changes are reproducible, tested, reviewable and reversible.
- Owner can inspect, pause, revoke, export and restore the entire network.
