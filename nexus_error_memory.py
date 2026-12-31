"""NEXUS Error Prevention and Memory Network.

Persists incidents, root-cause lessons, prevention rules and regression evidence.
This module records and searches errors; it does not automatically change production
code or execute remediation. Callers must enforce identity, authorization and redaction.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean, Column, DateTime, Integer, JSON, MetaData, String, Table, Text,
    create_engine, select, update,
)
from sqlalchemy.engine import Engine

metadata = MetaData()

incidents = Table(
    "nexus_error_incidents", metadata,
    Column("incident_id", String(36), primary_key=True),
    Column("fingerprint", String(64), nullable=False, index=True),
    Column("component", String(160), nullable=False),
    Column("agent_id", String(120)),
    Column("environment", String(40), nullable=False, default="unknown"),
    Column("error_type", String(200), nullable=False),
    Column("message", Text, nullable=False),
    Column("context", JSON, nullable=False),
    Column("status", String(24), nullable=False, default="open"),
    Column("root_cause", Text),
    Column("resolution", Text),
    Column("lesson_id", String(36)),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("resolved_at", DateTime(timezone=True)),
)

lessons = Table(
    "nexus_error_lessons", metadata,
    Column("lesson_id", String(36), primary_key=True),
    Column("fingerprint", String(64), nullable=False, index=True),
    Column("title", String(240), nullable=False),
    Column("root_cause", Text, nullable=False),
    Column("verified_fix", Text, nullable=False),
    Column("prevention_rule", Text, nullable=False),
    Column("regression_test_ref", Text),
    Column("verified", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

prevention_rules = Table(
    "nexus_prevention_rules", metadata,
    Column("rule_id", String(36), primary_key=True),
    Column("fingerprint", String(64), nullable=False, index=True),
    Column("component", String(160), nullable=False),
    Column("rule_text", Text, nullable=False),
    Column("test_ref", Text),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

def utcnow() -> datetime:
    return datetime.now(timezone.utc)

def _redact(value: str) -> str:
    """Best-effort secret scrubbing; callers must never submit raw credentials."""
    value = re.sub(r"(?i)(api[_-]?key|token|password|secret)\s*[:=]\s*[^\s,;]+",
                   r"\1=[REDACTED]", value)
    value = re.sub(r"(?i)bearer\s+[a-z0-9._~+/-]+=*", "Bearer [REDACTED]", value)
    return value[:12000]

def fingerprint_error(component: str, error_type: str, message: str) -> str:
    """Create a stable signature while ignoring common line numbers and UUIDs."""
    normalized = _redact(message).lower()
    normalized = re.sub(r"0x[0-9a-f]+", "0xADDR", normalized)
    normalized = re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27,}\b", "UUID", normalized)
    normalized = re.sub(r":\d+(?=\\D|$)", ":LINE", normalized)
    basis = "|".join((component.strip().lower(), error_type.strip().lower(), normalized))
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()

def initialize(engine: Engine) -> None:
    """Create missing tables. Prefer versioned migrations for production."""
    metadata.create_all(engine)

def record_error(
    engine: Engine, *, component: str, error_type: str, message: str,
    agent_id: str | None = None, environment: str = "unknown",
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Record an incident and return prior lessons/rules with the same signature."""
    safe_message = _redact(message)
    safe_context = context or {}
    fp = fingerprint_error(component, error_type, safe_message)
    incident_id = str(uuid.uuid4())
    now = utcnow()
    with engine.begin() as conn:
        conn.execute(incidents.insert().values(
            incident_id=incident_id, fingerprint=fp, component=component,
            agent_id=agent_id, environment=environment, error_type=error_type,
            message=safe_message, context=safe_context, status="open",
            root_cause=None, resolution=None, lesson_id=None, occurred_at=now,
            resolved_at=None,
        ))
        prior_lessons = conn.execute(
            select(lessons).where(lessons.c.fingerprint == fp)
            .order_by(lessons.c.created_at.desc()).limit(10)
        ).mappings().all()
        rules = conn.execute(
            select(prevention_rules).where(
                prevention_rules.c.fingerprint == fp,
                prevention_rules.c.enabled.is_(True),
            )
        ).mappings().all()
    return {
        "incident_id": incident_id,
        "fingerprint": fp,
        "repeat_incident": bool(prior_lessons or rules),
        "known_lessons": [dict(row) for row in prior_lessons],
        "active_prevention_rules": [dict(row) for row in rules],
    }

def resolve_error(
    engine: Engine, *, incident_id: str, title: str, root_cause: str,
    verified_fix: str, prevention_rule: str,
    regression_test_ref: str | None = None, verified: bool = False,
) -> str:
    """Save a lesson and prevention rule. Mark verified only after a real test passes."""
    lesson_id = str(uuid.uuid4())
    rule_id = str(uuid.uuid4())
    now = utcnow()
    with engine.begin() as conn:
        incident = conn.execute(
            select(incidents).where(incidents.c.incident_id == incident_id)
        ).mappings().first()
        if incident is None:
            raise ValueError("Unknown incident_id")
        conn.execute(lessons.insert().values(
            lesson_id=lesson_id, fingerprint=incident["fingerprint"],
            title=title, root_cause=root_cause, verified_fix=verified_fix,
            prevention_rule=prevention_rule,
            regression_test_ref=regression_test_ref, verified=verified,
            created_at=now,
        ))
        conn.execute(prevention_rules.insert().values(
            rule_id=rule_id, fingerprint=incident["fingerprint"],
            component=incident["component"], rule_text=prevention_rule,
            test_ref=regression_test_ref, enabled=verified,
            created_at=now,
        ))
        conn.execute(update(incidents).where(
            incidents.c.incident_id == incident_id
        ).values(
            status="resolved" if verified else "fix_proposed",
            root_cause=root_cause, resolution=verified_fix,
            lesson_id=lesson_id, resolved_at=now if verified else None,
        ))
    return lesson_id

def search_known_errors(engine: Engine, *, component: str | None = None,
                        limit: int = 50) -> list[dict[str, Any]]:
    """Retrieve recent incidents and lessons for preflight checks and diagnosis."""
    safe_limit = max(1, min(int(limit), 200))
    with engine.connect() as conn:
        query = select(incidents).order_by(incidents.c.occurred_at.desc())
        if component:
            query = query.where(incidents.c.component == component)
        rows = conn.execute(query.limit(safe_limit)).mappings().all()
    return [dict(row) for row in rows]

def active_rules_for(engine: Engine, *, component: str) -> list[dict[str, Any]]:
    """Return only enabled rules backed by a lesson explicitly marked verified."""
    with engine.connect() as conn:
        query = (
            select(prevention_rules)
            .select_from(
                prevention_rules.join(
                    lessons,
                    prevention_rules.c.fingerprint == lessons.c.fingerprint,
                )
            )
            .where(
                prevention_rules.c.component == component,
                prevention_rules.c.enabled.is_(True),
                lessons.c.verified.is_(True),
            )
            .order_by(prevention_rules.c.created_at.desc())
            .limit(10)
        )
        rows = conn.execute(query).mappings().all()
    return [dict(row) for row in rows]


def verified_prevention_context(
    engine: Engine, *, component: str, max_chars: int = 2400
) -> str:
    """Format a small, bounded prompt section from verified prevention rules only."""
    rules = active_rules_for(engine, component=component)
    if not rules:
        return "No verified prevention rules are recorded for this component."
    entries = []
    remaining = max(0, min(int(max_chars), 6000))
    for rule in rules:
        text_value = " ".join(str(rule.get("rule_text", "")).split())
        if not text_value or remaining <= 0:
            continue
        entry = f"- {text_value[:700]}"
        if len(entry) > remaining:
            entry = entry[:remaining]
        entries.append(entry)
        remaining -= len(entry) + 1
    return "\n".join(entries) or "No verified prevention rules are recorded for this component."
