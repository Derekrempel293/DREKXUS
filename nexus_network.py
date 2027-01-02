"""DREKXUS NEXUS durable coordination primitives.

This module provides database-backed agent, message, task and audit records.
It deliberately does not execute arbitrary tools or generated code. Callers must
authenticate the owner/agent and enforce capability policy before invoking it.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON, Boolean, Column, DateTime, Integer, MetaData, String, Table, Text,
    and_, create_engine, func, select, update,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import Engine

metadata = MetaData()

agents = Table(
    "nexus_agents", metadata,
    Column("agent_id", String(120), primary_key=True),
    Column("display_name", String(200), nullable=False),
    Column("provider", String(80), nullable=False),
    Column("endpoint", Text),
    Column("capabilities", JSON, nullable=False, default=list),
    Column("permissions", JSON, nullable=False, default=list),
    Column("status", String(24), nullable=False, default="registered"),
    Column("version", String(80)),
    Column("last_seen_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

messages = Table(
    "nexus_messages", metadata,
    Column("message_id", String(36), primary_key=True),
    Column("conversation_id", String(36), nullable=False),
    Column("sender_id", String(120), nullable=False),
    Column("recipient_id", String(120)),
    Column("message_type", String(48), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("status", String(24), nullable=False, default="queued"),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

external_idempotency = Table(
    "nexus_external_idempotency", metadata,
    Column("sender_id", String(120), primary_key=True),
    Column("idempotency_key", String(200), primary_key=True),
    Column("message_id", String(36), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

tasks = Table(
    "nexus_tasks", metadata,
    Column("task_id", String(36), primary_key=True),
    Column("title", String(240), nullable=False),
    Column("description", Text, nullable=False),
    Column("required_capabilities", JSON, nullable=False, default=list),
    Column("assigned_agent_id", String(120)),
    Column("status", String(24), nullable=False, default="queued"),
    Column("requires_approval", Boolean, nullable=False, default=False),
    Column("budget_limit", Integer),
    Column("result", JSON),
    Column("created_by", String(120), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

audit_events = Table(
    "nexus_audit_events", metadata,
    Column("event_id", String(36), primary_key=True),
    Column("actor_id", String(120), nullable=False),
    Column("event_type", String(100), nullable=False),
    Column("resource_id", String(160)),
    Column("details", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def initialize(engine: Engine) -> None:
    """Create missing coordination tables; production should use migrations."""
    metadata.create_all(engine)


def register_agent(
    engine: Engine, *, agent_id: str, display_name: str, provider: str,
    capabilities: list[str], permissions: list[str] | None = None,
    endpoint: str | None = None, version: str | None = None,
) -> None:
    """Register/update an agent. Permission grants must be owner-authorized upstream."""
    now = utcnow()
    row = {
        "agent_id": agent_id, "display_name": display_name, "provider": provider,
        "endpoint": endpoint, "capabilities": capabilities,
        "permissions": permissions or [], "status": "registered",
        "version": version, "last_seen_at": None, "created_at": now,
    }
    with engine.begin() as conn:
        exists = conn.execute(select(agents.c.agent_id).where(agents.c.agent_id == agent_id)).first()
        if exists:
            conn.execute(update(agents).where(agents.c.agent_id == agent_id).values(
                display_name=display_name, provider=provider, endpoint=endpoint,
                capabilities=capabilities, permissions=permissions or [],
                version=version, status="registered",
            ))
        else:
            conn.execute(agents.insert().values(**row))
        conn.execute(audit_events.insert().values(
            event_id=str(uuid.uuid4()), actor_id="owner_or_authorized_service",
            event_type="agent.registered", resource_id=agent_id,
            details={"provider": provider, "capabilities": capabilities},
            created_at=now,
        ))


def publish_message(
    engine: Engine, *, sender_id: str, recipient_id: str | None,
    message_type: str, payload: dict[str, Any],
    conversation_id: str | None = None,
) -> str:
    """Persist a message for a worker to deliver; never sends network traffic itself."""
    message_id = str(uuid.uuid4())
    now = utcnow()
    with engine.begin() as conn:
        conn.execute(messages.insert().values(
            message_id=message_id,
            conversation_id=conversation_id or str(uuid.uuid4()),
            sender_id=sender_id, recipient_id=recipient_id,
            message_type=message_type, payload=payload,
            status="queued", created_at=now,
        ))
        conn.execute(audit_events.insert().values(
            event_id=str(uuid.uuid4()), actor_id=sender_id,
            event_type="message.queued", resource_id=message_id,
            details={"recipient_id": recipient_id, "message_type": message_type},
            created_at=now,
        ))
    return message_id


def publish_idempotent_message(
    engine: Engine, *, sender_id: str, recipient_id: str,
    message_type: str, payload: dict[str, Any], conversation_id: str,
    idempotency_key: str,
) -> tuple[str, bool]:
    """Persist an inbound peer message once per sender/idempotency key."""
    key = str(idempotency_key).strip()
    if not key or len(key) > 200:
        raise ValueError("A valid peer idempotency key is required")
    with engine.connect() as conn:
        existing = conn.execute(
            select(external_idempotency.c.message_id).where(
                external_idempotency.c.sender_id == sender_id,
                external_idempotency.c.idempotency_key == key,
            )
        ).first()
    if existing:
        return existing.message_id, False

    message_id = str(uuid.uuid4())
    now = utcnow()
    try:
        with engine.begin() as conn:
            conn.execute(messages.insert().values(
                message_id=message_id,
                conversation_id=conversation_id,
                sender_id=sender_id,
                recipient_id=recipient_id,
                message_type=message_type,
                payload=payload,
                status="queued",
                created_at=now,
            ))
            conn.execute(external_idempotency.insert().values(
                sender_id=sender_id,
                idempotency_key=key,
                message_id=message_id,
                created_at=now,
            ))
            conn.execute(audit_events.insert().values(
                event_id=str(uuid.uuid4()),
                actor_id=sender_id,
                event_type="message.queued",
                resource_id=message_id,
                details={"recipient_id": recipient_id, "message_type": message_type, "idempotent": True},
                created_at=now,
            ))
        return message_id, True
    except IntegrityError:
        # Another request may have inserted the same sender/key concurrently.
        with engine.connect() as conn:
            existing = conn.execute(
                select(external_idempotency.c.message_id).where(
                    external_idempotency.c.sender_id == sender_id,
                    external_idempotency.c.idempotency_key == key,
                )
            ).first()
        if existing:
            return existing.message_id, False
        raise


def enqueue_task(
    engine: Engine, *, title: str, description: str,
    required_capabilities: list[str], created_by: str,
    requires_approval: bool = False, budget_limit: int | None = None,
) -> str:
    """Create a task. Approval-sensitive work remains blocked until explicitly approved."""
    task_id = str(uuid.uuid4())
    now = utcnow()
    with engine.begin() as conn:
        conn.execute(tasks.insert().values(
            task_id=task_id, title=title, description=description,
            required_capabilities=required_capabilities,
            assigned_agent_id=None,
            status="awaiting_approval" if requires_approval else "queued",
            requires_approval=requires_approval, budget_limit=budget_limit,
            result=None, created_by=created_by, created_at=now, updated_at=now,
        ))
        conn.execute(audit_events.insert().values(
            event_id=str(uuid.uuid4()), actor_id=created_by,
            event_type="task.created", resource_id=task_id,
            details={"requires_approval": requires_approval,
                     "required_capabilities": required_capabilities},
            created_at=now,
        ))
    return task_id


def list_agents(engine: Engine) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(select(agents).order_by(agents.c.created_at)).mappings().all()
    return [dict(row) for row in rows]


def select_fair_agent(
    engine: Engine,
    required_capabilities: list[str] | None = None,
    *,
    connection=None,
) -> dict[str, Any] | None:
    """Select the least-assigned eligible agent; lock rows when inside a claim transaction."""
    required = {str(item).strip().lower() for item in (required_capabilities or []) if str(item).strip()}

    def select_with(conn):
        statement = (
            select(agents)
            .where(
                agents.c.provider.notin_([ "owner_configured_https", "unconfigured" ]),
                agents.c.status.in_([ "registered", "online", "active" ]),
            )
            .order_by(agents.c.agent_id)
        )
        if connection is not None:
            statement = statement.with_for_update()
        internal = [dict(row) for row in conn.execute(statement).mappings().all()]
        if not internal:
            return None
        if required and required != {"general"}:
            scored = [
                (len(required.intersection({str(x).lower() for x in (agent.get("capabilities") or [])})), agent)
                for agent in internal
            ]
            best_score = max(score for score, _ in scored)
            if best_score:
                internal = [agent for score, agent in scored if score == best_score]
        rows = conn.execute(
            select(tasks.c.assigned_agent_id, func.count().label("total"))
            .where(tasks.c.assigned_agent_id.is_not(None))
            .group_by(tasks.c.assigned_agent_id)
        ).all()
        load = {row.assigned_agent_id: row.total for row in rows}
        return min(
            internal,
            key=lambda agent: (
                load.get(agent["agent_id"], 0),
                agent.get("created_at") or utcnow(),
                agent["agent_id"],
            ),
        )

    if connection is not None:
        return select_with(connection)
    with engine.connect() as conn:
        return select_with(conn)


def queued_tasks(engine: Engine, limit: int = 50) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 200))
    with engine.connect() as conn:
        rows = conn.execute(
            select(tasks).where(tasks.c.status == "queued")
            .order_by(tasks.c.created_at).limit(safe_limit)
        ).mappings().all()
    return [dict(row) for row in rows]