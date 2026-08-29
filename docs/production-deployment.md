# Production Deployment Guide

This project is intended to be used by humans through a public web UI and by agents through a stable JSON API. End users should not install anything; they should open the public URL.

## Target Production Shape

```text
User browser / external agent
        |
        v
HTTPS domain
        |
        v
Caddy / Nginx / Cloudflare reverse proxy
        |
        v
Agent Browser app server
        |
        v
Database + workflow storage + review queue
```

## Current Production-Ready Pieces

- Human web UI at `/` and `/ui`.
- Agent discovery manifest at `/.well-known/agent-browser.json`.
- Versioned API aliases under `/v1`.
- Readiness endpoint at `/v1/ready`.
- Security headers for served responses.
- SQLite persistence with JSON seed import for cases and workflows.
- Workflow candidate submissions with validator and risk scanner.
- Scoped API keys for protected write/review/audit endpoints.
- Human UI access to query, planning, candidate submission, and submission queue.
- Configurable public base URL, CORS origin, request body limit, API key enforcement, and SQLite path.
- Dockerfile, Caddyfile, systemd service template, and `.env.example`.

## Not Yet Production-Complete

These are required before calling this a public multi-user service:

- Full user account lifecycle and OAuth authorization.
- PostgreSQL migration path for public multi-user traffic.
- Full Web review console for approve, reject, request changes, and publish.
- Execution reports and trust score updates from real runs.
- Abuse prevention and rate limits.
- Backups and restore runbook.
- Monitoring and alerting.

## Minimal Public Launch

1. Provision a small VM.
2. Point a domain to the VM.
3. Install Python 3.12 and Caddy.
4. Copy the project to `/opt/agent-browser`.
5. Copy `.env.example` to `.env` and set:

```bash
AGENT_BROWSER_ENV=production
AGENT_BROWSER_PUBLIC_BASE_URL=https://your-domain.example
AGENT_BROWSER_CORS_ORIGIN=https://your-domain.example
AGENT_BROWSER_MAX_BODY_BYTES=1048576
AGENT_BROWSER_DB_PATH=/var/lib/agent-browser/agent_browser.sqlite3
AGENT_BROWSER_REQUIRE_API_KEY=true
```

6. Create a maintainer API key before accepting public writes:

```bash
PYTHONPATH=src python -m agent_browser.cli create-api-key --name maintainer --scope submission:write --scope review:write --scope audit:read --scope draft:write
```

7. Install `deploy/agent-browser.service` as a systemd unit.
8. Install `deploy/Caddyfile` and update the domain/email.
9. Verify:

```bash
curl https://your-domain.example/v1/ready
curl https://your-domain.example/.well-known/agent-browser.json
```

## Container Launch

```bash
docker build -t agent-browser:latest .
docker run --rm -p 8765:8765 --env-file .env agent-browser:latest
```

Put Caddy, Nginx, or Cloudflare in front for HTTPS.

## Launch Gate

Do not open public submissions until all of these pass:

- `/v1/ready` returns healthy counts.
- HTTPS works.
- Public manifest uses the production base URL.
- CORS is restricted to the production origin.
- Request body limit is set.
- Logs are retained.
- Backups are configured.
- Admin review workflow exists.
- High-risk workflow submissions cannot auto-publish.
- SQLite data path is backed up, or PostgreSQL migration is complete.
- `AGENT_BROWSER_REQUIRE_API_KEY=true` is set.
- Submission writes require a key with `submission:write` before opening the service to untrusted public agents.
- Review actions require `review:write`; audit log reads require `audit:read`.
