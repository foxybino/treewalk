"""SQLite snapshot creation and transactional rollback engine.

Snapshots copy the live SQLite DB via sqlite3.Connection.backup() (WAL-safe).
Restoring a snapshot:
  1. Automatically creates a safety snapshot ('auto_pre_rollback') first.
  2. Atomically replaces all genealogy tables from the target snapshot while
     preserving `app_users`, `snapshots`, `schema_migrations`, and `audit_log`.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from .repository import log_audit, new_id

GENEALOGY_TABLES_DELETE_ORDER = (
    "person_links",
    "person_labels",
    "labels",
    "source_links",
    "sources",
    "notes",
    "media_links",
    "media",
    "events",
    "family_children",
    "families",
    "alternate_names",
    "persons",
    "tree_metadata",
)

GENEALOGY_TABLES_INSERT_ORDER = (
    "tree_metadata",
    "persons",
    "alternate_names",
    "families",
    "family_children",
    "events",
    "media",
    "media_links",
    "notes",
    "sources",
    "source_links",
    "labels",
    "person_labels",
    "person_links",
)


def snapshots_dir(data_dir: Path) -> Path:
    d = data_dir / "snapshots"
    d.mkdir(parents=True, exist_ok=True)
    return d


def create_snapshot(
    conn: sqlite3.Connection,
    data_dir: Path,
    actor_email: str,
    label: str = "",
    trigger_type: str = "manual",
) -> dict[str, Any]:
    """Create a WAL-safe SQLite snapshot and record its metadata."""
    sid = new_id("snap_")
    sdir = snapshots_dir(data_dir)
    filename = f"{sid}.db"
    dst_path = sdir / filename

    # Flush current transaction state before taking online backup
    conn.commit()
    dst_conn = sqlite3.connect(str(dst_path))
    try:
        conn.backup(dst_conn)
    finally:
        dst_conn.close()

    size_bytes = dst_path.stat().st_size if dst_path.is_file() else 0
    person_count = conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
    family_count = conn.execute("SELECT COUNT(*) FROM families").fetchone()[0]
    event_count = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    clean_label = label.strip() or f"Snapshot ({person_count} people)"
    conn.execute(
        """
        INSERT INTO snapshots (
            id, label, trigger_type, created_by,
            person_count, family_count, event_count, db_filename, size_bytes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            sid,
            clean_label,
            trigger_type,
            actor_email,
            person_count,
            family_count,
            event_count,
            filename,
            size_bytes,
        ),
    )
    log_audit(
        conn,
        actor_email,
        "snapshot",
        "snapshot",
        sid,
        f"Created {trigger_type} snapshot: {clean_label}",
    )
    row = conn.execute("SELECT * FROM snapshots WHERE id = ?", (sid,)).fetchone()
    return dict(row)


def list_snapshots(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM snapshots ORDER BY created_at DESC, rowid DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def restore_snapshot(
    conn: sqlite3.Connection,
    data_dir: Path,
    snapshot_id: str,
    actor_email: str,
) -> dict[str, Any]:
    """Restore genealogy tables from a saved snapshot after creating a pre-rollback safety snapshot."""
    target = conn.execute(
        "SELECT * FROM snapshots WHERE id = ?", (snapshot_id,)
    ).fetchone()
    if not target:
        raise FileNotFoundError("Snapshot not found")

    snap_path = (snapshots_dir(data_dir) / target["db_filename"]).resolve()
    if not snap_path.is_file():
        raise FileNotFoundError("Snapshot database file missing on disk")

    # 1. Create automatic safety snapshot before rolling back
    safety = create_snapshot(
        conn=conn,
        data_dir=data_dir,
        actor_email=actor_email,
        label=f"Auto safety snapshot before restoring '{target['label']}'",
        trigger_type="auto_pre_rollback",
    )

    # 2. Attach snapshot DB and copy genealogy tables inside a single transaction
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("ATTACH DATABASE ? AS snap_src", (str(snap_path),))
        try:
            with conn:
                for table in GENEALOGY_TABLES_DELETE_ORDER:
                    conn.execute(f"DELETE FROM main.{table}")
                for table in GENEALOGY_TABLES_INSERT_ORDER:
                    # Intersect columns so restores remain forward-compatible across migrations
                    main_cols = [
                        r[1]
                        for r in conn.execute(f"PRAGMA main.table_info({table})").fetchall()
                    ]
                    src_cols = {
                        r[1]
                        for r in conn.execute(f"PRAGMA snap_src.table_info({table})").fetchall()
                    }
                    shared = [c for c in main_cols if c in src_cols]
                    if not shared:
                        continue
                    cols_sql = ", ".join(shared)
                    conn.execute(
                        f"INSERT INTO main.{table} ({cols_sql}) SELECT {cols_sql} FROM snap_src.{table}"
                    )
        finally:
            conn.execute("DETACH DATABASE snap_src")
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")

    log_audit(
        conn,
        actor_email,
        "rollback",
        "snapshot",
        snapshot_id,
        f"Restored snapshot '{target['label']}' (safety snapshot: {safety['id']})",
    )
    return {
        "restored_snapshot": dict(target),
        "safety_snapshot": safety,
    }


def delete_snapshot(
    conn: sqlite3.Connection,
    data_dir: Path,
    snapshot_id: str,
    actor_email: str,
) -> bool:
    row = conn.execute("SELECT * FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()
    if not row:
        return False
    snap_path = (snapshots_dir(data_dir) / row["db_filename"]).resolve()
    if snap_path.is_file() and str(snap_path).startswith(str(snapshots_dir(data_dir).resolve())):
        snap_path.unlink(missing_ok=True)
    conn.execute("DELETE FROM snapshots WHERE id = ?", (snapshot_id,))
    log_audit(conn, actor_email, "delete", "snapshot", snapshot_id, row["label"])
    return True
