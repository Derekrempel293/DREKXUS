# DREKXUS network bridge setup

This branch adds an opt-in authenticated bridge foundation. It does not claim
MUSE, DINGUS or another service is connected until configured and tested.

## App registration
After engine and app are initialized in app.py, add:
    from nexus_network import create_network_blueprint, initialize_network
    initialize_network(engine)
    app.register_blueprint(create_network_blueprint(engine))

The existing app-wide owner authentication middleware protects these routes.

## Peer configuration
Set NEXUS_PEERS_JSON server-side:
    [{"id":"muse","url":"https://YOUR-MUSE-HOST","secret":"LONG_RANDOM_SECRET"}]
Set NEXUS_INBOUND_SHARED_SECRET to the matching inbound secret on the receiver.
Do not put secrets in Git or browser code. Only HTTPS endpoints are accepted.
Use trusted public hosts and hosting-layer egress allowlists.

## Routes
GET /api/network/status
POST /api/network/agents
POST /api/network/tasks
POST /api/network/tasks/claim
POST /api/network/tasks/<task_id>/complete
POST /api/network/peers/<peer_id>/send
POST /api/network/inbox (HMAC-SHA256, five-minute replay window)

The task queue persists assignments and per-agent counters. Work is claimed
oldest-first; fair distribution requires a scheduler to poll enabled agents at
equal intervals and enforce equal concurrency quotas. This module does not yet
start a background worker or make unsolicited outbound connections.

## Before production activation
Add per-peer key IDs and rotation, PostgreSQL row-lock claim leases, retry and
dead-letter handling, sender-to-key binding, rate limits, capability-aware
routing, egress restrictions, and two-endpoint integration tests. Keep external
spending, production deploys, destructive actions and permission changes under
owner approval.
