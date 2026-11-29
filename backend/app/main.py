"""Treewalk FastAPI application."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import exporters, repository, snapshots
from .auth import AuthUser, require_admin, require_editor, require_super_admin, require_viewer
from .config import Settings, get_settings
from .dates import clean_raw_date, date_to_sort_key
from .db import get_db, run_migrations
from .importers.bundle import import_uploaded_bytes
from .schemas import (
    AddChildRequest,
    AlternateNameCreate,
    AuthMeResponse,
    EventCreate,
    EventUpdate,
    FamilyCreate,
    FamilyUpdate,
    LabelCreate,
    NoteCreate,
    PersonCreate,
    PersonLinkCreate,
    PersonUpdate,
    QuickRelationRequest,
    SnapshotCreate,
    TreeSettingsUpdate,
    UserPreassignCreate,
    UserRoleUpdate,
)

SAFE_IMAGE_MIMES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
SAFE_SERVE_MIMES = SAFE_IMAGE_MIMES | {"application/pdf"}
UPLOAD_CHUNK_SIZE = 64 * 1024
SINGLETON_PERSON_EVENTS = {"BIRT", "DEAT", "BURI", "CREM"}

EVENT_NAMES = {
    "BIRT": "Birth",
    "DEAT": "Death",
    "CHR": "Christening",
    "BAPM": "Baptism",
    "BURI": "Burial",
    "CREM": "Cremation",
    "RESI": "Residence",
    "OCCU": "Occupation",
    "GRAD": "Graduation",
    "CENS": "Census",
    "MARR": "Marriage",
    "DIV": "Divorce",
    "ENGA": "Engagement",
    "ADOP": "Adoption",
    "IMMI": "Immigration",
    "EMIG": "Emigration",
    "RETI": "Retirement",
    "EVEN": "Event",
}


def _event_summary(
    event_type: str,
    subject_name: str = "",
    date_raw: str = "",
    place: str = "",
    custom_label: str = "",
) -> str:
    etype = event_type.upper()
    label = (
        custom_label.strip()
        if etype == "EVEN" and custom_label.strip()
        else EVENT_NAMES.get(etype, etype)
    )
    head = f"{label} for {subject_name}" if subject_name else label
    details = ", ".join(p for p in (date_raw.strip(), place.strip()) if p)
    return f"{head} ({details})" if details else head


def _sniff_media_type(data: bytes) -> tuple[str, str] | None:
    """Detect and validate media MIME type & canonical extension strictly from magic bytes."""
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


async def _read_upload_limited(upload: UploadFile, max_bytes: int) -> bytes:
    """Stream an UploadFile in chunks and abort immediately if it exceeds max_bytes."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Uploaded file exceeds size limit ({max_bytes // (1024 * 1024)} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        cfg.media_dir.mkdir(parents=True, exist_ok=True)
        run_migrations(cfg.db_path, cfg.migrations_dir)
        yield

    app = FastAPI(
        title="Treewalk",
        description="Open-source self-hosted family tree web app",
        version="1.0.0",
        lifespan=lifespan,
    )

    def _cfg() -> Settings:
        return cfg

    # Override dependency so tests can inject custom Settings
    app.dependency_overrides[get_settings] = _cfg

    # ------------------------------------------------------------------
    # Health & Auth
    # ------------------------------------------------------------------
    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/auth/me", response_model=AuthMeResponse)
    def auth_me(user: AuthUser = Depends(require_viewer)) -> AuthMeResponse:
        return AuthMeResponse(
            email=user.email,
            display_name=user.display_name,
            roles=list(user.roles),
            app_role=user.app_role,
            primary_role=user.primary_role,
            is_founder=user.is_founder,
            can_view=user.can_view,
            can_edit=user.can_edit,
            can_admin=user.can_admin,
            can_manage_users=user.can_manage_users,
            auth_mode=user.auth_mode,
        )

    # ------------------------------------------------------------------
    # Internal RBAC User & Role Management (Founder / Super Admin)
    # ------------------------------------------------------------------
    @app.get("/api/users")
    def list_users(
        _user: AuthUser = Depends(require_super_admin),
        s: Settings = Depends(get_settings),
    ) -> list[dict[str, Any]]:
        with get_db(s) as conn:
            rows = conn.execute(
                "SELECT * FROM app_users ORDER BY last_seen_at DESC, email ASC"
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                hl_roles = [x.strip() for x in (d["homelab_roles"] or "").split(",") if x.strip()]
                d["homelab_roles_list"] = hl_roles
                d["is_founder"] = "founder" in hl_roles
                out.append(d)
            return out

    @app.post("/api/users", status_code=status.HTTP_201_CREATED)
    def preassign_user_role(
        body: UserPreassignCreate,
        user: AuthUser = Depends(require_super_admin),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        email = body.email.strip().lower()
        if "@" not in email:
            raise HTTPException(status_code=400, detail="Valid email address required")
        with get_db(s) as conn:
            existing = conn.execute(
                "SELECT * FROM app_users WHERE email = ?", (email,)
            ).fetchone()
            if existing and "founder" in (existing["homelab_roles"] or "").split(","):
                raise HTTPException(
                    status_code=400, detail="Founder role is immutable and cannot be changed"
                )
            before = {"app_role": existing["app_role"]} if existing else None
            conn.execute(
                """
                INSERT INTO app_users (email, display_name, app_role, updated_by)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    app_role = excluded.app_role,
                    display_name = CASE WHEN excluded.display_name != '' THEN excluded.display_name ELSE app_users.display_name END,
                    updated_by = excluded.updated_by,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                """,
                (email, body.display_name.strip() or email.split("@")[0], body.app_role, user.email),
            )
            repository.log_audit(
                conn,
                user.email,
                "role_change",
                "user",
                email,
                f"Assigned role '{body.app_role}' to {email}",
                before=before,
                after={"app_role": body.app_role},
            )
            row = conn.execute("SELECT * FROM app_users WHERE email = ?", (email,)).fetchone()
            d = dict(row)
            hl_roles = [x.strip() for x in (d["homelab_roles"] or "").split(",") if x.strip()]
            d["homelab_roles_list"] = hl_roles
            d["is_founder"] = "founder" in hl_roles
            return d

    @app.put("/api/users/{email}/role")
    def update_user_role(
        email: str,
        body: UserRoleUpdate,
        user: AuthUser = Depends(require_super_admin),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        target_email = email.strip().lower()
        with get_db(s) as conn:
            existing = conn.execute(
                "SELECT * FROM app_users WHERE email = ?", (target_email,)
            ).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="User not found")
            hl_roles = [x.strip() for x in (existing["homelab_roles"] or "").split(",") if x.strip()]
            if "founder" in hl_roles:
                raise HTTPException(
                    status_code=400, detail="Founder role is immutable and cannot be changed"
                )
            if target_email == user.email and not user.is_founder and body.app_role != "super_admin":
                raise HTTPException(
                    status_code=400, detail="You cannot demote your own Super Admin role"
                )
            before = {"app_role": existing["app_role"]}
            conn.execute(
                """
                UPDATE app_users
                SET app_role = ?, updated_by = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                WHERE email = ?
                """,
                (body.app_role, user.email, target_email),
            )
            repository.log_audit(
                conn,
                user.email,
                "role_change",
                "user",
                target_email,
                f"Changed {target_email} role from '{existing['app_role']}' to '{body.app_role}'",
                before=before,
                after={"app_role": body.app_role},
            )
            row = conn.execute(
                "SELECT * FROM app_users WHERE email = ?", (target_email,)
            ).fetchone()
            d = dict(row)
            d["homelab_roles_list"] = hl_roles
            d["is_founder"] = False
            return d

    # ------------------------------------------------------------------
    # Stats, Settings & Audit
    # ------------------------------------------------------------------
    @app.get("/api/stats")
    def stats(
        _user: AuthUser = Depends(require_viewer),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            return repository.get_stats(conn)

    @app.put("/api/settings")
    def update_settings(
        body: TreeSettingsUpdate,
        user: AuthUser = Depends(require_admin),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            conn.execute(
                """
                INSERT INTO tree_metadata (key, value) VALUES ('tree_name', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                """,
                (body.tree_name.strip(),),
            )
            if body.root_person_id is not None:
                conn.execute("UPDATE persons SET is_root = 0")
                if body.root_person_id:
                    conn.execute(
                        "UPDATE persons SET is_root = 1 WHERE id = ?", (body.root_person_id,)
                    )
            repository.log_audit(conn, user.email, "update", "settings", "", body.tree_name)
            return repository.get_stats(conn)

    @app.get("/api/audit")
    def list_audit(
        limit: int = Query(100, ge=1, le=500),
        offset: int = Query(0, ge=0),
        entity_type: str = Query(default=""),
        actor_email: str = Query(default=""),
        action: str = Query(default=""),
        _user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        where: list[str] = []
        params: list[Any] = []
        if entity_type.strip():
            where.append("entity_type = ?")
            params.append(entity_type.strip())
        if actor_email.strip():
            where.append("actor_email LIKE ? COLLATE NOCASE")
            params.append(f"%{actor_email.strip()}%")
        if action.strip():
            where.append("action = ?")
            params.append(action.strip())
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        with get_db(s) as conn:
            total = conn.execute(
                f"SELECT COUNT(*) FROM audit_log {where_sql}", params
            ).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM audit_log {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
            return {"total": total, "items": [dict(r) for r in rows]}

    # ------------------------------------------------------------------
    # Snapshots & Rollback
    # ------------------------------------------------------------------
    @app.get("/api/snapshots")
    def list_snapshots(
        _user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> list[dict[str, Any]]:
        with get_db(s) as conn:
            return snapshots.list_snapshots(conn)

    @app.post("/api/snapshots", status_code=status.HTTP_201_CREATED)
    def create_snapshot(
        body: SnapshotCreate,
        user: AuthUser = Depends(require_admin),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            return snapshots.create_snapshot(
                conn=conn,
                data_dir=s.data_dir,
                actor_email=user.email,
                label=body.label,
                trigger_type="manual",
            )

    @app.post("/api/snapshots/{snapshot_id}/restore")
    def restore_snapshot(
        snapshot_id: str,
        user: AuthUser = Depends(require_admin),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        try:
            with get_db(s) as conn:
                return snapshots.restore_snapshot(
                    conn=conn,
                    data_dir=s.data_dir,
                    snapshot_id=snapshot_id,
                    actor_email=user.email,
                )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/snapshots/{snapshot_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_snapshot(
        snapshot_id: str,
        user: AuthUser = Depends(require_admin),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            ok = snapshots.delete_snapshot(conn, s.data_dir, snapshot_id, user.email)
            if not ok:
                raise HTTPException(status_code=404, detail="Snapshot not found")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------
    # Tree Graph & Relationship Finder
    # ------------------------------------------------------------------
    @app.get("/api/tree")
    def get_tree(
        root_id: str | None = Query(default=None),
        ancestors: int = Query(default=3, ge=0, le=8),
        descendants: int = Query(default=2, ge=0, le=8),
        full: bool = Query(default=False),
        expand: str = Query(default=""),
        _user: AuthUser = Depends(require_viewer),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        expand_ids = [x.strip() for x in expand.split(",") if x.strip()]
        with get_db(s) as conn:
            return repository.get_tree_graph(
                conn,
                root_id=root_id,
                ancestors=ancestors,
                descendants=descendants,
                full=full,
                expand_ids=expand_ids,
            )

    @app.get("/api/relationships/path")
    def relationship_path(
        person_a: str = Query(...),
        person_b: str = Query(...),
        _user: AuthUser = Depends(require_viewer),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            return repository.find_relationship(conn, person_a, person_b)

    # ------------------------------------------------------------------
    # Persons CRUD
    # ------------------------------------------------------------------
    @app.get("/api/persons")
    def list_persons(
        q: str = Query(default=""),
        surname: str = Query(default=""),
        label_id: str = Query(default=""),
        has_photo: bool | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        _user: AuthUser = Depends(require_viewer),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            return repository.list_persons(
                conn,
                q=q,
                surname=surname,
                label_id=label_id,
                has_photo=has_photo,
                limit=limit,
                offset=offset,
            )

    @app.post("/api/persons", status_code=status.HTTP_201_CREATED)
    def create_person(
        body: PersonCreate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            return repository.create_person(conn, body.model_dump(), user.email)

    @app.get("/api/persons/{person_id}")
    def get_person(
        person_id: str,
        _user: AuthUser = Depends(require_viewer),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            detail = repository.get_person_detail(conn, person_id)
            if not detail:
                raise HTTPException(status_code=404, detail="Person not found")
            return detail

    @app.put("/api/persons/{person_id}")
    def update_person(
        person_id: str,
        body: PersonUpdate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            updates = body.model_dump(exclude_unset=True)
            if updates.get("is_living") is True:
                has_deat = conn.execute(
                    "SELECT 1 FROM events WHERE person_id = ? AND event_type = 'DEAT' LIMIT 1",
                    (person_id,),
                ).fetchone()
                if has_deat:
                    updates["is_living"] = False
            detail = repository.update_person(conn, person_id, updates, user.email)
            if not detail:
                raise HTTPException(status_code=404, detail="Person not found")
            return detail

    @app.get("/api/persons/{person_id}/delete-impact")
    def person_delete_impact(
        person_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            try:
                return repository.analyze_removal_impact(conn, "person", person_id)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/persons/{person_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_person(
        person_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            try:
                ok = repository.delete_person(conn, person_id, user.email)
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            if not ok:
                raise HTTPException(status_code=404, detail="Person not found")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------
    # Quick Relative Linking (Add Parent / Spouse / Child)
    # ------------------------------------------------------------------
    @app.post("/api/persons/{person_id}/relatives", status_code=status.HTTP_201_CREATED)
    def add_relative(
        person_id: str,
        body: QuickRelationRequest,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            anchor = conn.execute("SELECT * FROM persons WHERE id = ?", (person_id,)).fetchone()
            if not anchor:
                raise HTTPException(status_code=404, detail="Person not found")

            if body.existing_person_id:
                rel_row = conn.execute(
                    "SELECT id FROM persons WHERE id = ?", (body.existing_person_id,)
                ).fetchone()
                if not rel_row:
                    raise HTTPException(status_code=404, detail="Target person not found")
                target_id = body.existing_person_id
            elif body.new_person:
                created = repository.create_person(
                    conn, body.new_person.model_dump(), user.email
                )
                target_id = created["id"]
            else:
                raise HTTPException(
                    status_code=400, detail="Provide existing_person_id or new_person"
                )

            if target_id == person_id:
                raise HTTPException(status_code=400, detail="Cannot relate a person to themselves")

            if body.relation == "spouse":
                fam = repository.create_family(
                    conn,
                    {"partner1_id": person_id, "partner2_id": target_id},
                    user.email,
                )
                return {"family": fam, "person": repository.get_person_detail(conn, person_id)}

            if body.relation == "child":
                fid = body.family_id
                if not fid:
                    existing_fam = conn.execute(
                        "SELECT id FROM families WHERE partner1_id = ? OR partner2_id = ? LIMIT 1",
                        (person_id, person_id),
                    ).fetchone()
                    if existing_fam:
                        fid = existing_fam["id"]
                    else:
                        fam = repository.create_family(
                            conn, {"partner1_id": person_id}, user.email
                        )
                        fid = fam["id"]
                conn.execute(
                    "INSERT OR IGNORE INTO family_children (family_id, child_id) VALUES (?, ?)",
                    (fid, target_id),
                )
                repository.log_audit(conn, user.email, "link_child", "family", fid, target_id)
                return {
                    "family": repository.get_family_detail(conn, fid),
                    "person": repository.get_person_detail(conn, person_id),
                }

            # relation == "parent"
            existing_famc = conn.execute(
                """
                SELECT f.id, f.partner1_id, f.partner2_id
                FROM family_children fc
                JOIN families f ON f.id = fc.family_id
                WHERE fc.child_id = ?
                LIMIT 1
                """,
                (person_id,),
            ).fetchone()
            if existing_famc and (
                existing_famc["partner1_id"] is None or existing_famc["partner2_id"] is None
            ):
                fid = existing_famc["id"]
                if existing_famc["partner1_id"] is None:
                    conn.execute(
                        "UPDATE families SET partner1_id = ? WHERE id = ?", (target_id, fid)
                    )
                else:
                    conn.execute(
                        "UPDATE families SET partner2_id = ? WHERE id = ?", (target_id, fid)
                    )
                repository.log_audit(conn, user.email, "link_parent", "family", fid, target_id)
            else:
                fam = repository.create_family(
                    conn,
                    {"partner1_id": target_id, "child_ids": [person_id]},
                    user.email,
                )
                fid = fam["id"]

            return {
                "family": repository.get_family_detail(conn, fid),
                "person": repository.get_person_detail(conn, person_id),
            }

    # ------------------------------------------------------------------
    # Person Events, Alternate Names, Notes, Labels
    # ------------------------------------------------------------------
    @app.post("/api/persons/{person_id}/events", status_code=status.HTTP_201_CREATED)
    def add_person_event(
        person_id: str,
        body: EventCreate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            person_row = conn.execute("SELECT * FROM persons WHERE id = ?", (person_id,)).fetchone()
            if not person_row:
                raise HTTPException(status_code=404, detail="Person not found")
            ev_id = repository.new_id("ev_")
            raw_date = clean_raw_date(body.date_raw)
            etype = body.event_type.strip().upper()
            place = body.place.strip()
            desc = body.description.strip()
            val = body.value.strip()
            cause = body.cause.strip()
            if etype in SINGLETON_PERSON_EVENTS:
                dup = conn.execute(
                    "SELECT 1 FROM events WHERE person_id = ? AND event_type = ? LIMIT 1",
                    (person_id, etype),
                ).fetchone()
                if dup:
                    label = EVENT_NAMES.get(etype, etype)
                    raise HTTPException(
                        status_code=400,
                        detail=f"This person already has a {label} event. Edit the existing event instead.",
                    )
            if etype == "EVEN" and not val:
                raise HTTPException(
                    status_code=400,
                    detail="Please provide a custom label for a generic Event.",
                )
            conn.execute(
                """
                INSERT INTO events (id, person_id, event_type, date_raw, date_sort, place, description, value, cause)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev_id,
                    person_id,
                    etype,
                    raw_date,
                    date_to_sort_key(raw_date),
                    place,
                    desc,
                    val,
                    cause,
                ),
            )
            if etype == "DEAT":
                conn.execute("UPDATE persons SET is_living = 0 WHERE id = ?", (person_id,))
            person_name = repository.format_full_name(person_row)
            repository.log_audit(
                conn,
                user.email,
                "create",
                "event",
                ev_id,
                _event_summary(etype, person_name, raw_date, place, custom_label=val),
                after={
                    "person": person_name,
                    "event_type": etype,
                    "label": val,
                    "date_raw": raw_date,
                    "place": place,
                    "description": desc,
                    "cause": cause,
                },
            )
            row = conn.execute("SELECT * FROM events WHERE id = ?", (ev_id,)).fetchone()
            return dict(row)

    @app.put("/api/events/{event_id}")
    def update_event(
        event_id: str,
        body: EventUpdate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Event not found")
            subject_name = ""
            if row["person_id"]:
                prow = conn.execute("SELECT * FROM persons WHERE id = ?", (row["person_id"],)).fetchone()
                if prow:
                    subject_name = repository.format_full_name(prow)
            before_state = {
                "person": subject_name,
                "event_type": row["event_type"],
                "date_raw": row["date_raw"],
                "place": row["place"],
                "description": row["description"],
                "cause": row["cause"],
            }
            data = body.model_dump(exclude_unset=True)
            next_type = (
                data["event_type"].strip().upper()
                if data.get("event_type") is not None
                else row["event_type"]
            )
            next_val = (
                data["value"].strip()
                if data.get("value") is not None
                else row["value"]
            )
            if row["person_id"] and next_type in SINGLETON_PERSON_EVENTS:
                dup = conn.execute(
                    "SELECT 1 FROM events WHERE person_id = ? AND event_type = ? AND id != ? LIMIT 1",
                    (row["person_id"], next_type, event_id),
                ).fetchone()
                if dup:
                    label = EVENT_NAMES.get(next_type, next_type)
                    raise HTTPException(
                        status_code=400,
                        detail=f"This person already has a {label} event. Edit the existing event instead.",
                    )
            if next_type == "EVEN" and not next_val:
                raise HTTPException(
                    status_code=400,
                    detail="Please provide a custom label for a generic Event.",
                )
            fields: list[str] = []
            values: list[Any] = []
            for k in ("event_type", "place", "description", "value", "cause"):
                if k in data and data[k] is not None:
                    val = data[k].strip()
                    if k == "event_type":
                        val = val.upper()
                    fields.append(f"{k} = ?")
                    values.append(val)
            if "date_raw" in data and data["date_raw"] is not None:
                raw_date = clean_raw_date(data["date_raw"])
                fields.append("date_raw = ?")
                values.append(raw_date)
                fields.append("date_sort = ?")
                values.append(date_to_sort_key(raw_date))
            if fields:
                fields.append("updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')")
                values.append(event_id)
                conn.execute(f"UPDATE events SET {', '.join(fields)} WHERE id = ?", values)
            updated = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            if fields and updated:
                repository.log_audit(
                    conn,
                    user.email,
                    "update",
                    "event",
                    event_id,
                    _event_summary(
                        updated["event_type"],
                        subject_name,
                        updated["date_raw"],
                        updated["place"],
                        custom_label=updated["value"],
                    ),
                    before=before_state,
                    after={
                        "person": subject_name,
                        "event_type": updated["event_type"],
                        "date_raw": updated["date_raw"],
                        "place": updated["place"],
                        "description": updated["description"],
                        "cause": updated["cause"],
                    },
                )
            return dict(updated)

    @app.delete("/api/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_event(
        event_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Event not found")
            subject_name = ""
            if row["person_id"]:
                prow = conn.execute("SELECT * FROM persons WHERE id = ?", (row["person_id"],)).fetchone()
                if prow:
                    subject_name = repository.format_full_name(prow)
            conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            repository.log_audit(
                conn,
                user.email,
                "delete",
                "event",
                event_id,
                _event_summary(row["event_type"], subject_name, row["date_raw"], row["place"]),
                before={
                    "person": subject_name,
                    "event_type": row["event_type"],
                    "date_raw": row["date_raw"],
                    "place": row["place"],
                    "description": row["description"],
                    "cause": row["cause"],
                },
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/persons/{person_id}/alternate-names", status_code=status.HTTP_201_CREATED)
    def add_alt_name(
        person_id: str,
        body: AlternateNameCreate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            if not conn.execute("SELECT 1 FROM persons WHERE id = ?", (person_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Person not found")
            aid = repository.new_id("an_")
            full = body.full_name.strip() or f"{body.given_name.strip()} {body.surname.strip()}".strip()
            conn.execute(
                """
                INSERT INTO alternate_names (id, person_id, name_type, given_name, surname, full_name)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (aid, person_id, body.name_type.strip(), body.given_name.strip(), body.surname.strip(), full),
            )
            repository.log_audit(conn, user.email, "create", "alternate_name", aid, full)
            return dict(conn.execute("SELECT * FROM alternate_names WHERE id = ?", (aid,)).fetchone())

    @app.delete("/api/alternate-names/{alt_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_alt_name(
        alt_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            res = conn.execute("DELETE FROM alternate_names WHERE id = ?", (alt_id,))
            if res.rowcount == 0:
                raise HTTPException(status_code=404, detail="Alternate name not found")
            repository.log_audit(conn, user.email, "delete", "alternate_name", alt_id, "")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/persons/{person_id}/notes", status_code=status.HTTP_201_CREATED)
    def add_person_note(
        person_id: str,
        body: NoteCreate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            if not conn.execute("SELECT 1 FROM persons WHERE id = ?", (person_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Person not found")
            nid = repository.new_id("nt_")
            conn.execute(
                "INSERT INTO notes (id, entity_type, entity_id, content, is_private) VALUES (?, 'person', ?, ?, ?)",
                (nid, person_id, body.content.strip(), 1 if body.is_private else 0),
            )
            repository.log_audit(conn, user.email, "create", "note", nid, person_id)
            return dict(conn.execute("SELECT * FROM notes WHERE id = ?", (nid,)).fetchone())

    @app.delete("/api/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_note(
        note_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            res = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            if res.rowcount == 0:
                raise HTTPException(status_code=404, detail="Note not found")
            repository.log_audit(conn, user.email, "delete", "note", note_id, "")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/persons/{person_id}/links", status_code=status.HTTP_201_CREATED)
    def add_person_link(
        person_id: str,
        body: PersonLinkCreate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        url = body.url.strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            raise HTTPException(
                status_code=400,
                detail="URL must start with http:// or https://",
            )
        with get_db(s) as conn:
            if not conn.execute("SELECT 1 FROM persons WHERE id = ?", (person_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Person not found")
            lid = repository.new_id("lnk_")
            title = body.title.strip()
            link_type = body.link_type.strip() or "Web Home"
            conn.execute(
                """
                INSERT INTO person_links (id, person_id, url, title, link_type)
                VALUES (?, ?, ?, ?, ?)
                """,
                (lid, person_id, url, title, link_type),
            )
            repository.log_audit(
                conn,
                user.email,
                "create",
                "link",
                lid,
                title or url,
                after={"person_id": person_id, "url": url, "title": title, "link_type": link_type},
            )
            return dict(conn.execute("SELECT * FROM person_links WHERE id = ?", (lid,)).fetchone())

    @app.delete("/api/links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_person_link(
        link_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            row = conn.execute("SELECT * FROM person_links WHERE id = ?", (link_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Link not found")
            conn.execute("DELETE FROM person_links WHERE id = ?", (link_id,))
            repository.log_audit(
                conn,
                user.email,
                "delete",
                "link",
                link_id,
                row["title"] or row["url"],
                before={"url": row["url"], "title": row["title"], "link_type": row["link_type"]},
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------
    # Families CRUD
    # ------------------------------------------------------------------
    @app.post("/api/families", status_code=status.HTTP_201_CREATED)
    def create_family(
        body: FamilyCreate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            return repository.create_family(conn, body.model_dump(), user.email)

    @app.get("/api/families/{family_id}")
    def get_family(
        family_id: str,
        _user: AuthUser = Depends(require_viewer),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            fam = repository.get_family_detail(conn, family_id)
            if not fam:
                raise HTTPException(status_code=404, detail="Family not found")
            return fam

    @app.put("/api/families/{family_id}")
    def update_family(
        family_id: str,
        body: FamilyUpdate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            existing = conn.execute("SELECT * FROM families WHERE id = ?", (family_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Family not found")
            data = body.model_dump(exclude_unset=True)
            fields: list[str] = []
            values: list[Any] = []
            for k in ("partner1_id", "partner2_id", "relationship_type", "notes"):
                if k in data:
                    val = data[k]
                    if isinstance(val, str):
                        val = val.strip() or (None if k.endswith("_id") else "")
                    fields.append(f"{k} = ?")
                    values.append(val)
            if fields:
                fields.append("updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')")
                values.append(family_id)
                conn.execute(f"UPDATE families SET {', '.join(fields)} WHERE id = ?", values)
                repository.log_audit(conn, user.email, "update", "family", family_id, "")
            return repository.get_family_detail(conn, family_id)  # type: ignore[return-value]

    @app.get("/api/families/{family_id}/delete-impact")
    def family_delete_impact(
        family_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            try:
                return repository.analyze_removal_impact(conn, "family", family_id)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/families/{family_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_family(
        family_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            fam = conn.execute(
                "SELECT partner1_id, partner2_id FROM families WHERE id = ?",
                (family_id,),
            ).fetchone()
            if not fam:
                raise HTTPException(status_code=404, detail="Family not found")
            names: list[str] = []
            for pid in (fam["partner1_id"], fam["partner2_id"]):
                if pid:
                    p = conn.execute(
                        "SELECT given_name, surname FROM persons WHERE id = ?",
                        (pid,),
                    ).fetchone()
                    if p:
                        full = f"{p['given_name']} {p['surname']}".strip()
                        if full:
                            names.append(full)
            conn.execute("DELETE FROM families WHERE id = ?", (family_id,))
            repository.log_audit(conn, user.email, "delete", "family", family_id, " & ".join(names))
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/families/{family_id}/children", status_code=status.HTTP_201_CREATED)
    def add_family_child(
        family_id: str,
        body: AddChildRequest,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            if not conn.execute("SELECT 1 FROM families WHERE id = ?", (family_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Family not found")
            if not conn.execute("SELECT 1 FROM persons WHERE id = ?", (body.child_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Child person not found")
            conn.execute(
                """
                INSERT OR REPLACE INTO family_children (family_id, child_id, relationship, birth_order)
                VALUES (?, ?, ?, ?)
                """,
                (family_id, body.child_id, body.relationship.strip(), body.birth_order),
            )
            repository.log_audit(conn, user.email, "link_child", "family", family_id, body.child_id)
            return repository.get_family_detail(conn, family_id)  # type: ignore[return-value]

    @app.get("/api/families/{family_id}/children/{child_id}/unlink-impact")
    def family_child_unlink_impact(
        family_id: str,
        child_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            try:
                return repository.analyze_removal_impact(conn, "family_child", family_id, child_id)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/families/{family_id}/children/{child_id}", status_code=status.HTTP_204_NO_CONTENT)
    def remove_family_child(
        family_id: str,
        child_id: str,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            conn.execute(
                "DELETE FROM family_children WHERE family_id = ? AND child_id = ?",
                (family_id, child_id),
            )
            repository.cleanup_empty_families(conn)
            repository.log_audit(conn, user.email, "unlink_child", "family", family_id, child_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/families/{family_id}/events", status_code=status.HTTP_201_CREATED)
    def add_family_event(
        family_id: str,
        body: EventCreate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            if not conn.execute("SELECT 1 FROM families WHERE id = ?", (family_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Family not found")
            ev_id = repository.new_id("ev_")
            raw_date = clean_raw_date(body.date_raw)
            conn.execute(
                """
                INSERT INTO events (id, family_id, event_type, date_raw, date_sort, place, description, value)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev_id,
                    family_id,
                    body.event_type.strip().upper(),
                    raw_date,
                    date_to_sort_key(raw_date),
                    body.place.strip(),
                    body.description.strip(),
                    body.value.strip(),
                ),
            )
            if body.event_type.strip().upper() == "DIV":
                conn.execute(
                    "UPDATE families SET relationship_type = 'divorced' WHERE id = ?",
                    (family_id,),
                )
            elif body.event_type.strip().upper() == "MARR":
                conn.execute(
                    "UPDATE families SET relationship_type = 'married' WHERE id = ?",
                    (family_id,),
                )
            repository.log_audit(
                conn,
                user.email,
                "create",
                "family_event",
                ev_id,
                _event_summary(body.event_type, "", raw_date, body.place.strip()),
                after={
                    "family_id": family_id,
                    "event_type": body.event_type.strip().upper(),
                    "date_raw": raw_date,
                    "place": body.place.strip(),
                },
            )
            return dict(conn.execute("SELECT * FROM events WHERE id = ?", (ev_id,)).fetchone())

    # ------------------------------------------------------------------
    # Labels
    # ------------------------------------------------------------------
    @app.get("/api/labels")
    def list_labels(
        _user: AuthUser = Depends(require_viewer),
        s: Settings = Depends(get_settings),
    ) -> list[dict[str, Any]]:
        with get_db(s) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM labels ORDER BY name ASC").fetchall()]

    @app.post("/api/labels", status_code=status.HTTP_201_CREATED)
    def create_label(
        body: LabelCreate,
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        with get_db(s) as conn:
            lid = repository.new_id("lbl_")
            conn.execute(
                "INSERT OR IGNORE INTO labels (id, name, color) VALUES (?, ?, ?)",
                (lid, body.name.strip(), body.color.strip()),
            )
            row = conn.execute("SELECT * FROM labels WHERE name = ?", (body.name.strip(),)).fetchone()
            repository.log_audit(conn, user.email, "create", "label", row["id"], row["name"])
            return dict(row)

    @app.post("/api/persons/{person_id}/labels/{label_id}", status_code=status.HTTP_204_NO_CONTENT)
    def attach_label(
        person_id: str,
        label_id: str,
        _user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO person_labels (person_id, label_id) VALUES (?, ?)",
                (person_id, label_id),
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.delete("/api/persons/{person_id}/labels/{label_id}", status_code=status.HTTP_204_NO_CONTENT)
    def detach_label(
        person_id: str,
        label_id: str,
        _user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            conn.execute(
                "DELETE FROM person_labels WHERE person_id = ? AND label_id = ?",
                (person_id, label_id),
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------
    # Media Upload & Serving
    # ------------------------------------------------------------------
    @app.post("/api/persons/{person_id}/media", status_code=status.HTTP_201_CREATED)
    async def upload_person_media(
        person_id: str,
        file: UploadFile = File(...),
        title: str = Form(default=""),
        is_primary: bool = Form(default=False),
        user: AuthUser = Depends(require_editor),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        max_bytes = s.max_upload_mb * 1024 * 1024
        payload = await _read_upload_limited(file, max_bytes)
        detected = _sniff_media_type(payload)
        if detected is None:
            raise HTTPException(
                status_code=400,
                detail="Unsupported or invalid media file. Allowed formats: JPEG, PNG, GIF, WebP, PDF.",
            )
        mime, ext = detected

        with get_db(s) as conn:
            if not conn.execute("SELECT 1 FROM persons WHERE id = ?", (person_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Person not found")
            mid = repository.new_id("med_")
            stored = f"{mid}{ext}"
            s.media_dir.mkdir(parents=True, exist_ok=True)
            dst = s.media_dir / stored
            dst.write_bytes(payload)

            conn.execute(
                """
                INSERT INTO media (id, title, filename, mime_type, file_size)
                VALUES (?, ?, ?, ?, ?)
                """,
                (mid, title.strip() or (file.filename or ""), stored, mime, len(payload)),
            )
            if is_primary:
                conn.execute(
                    "UPDATE media_links SET is_primary = 0 WHERE entity_type = 'person' AND entity_id = ?",
                    (person_id,),
                )
            conn.execute(
                """
                INSERT INTO media_links (media_id, entity_type, entity_id, is_primary)
                VALUES (?, 'person', ?, ?)
                """,
                (mid, person_id, 1 if is_primary else 0),
            )
            repository.log_audit(conn, user.email, "upload", "media", mid, stored)
            return {
                "id": mid,
                "title": title.strip() or (file.filename or ""),
                "file_url": f"/api/media/{mid}/file",
                "mime_type": mime,
            }

    @app.get("/api/media/{media_id}/file")
    def get_media_file(
        media_id: str,
        _user: AuthUser = Depends(require_viewer),
        s: Settings = Depends(get_settings),
    ) -> FileResponse:
        with get_db(s) as conn:
            row = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
            if not row or not row["filename"]:
                raise HTTPException(status_code=404, detail="Media not found")
            fpath = (s.media_dir / row["filename"]).resolve()
            if not str(fpath).startswith(str(s.media_dir.resolve())) or not fpath.is_file():
                raise HTTPException(status_code=404, detail="Media file missing on disk")
            stored_mime = (row["mime_type"] or "").lower()
            serve_mime = stored_mime if stored_mime in SAFE_SERVE_MIMES else "application/octet-stream"
            headers = {
                "Cache-Control": "private, max-age=86400",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; sandbox",
            }
            if serve_mime not in SAFE_IMAGE_MIMES:
                headers["Content-Disposition"] = f'attachment; filename="{fpath.name}"'
            return FileResponse(
                path=fpath,
                media_type=serve_mime,
                headers=headers,
            )

    # ------------------------------------------------------------------
    # Import & Export
    # ------------------------------------------------------------------
    @app.post("/api/import")
    async def import_tree(
        file: UploadFile = File(...),
        replace: bool = Form(default=True),
        user: AuthUser = Depends(require_admin),
        s: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        payload = await _read_upload_limited(file, s.max_upload_mb * 1024 * 1024)
        try:
            with get_db(s) as conn:
                existing_people = conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
                if existing_people > 0:
                    snapshots.create_snapshot(
                        conn=conn,
                        data_dir=s.data_dir,
                        actor_email=user.email,
                        label=f"Auto safety snapshot before importing {file.filename or 'upload'}",
                        trigger_type="auto_pre_import",
                    )
                return import_uploaded_bytes(
                    conn=conn,
                    filename=file.filename or "upload.ged",
                    payload=payload,
                    media_dir=s.media_dir,
                    actor_email=user.email,
                    replace=replace,
                )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/export/{fmt}")
    def export_tree(
        fmt: str,
        _user: AuthUser = Depends(require_viewer),
        s: Settings = Depends(get_settings),
    ) -> Response:
        with get_db(s) as conn:
            if fmt == "gedcom551":
                content = exporters.export_gedcom(conn, version="5.5.1")
                return PlainTextResponse(
                    content,
                    media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="treewalk-gedcom-5.5.1.ged"'},
                )
            if fmt == "gedcom7":
                content = exporters.export_gedcom(conn, version="7.0")
                return PlainTextResponse(
                    content,
                    media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="treewalk-gedcom-7.0.ged"'},
                )
            if fmt == "gedcom7-zip":
                archive = exporters.export_gedcom_zip(conn, s.media_dir, version="7.0")
                return Response(
                    content=archive,
                    media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="treewalk-gedcom-7.0.gdz"'},
                )
            if fmt == "gedcom551-zip":
                archive = exporters.export_gedcom_zip(conn, s.media_dir, version="5.5.1")
                return Response(
                    content=archive,
                    media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="treewalk-gedcom-5.5.1.zip"'},
                )
            if fmt == "gramps":
                content = exporters.export_gramps_xml(conn)
                return Response(
                    content=content.encode("utf-8"),
                    media_type="application/xml; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="treewalk.gramps"'},
                )
            if fmt == "gedcomx":
                content = exporters.export_gedcomx_json(conn)
                return Response(
                    content=content.encode("utf-8"),
                    media_type="application/json; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="treewalk-gedcomx.json"'},
                )
            if fmt == "csv":
                content = exporters.export_csv(conn)
                return PlainTextResponse(
                    content,
                    media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="treewalk-individuals.csv"'},
                )
            raise HTTPException(
                status_code=400,
                detail="Unsupported format. Use gedcom551, gedcom551-zip, gedcom7, gedcom7-zip, gramps, gedcomx, or csv.",
            )

    # ------------------------------------------------------------------
    # Frontend SPA static serving (when built dist/ exists)
    # ------------------------------------------------------------------
    if cfg.static_dir.is_dir():
        assets_dir = cfg.static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        index_html = cfg.static_dir / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (cfg.static_dir / full_path).resolve()
            if (
                full_path
                and str(candidate).startswith(str(cfg.static_dir.resolve()))
                and candidate.is_file()
            ):
                return FileResponse(candidate)
            return FileResponse(index_html)

    return app


app = create_app()
