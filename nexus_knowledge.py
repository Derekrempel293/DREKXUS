"""Shared, provenance-aware NEXUS knowledge store.

New entries are drafts by default. Retrieval exposes only verified entries.
Callers must authenticate reviewers and enforce authorization before verification.
This module intentionally stores evidence metadata rather than treating model output
or agent consensus as proof.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean, Column, DateTime, Float, JSON, MetaData, String, Table, Text,
    select, update,
)
from sqlalchemy.engine import Engine

metadata = MetaData()

knowledge = Table(
    "nexus_shared_knowledge", metadata,
    Column("knowledge_id", String(36), primary_key=True),
    Column("fingerprint", String(64), nullable=False, index=True),
    Column("title", String(240), nullable=False),
    Column("content", Text, nullable=False),
    Column("scope", String(120), nullable=False, default="global"),
    Column("source_agent", String(120), nullable=False),
    Column("provenance", JSON, nullable=False),
    Column("confidence", Float, nullable=False, default=0.5),
    Column("status", String(24), nullable=False, default="draft"),
    Column("verified_by", String(120)),
    Column("verification_note", Text),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

def utcnow() -> datetime:
    return datetime.now(timezone.utc)

def _fingerprint(title: str, content: str, scope: str) -> str:
    canonical = " ".join((title + " " + content).casefold().split())
    return hashlib.sha256((scope.casefold().strip() + "|" + canonical).encode("utf-8")).hexdigest()

def initialize(engine: Engine) -> None:
    """Create the shared-knowledge table; production should use versioned migrations."""
    metadata.create_all(engine)

def submit_knowledge(
    engine: Engine, *, title: str, content: str, source_agent: str,
    provenance: dict[str, Any], scope: str = "global",
    confidence: float = 0.5,
) -> dict[str, Any]:
    """Submit a draft. Duplicate content in the same scope returns the existing record."""
    title = str(title).strip()
    content = str(content).strip()
    source_agent = str(source_agent).strip()
    scope = str(scope).strip() or "global"
    if not title or len(title) > 240 or not content or len(content) > 20000:
        raise ValueError("Knowledge title and content are required and must be within limits")
    if not source_agent or len(source_agent) > 120 or len(scope) > 120:
        raise ValueError("Invalid source agent or scope")
    if not isinstance(provenance, dict):
        raise ValueError("Provenance must be a JSON object")
    confidence = float(confidence)
    if not 0 <= confidence <= 1:
        raise ValueError("Confidence must be between zero and one")
    fingerprint = _fingerprint(title, content, scope)
    now = utcnow()
    with engine.begin() as conn:
        existing = conn.execute(
            select(knowledge).where(knowledge.c.fingerprint == fingerprint)
        ).mappings().first()
        if existing:
            return {"knowledge_id": existing["knowledge_id"], "created": False,
                    "status": existing["status"]}
        knowledge_id = str(uuid.uuid4())
        conn.execute(knowledge.insert().values(
            knowledge_id=knowledge_id, fingerprint=fingerprint, title=title,
            content=content, scope=scope, source_agent=source_agent,
            provenance=provenance, confidence=confidence, status="draft",
            verified_by=None, verification_note=None, created_at=now, updated_at=now,
        ))
    return {"knowledge_id": knowledge_id, "created": True, "status": "draft"}

def verify_knowledge(
    engine: Engine, *, knowledge_id: str, reviewer_id: str,
    verification_note: str,
) -> bool:
    """Promote a draft only after an authorized reviewer independently checks its evidence."""
    reviewer_id = str(reviewer_id).strip()
    note = str(verification_note).strip()
    if not reviewer_id or not note:
        raise ValueError("Reviewer identity and verification note are required")
    with engine.begin() as conn:
        result = conn.execute(
            update(knowledge).where(
                knowledge.c.knowledge_id == knowledge_id,
                knowledge.c.status == "draft",
            ).values(
                status="verified", verified_by=reviewer_id,
                verification_note=note[:4000], updated_at=utcnow(),
            )
        )
    return result.rowcount == 1

def reject_knowledge(engine: Engine, *, knowledge_id: str, reviewer_id: str, reason: str) -> bool:
    """Reject a draft; rejected knowledge is never returned by retrieval."""
    reviewer_id = str(reviewer_id).strip()
    reason = str(reason).strip()
    if not reviewer_id or not reason:
        raise ValueError("Reviewer identity and rejection reason are required")
    with engine.begin() as conn:
        result = conn.execute(
            update(knowledge).where(
                knowledge.c.knowledge_id == knowledge_id,
                knowledge.c.status == "draft",
            ).values(
                status="rejected", verified_by=reviewer_id,
                verification_note=reason[:4000], updated_at=utcnow(),
            )
        )
    return result.rowcount == 1

def retrieve_knowledge(
    engine: Engine, *, query: str = "", department: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Return verified global and matching department knowledge only."""
    safe_limit = max(1, min(int(limit), 100))
    scopes = ["global"]
    if department and department.strip() and department.strip() != "global":
        scopes.append(department.strip())
    with engine.connect() as conn:
        rows = conn.execute(
            select(knowledge).where(
                knowledge.c.status == "verified",
                knowledge.c.scope.in_(scopes),
            ).order_by(knowledge.c.updated_at.desc()).limit(500)
        ).mappings().all()
    terms = [term for term in str(query).casefold().split() if len(term) > 2]
    results = []
    for row in rows:
        item = dict(row)
        haystack = (item["title"] + " " + item["content"]).casefold()
        score = sum(1 for term in terms if term in haystack)
        if terms and score == 0:
            continue
        item["match_score"] = score
        results.append(item)
    results.sort(key=lambda item: (item["match_score"], item["updated_at"]), reverse=True)
    return results[:safe_limit]
