"""Bundle Treewalk's Python backend modules + SQL migrations for browser Pyodide execution."""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_APP = ROOT / "backend" / "app"
MIGRATIONS = ROOT / "backend" / "migrations"
OUT_DIR = ROOT / "frontend" / "public" / "pyodide"
OUT_ZIP = OUT_DIR / "treewalk-py.zip"

# Modules needed inside Pyodide (pure stdlib Python + sqlite3 — no FastAPI/uvicorn required)
INCLUDE_APP_FILES = [
    "__init__.py",
    "config.py",
    "dates.py",
    "db.py",
    "repository.py",
    "exporters.py",
    "snapshots.py",
    "importers/__init__.py",
    "importers/gedcom.py",
    "importers/mftpkg.py",
    "importers/bundle.py",
]


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in INCLUDE_APP_FILES:
            src = BACKEND_APP / rel
            if not src.is_file():
                raise FileNotFoundError(f"Missing backend module: {src}")
            zf.write(src, arcname=f"app/{rel}")
        for sql in sorted(MIGRATIONS.glob("*.sql")):
            zf.write(sql, arcname=f"migrations/{sql.name}")
    print(f"Wrote {OUT_ZIP} ({OUT_ZIP.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
