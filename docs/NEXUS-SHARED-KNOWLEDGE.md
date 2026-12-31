# NEXUS shared knowledge store

The shared knowledge store is a provenance-aware staging and retrieval layer. It is not a vector database yet; current retrieval uses bounded SQL filtering and simple term matching so it remains testable on the existing PostgreSQL/SQLite-compatible foundation.

## Trust model

- Agent submissions are **drafts** by default and are never returned by retrieval.
- Only an authenticated, authorized reviewer may call verification through an appropriately protected application boundary.
- Verification requires a reviewer identity and a written verification note. A model's confidence score or agent consensus is not proof.
- Rejected entries are excluded from retrieval.
- Entries carry source agent, provenance metadata, confidence, scope, timestamps and a content fingerprint.
- Duplicate submissions in the same scope return the existing record.
- Global knowledge and department-scoped knowledge are separated; a department receives only global and its own verified entries.

## Current integration boundary

The module exposes database functions for submission, verification, rejection and retrieval. Before adding public API routes or automatic publication from model responses, the application must enforce owner/agent authentication, authorization, input validation and audit logging. Never expose the raw verification function to unauthenticated callers. Embedding/pgvector search can be added later behind this stable interface after the basic data lifecycle is tested.

## Verification

Run `python -m unittest discover -s tests -v`. The shared knowledge tests cover draft isolation, verified retrieval, duplicate submissions, department scopes, rejection and confidence bounds.
