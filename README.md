# Treewalk

Self-hosted family tree web application built with FastAPI, SQLite, and React.

**Live browser demo (Pyodide + SQLite in WebAssembly):** [`https://foxybino.github.io/treewalk/`](https://foxybino.github.io/treewalk/)

## Features

- **Interactive Tree**: Pan, zoom, drag nodes, expand branches inline, and inspect kinship lines.
- **Full Editing**: Manage people, shared marriage/divorce events, life timelines, notes, links, and photos with removal impact checks.
- **Search & Kinship**: Instant search, surname/photo filters, and shortest-path relationship finder.
- **Import / Export**: Import GEDCOM 5.5.1/7.0 (`.ged`, `.zip`, `.gdz`) and MacFamilyTree (`.mftpkg`, `.mftpkg.zip`); export GEDCOM 7.0, GEDCOM 5.5.1, Gramps XML, GEDCOM-X JSON, and CSV.
- **Role-Based Access & History**: Fail-closed reverse-proxy forward-auth, per-user app roles, audit log diffs, and database snapshots/rollback.

## Quick Start

```bash
# Local dev (no reverse proxy required)
TREEWALK_AUTH_MODE=dev docker compose up --build
```

Open `http://localhost:8000`.

### Local Dev (without Docker)

```bash
# Backend
python3 -m venv backend/.venv && source backend/.venv/bin/activate
pip install -r backend/requirements-dev.txt
(cd backend && TREEWALK_AUTH_MODE=dev uvicorn app.main:app --reload --port 8000)

# Frontend
(cd frontend && npm install && npm run dev)
```

### CLI Import

```bash
(cd backend && python -m app.cli import "/path/to/tree.ged") # or .mftpkg
```

## Reverse-Proxy Auth

In production (`TREEWALK_AUTH_MODE=headers`), put Treewalk behind an authenticating reverse proxy (e.g. Nginx, Caddy, Traefik) that forwards:

- `X-Auth-Email` (required; missing header returns `401`)
- `X-Auth-User` (optional display name)
- `X-Auth-Roles` (optional comma-separated roles: `admin`, `editor`, `member`, `viewer`)
- `X-Treewalk-Proxy-Secret` (optional shared secret if `TREEWALK_PROXY_SECRET` is set)

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `TREEWALK_DATA_DIR` | `./data` | SQLite database and uploaded media directory |
| `TREEWALK_AUTH_MODE` | `headers` | `headers` (fail-closed proxy auth) or `dev` (local bypass) |
| `TREEWALK_PROXY_SECRET` | *(empty)* | Optional shared secret required from the reverse proxy |
| `TREEWALK_MEMBER_CAN_EDIT` | `false` | Allow proxy `member` role to edit records |
| `TREEWALK_SITE_URL` | `https://tree.example.com` | Public base URL |
| `TREEWALK_TREE_NAME` | `Family Tree` | Default tree title |
