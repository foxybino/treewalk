"""In-browser Pyodide API router executing Treewalk's real Python/SQLite backend."""

from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path
from typing import Any

from app import exporters, repository, snapshots
from app.dates import clean_raw_date, date_to_sort_key
from app.db import connect, run_migrations
from app.importers.bundle import import_uploaded_bytes
from app.importers.gedcom import import_gedcom

DATA_DIR = Path("/treewalk_data")
DB_PATH = DATA_DIR / "treewalk.db"
MEDIA_DIR = DATA_DIR / "media"
MIGRATIONS_DIR = Path("/treewalk_py/migrations")
DEMO_EMAIL = "demo@treewalk.local"


def init_db(saved_db_bytes: bytes | None = None, demo_ged_text: str = "") -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    if saved_db_bytes:
        DB_PATH.write_bytes(saved_db_bytes)
    run_migrations(DB_PATH, MIGRATIONS_DIR)

    conn = connect(DB_PATH)
    try:
        count = conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
        if count == 0 and demo_ged_text:
            import_gedcom(
                conn=conn,
                gedcom_text=demo_ged_text,
                media_dir=MEDIA_DIR,
                actor_email=DEMO_EMAIL,
                replace=True,
                tree_name="Alder & Holloway Demo Tree",
            )
            # Set Maya Alder as default root so ancestors + descendants are both visible
            maya = conn.execute(
                "SELECT id FROM persons WHERE given_name = 'Maya' LIMIT 1"
            ).fetchone()
            if maya:
                conn.execute("UPDATE persons SET is_root = 1 WHERE id = ?", (maya["id"],))
            conn.commit()
    finally:
        conn.close()


def dump_db_bytes() -> bytes:
    """Checkpoint WAL and return full SQLite DB bytes for IndexedDB persistence."""
    conn = connect(DB_PATH)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        conn.commit()
    finally:
        conn.close()
    return DB_PATH.read_bytes() if DB_PATH.is_file() else b""


def reset_demo(demo_ged_text: str) -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()
    for p in MEDIA_DIR.glob("*"):
        if p.is_file():
            p.unlink()
    init_db(None, demo_ged_text)


def _sniff_media(data: bytes) -> tuple[str, str] | None:
    if data.startswith(b"\xff\xd8\xff"):
        return ("image/jpeg", ".jpg")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ("image/png", ".png")
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ("image/gif", ".gif")
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ("image/webp", ".webp")
    if data.startswith(b"%PDF-"):
        return ("application/pdf", ".pdf")
    return None


def handle_rpc(method: str, params_json: str) -> str:
    """Execute a Treewalk API operation and return JSON {ok, data, mutated} or {ok: False, error}."""
    params = json.loads(params_json) if params_json else {}
    conn: sqlite3.Connection = connect(DB_PATH)
    mutated = False
    try:
        if method == "authMe":
            data: Any = {
                "email": DEMO_EMAIL,
                "display_name": "Demo Editor",
                "roles": ["founder", "admin"],
                "app_role": "default",
                "primary_role": "founder",
                "is_founder": True,
                "can_view": True,
                "can_edit": True,
                "can_admin": True,
                "can_manage_users": False,
                "auth_mode": "pyodide-demo",
            }
        elif method == "stats":
            data = repository.get_stats(conn)
        elif method == "getTree":
            data = repository.get_tree_graph(
                conn,
                root_id=params.get("rootId"),
                ancestors=int(params.get("ancestors", 3)),
                descendants=int(params.get("descendants", 2)),
                full=bool(params.get("full", False)),
                expand_ids=params.get("expandIds") or [],
            )
        elif method == "listPersons":
            data = repository.list_persons(
                conn,
                q=params.get("q", ""),
                surname=params.get("surname", ""),
                label_id=params.get("label_id", ""),
                has_photo=params.get("has_photo"),
                limit=int(params.get("limit", 100)),
                offset=int(params.get("offset", 0)),
            )
        elif method == "getPerson":
            data = repository.get_person_detail(conn, params["id"])
            if not data:
                raise ValueError("Person not found")
        elif method == "createPerson":
            data = repository.create_person(conn, params["payload"], DEMO_EMAIL)
            mutated = True
        elif method == "updatePerson":
            data = repository.update_person(conn, params["id"], params["payload"], DEMO_EMAIL)
            if not data:
                raise ValueError("Person not found")
            mutated = True
        elif method == "deletePerson":
            repository.delete_person(conn, params["id"], DEMO_EMAIL)
            data = None
            mutated = True
        elif method == "addRelative":
            pid = params["personId"]
            body = params["payload"]
            if body.get("existing_person_id"):
                target_id = body["existing_person_id"]
            else:
                created = repository.create_person(conn, body["new_person"], DEMO_EMAIL)
                target_id = created["id"]
            rel = body["relation"]
            if rel == "spouse":
                repository.create_family(conn, {"partner1_id": pid, "partner2_id": target_id}, DEMO_EMAIL)
            elif rel == "child":
                fam = conn.execute(
                    "SELECT id FROM families WHERE partner1_id = ? OR partner2_id = ? LIMIT 1",
                    (pid, pid),
                ).fetchone()
                fid = fam["id"] if fam else repository.create_family(conn, {"partner1_id": pid}, DEMO_EMAIL)["id"]
                conn.execute(
                    "INSERT OR IGNORE INTO family_children (family_id, child_id) VALUES (?, ?)",
                    (fid, target_id),
                )
            else:
                famc = conn.execute(
                    "SELECT f.id, f.partner1_id, f.partner2_id FROM family_children fc JOIN families f ON f.id = fc.family_id WHERE fc.child_id = ? LIMIT 1",
                    (pid,),
                ).fetchone()
                if famc and (famc["partner1_id"] is None or famc["partner2_id"] is None):
                    col = "partner1_id" if famc["partner1_id"] is None else "partner2_id"
                    conn.execute(f"UPDATE families SET {col} = ? WHERE id = ?", (target_id, famc["id"]))
                else:
                    repository.create_family(conn, {"partner1_id": target_id, "child_ids": [pid]}, DEMO_EMAIL)
            data = {"person": repository.get_person_detail(conn, pid)}
            mutated = True
        elif method == "addEvent":
            pid = params["personId"]
            body = params["payload"]
            ev_id = repository.new_id("ev_")
            raw_date = clean_raw_date(body.get("date_raw", ""))
            etype = str(body.get("event_type", "EVEN")).strip().upper()
            val = str(body.get("value", "")).strip()
            if etype in {"BIRT", "DEAT", "BURI", "CREM"}:
                dup = conn.execute(
                    "SELECT 1 FROM events WHERE person_id = ? AND event_type = ? LIMIT 1",
                    (pid, etype),
                ).fetchone()
                if dup:
                    raise ValueError(f"This person already has a {etype} event. Edit the existing event instead.")
            if etype == "EVEN" and not val:
                raise ValueError("Please provide a custom label for a generic Event.")
            conn.execute(
                """
                INSERT INTO events (id, person_id, event_type, date_raw, date_sort, place, description, value, cause)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev_id,
                    pid,
                    etype,
                    raw_date,
                    date_to_sort_key(raw_date),
                    body.get("place", "").strip(),
                    body.get("description", "").strip(),
                    val,
                    body.get("cause", "").strip(),
                ),
            )
            if etype == "DEAT":
                conn.execute("UPDATE persons SET is_living = 0 WHERE id = ?", (pid,))
            prow = conn.execute("SELECT * FROM persons WHERE id = ?", (pid,)).fetchone()
            pname = repository.format_full_name(prow) if prow else pid
            repository.log_audit(conn, DEMO_EMAIL, "create", "event", ev_id, f"{val or etype} for {pname}")
            data = dict(conn.execute("SELECT * FROM events WHERE id = ?", (ev_id,)).fetchone())
            mutated = True
        elif method == "addFamilyEvent":
            fid = params["familyId"]
            body = params["payload"]
            ev_id = repository.new_id("ev_")
            raw_date = clean_raw_date(body.get("date_raw", ""))
            etype = str(body.get("event_type", "MARR")).strip().upper()
            conn.execute(
                """
                INSERT INTO events (id, family_id, event_type, date_raw, date_sort, place, description, value)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev_id,
                    fid,
                    etype,
                    raw_date,
                    date_to_sort_key(raw_date),
                    body.get("place", "").strip(),
                    body.get("description", "").strip(),
                    body.get("value", "").strip(),
                ),
            )
            if etype == "DIV":
                conn.execute("UPDATE families SET relationship_type = 'divorced' WHERE id = ?", (fid,))
            elif etype == "MARR":
                conn.execute("UPDATE families SET relationship_type = 'married' WHERE id = ?", (fid,))
            data = dict(conn.execute("SELECT * FROM events WHERE id = ?", (ev_id,)).fetchone())
            mutated = True
        elif method == "updateEvent":
            ev_id = params["eventId"]
            body = params["payload"]
            fields, vals = [], []
            for k in ("event_type", "place", "description", "value", "cause"):
                if k in body and body[k] is not None:
                    v = str(body[k]).strip()
                    if k == "event_type":
                        v = v.upper()
                    fields.append(f"{k} = ?")
                    vals.append(v)
            if "date_raw" in body and body["date_raw"] is not None:
                rd = clean_raw_date(body["date_raw"])
                fields.extend(["date_raw = ?", "date_sort = ?"])
                vals.extend([rd, date_to_sort_key(rd)])
            if fields:
                vals.append(ev_id)
                conn.execute(f"UPDATE events SET {', '.join(fields)} WHERE id = ?", vals)
            data = dict(conn.execute("SELECT * FROM events WHERE id = ?", (ev_id,)).fetchone())
            mutated = True
        elif method == "deleteEvent":
            conn.execute("DELETE FROM events WHERE id = ?", (params["eventId"],))
            data = None
            mutated = True
        elif method == "addNote":
            nid = repository.new_id("nt_")
            conn.execute(
                "INSERT INTO notes (id, entity_type, entity_id, content) VALUES (?, 'person', ?, ?)",
                (nid, params["personId"], params["content"].strip()),
            )
            data = dict(conn.execute("SELECT * FROM notes WHERE id = ?", (nid,)).fetchone())
            mutated = True
        elif method == "deleteNote":
            conn.execute("DELETE FROM notes WHERE id = ?", (params["noteId"],))
            data = None
            mutated = True
        elif method == "addLink":
            url = params["payload"]["url"].strip()
            if not (url.startswith("http://") or url.startswith("https://")):
                raise ValueError("URL must start with http:// or https://")
            lid = repository.new_id("lnk_")
            conn.execute(
                "INSERT INTO person_links (id, person_id, url, title, link_type) VALUES (?, ?, ?, ?, ?)",
                (lid, params["personId"], url, params["payload"].get("title", "").strip(), params["payload"].get("link_type", "Web Home")),
            )
            data = dict(conn.execute("SELECT * FROM person_links WHERE id = ?", (lid,)).fetchone())
            mutated = True
        elif method == "deleteLink":
            conn.execute("DELETE FROM person_links WHERE id = ?", (params["linkId"],))
            data = None
            mutated = True
        elif method == "personDeleteImpact":
            data = repository.analyze_removal_impact(conn, "person", params["personId"])
        elif method == "familyDeleteImpact":
            data = repository.analyze_removal_impact(conn, "family", params["familyId"])
        elif method == "familyChildUnlinkImpact":
            data = repository.analyze_removal_impact(
                conn, "family_child", params["familyId"], params["childId"]
            )
        elif method == "removeFamilyChild":
            conn.execute(
                "DELETE FROM family_children WHERE family_id = ? AND child_id = ?",
                (params["familyId"], params["childId"]),
            )
            repository.cleanup_empty_families(conn)
            data = None
            mutated = True
        elif method == "deleteFamily":
            conn.execute("DELETE FROM families WHERE id = ?", (params["familyId"],))
            data = None
            mutated = True
        elif method == "uploadPhoto":
            raw = base64.b64decode(params["base64"])
            det = _sniff_media(raw)
            if not det:
                raise ValueError("Unsupported file format (JPEG, PNG, GIF, WebP, PDF only).")
            mime, ext = det
            mid = repository.new_id("med_")
            fname = f"{mid}{ext}"
            (MEDIA_DIR / fname).write_bytes(raw)
            conn.execute(
                "INSERT INTO media (id, title, filename, mime_type, file_size) VALUES (?, ?, ?, ?, ?)",
                (mid, params.get("title", fname), fname, mime, len(raw)),
            )
            if params.get("isPrimary", True):
                conn.execute(
                    "UPDATE media_links SET is_primary = 0 WHERE entity_type = 'person' AND entity_id = ?",
                    (params["personId"],),
                )
            conn.execute(
                "INSERT INTO media_links (media_id, entity_type, entity_id, is_primary) VALUES (?, 'person', ?, ?)",
                (mid, params["personId"], 1 if params.get("isPrimary", True) else 0),
            )
            data = {"id": mid, "file_url": f"data:{mime};base64,{params['base64']}"}
            mutated = True
        elif method == "findRelationship":
            data = repository.find_relationship(conn, params["personA"], params["personB"])
        elif method == "importFile":
            raw = base64.b64decode(params["base64"])
            existing = conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
            if existing > 0:
                snapshots.create_snapshot(
                    conn, DATA_DIR, DEMO_EMAIL, f"Auto safety snapshot before importing {params['filename']}", "auto_pre_import"
                )
            data = import_uploaded_bytes(
                conn=conn,
                filename=params["filename"],
                payload=raw,
                media_dir=MEDIA_DIR,
                actor_email=DEMO_EMAIL,
                replace=bool(params.get("replace", True)),
            )
            mutated = True
        elif method == "exportFormat":
            fmt = params["fmt"]
            if fmt == "gedcom551":
                content = exporters.export_gedcom(conn, "5.5.1").encode("utf-8")
                fname, mime = "treewalk-gedcom-5.5.1.ged", "text/plain"
            elif fmt == "gedcom7":
                content = exporters.export_gedcom(conn, "7.0").encode("utf-8")
                fname, mime = "treewalk-gedcom-7.0.ged", "text/plain"
            elif fmt == "gedcom7-zip":
                content = exporters.export_gedcom_zip(conn, MEDIA_DIR, "7.0")
                fname, mime = "treewalk-gedcom-7.0.gdz", "application/zip"
            elif fmt == "gedcom551-zip":
                content = exporters.export_gedcom_zip(conn, MEDIA_DIR, "5.5.1")
                fname, mime = "treewalk-gedcom-5.5.1.zip", "application/zip"
            elif fmt == "gramps":
                content = exporters.export_gramps_xml(conn).encode("utf-8")
                fname, mime = "treewalk.gramps", "application/xml"
            elif fmt == "gedcomx":
                content = exporters.export_gedcomx_json(conn).encode("utf-8")
                fname, mime = "treewalk-gedcomx.json", "application/json"
            elif fmt == "csv":
                content = exporters.export_csv(conn).encode("utf-8")
                fname, mime = "treewalk-individuals.csv", "text/csv"
            else:
                raise ValueError(f"Unsupported format: {fmt}")
            data = {
                "filename": fname,
                "mime": mime,
                "base64": base64.b64encode(content).decode("ascii"),
            }
        elif method == "listAudit":
            rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 150").fetchall()
            data = {"total": len(rows), "items": [dict(r) for r in rows]}
        elif method == "listSnapshots":
            data = snapshots.list_snapshots(conn)
        elif method == "createSnapshot":
            data = snapshots.create_snapshot(conn, DATA_DIR, DEMO_EMAIL, params.get("label", ""), "manual")
            mutated = True
        elif method == "restoreSnapshot":
            data = snapshots.restore_snapshot(conn, DATA_DIR, params["snapshotId"], DEMO_EMAIL)
            mutated = True
        elif method == "deleteSnapshot":
            snapshots.delete_snapshot(conn, DATA_DIR, params["snapshotId"], DEMO_EMAIL)
            data = None
            mutated = True
        else:
            raise ValueError(f"Unknown demo RPC method: {method}")

        if mutated:
            conn.commit()
        return json.dumps({"ok": True, "data": data, "mutated": mutated})
    except Exception as exc:
        conn.rollback()
        return json.dumps({"ok": False, "error": str(exc)})
    finally:
        conn.close()
