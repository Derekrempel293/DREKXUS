# NEXUS distributed resource nodes

## Purpose

The node registry is the inventory layer for the larger DREKXUS network. It can describe CPU, GPU, memory, storage, coordinator, edge and cloud resources without assuming that any external provider is already connected.

## Safety and trust boundaries

- A registry record is descriptive metadata, not proof that a machine is reachable or trustworthy.
- Nodes must send authenticated heartbeats through a future adapter before they can be considered live. The current heartbeat function is a database primitive and must only be called behind an authenticated owner or node boundary.
- Remote endpoints must use HTTPS. Do not put API keys, bearer tokens, passwords or private connection strings in node records.
- The default scheduler query has a zero-cost ceiling. Paid capacity is excluded unless a caller deliberately supplies a non-zero ceiling after owner approval.
- A fresh heartbeat and an online status are required; stale or offline nodes are not returned.
- Registration does not execute workloads, install software, create accounts, or provision external compute.

## Node types

| Type | Intended role |
|---|---|
| cpu | General-purpose parallel processing |
| gpu | Model inference, permitted batch experiments |
| memory | Shared knowledge and cache services |
| storage | Checkpoints, datasets and backups |
| coordinator | Scheduling, health and routing |
| edge | Local or user-controlled devices |
| cloud | Provider-hosted compute services |

## Current implementation boundary

nexus_nodes.py stores resource descriptions and filters eligible nodes by type, declared capabilities, heartbeat freshness, currency and maximum hourly cost. It does not launch jobs or establish provider connections. Provider adapters, signed node identity, workload sandboxing, quotas, artifact transfer and failover must be added and tested before remote execution is enabled.

## Tests

Run python -m unittest discover -s tests -v.
