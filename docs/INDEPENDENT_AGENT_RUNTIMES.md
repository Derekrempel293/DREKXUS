# Independent DREKXUS specialist runtimes

DREKXUS now supports a separate model runtime for every department. Each runtime can use its own provider-compatible API key, endpoint and model. Each specialist reads only its own department memory. Specialists exchange work through the explicit peer-review context and durable message bus rather than silently reading one another's private memory.

## Configure one runtime per department

Set these as server-side environment variables in the deployment platform. Never commit real keys or paste them into chat.

| Department | API key variable | Model variable | Optional endpoint |
|---|---|---|---|
| Central | `AGENT_CENTRAL_API_KEY` | `AGENT_CENTRAL_MODEL` | `AGENT_CENTRAL_BASE_URL` |
| Research | `AGENT_RESEARCH_API_KEY` | `AGENT_RESEARCH_MODEL` | `AGENT_RESEARCH_BASE_URL` |
| Logic | `AGENT_LOGIC_API_KEY` | `AGENT_LOGIC_MODEL` | `AGENT_LOGIC_BASE_URL` |
| Creator | `AGENT_CREATOR_API_KEY` | `AGENT_CREATOR_MODEL` | `AGENT_CREATOR_BASE_URL` |
| Coding | `AGENT_CODING_API_KEY` | `AGENT_CODING_MODEL` | `AGENT_CODING_BASE_URL` |
| Music | `AGENT_MUSIC_API_KEY` | `AGENT_MUSIC_MODEL` | `AGENT_MUSIC_BASE_URL` |
| Inventions | `AGENT_INVENTIONS_API_KEY` | `AGENT_INVENTIONS_MODEL` | `AGENT_INVENTIONS_BASE_URL` |
| Roofing | `AGENT_ROOFING_API_KEY` | `AGENT_ROOFING_MODEL` | `AGENT_ROOFING_BASE_URL` |
| Space | `AGENT_SPACE_API_KEY` | `AGENT_SPACE_MODEL` | `AGENT_SPACE_BASE_URL` |
| Business | `AGENT_BUSINESS_API_KEY` | `AGENT_BUSINESS_MODEL` | `AGENT_BUSINESS_BASE_URL` |
| Guardian | `AGENT_GUARDIAN_API_KEY` | `AGENT_GUARDIAN_MODEL` | `AGENT_GUARDIAN_BASE_URL` |

The runtime adapter currently supports OpenAI-compatible chat-completions APIs. For Gemini, set `AGENT_<ID>_PROVIDER=gemini`; it uses `GEMINI_BASE_URL` unless an agent-specific base URL is supplied. For another compatible service, set `AGENT_<ID>_PROVIDER=openai_compatible` and its base URL. A key with no explicit base URL defaults to OpenAI's API endpoint.

## Independence levels

Central Intelligence must have a working runtime because it performs the final synthesis. If Central is not configured, the network refuses to start a multi-agent run rather than spend provider calls and then fail at synthesis.

- **Independent model runtime:** unique department API key + model + provider endpoint. This is the target configuration.
- **Shared fallback:** if an agent-specific key is absent, it may use the legacy `GEMINI_API_KEY` runtime. Status reports this as `gemini_shared_fallback` and `independent: false`.
- **Unconfigured:** neither agent-specific nor shared credentials exist; the department cannot generate a model response.

A separate API key does not guarantee a separate underlying model or compute pool if the provider maps both keys to the same model service. For genuine model diversity, select different providers/models and ensure provider account capacity is available.

## Memory and collaboration boundaries

- Each specialist's conversation memory is filtered to its own department.
- Central receives reports explicitly supplied through the collaboration workflow.
- Shared reports and messages are stored as collaboration records; they do not grant every specialist unrestricted access to every private memory.
- External agents such as MUSE and DINGUS remain disabled until their actual HTTPS endpoints and credentials are configured.

## Rollout

1. Add credentials for one specialist at a time in the deployment platform.
2. Choose the model and endpoint for that specialist.
3. Redeploy the application.
4. Check authenticated `/api/status` and confirm that specialist reports `independent: true`.
5. Send a test request directly to that department.
6. Repeat for the remaining departments.
7. Only after all runtime checks pass should the team treat the network as independently powered.

Do not use placeholder credentials. Keep Guardian approval gates enabled for consequential actions.