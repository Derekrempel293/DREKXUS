"""Bounded, recoverable NEXUS external-message delivery worker.

Run as a separate long-lived process:
    python nexus_worker.py --poll-seconds 15
or perform one pass:
    python nexus_worker.py --once

This worker delivers only to explicitly configured HTTPS external agents. It
never executes generated code or performs privileged tasks. Delivery is
at-least-once: external endpoints should deduplicate using message_id.
"""
from __future__ import annotations

import argparse
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, select, update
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


def _as_utc(value: datetime) -> datetime:
    # SQLite drops timezone metadata even for DateTime(timezone=True).
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def initialize(engine: Engine) -> None:
    nexus_network.initialize(engine)
    metadata.create_all(engine)


def write_heartbeat(engine: Engine, status: str = "running") -> None:
    worker_id = os.getenv("NEXUS_WORKER_ID", "worker-1")[:120]
    now = utcnow()
    with engine.begin() as conn:
        exists = conn.execute(
            select(heartbeats.c.worker_id).where(heartbeats.c.worker_id == worker_id)
        ).first()
        if exists:
            conn.execute(update(heartbeats).where(
                heartbeats.c.worker_id == worker_id
            ).values(status=status, last_seen_at=now))
        else:
            conn.execute(heartbeats.insert().values(
                worker_id=worker_id, status=status, last_seen_at=now
            ))


def _latest_attempt(engine: Engine, message_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            select(attempts)
            .where(attempts.c.message_id == message_id)
            .order_by(attempts.c.attempt_number.desc())
            .limit(1)
        ).mappings().first()
    return dict(row) if row else None


def recover_stale_claims(
    engine: Engine, *, stale_after_seconds: int = 180, max_attempts: int = 3
) -> int:
    """Return abandoned processing messages to the queue or dead-letter them."""
    cutoff = utcnow() - timedelta(seconds=max(30, stale_after_seconds))
    recovered = 0
    with engine.begin() as conn:
        stale = conn.execute(
            select(attempts).where(attempts.c.status == "processing")
        ).mappings().all()
        for attempt in stale:
            if _as_utc(attempt["started_at"]) >= cutoff:
                continue
            next_status = (
                "queued" if attempt["attempt_number"] < max_attempts else "failed"
            )
            conn.execute(
                update(nexus_network.messages)
                .where(
                    nexus_network.messages.c.message_id == attempt["message_id"],
                    nexus_network.messages.c.status == "processing",
                )
                .values(status=next_status)
            )
            conn.execute(
                update(attempts)
                .where(attempts.c.attempt_id == attempt["attempt_id"])
                .values(
                    status="abandoned",
                    error_type="WorkerInterrupted",
                    finished_at=utcnow(),
                )
            )
            conn.execute(nexus_network.audit_events.insert().values(
                event_id=str(uuid.uuid4()),
                actor_id="nexus_worker",
                event_type="message.claim_recovered",
                resource_id=attempt["message_id"],
                details={
                    "attempt": attempt["attempt_number"],
                    "next_status": next_status,
                },
                created_at=utcnow(),
            ))
            recovered += 1
    return recovered


def _backoff_seconds(attempt_number: int) -> int:
    return min(300, 5 * (2 ** max(0, attempt_number - 1)))


def process_one(
    engine: Engine, *, max_attempts: int = 3, timeout_seconds: int = 25,
    stale_after_seconds: int = 180,
) -> dict[str, Any]:
    """Claim and deliver one eligible message with bounded retries."""
    recover_stale_claims(
        engine, stale_after_seconds=stale_after_seconds, max_attempts=max_attempts
    )

    external_ids = {
        item["agent_id"] for item in nexus_connectors.configured_external_agents()
    }
    if not external_ids:
        return {"status": "idle", "reason": "no_external_agents_configured"}

    with engine.connect() as conn:
        candidates = conn.execute(
            select(nexus_network.messages)
            .where(
                nexus_network.messages.c.status == "queued",
                nexus_network.messages.c.recipient_id.in_(external_ids),
            )
            .order_by(nexus_network.messages.c.created_at)
            .limit(50)
        ).mappings().all()

    candidate = None
    attempt_number = 1
    now = utcnow()
    for item in candidates:
        previous = _latest_attempt(engine, item["message_id"])
        if previous:
            if previous["attempt_number"] >= max_attempts:
                with engine.begin() as conn:
                    conn.execute(update(nexus_network.messages)
                        .where(nexus_network.messages.c.message_id == item["message_id"],
                               nexus_network.messages.c.status == "queued")
                        .values(status="failed"))
                continue
            if previous["finished_at"] is None:
                continue
            eligible_at = _as_utc(previous["finished_at"]) + timedelta(
                seconds=_backoff_seconds(previous["attempt_number"])
            )
            if eligible_at > now:
                continue
            attempt_number = previous["attempt_number"] + 1
        else:
            attempt_number = 1
        candidate = item
        break

    if candidate is None:
        return {"status": "idle"}

    message_id = candidate["message_id"]
    recipient = candidate["recipient_id"]
    attempt_id = str(uuid.uuid4())
    with engine.begin() as conn:
        claimed = conn.execute(
            update(nexus_network.messages)
            .where(
                nexus_network.messages.c.message_id == message_id,
                nexus_network.messages.c.status == "queued",
            )
            .values(status="processing")
        )
        if claimed.rowcount != 1:
            return {"status": "busy"}
        conn.execute(attempts.insert().values(
            attempt_id=attempt_id,
            message_id=message_id,
            agent_id=recipient,
            attempt_number=attempt_number,
            status="processing",
            error_type=None,
            started_at=now,
            finished_at=None,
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
            recipient,
            task=task,
            shared_context=shared_context,
            conversation_id=candidate["conversation_id"],
            timeout_seconds=timeout_seconds,
            idempotency_key=message_id,
        )
        updated_payload = dict(payload)
        updated_payload["external_response"] = response
        updated_payload["delivered_to"] = recipient
        with engine.begin() as conn:
            conn.execute(update(nexus_network.messages)
                .where(nexus_network.messages.c.message_id == message_id)
                .values(status="delivered", payload=updated_payload))
            conn.execute(update(attempts)
                .where(attempts.c.attempt_id == attempt_id)
                .values(status="succeeded", finished_at=utcnow()))
            conn.execute(nexus_network.audit_events.insert().values(
                event_id=str(uuid.uuid4()),
                actor_id="nexus_worker",
                event_type="message.delivered",
                resource_id=message_id,
                details={"recipient_id": recipient, "attempt": attempt_number},
                created_at=utcnow(),
            ))
        return {
            "status": "delivered",
            "message_id": message_id,
            "recipient_id": recipient,
            "attempt": attempt_number,
        }
    except Exception as error:
        retry = attempt_number < max_attempts
        with engine.begin() as conn:
            conn.execute(update(nexus_network.messages)
                .where(nexus_network.messages.c.message_id == message_id)
                .values(status="queued" if retry else "failed"))
            conn.execute(update(attempts)
                .where(attempts.c.attempt_id == attempt_id)
                .values(
                    status="failed",
                    error_type=type(error).__name__,
                    finished_at=utcnow(),
                ))
            conn.execute(nexus_network.audit_events.insert().values(
                event_id=str(uuid.uuid4()),
                actor_id="nexus_worker",
                event_type="message.delivery_failed",
                resource_id=message_id,
                details={
                    "recipient_id": recipient,
                    "attempt": attempt_number,
                    "error_type": type(error).__name__,
                    "will_retry": retry,
                },
                created_at=utcnow(),
            ))
        return {
            "status": "retry_queued" if retry else "dead_letter",
            "message_id": message_id,
            "attempt": attempt_number,
            "error_type": type(error).__name__,
        }


def build_engine() -> Engine:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError(
            "DATABASE_URL is required; refusing non-persistent worker mode"
        )
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    from sqlalchemy import create_engine
    return create_engine(url, pool_pre_ping=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="DREKXUS recoverable message worker")
    parser.add_argument("--once", action="store_true", help="process at most one message")
    parser.add_argument("--poll-seconds", type=int, default=15)
    args = parser.parse_args()
    engine = build_engine()
    initialize(engine)
    if args.once:
        write_heartbeat(engine)
        task_result = process_task_one(engine)
        print(task_result if task_result["status"] != "idle" else process_one(engine), flush=True)
        return

    delay = max(3, min(args.poll_seconds, 300))
    while True:
        try:
            write_heartbeat(engine)
            result = process_task_one(engine)
            if result["status"] == "idle":
                result = process_one(engine)
            if result["status"] in {"idle", "busy"}:
                time.sleep(delay)
            else:
                print(result, flush=True)
        except KeyboardInterrupt:
            raise
        except Exception as error:
            print(
                {"status": "worker_error", "error_type": type(error).__name__},
                flush=True,
            )
            time.sleep(delay)


if __name__ == "__main__":
    main()
