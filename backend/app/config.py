"""Runtime configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    db_path: Path
    media_dir: Path
    static_dir: Path
    migrations_dir: Path
    auth_mode: str  # "headers" (production RBAC forward-auth) or "dev" (local dev)
    proxy_secret: str
    member_can_edit: bool
    dev_email: str
    dev_roles: str
    site_url: str
    tree_name: str
    max_upload_mb: int


def get_settings() -> Settings:
    project_root = Path(__file__).resolve().parents[2]
    data_dir = Path(os.environ.get("TREEWALK_DATA_DIR", str(project_root / "data")))
    db_path = Path(os.environ.get("TREEWALK_DB_PATH", str(data_dir / "treewalk.db")))
    media_dir = Path(os.environ.get("TREEWALK_MEDIA_DIR", str(data_dir / "media")))
    static_dir = Path(
        os.environ.get("TREEWALK_STATIC_DIR", str(project_root / "frontend" / "dist"))
    )
    migrations_dir = Path(__file__).resolve().parents[1] / "migrations"

    auth_mode = os.environ.get("TREEWALK_AUTH_MODE", "headers").strip().lower()
    if auth_mode not in ("headers", "dev"):
        auth_mode = "headers"

    return Settings(
        data_dir=data_dir,
        db_path=db_path,
        media_dir=media_dir,
        static_dir=static_dir,
        migrations_dir=migrations_dir,
        auth_mode=auth_mode,
        proxy_secret=os.environ.get("TREEWALK_PROXY_SECRET", "").strip(),
        member_can_edit=_env_bool("TREEWALK_MEMBER_CAN_EDIT", False),
        dev_email=os.environ.get("TREEWALK_DEV_EMAIL", "dev@example.com"),
        dev_roles=os.environ.get("TREEWALK_DEV_ROLES", "founder,admin"),
        site_url=os.environ.get("TREEWALK_SITE_URL", "https://tree.example.com"),
        tree_name=os.environ.get("TREEWALK_TREE_NAME", "Family Tree"),
        max_upload_mb=int(os.environ.get("TREEWALK_MAX_UPLOAD_MB", "100")),
    )
