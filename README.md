# Treewalk

Open-source, self-hosted family tree web application for private self-hosting.

**Try the live browser-only PWA demo (Pyodide + SQLite in WebAssembly):** [`https://foxybino.github.io/treewalk/`](https://foxybino.github.io/treewalk/)
*(Runs 100% locally in your browser — export a `.gdz` / `.ged` backup to keep your changes permanently.)*

## Features

- **Interactive Family Tree**: Pan & zoom hourglass pedigree/descendant viewer with configurable generation depth and one-click re-centering.
- **Fast Search & Directory**: Search across given names, surnames, maiden/alternate names, dates, and places, with surname chips and photo filtering.
- **Full Record & Relationship Editing**: Create, edit, and delete people, life events (birth, death, marriage, residence, occupation, etc.), notes, photos, and family links (add/link parents, spouses, and children).
- **Relationship Finder**: Discover the shortest kinship path between any two people (e.g., *Great-Grandmother*, *2nd Cousin once removed*).
- **Dual Format Import**:
  - **GEDCOM 5.5.1 & 7.0** (`.ged` and `.zip`/`.gdz` archives with media, supporting CRLF, CR, and LF line endings)
  - **MacFamilyTree** (`.mftpkg` Core Data SQLite packages and zipped `.mftpkg.zip` bundles with embedded photos)
- **Standardized Genealogical Exports**:
  - GEDCOM 7.0 (`.ged` and `.gdz` archive with media)
  - GEDCOM 5.5.1 (`.ged` and `.zip` archive with media)
  - Gramps XML 1.7.1 (`.gramps`)
  - GEDCOM-X JSON (`.json`)
  - CSV (`.csv`)
- **Reverse-Proxy Auth Ready**: Consumes reverse-proxy forward-auth headers (`X-Auth-Email`, `X-Auth-User`, `X-Auth-Roles`) and fails closed when identity headers are absent.

## Quick Start (Docker)

```bash
docker compose up --build
```

For local development without a reverse proxy, set `TREEWALK_AUTH_MODE=dev`:

```bash
TREEWALK_AUTH_MODE=dev docker compose up --build
```

Then open `http://localhost:8000`.

## Local Development

### Backend (Python 3.12 + FastAPI + SQLite)

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend
TREEWALK_AUTH_MODE=dev uvicorn app.main:app --reload --port 8000
```

### Seed from CLI (GEDCOM or `.mftpkg`)

```bash
cd backend
python -m app.cli import "/path/to/Family Tree.mftpkg"
# or
python -m app.cli import "/path/to/Family Tree.ged"
```

### Frontend (React + Vite + TypeScript + Tailwind)

```bash
cd frontend
npm install
npm run dev
```

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `TREEWALK_DATA_DIR` | `./data` | Directory for SQLite DB and uploaded media |
| `TREEWALK_AUTH_MODE` | `headers` | `headers` (fail-closed forward-auth) or `dev` (local dev bypass) |
| `TREEWALK_MEMBER_CAN_EDIT` | `false` | Allow `member` role to create/edit records |
| `TREEWALK_SITE_URL` | `https://tree.example.com` | Public base URL |
| `TREEWALK_TREE_NAME` | `Family Tree` | Default tree display title |


