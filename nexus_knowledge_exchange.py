"""Signed, review-first knowledge exchange with NEXUS AI.

Only verified local lessons are exported. Remote material is stored in a
separate inbox and is never activated as a local prevention rule automatically.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler

from sqlalchemy import Column, DateTime, MetaData, String, Table, Text, JSON, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError

metadata = MetaData()
shared_inbox = Table(
    "nexus_shared_knowledge_inbox", metadata,
    Column("inbox_id", String(36), primary_key=True),
    Column("source_system", String(40), nullable=False),
    Column("source_id", String(200), nullable=False),
    Column("batch_id", String(200), nullable=False),
    Column("title", String(300), nullable=False),
    Column("content", Text, nullable=False),
    Column("tags", JSON, nullable=False),
    Column("source_ref", String(500)),
    Column("source_verified", String(8), nullable=False),
    Column("verification_ref", String(500)),
    Column("local_status", String(32), nullable=False, default="pending_review"),
    Column("received_at", DateTime(timezone=True), nullable=False),
    Column("reviewed_by", String(120)),
    Column("reviewed_at", DateTime(timezone=True)),
    Column("review_note", Text),
    UniqueConstraint("source_system", "source_id", name="uq_nexus_shared_knowledge_source"),
)

def initialize(engine):
    metadata.create_all(engine)

def signature(secret: str, raw: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()

def verify_signature(secret: str, raw: bytes, supplied: str) -> bool:
    expected = signature(secret, raw) if secret else ""
    return bool(expected and supplied and secrets.compare_digest(expected, supplied))

def receive_batch(engine, batch: dict) -> dict:
    source = batch.get("source_system")
    if source not in {"NEXUS_AI", "DREKXUS"} or batch.get("protocol") != "nexus-knowledge/1":
        raise ValueError("Unsupported knowledge exchange protocol or source")
    items = batch.get("items")
    if not isinstance(items, list) or len(items) > 100:
        raise ValueError("Knowledge batch must contain at most 100 items")
    accepted = duplicates = 0
    with engine.begin() as conn:
        for item in items:
            if not isinstance(item, dict):
                continue
            source_id = str(item.get("source_id", ""))[:200]
            title = str(item.get("title", "")).strip()[:300]
            content = str(item.get("content", "")).strip()[:12000]
            if not source_id or not title or not content:
                continue
            values = {
                "inbox_id": str(uuid.uuid4()), "source_system": source,
                "source_id": source_id, "batch_id": str(batch.get("batch_id", ""))[:200],
                "title": title, "content": content,
                "tags": [str(x)[:80] for x in (item.get("tags") or [])[:30]],
                "source_ref": str(item.get("source_ref", ""))[:500],
                "source_verified": "true" if item.get("source_verified") is True else "false",
                "verification_ref": str(item.get("verification_ref", ""))[:500],
                "local_status": "pending_review", "received_at": datetime.now(timezone.utc),
            }
            # The database uniqueness constraint is the final concurrency guard;
            # a savepoint lets a duplicate batch item be counted without aborting
            # the surrounding transaction on PostgreSQL.
            try:
                with conn.begin_nested():
                    conn.execute(shared_inbox.insert().values(**values))
                accepted += 1
            except IntegrityError:
                duplicates += 1
    return {"status": "accepted_for_review", "accepted": accepted,
            "duplicates": duplicates, "activated": 0}


def review_item(engine, *, inbox_id: str, decision: str, reviewer: str, note: str = "") -> dict:
    """Record owner review; approval does not activate an imported lesson."""
    if decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be approved or rejected")
    with engine.begin() as conn:
        result = conn.execute(
            shared_inbox.update()
            .where(shared_inbox.c.inbox_id == inbox_id,
                   shared_inbox.c.local_status == "pending_review")
            .values(local_status=decision, reviewed_by=str(reviewer)[:120],
                    reviewed_at=datetime.now(timezone.utc), review_note=str(note)[:1000])
        )
        if result.rowcount != 1:
            exists = conn.execute(select(shared_inbox.c.inbox_id).where(
                shared_inbox.c.inbox_id == inbox_id
            )).first()
            if exists:
                raise ValueError("Knowledge item has already been reviewed")
            raise KeyError("Knowledge item not found")
    return {"inbox_id": inbox_id, "local_status": decision, "activated": False}

def verified_lesson_batch(engine, limit: int = 100) -> dict:
    from nexus_error_memory import lessons
    safe_limit = max(1, min(int(limit), 100))
    with engine.connect() as conn:
        rows = conn.execute(select(lessons).where(
            lessons.c.verified.is_(True)
        ).order_by(lessons.c.created_at.desc()).limit(safe_limit)).mappings().all()
    items = [{
        "source_id": str(row["lesson_id"]),
        "title": str(row["title"])[:300],
        "content": (
            f"Root cause: {row['root_cause']}\n"
            f"Verified fix: {row['verified_fix']}\n"
            f"Prevention rule: {row['prevention_rule']}"
        )[:12000],
        "tags": ["verified_lesson", "prevention"],
        "source_ref": "DREKXUS:nexus_error_lessons",
        "source_verified": True,
        "verification_ref": str(row.get("regression_test_ref") or "")[:500],
    } for row in rows]
    return {"protocol": "nexus-knowledge/1", "batch_id": str(uuid.uuid4()),
            "source_system": "DREKXUS", "items": items}

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None

def push_verified_lessons(engine) -> dict:
    endpoint = os.getenv("NEXUS_KNOWLEDGE_URL", "").strip()
    api_key = os.getenv("NEXUS_KNOWLEDGE_TOKEN", "").strip()
    secret = os.getenv("NEXUS_KNOWLEDGE_SHARED_SECRET", "")
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise RuntimeError("A valid HTTPS NEXUS_KNOWLEDGE_URL is not configured")
    if not api_key or not secret:
        raise RuntimeError("Knowledge exchange credentials are not configured")
    payload = verified_lesson_batch(engine)
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    request = Request(endpoint, data=raw, method="POST", headers={
        "Content-Type": "application/json", "X-API-Key": api_key,
        "X-Knowledge-Signature": signature(secret, raw),
    })
    try:
        with build_opener(_NoRedirect()).open(request, timeout=15) as response:
            result = json.loads(response.read(64000).decode())
    except (HTTPError, URLError, TimeoutError, ValueError):
        raise RuntimeError("NEXUS knowledge receiver did not accept the batch") from None
    return {"sent": len(payload["items"]), "receiver": result, "activated": 0}
