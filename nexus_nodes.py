"""DREKXUS distributed resource-node registry.

This registry records compute, memory, storage, edge, cloud and coordinator
nodes without storing credentials or launching remote workloads. A node is
eligible only while its heartbeat is fresh, its status is online, its declared
capabilities match, and its hourly cost is within the caller's ceiling.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import (
    JSON, Column, DateTime, Float, Integer, MetaData, String, Table, Text,
    select, update,
)
from sqlalchemy.engine import Engine

metadata = MetaData()
VALID_NODE_TYPES = {
    "cpu", "gpu", "memory", "storage", "coordinator", "edge", "cloud"
}
VALID_STATUSES = {"online", "offline", "draining", "disabled"}
nodes = Table(
    "nexus_resource_nodes", metadata,
    Column("node_id", String(120), primary_key=True),
    Column("display_name", String(200), nullable=False),
    Column("node_type", String(32), nullable=False),
    Column("provider", String(100), nullable=False),
    Column("endpoint", Text),
    Column("capabilities", JSON, nullable=False, default=list),
    Column("permissions", JSON, nullable=False, default=list),
    Column("cpu_cores", Integer, nullable=False, default=0),
    Column("memory_gb", Float, nullable=False, default=0),
    Column("gpu_count", Integer, nullable=False, default=0),
    Column("gpu_memory_gb", Float, nullable=False, default=0),
    Column("cost_per_hour", Float, nullable=False, default=0),
    Column("currency", String(3), nullable=False, default="USD"),
    Column("status", String(24), nullable=False, default="offline"),
    Column("trust_level", String(24), nullable=False, default="unverified"),
    Column("last_seen_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def initialize(engine: Engine) -> None:
    metadata.create_all(engine)


def register_node(
    engine: Engine, *, node_id: str, display_name: str, node_type: str,
    provider: str, capabilities: list[str], endpoint: str | None = None,
    permissions: list[str] | None = None, cpu_cores: int = 0,
    memory_gb: float = 0, gpu_count: int = 0, gpu_memory_gb: float = 0,
    cost_per_hour: float = 0, currency: str = "USD",
    trust_level: str = "unverified", status: str = "offline",
) -> None:
    """Register/update descriptive capacity only; never stores API keys or tokens."""
    node_id = str(node_id).strip()
    display_name = str(display_name).strip()
    provider = str(provider).strip()
    node_type = str(node_type).strip().lower()
    status = str(status).strip().lower()
    if not node_id or len(node_id) > 120 or not display_name or len(display_name) > 200:
        raise ValueError("A valid node ID and display name are required")
    if not provider or len(provider) > 100 or node_type not in VALID_NODE_TYPES:
        raise ValueError("A valid provider and supported node type are required")
    if status not in VALID_STATUSES:
        raise ValueError("Unsupported node status")
    if endpoint and not str(endpoint).startswith("https://"):
        raise ValueError("Remote node endpoints must use HTTPS")
    if not isinstance(capabilities, list) or len(capabilities) > 50:
        raise ValueError("Capabilities must be a list of at most 50 items")
    if any(not isinstance(item, str) or not item.strip() or len(item) > 80 for item in capabilities):
        raise ValueError("Each capability must be short non-empty text")
    if not isinstance(permissions or [], list) or len(permissions or []) > 30:
        raise ValueError("Permissions must be a list of at most 30 items")
    cpu_cores, gpu_count = int(cpu_cores), int(gpu_count)
    memory_gb, gpu_memory_gb, cost_per_hour = float(memory_gb), float(gpu_memory_gb), float(cost_per_hour)
    if min(cpu_cores, gpu_count) < 0 or min(memory_gb, gpu_memory_gb, cost_per_hour) < 0:
        raise ValueError("Capacity and cost values cannot be negative")
    currency = str(currency).upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("Currency must be a three-letter code")
    now = utcnow()
    values = {
        "display_name": display_name, "node_type": node_type,
        "provider": provider, "endpoint": endpoint,
        "capabilities": [item.strip().lower() for item in capabilities],
        "permissions": [str(item).strip() for item in (permissions or [])],
        "cpu_cores": cpu_cores, "memory_gb": memory_gb,
        "gpu_count": gpu_count, "gpu_memory_gb": gpu_memory_gb,
        "cost_per_hour": cost_per_hour, "currency": currency,
        "status": status, "trust_level": str(trust_level)[:24],
        "updated_at": now,
    }
    with engine.begin() as conn:
        exists = conn.execute(
            select(nodes.c.node_id).where(nodes.c.node_id == node_id)
        ).first()
        if exists:
            conn.execute(update(nodes).where(nodes.c.node_id == node_id).values(**values))
        else:
            conn.execute(nodes.insert().values(
                node_id=node_id, **values, last_seen_at=None, created_at=now
            ))


def heartbeat(engine: Engine, *, node_id: str, status: str = "online") -> bool:
    """Refresh node liveness; callers must authenticate the node before invoking."""
    status = str(status).strip().lower()
    if status not in VALID_STATUSES:
        raise ValueError("Unsupported node status")
    now = utcnow()
    with engine.begin() as conn:
        result = conn.execute(
            update(nodes).where(nodes.c.node_id == node_id).values(
                status=status, last_seen_at=now, updated_at=now
            )
        )
    return result.rowcount == 1


def eligible_nodes(
    engine: Engine, *, node_type: str | None = None,
    required_capabilities: list[str] | None = None,
    max_cost_per_hour: float = 0, currency: str = "USD",
    heartbeat_ttl_seconds: int = 180,
) -> list[dict[str, Any]]:
    """Return fresh, online nodes that fit capability and cost constraints."""
    if max_cost_per_hour < 0 or heartbeat_ttl_seconds < 1:
        raise ValueError("Cost ceiling and heartbeat lifetime must be non-negative")
    required = {str(item).strip().lower() for item in (required_capabilities or [])}
    cutoff = utcnow() - timedelta(seconds=heartbeat_ttl_seconds)
    with engine.connect() as conn:
        rows = conn.execute(
            select(nodes).where(
                nodes.c.status == "online",
                nodes.c.last_seen_at.is_not(None),
                nodes.c.last_seen_at >= cutoff,
                nodes.c.cost_per_hour <= float(max_cost_per_hour),
                nodes.c.currency == str(currency).upper(),
            )
        ).mappings().all()
    found = []
    for row in rows:
        item = dict(row)
        if node_type and item["node_type"] != node_type:
            continue
        if not required.issubset(set(item.get("capabilities") or [])):
            continue
        found.append(item)
    return sorted(found, key=lambda item: (
        item["cost_per_hour"], -item["gpu_count"], -item["cpu_cores"], item["node_id"]
    ))


def list_nodes(engine: Engine) -> list[dict[str, Any]]:
    """Return the owner-visible node inventory, including offline registrations."""
    with engine.connect() as conn:
        rows = conn.execute(
            select(nodes).order_by(nodes.c.node_type, nodes.c.node_id)
        ).mappings().all()
    return [dict(row) for row in rows]
