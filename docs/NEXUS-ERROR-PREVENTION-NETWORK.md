# NEXUS Error Prevention and Memory Network

This is a fourth cooperating network alongside Intelligence, Automation and Evolution.

## Mission
Make failures useful, searchable and less likely to recur. The network records incidents, groups matching failures, preserves root-cause analysis, stores verified fixes, creates prevention rules and requires regression evidence before a rule becomes active.

## Workflow
1. Capture an error with component, agent, environment, timestamp and redacted context.
2. Generate a stable fingerprint and search prior incidents, lessons and active rules.
3. If a match exists, surface the prior diagnosis and prevention rule before retrying.
4. Diagnose root cause; distinguish confirmed facts from hypotheses.
5. Propose a fix in an isolated branch or sandbox.
6. Run targeted regression tests and broader relevant tests.
7. Save the fix, lesson, test reference and prevention rule.
8. Enable the rule only after verification; otherwise keep it as an unverified hypothesis.
9. Monitor recurrence rates and revise ineffective rules.

## Error categories
- Application exceptions and failed requests
- Provider/API errors, timeouts and rate limits
- Database, migration and memory failures
- Build, deployment and configuration failures
- Agent reasoning/output defects and failed verification
- Security-policy violations and unauthorized action attempts
- Resource exhaustion, GPU/worker failures and queue backlogs

## Non-negotiable safeguards
- Never store passwords, API keys, bearer tokens, private keys or raw credentials in error memory.
- Redact logs before persistence; secret scrubbing is best-effort, not a substitute for safe logging at source.
- Preserve incident history; corrections append new lessons rather than silently erasing prior diagnoses.
- Do not automatically repeat a failed action indefinitely. Use bounded retries, backoff and circuit breakers.
- Never let an agent mark its own fix verified without test evidence from an authorized test runner.
- A prevention rule can block or warn, but must not silently broaden permissions or modify production.
- Owner retains authority over data retention, integrations, destructive remediation and production changes.

## Current implementation status
The accompanying `nexus_error_memory.py` module provides SQLAlchemy tables and functions to record incidents, fingerprint errors, retrieve prior lessons/rules, and save resolutions. It is not yet integrated into the Flask app, migrations, worker, dashboard or deployment. Its secret redaction is best-effort and requires upstream redaction and review.
