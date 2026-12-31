# Shared knowledge exchange (nexus-knowledge/1)

The DREKXUS/NEXUS AI bridge is explicit, signed and review-first. It is not an automatic shared database.

## Configure server-side secrets

Both services must receive the same random `NEXUS_KNOWLEDGE_SHARED_SECRET` (32+ random bytes recommended).

NEXUS AI:
- `NEXUS_KNOWLEDGE_SHARED_SECRET`
- `DREKXUS_KNOWLEDGE_URL=https://<DREKXUS-host>/api/knowledge/inbox`
- `DREKXUS_KNOWLEDGE_TOKEN` (must match DREKXUS's inbound token)
- `NEXUS_API_KEYS` must include an admin key for DREKXUS's outbound push.

DREKXUS:
- `NEXUS_KNOWLEDGE_SHARED_SECRET`
- `DREKXUS_KNOWLEDGE_TOKEN` (inbound bearer token for NEXUS)
- `NEXUS_KNOWLEDGE_URL=https://<NEXUS-host>/v1/knowledge/inbox`
- `NEXUS_KNOWLEDGE_TOKEN` (NEXUS admin API key for outbound push)

Never commit or paste these values into source control. Use the platform secret manager.

## Direction and controls

- DREKXUS `POST /api/knowledge/push` (authenticated owner session) exports only lessons marked verified in its local error-memory store.
- NEXUS AI `POST /v1/knowledge/push` (admin API key) exports only local memories tagged `shareable`.
- NEXUS AI `GET /v1/knowledge/inbox` lists received items.
- NEXUS AI `POST /v1/knowledge/inbox` and DREKXUS `POST /api/knowledge/inbox` accept signed batches.
- DREKXUS inbox records are stored in `nexus_shared_knowledge_inbox`; NEXUS inbox records are stored in `knowledge_inbox`.

## Contract

JSON envelope: `protocol=nexus-knowledge/1`, `batch_id`, `source_system`, and up to 100 items. Each item includes stable `source_id`, title, content, tags, source reference, source verification claim and optional verification reference. HMAC-SHA256 of the exact request bytes is sent in `X-Knowledge-Signature: sha256=...`; the receiver also requires its own API/bearer credential. HTTPS only; redirects are rejected; payload size and item fields are bounded.

## Trust boundary

Every received item is stored as `pending_review`. The sender's verification flag is provenance, not local verification. Received content is not automatically merged into active memory or prevention rules. Duplicate source IDs are ignored. There is no continuous background sync; pushes are explicit admin/owner actions. Review and any later activation remain local decisions.


## Human review
- `GET /api/knowledge/inbox` lists imported items for the authenticated owner.
- `POST /api/knowledge/inbox/{inbox_id}/review` accepts JSON `{"decision":"approved"|"rejected","note":"..."}`.
- Review is one-way from `pending_review`; repeat decisions are rejected.
- Approval records reviewer, timestamp and note but does not create a local error lesson or prevention rule.
