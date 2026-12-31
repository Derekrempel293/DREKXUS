"""Bounded NEXUS message-delivery worker.

Run as a separate process (not inside Flask): python nexus_worker.py --once
or python nexus_worker.py --poll-seconds 15. It only delivers messages explicitly
addressed to owner-configured HTTPS agents. It never executes generated code.
"""
from __future__ import annotations

import argparse
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, Text, select, update
from sqlalchemy.engine import Engine

import nexus_connectors
import nexus_network

metadata = MetaData()
attempts = Table(
    "nexus_message_attempts", metadata,
    Column("attempt_id", String(36), primary_key=True),
    Column("message_id", String(36), nullable=False, index=True),
    Column("agent_id", String(120), nullable=False),
    Column("attempt_number", Integer, nullable=False),
    Column("status", String(24), nullable=False),
    Column("error_type", String(160)),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
)

def utcnow() -> datetime:
    return datetime.now(timezone.utc)

def initialize(engine: Engine) -> None:
    nexus_network.initialize(engine)
    metadata.create_all(engine)

def _attempt_count(engine: Engine, message_id: str) -> int:
    with engine.connect() as conn:
        value = conn.execute(
            select(attempts.c.attempt_number)
            .where(attempts.c.message_id == message_id)
            .order_by(attempts.c.attempt_number.desc()).limit(1)
        ).scalar_one_or_none()
    return int(value or 0)

def process_one(engine: Engine, *, max_attempts: int = 3,
                timeout_seconds: int = 25) -> dict[str, Any]:
    """Atomically claim and deliver one queued external-agent message."""
    with engine.connect() as conn:
        candidate = conn.execute(
            select(nexus_network.messages)
            .where(nexus_network.messages.c.status == "queued",
                   nexus_network.messages.c.recipient_id.is_not(None))
            .order_by(nexus_network.messages.c.created_at)
            .limit(1)
        ).mappings().first()
    if candidate is None:
        return {"status": "idle"}

    message_id = candidate["message_id"]
    recipient = candidate["recipient_id"]
    attempt_number = _attempt_count(engine, message_id) + 1
    if attempt_number > max_attempts:
        with engine.begin() as conn:
            conn.execute(update(nexus_network.messages)
                         .where(nexus_network.messages.c.message_id == message_id,
                                nexus_network.messages.c.status == "queued")
                         .values(status="failed"))
        return {"status": "dead_letter", "message_id": message_id}

    attempt_id = str(uuid.uuid4())
    now = utcnow()
    # Conditional update prevents two workers from delivering the same row.
    with engine.begin() as conn:
        claimed = conn.execute(
            update(nexus_network.messages)
            .where(nexus_network.messages.c.message_id == message_id,
                   nexus_network.messages.c.status == "queued")
            .values(status="processing")
        )
        if claimed.rowcount != 1:
            return {"status": "busy"}
        conn.execute(attempts.insert().values(
            attempt_id=attempt_id, message_id=message_id, agent_id=recipient,
            attempt_number=attempt_number, status="processing",
            error_type=None, started_at=now, finished_at=None,
        ))

    payload = candidate["payload"] or {}
    task = payload.get("task") or payload.get("message") or payload.get("content")
    if not isinstance(task, str):
        task = str(task if task is not None else payload)
    shared_context = payload.get("shared_context", "")
    if not isinstance(shared_context, str):
        shared_context = str(shared_context)
    try:
        response = nexus_connectors.invoke_external_agent(
            recipient, task=task, shared_context=shared_context,
            conversation_id=candidate["conversation_id"],
            timeout_seconds=timeout_seconds,
        )
        updated_payload = dict(payload)
        updated_payload["external_response"] = response
        updated_payload["delivered_to"] = recipient
        with engine.begin() as conn:
            conn.execute(update(nexus_network.messages)
                         .where(nexus_network.messages.c.message_id == message_id)
                         .values(status="delivered", payload=updated_payload))
            conn.execute(update(attempts).where(attempts.c.attempt_id == attempt_id)
                         .values(status="succeeded", finished_at=utcnow()))
            conn.execute(nexus_network.audit_events.insert().values(
                event_id=str(uuid.uuid4()), actor_id="nexus_worker",
                event_type="message.delivered", resource_id=message_id,
                details={"recipient_id": recipient, "attempt": attempt_number},
                created_at=utcnow(),
            ))
        return {"status": "delivered", "message_id": message_id,
                "recipient_id": recipient, "attempt": attempt_number}
    except Exception as error:
        retry = attempt_number < max_attempts
        with engine.begin() as conn:
            conn.execute(update(nexus_network.messages)
                         .where(nexus_network.messages.c.message_id == message_id)
                         .values(status="queued" if retry else "failed"))
            conn.execute(update(attempts).where(attempts.c.attempt_id == attempt_id)
                         .values(status="failed", error_type=type(error).__name__,
                                 finished_at=utcnow()))
            conn.execute(nexus_network.audit_events.insert().values(
                event_id=str(uuid.uuid4()), actor_id="nexus_worker",
                event_type="message.delivery_failed", resource_id=message_id,
                details={"recipient_id": recipient, "attempt": attempt_number,
                         "error_type": type(error).__name__, "will_retry": retry},
                created_at=utcnow(),
            ))
        return {"status": "retry_queued" if retry else "dead_letter",
                "message_id": message_id, "attempt": attempt_number,
                "error_type": type(error).__name__}

def build_engine() -> Engine:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is required; refusing non-persistent worker mode")
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    from sqlalchemy import create_engine
    return create_engine(url, pool_pre_ping=True)

def main() -> None:
    parser = argparse.ArgumentParser(description="DREKXUS bounded message worker")
    parser.add_argument("--once", action="store_true", help="process at most one message")
    parser.add_argument("--poll-seconds", type=int, default=15)
    args = parser.parse_args()
    engine = build_engine()
    initialize(engine)
    if args.once:
        print(process_one(engine))
        return
    delay = max(3, min(args.poll_seconds, 300))
    while True:
        result = process_one(engine)
        if result["status"] in {"idle", "busy"}:
            time.sleep(delay)
        else:
            print(result, flush=True)

if __name__ == "__main__":
    main()
