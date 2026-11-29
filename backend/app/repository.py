"""Database repository: queries, mutations, tree graph extraction, and kinship calculation."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections import deque
from typing import Any

from .dates import clean_raw_date, date_to_sort_key, extract_year


def new_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex[:12]
    return f"{prefix}{raw}" if prefix else raw


def format_full_name(row: sqlite3.Row | dict[str, Any]) -> str:
    parts = [
        (row["name_prefix"] or "").strip(),
        (row["given_name"] or "").strip(),
        (row["middle_name"] or "").strip(),
        (row["surname"] or "").strip(),
        (row["name_suffix"] or "").strip(),
    ]
    joined = " ".join(p for p in parts if p)
    return joined or "Unknown Person"


def log_audit(
    conn: sqlite3.Connection,
    actor_email: str,
    action: str,
    entity_type: str,
    entity_id: str = "",
    summary: str = "",
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_log (actor_email, action, entity_type, entity_id, summary, before_json, after_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor_email,
            action,
            entity_type,
            entity_id,
            summary,
            json.dumps(before, default=str) if before is not None else "",
            json.dumps(after, default=str) if after is not None else "",
        ),
    )


def _person_snapshot_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "given_name": row["given_name"],
        "middle_name": row["middle_name"],
        "surname": row["surname"],
        "name_prefix": row["name_prefix"],
        "name_suffix": row["name_suffix"],
        "sex": row["sex"],
        "is_living": bool(row["is_living"]),
        "is_private": bool(row["is_private"]),
        "is_root": bool(row["is_root"]),
        "familysearch_id": row["familysearch_id"],
        "bio": row["bio"],
    }


def _person_vitals_map(
    conn: sqlite3.Connection, person_ids: list[str]
) -> dict[str, dict[str, str]]:
    if not person_ids:
        return {}
    placeholders = ",".join("?" for _ in person_ids)
    rows = conn.execute(
        f"""
        SELECT person_id, event_type, date_raw, place
        FROM events
        WHERE person_id IN ({placeholders})
          AND event_type IN ('BIRT', 'DEAT', 'CHR', 'BURI')
        ORDER BY date_sort ASC, id ASC
        """,
        person_ids,
    ).fetchall()
    vitals: dict[str, dict[str, str]] = {pid: {} for pid in person_ids}
    for r in rows:
        pid = r["person_id"]
        etype = r["event_type"]
        if etype == "BIRT" and "birth_date" not in vitals[pid]:
            vitals[pid]["birth_date"] = r["date_raw"]
            vitals[pid]["birth_year"] = extract_year(r["date_raw"])
            vitals[pid]["birth_place"] = r["place"]
        elif etype == "DEAT" and "death_date" not in vitals[pid]:
            vitals[pid]["death_date"] = r["date_raw"]
            vitals[pid]["death_year"] = extract_year(r["date_raw"])
            vitals[pid]["death_place"] = r["place"]
            vitals[pid]["has_death"] = "1"
    return vitals


def _primary_photo_map(
    conn: sqlite3.Connection, person_ids: list[str]
) -> dict[str, str]:
    if not person_ids:
        return {}
    placeholders = ",".join("?" for _ in person_ids)
    rows = conn.execute(
        f"""
        SELECT ml.entity_id, m.id AS media_id
        FROM media_links ml
        JOIN media m ON m.id = ml.media_id
        WHERE ml.entity_type = 'person'
          AND ml.entity_id IN ({placeholders})
          AND m.filename != ''
        ORDER BY ml.is_primary DESC, ml.sort_order ASC, m.created_at ASC
        """,
        person_ids,
    ).fetchall()
    result: dict[str, str] = {}
    for r in rows:
        if r["entity_id"] not in result:
            result[r["entity_id"]] = f"/api/media/{r['media_id']}/file"
    return result


def _person_labels_map(
    conn: sqlite3.Connection, person_ids: list[str]
) -> dict[str, list[dict[str, str]]]:
    if not person_ids:
        return {}
    placeholders = ",".join("?" for _ in person_ids)
    rows = conn.execute(
        f"""
        SELECT pl.person_id, l.id, l.name, l.color
        FROM person_labels pl
        JOIN labels l ON l.id = pl.label_id
        WHERE pl.person_id IN ({placeholders})
        ORDER BY l.name ASC
        """,
        person_ids,
    ).fetchall()
    result: dict[str, list[dict[str, str]]] = {pid: [] for pid in person_ids}
    for r in rows:
        result[r["person_id"]].append(
            {"id": r["id"], "name": r["name"], "color": r["color"]}
        )
    return result


def serialize_person_summaries(
    conn: sqlite3.Connection, rows: list[sqlite3.Row]
) -> list[dict[str, Any]]:
    ids = [r["id"] for r in rows]
    vitals = _person_vitals_map(conn, ids)
    photos = _primary_photo_map(conn, ids)
    labels = _person_labels_map(conn, ids)
    out = []
    for r in rows:
        pid = r["id"]
        v = vitals.get(pid, {})
        out.append(
            {
                "id": pid,
                "gedcom_id": r["gedcom_id"],
                "given_name": r["given_name"],
                "middle_name": r["middle_name"],
                "surname": r["surname"],
                "name_prefix": r["name_prefix"],
                "name_suffix": r["name_suffix"],
                "full_name": format_full_name(r),
                "sex": r["sex"],
                "is_living": bool(r["is_living"]),
                "is_private": bool(r["is_private"]),
                "is_root": bool(r["is_root"]),
                "birth_date": v.get("birth_date", ""),
                "birth_year": v.get("birth_year", ""),
                "birth_place": v.get("birth_place", ""),
                "death_date": v.get("death_date", ""),
                "death_year": v.get("death_year", ""),
                "death_place": v.get("death_place", ""),
                "has_death": v.get("has_death") == "1",
                "photo_url": photos.get(pid),
                "labels": labels.get(pid, []),
            }
        )
    return out


def list_persons(
    conn: sqlite3.Connection,
    q: str = "",
    surname: str = "",
    label_id: str = "",
    has_photo: bool | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    where: list[str] = []
    params: list[Any] = []

    if q.strip():
        like = f"%{q.strip()}%"
        where.append(
            """(
                p.given_name LIKE ? COLLATE NOCASE
                OR p.middle_name LIKE ? COLLATE NOCASE
                OR p.surname LIKE ? COLLATE NOCASE
                OR (p.given_name || ' ' || p.surname) LIKE ? COLLATE NOCASE
                OR (p.given_name || ' ' || p.middle_name || ' ' || p.surname) LIKE ? COLLATE NOCASE
                OR EXISTS (
                    SELECT 1 FROM alternate_names an
                    WHERE an.person_id = p.id
                      AND (an.full_name LIKE ? COLLATE NOCASE OR an.surname LIKE ? COLLATE NOCASE OR an.given_name LIKE ? COLLATE NOCASE)
                )
                OR EXISTS (
                    SELECT 1 FROM events e
                    WHERE e.person_id = p.id
                      AND (e.place LIKE ? COLLATE NOCASE OR e.date_raw LIKE ? COLLATE NOCASE)
                )
            )"""
        )
        params.extend([like] * 10)

    if surname.strip():
        where.append("p.surname = ? COLLATE NOCASE")
        params.append(surname.strip())

    if label_id.strip():
        where.append(
            "EXISTS (SELECT 1 FROM person_labels pl WHERE pl.person_id = p.id AND pl.label_id = ?)"
        )
        params.append(label_id.strip())

    if has_photo is True:
        where.append(
            """EXISTS (
                SELECT 1 FROM media_links ml JOIN media m ON m.id = ml.media_id
                WHERE ml.entity_type = 'person' AND ml.entity_id = p.id AND m.filename != ''
            )"""
        )

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(
        f"SELECT COUNT(*) FROM persons p {where_sql}", params
    ).fetchone()[0]

    rows = conn.execute(
        f"""
        SELECT p.*
        FROM persons p
        {where_sql}
        ORDER BY p.surname COLLATE NOCASE ASC, p.given_name COLLATE NOCASE ASC
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": serialize_person_summaries(conn, rows),
    }


def get_person_detail(conn: sqlite3.Connection, person_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM persons WHERE id = ?", (person_id,)).fetchone()
    if not row:
        return None

    summary = serialize_person_summaries(conn, [row])[0]
    summary["familysearch_id"] = row["familysearch_id"]
    summary["bio"] = row["bio"]
    summary["created_at"] = row["created_at"]
    summary["updated_at"] = row["updated_at"]

    # Alternate names
    alt_rows = conn.execute(
        "SELECT * FROM alternate_names WHERE person_id = ? ORDER BY name_type ASC",
        (person_id,),
    ).fetchall()
    summary["alternate_names"] = [dict(r) for r in alt_rows]

    # Events
    event_rows = conn.execute(
        """
        SELECT * FROM events
        WHERE person_id = ?
        ORDER BY CASE WHEN date_sort = '' THEN 1 ELSE 0 END, date_sort ASC, event_type ASC
        """,
        (person_id,),
    ).fetchall()
    summary["events"] = [dict(r) for r in event_rows]

    # Notes
    note_rows = conn.execute(
        "SELECT * FROM notes WHERE entity_type = 'person' AND entity_id = ? ORDER BY created_at ASC",
        (person_id,),
    ).fetchall()
    summary["notes"] = [dict(r) for r in note_rows]

    # Links / URIs
    link_rows = conn.execute(
        "SELECT * FROM person_links WHERE person_id = ? ORDER BY created_at ASC",
        (person_id,),
    ).fetchall()
    summary["links"] = [dict(r) for r in link_rows]

    # Media
    media_rows = conn.execute(
        """
        SELECT m.*, ml.is_primary, ml.sort_order
        FROM media_links ml
        JOIN media m ON m.id = ml.media_id
        WHERE ml.entity_type = 'person' AND ml.entity_id = ?
        ORDER BY ml.is_primary DESC, ml.sort_order ASC, m.created_at ASC
        """,
        (person_id,),
    ).fetchall()
    summary["media"] = [
        {
            **dict(m),
            "file_url": f"/api/media/{m['id']}/file" if m["filename"] else None,
        }
        for m in media_rows
    ]

    # Sources
    source_rows = conn.execute(
        """
        SELECT s.*, sl.page
        FROM source_links sl
        JOIN sources s ON s.id = sl.source_id
        WHERE sl.entity_type = 'person' AND sl.entity_id = ?
        """,
        (person_id,),
    ).fetchall()
    summary["sources"] = [dict(s) for s in source_rows]

    # Parent families (FAMC)
    famc_rows = conn.execute(
        """
        SELECT f.*, fc.relationship AS child_relationship
        FROM family_children fc
        JOIN families f ON f.id = fc.family_id
        WHERE fc.child_id = ?
        """,
        (person_id,),
    ).fetchall()
    parent_families = []
    for fam in famc_rows:
        parent_ids = [pid for pid in (fam["partner1_id"], fam["partner2_id"]) if pid]
        parent_rows = (
            conn.execute(
                f"SELECT * FROM persons WHERE id IN ({','.join('?' for _ in parent_ids)})",
                parent_ids,
            ).fetchall()
            if parent_ids
            else []
        )
        sibling_rows = conn.execute(
            """
            SELECT p.* FROM family_children fc
            JOIN persons p ON p.id = fc.child_id
            WHERE fc.family_id = ? AND fc.child_id != ?
            ORDER BY fc.birth_order ASC, p.given_name COLLATE NOCASE ASC
            """,
            (fam["id"], person_id),
        ).fetchall()
        parent_families.append(
            {
                "family_id": fam["id"],
                "relationship": fam["child_relationship"],
                "parents": serialize_person_summaries(conn, parent_rows),
                "siblings": serialize_person_summaries(conn, sibling_rows),
            }
        )
    summary["parent_families"] = parent_families

    # Spouse / own families (FAMS)
    fams_rows = conn.execute(
        """
        SELECT * FROM families
        WHERE partner1_id = ? OR partner2_id = ?
        ORDER BY created_at ASC
        """,
        (person_id, person_id),
    ).fetchall()
    spouse_families = []
    for fam in fams_rows:
        spouse_id = (
            fam["partner2_id"] if fam["partner1_id"] == person_id else fam["partner1_id"]
        )
        spouse_summary = None
        if spouse_id:
            srow = conn.execute(
                "SELECT * FROM persons WHERE id = ?", (spouse_id,)
            ).fetchone()
            if srow:
                spouse_summary = serialize_person_summaries(conn, [srow])[0]
        child_rows = conn.execute(
            """
            SELECT p.*, fc.relationship AS child_relationship, fc.birth_order
            FROM family_children fc
            JOIN persons p ON p.id = fc.child_id
            WHERE fc.family_id = ?
            ORDER BY fc.birth_order ASC, p.given_name COLLATE NOCASE ASC
            """,
            (fam["id"],),
        ).fetchall()
        fam_events = conn.execute(
            "SELECT * FROM events WHERE family_id = ? ORDER BY date_sort ASC",
            (fam["id"],),
        ).fetchall()
        spouse_families.append(
            {
                "family_id": fam["id"],
                "relationship_type": fam["relationship_type"],
                "notes": fam["notes"],
                "spouse": spouse_summary,
                "children": serialize_person_summaries(conn, child_rows),
                "events": [dict(e) for e in fam_events],
            }
        )
    summary["spouse_families"] = spouse_families
    return summary


def create_person(
    conn: sqlite3.Connection,
    data: dict[str, Any],
    actor_email: str,
) -> dict[str, Any]:
    pid = new_id("p_")
    if data.get("is_root"):
        conn.execute("UPDATE persons SET is_root = 0")
    conn.execute(
        """
        INSERT INTO persons (
            id, given_name, middle_name, surname, name_prefix, name_suffix,
            sex, is_living, is_private, is_root, familysearch_id, bio
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            pid,
            data.get("given_name", "").strip(),
            data.get("middle_name", "").strip(),
            data.get("surname", "").strip(),
            data.get("name_prefix", "").strip(),
            data.get("name_suffix", "").strip(),
            data.get("sex", "U"),
            1 if data.get("is_living") else 0,
            1 if data.get("is_private") else 0,
            1 if data.get("is_root") else 0,
            data.get("familysearch_id", "").strip(),
            data.get("bio", "").strip(),
        ),
    )

    if data.get("birth_date") or data.get("birth_place"):
        raw = clean_raw_date(data.get("birth_date"))
        conn.execute(
            """
            INSERT INTO events (id, person_id, event_type, date_raw, date_sort, place)
            VALUES (?, ?, 'BIRT', ?, ?, ?)
            """,
            (
                new_id("ev_"),
                pid,
                raw,
                date_to_sort_key(raw),
                (data.get("birth_place") or "").strip(),
            ),
        )

    if data.get("death_date") or data.get("death_place"):
        raw = clean_raw_date(data.get("death_date"))
        conn.execute(
            """
            INSERT INTO events (id, person_id, event_type, date_raw, date_sort, place)
            VALUES (?, ?, 'DEAT', ?, ?, ?)
            """,
            (
                new_id("ev_"),
                pid,
                raw,
                date_to_sort_key(raw),
                (data.get("death_place") or "").strip(),
            ),
        )

    detail = get_person_detail(conn, pid)
    assert detail is not None
    created_row = conn.execute("SELECT * FROM persons WHERE id = ?", (pid,)).fetchone()
    log_audit(
        conn,
        actor_email,
        "create",
        "person",
        pid,
        detail["full_name"],
        after=_person_snapshot_dict(created_row) if created_row else None,
    )
    return detail


def update_person(
    conn: sqlite3.Connection,
    person_id: str,
    updates: dict[str, Any],
    actor_email: str,
) -> dict[str, Any] | None:
    existing = conn.execute("SELECT * FROM persons WHERE id = ?", (person_id,)).fetchone()
    if not existing:
        return None

    allowed = {
        "given_name",
        "middle_name",
        "surname",
        "name_prefix",
        "name_suffix",
        "sex",
        "is_living",
        "is_private",
        "is_root",
        "familysearch_id",
        "bio",
    }
    fields: list[str] = []
    values: list[Any] = []
    for k, v in updates.items():
        if k not in allowed or v is None:
            continue
        if k == "is_root" and v:
            conn.execute("UPDATE persons SET is_root = 0")
        if isinstance(v, bool):
            v = 1 if v else 0
        elif isinstance(v, str):
            v = v.strip()
        fields.append(f"{k} = ?")
        values.append(v)

    before_state = _person_snapshot_dict(existing)
    if fields:
        fields.append("updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')")
        values.append(person_id)
        conn.execute(f"UPDATE persons SET {', '.join(fields)} WHERE id = ?", values)

    detail = get_person_detail(conn, person_id)
    updated_row = conn.execute("SELECT * FROM persons WHERE id = ?", (person_id,)).fetchone()
    if detail:
        log_audit(
            conn,
            actor_email,
            "update",
            "person",
            person_id,
            detail["full_name"],
            before=before_state,
            after=_person_snapshot_dict(updated_row) if updated_row else None,
        )
    return detail


_FAMILY_EVENT_LABELS: dict[str, str] = {
    "MARR": "Marriage",
    "DIV": "Divorce",
    "ENGA": "Engagement",
    "MARB": "Marriage Bann",
    "MARL": "Marriage License",
    "ANUL": "Annulment",
}


def cleanup_empty_families(conn: sqlite3.Connection) -> int:
    """Remove ghost families that have neither partners nor children."""
    res = conn.execute(
        """
        DELETE FROM families
        WHERE partner1_id IS NULL
          AND partner2_id IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM family_children fc WHERE fc.family_id = families.id
          )
        """
    )
    return res.rowcount


def _graph_stats(
    person_ids: set[str],
    families: list[tuple[str, str | None, str | None]],
    children_by_family: dict[str, list[str]],
) -> tuple[int, dict[str, int]]:
    """Return (connected_component_count, degree_by_person) for an undirected family graph."""
    adj: dict[str, set[str]] = {pid: set() for pid in person_ids}

    def _link(a: str | None, b: str | None) -> None:
        if a and b and a != b and a in adj and b in adj:
            adj[a].add(b)
            adj[b].add(a)

    for fid, p1, p2 in families:
        _link(p1, p2)
        kids = [c for c in children_by_family.get(fid, []) if c in adj]
        for cid in kids:
            _link(p1, cid)
            _link(p2, cid)
        # Siblings in the same family remain connected even if both parents are unknown
        if len(kids) > 1:
            first = kids[0]
            for other in kids[1:]:
                _link(first, other)

    visited: set[str] = set()
    components = 0
    for pid in person_ids:
        if pid in visited:
            continue
        components += 1
        stack = [pid]
        visited.add(pid)
        while stack:
            cur = stack.pop()
            for nb in adj[cur]:
                if nb not in visited:
                    visited.add(nb)
                    stack.append(nb)

    degrees = {pid: len(nbs) for pid, nbs in adj.items()}
    return components, degrees


def analyze_removal_impact(
    conn: sqlite3.Connection,
    kind: str,
    target_id: str,
    child_id: str | None = None,
) -> dict[str, Any]:
    """Analyze logical/graph impact of removing a person, family, or parent-child link."""
    person_rows = conn.execute("SELECT id, given_name, middle_name, surname, name_prefix, name_suffix, is_root FROM persons").fetchall()
    persons_by_id = {r["id"]: r for r in person_rows}
    name_of = {pid: format_full_name(r) for pid, r in persons_by_id.items()}

    fam_rows = conn.execute("SELECT id, partner1_id, partner2_id FROM families").fetchall()
    fc_rows = conn.execute("SELECT family_id, child_id FROM family_children").fetchall()

    before_persons = set(persons_by_id.keys())
    before_families = [(r["id"], r["partner1_id"], r["partner2_id"]) for r in fam_rows]
    before_children: dict[str, list[str]] = {}
    for r in fc_rows:
        before_children.setdefault(r["family_id"], []).append(r["child_id"])

    blocked = False
    block_reason: str | None = None
    warnings: list[str] = []
    deleted_events: list[dict[str, str]] = []
    unlinked_children: list[dict[str, str]] = []

    after_persons = set(before_persons)
    after_families: list[tuple[str, str | None, str | None]] = list(before_families)
    after_children: dict[str, list[str]] = {k: list(v) for k, v in before_children.items()}

    if kind == "person":
        row = persons_by_id.get(target_id)
        if not row:
            raise LookupError("Person not found")
        if row["is_root"] == 1 and len(before_persons) > 1:
            blocked = True
            block_reason = (
                "Cannot delete the Root Person while other people exist in the tree. "
                "Choose a different Root Person in Settings first."
            )
        after_persons.discard(target_id)
        new_fams: list[tuple[str, str | None, str | None]] = []
        emptied_family_ids: list[str] = []
        for fid, p1, p2 in after_families:
            np1 = None if p1 == target_id else p1
            np2 = None if p2 == target_id else p2
            kids = [c for c in after_children.get(fid, []) if c != target_id]
            after_children[fid] = kids
            if np1 is None and np2 is None and not kids:
                emptied_family_ids.append(fid)
            else:
                new_fams.append((fid, np1, np2))
        after_families = new_fams
        if emptied_family_ids:
            placeholders = ",".join("?" for _ in emptied_family_ids)
            ev_rows = conn.execute(
                f"SELECT event_type, date_raw, value FROM events WHERE family_id IN ({placeholders})",
                emptied_family_ids,
            ).fetchall()
            for ev in ev_rows:
                label = (
                    ev["value"].strip()
                    if ev["event_type"] == "EVEN" and ev["value"]
                    else _FAMILY_EVENT_LABELS.get(ev["event_type"], ev["event_type"])
                )
                deleted_events.append(
                    {"event_type": ev["event_type"], "label": label, "date_raw": ev["date_raw"] or ""}
                )

    elif kind == "family":
        fam_match = next((f for f in before_families if f[0] == target_id), None)
        if not fam_match:
            raise LookupError("Family not found")
        ev_rows = conn.execute(
            "SELECT event_type, date_raw, value FROM events WHERE family_id = ?",
            (target_id,),
        ).fetchall()
        for ev in ev_rows:
            label = (
                ev["value"].strip()
                if ev["event_type"] == "EVEN" and ev["value"]
                else _FAMILY_EVENT_LABELS.get(ev["event_type"], ev["event_type"])
            )
            deleted_events.append(
                {"event_type": ev["event_type"], "label": label, "date_raw": ev["date_raw"] or ""}
            )
        for cid in before_children.get(target_id, []):
            if cid in name_of:
                unlinked_children.append({"id": cid, "full_name": name_of[cid]})
        after_families = [f for f in after_families if f[0] != target_id]
        after_children.pop(target_id, None)

    elif kind == "family_child":
        if not child_id:
            raise LookupError("Child not specified")
        if child_id not in before_children.get(target_id, []):
            raise LookupError("Parent-child link not found")
        after_children[target_id] = [c for c in after_children.get(target_id, []) if c != child_id]
        # If removing this child leaves a ghost family with no partners and no children, drop its events too
        fam_match = next((f for f in before_families if f[0] == target_id), None)
        if fam_match and fam_match[1] is None and fam_match[2] is None and not after_children[target_id]:
            after_families = [f for f in after_families if f[0] != target_id]
            ev_rows = conn.execute(
                "SELECT event_type, date_raw, value FROM events WHERE family_id = ?",
                (target_id,),
            ).fetchall()
            for ev in ev_rows:
                label = _FAMILY_EVENT_LABELS.get(ev["event_type"], ev["event_type"])
                deleted_events.append(
                    {"event_type": ev["event_type"], "label": label, "date_raw": ev["date_raw"] or ""}
                )
    else:
        raise ValueError(f"Unknown removal kind: {kind}")

    before_comp, before_deg = _graph_stats(before_persons, before_families, before_children)
    after_comp, after_deg = _graph_stats(after_persons, after_families, after_children)

    # Adjust before_comp when deleting an already-isolated person (they were their own component)
    expected_before_comp = before_comp
    if kind == "person" and before_deg.get(target_id, 0) == 0:
        expected_before_comp = max(0, before_comp - 1)

    splits_tree = after_comp > expected_before_comp
    orphaned_people = [
        {"id": pid, "full_name": name_of[pid]}
        for pid in sorted(after_persons, key=lambda x: name_of.get(x, ""))
        if before_deg.get(pid, 0) > 0 and after_deg.get(pid, 0) == 0
    ]

    if deleted_events:
        ev_preview = ", ".join(
            f"{e['label']} ({e['date_raw']})" if e["date_raw"] else e["label"]
            for e in deleted_events[:4]
        )
        suffix = f" +{len(deleted_events) - 4} more" if len(deleted_events) > 4 else ""
        warnings.append(
            f"Permanently deletes {len(deleted_events)} shared family "
            f"{'event' if len(deleted_events) == 1 else 'events'}: {ev_preview}{suffix}."
        )
    if unlinked_children:
        c_preview = ", ".join(c["full_name"] for c in unlinked_children[:4])
        suffix = f" +{len(unlinked_children) - 4} more" if len(unlinked_children) > 4 else ""
        warnings.append(
            f"Unlinks {len(unlinked_children)} "
            f"{'child' if len(unlinked_children) == 1 else 'children'}: {c_preview}{suffix}."
        )
    if orphaned_people:
        o_preview = ", ".join(p["full_name"] for p in orphaned_people[:4])
        suffix = f" +{len(orphaned_people) - 4} more" if len(orphaned_people) > 4 else ""
        warnings.append(
            f"Leaves {len(orphaned_people)} "
            f"{'person' if len(orphaned_people) == 1 else 'people'} completely disconnected "
            f"from the tree: {o_preview}{suffix}."
        )
    if splits_tree and (len(orphaned_people) < (after_comp - expected_before_comp) or not orphaned_people):
        warnings.append(
            f"Splits the tree into {after_comp} disconnected branches "
            f"(was {expected_before_comp})."
        )

    return {
        "blocked": blocked,
        "block_reason": block_reason,
        "warnings": warnings,
        "orphaned_people": orphaned_people,
        "splits_tree": splits_tree,
        "new_components": after_comp,
        "deleted_events": deleted_events,
        "unlinked_children": unlinked_children,
    }


def delete_person(conn: sqlite3.Connection, person_id: str, actor_email: str) -> bool:
    row = conn.execute("SELECT * FROM persons WHERE id = ?", (person_id,)).fetchone()
    if not row:
        return False
    if row["is_root"] == 1:
        total = conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
        if total > 1:
            raise ValueError(
                "Cannot delete the Root Person while other people exist in the tree. "
                "Choose a different Root Person in Settings first."
            )
    name = format_full_name(row)
    before_state = _person_snapshot_dict(row)
    conn.execute("DELETE FROM notes WHERE entity_type = 'person' AND entity_id = ?", (person_id,))
    conn.execute("DELETE FROM media_links WHERE entity_type = 'person' AND entity_id = ?", (person_id,))
    conn.execute("DELETE FROM source_links WHERE entity_type = 'person' AND entity_id = ?", (person_id,))
    conn.execute("DELETE FROM persons WHERE id = ?", (person_id,))
    cleanup_empty_families(conn)
    log_audit(conn, actor_email, "delete", "person", person_id, name, before=before_state)
    return True


def create_family(
    conn: sqlite3.Connection,
    data: dict[str, Any],
    actor_email: str,
) -> dict[str, Any]:
    fid = new_id("f_")
    conn.execute(
        """
        INSERT INTO families (id, partner1_id, partner2_id, relationship_type, notes)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            fid,
            data.get("partner1_id") or None,
            data.get("partner2_id") or None,
            (data.get("relationship_type") or "married").strip(),
            (data.get("notes") or "").strip(),
        ),
    )
    for idx, cid in enumerate(data.get("child_ids") or []):
        conn.execute(
            """
            INSERT OR IGNORE INTO family_children (family_id, child_id, birth_order)
            VALUES (?, ?, ?)
            """,
            (fid, cid, idx),
        )
    if data.get("marriage_date") or data.get("marriage_place"):
        raw = clean_raw_date(data.get("marriage_date"))
        conn.execute(
            """
            INSERT INTO events (id, family_id, event_type, date_raw, date_sort, place)
            VALUES (?, ?, 'MARR', ?, ?, ?)
            """,
            (
                new_id("ev_"),
                fid,
                raw,
                date_to_sort_key(raw),
                (data.get("marriage_place") or "").strip(),
            ),
        )
    log_audit(conn, actor_email, "create", "family", fid, "Created family record")
    return get_family_detail(conn, fid)  # type: ignore[return-value]


def get_family_detail(conn: sqlite3.Connection, family_id: str) -> dict[str, Any] | None:
    fam = conn.execute("SELECT * FROM families WHERE id = ?", (family_id,)).fetchone()
    if not fam:
        return None
    p1 = (
        conn.execute("SELECT * FROM persons WHERE id = ?", (fam["partner1_id"],)).fetchone()
        if fam["partner1_id"]
        else None
    )
    p2 = (
        conn.execute("SELECT * FROM persons WHERE id = ?", (fam["partner2_id"],)).fetchone()
        if fam["partner2_id"]
        else None
    )
    children = conn.execute(
        """
        SELECT p.* FROM family_children fc
        JOIN persons p ON p.id = fc.child_id
        WHERE fc.family_id = ?
        ORDER BY fc.birth_order ASC, p.given_name COLLATE NOCASE ASC
        """,
        (family_id,),
    ).fetchall()
    events = conn.execute(
        "SELECT * FROM events WHERE family_id = ? ORDER BY date_sort ASC",
        (family_id,),
    ).fetchall()
    return {
        "id": fam["id"],
        "gedcom_id": fam["gedcom_id"],
        "partner1_id": fam["partner1_id"],
        "partner2_id": fam["partner2_id"],
        "partner1": serialize_person_summaries(conn, [p1])[0] if p1 else None,
        "partner2": serialize_person_summaries(conn, [p2])[0] if p2 else None,
        "relationship_type": fam["relationship_type"],
        "notes": fam["notes"],
        "children": serialize_person_summaries(conn, children),
        "events": [dict(e) for e in events],
    }


def get_tree_graph(
    conn: sqlite3.Connection,
    root_id: str | None = None,
    ancestors: int = 3,
    descendants: int = 2,
    full: bool = False,
    expand_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Return an hourglass subgraph centered on root_id, or the entire tree when full=True."""
    if not root_id:
        row = conn.execute(
            "SELECT id FROM persons WHERE is_root = 1 LIMIT 1"
        ).fetchone()
        if not row:
            # Pick a well-connected person (most family connections) as sensible default root
            row = conn.execute(
                """
                SELECT p.id FROM persons p
                LEFT JOIN families f ON f.partner1_id = p.id OR f.partner2_id = p.id
                LEFT JOIN family_children fc ON fc.child_id = p.id
                GROUP BY p.id
                ORDER BY (COUNT(DISTINCT f.id) + COUNT(DISTINCT fc.family_id)) DESC, p.surname ASC
                LIMIT 1
                """
            ).fetchone()
        if not row:
            return {"root_id": None, "persons": {}, "families": []}
        root_id = row["id"]

    root_exists = conn.execute("SELECT id FROM persons WHERE id = ?", (root_id,)).fetchone()
    if not root_exists:
        return {"root_id": None, "persons": {}, "families": []}

    if full:
        p_rows = conn.execute("SELECT * FROM persons ORDER BY surname COLLATE NOCASE ASC, given_name COLLATE NOCASE ASC").fetchall()
        persons_map = {p["id"]: p for p in serialize_person_summaries(conn, p_rows)}
        f_rows = conn.execute("SELECT * FROM families").fetchall()
        families_out: list[dict[str, Any]] = []
        for f in f_rows:
            child_rows = conn.execute(
                "SELECT child_id FROM family_children WHERE family_id = ? ORDER BY birth_order ASC",
                (f["id"],),
            ).fetchall()
            marr = conn.execute(
                "SELECT date_raw, place FROM events WHERE family_id = ? AND event_type = 'MARR' LIMIT 1",
                (f["id"],),
            ).fetchone()
            families_out.append(
                {
                    "id": f["id"],
                    "partner1_id": f["partner1_id"] if f["partner1_id"] in persons_map else None,
                    "partner2_id": f["partner2_id"] if f["partner2_id"] in persons_map else None,
                    "relationship_type": f["relationship_type"],
                    "marriage_date": marr["date_raw"] if marr else "",
                    "marriage_place": marr["place"] if marr else "",
                    "child_ids": [c["child_id"] for c in child_rows if c["child_id"] in persons_map],
                }
            )
        return {
            "root_id": root_id,
            "persons": persons_map,
            "families": families_out,
            "expandable": {},
        }

    included_persons: set[str] = {root_id}
    included_families: set[str] = set()

    # Traverse ancestors (upward)
    up_queue: deque[tuple[str, int]] = deque([(root_id, 0)])
    visited_up: set[str] = {root_id}
    while up_queue:
        pid, depth = up_queue.popleft()
        if depth >= ancestors:
            continue
        fams = conn.execute(
            """
            SELECT f.id, f.partner1_id, f.partner2_id
            FROM family_children fc
            JOIN families f ON f.id = fc.family_id
            WHERE fc.child_id = ?
            """,
            (pid,),
        ).fetchall()
        for f in fams:
            included_families.add(f["id"])
            for parent_id in (f["partner1_id"], f["partner2_id"]):
                if parent_id:
                    included_persons.add(parent_id)
                    if parent_id not in visited_up:
                        visited_up.add(parent_id)
                        up_queue.append((parent_id, depth + 1))

    # Include siblings of root
    root_parent_fams = conn.execute(
        "SELECT family_id FROM family_children WHERE child_id = ?", (root_id,)
    ).fetchall()
    for rf in root_parent_fams:
        included_families.add(rf["family_id"])
        sibs = conn.execute(
            "SELECT child_id FROM family_children WHERE family_id = ?", (rf["family_id"],)
        ).fetchall()
        for s in sibs:
            included_persons.add(s["child_id"])

    # Traverse descendants (downward) + spouses
    down_queue: deque[tuple[str, int]] = deque([(root_id, 0)])
    visited_down: set[str] = {root_id}
    while down_queue:
        pid, depth = down_queue.popleft()
        fams = conn.execute(
            "SELECT id, partner1_id, partner2_id FROM families WHERE partner1_id = ? OR partner2_id = ?",
            (pid, pid),
        ).fetchall()
        for f in fams:
            included_families.add(f["id"])
            for sp in (f["partner1_id"], f["partner2_id"]):
                if sp:
                    included_persons.add(sp)
            if depth < descendants:
                children = conn.execute(
                    "SELECT child_id FROM family_children WHERE family_id = ? ORDER BY birth_order ASC",
                    (f["id"],),
                ).fetchall()
                for c in children:
                    cid = c["child_id"]
                    included_persons.add(cid)
                    if cid not in visited_down:
                        visited_down.add(cid)
                        down_queue.append((cid, depth + 1))

    # Expand any explicitly requested branch nodes (1 hop of parents, spouses, siblings, children)
    for eid in expand_ids or []:
        if eid not in included_persons:
            continue
        # Parents & siblings
        p_fams = conn.execute(
            """
            SELECT f.id, f.partner1_id, f.partner2_id
            FROM family_children fc
            JOIN families f ON f.id = fc.family_id
            WHERE fc.child_id = ?
            """,
            (eid,),
        ).fetchall()
        for f in p_fams:
            included_families.add(f["id"])
            for parent_id in (f["partner1_id"], f["partner2_id"]):
                if parent_id:
                    included_persons.add(parent_id)
            for s in conn.execute(
                "SELECT child_id FROM family_children WHERE family_id = ?", (f["id"],)
            ).fetchall():
                included_persons.add(s["child_id"])

        # Spouses & children
        s_fams = conn.execute(
            "SELECT id, partner1_id, partner2_id FROM families WHERE partner1_id = ? OR partner2_id = ?",
            (eid, eid),
        ).fetchall()
        for f in s_fams:
            included_families.add(f["id"])
            for sp in (f["partner1_id"], f["partner2_id"]):
                if sp:
                    included_persons.add(sp)
            for c in conn.execute(
                "SELECT child_id FROM family_children WHERE family_id = ?", (f["id"],)
            ).fetchall():
                included_persons.add(c["child_id"])

    # Fetch all included persons
    p_list = list(included_persons)
    p_rows = conn.execute(
        f"SELECT * FROM persons WHERE id IN ({','.join('?' for _ in p_list)})", p_list
    ).fetchall()
    persons_map = {p["id"]: p for p in serialize_person_summaries(conn, p_rows)}

    # Detect which included persons have hidden ancestors or hidden descendants/spouses
    expandable: dict[str, dict[str, bool]] = {}
    placeholders = ",".join("?" for _ in p_list)
    parent_edges = conn.execute(
        f"""
        SELECT fc.child_id, f.partner1_id, f.partner2_id
        FROM family_children fc
        JOIN families f ON f.id = fc.family_id
        WHERE fc.child_id IN ({placeholders})
        """,
        p_list,
    ).fetchall()
    for r in parent_edges:
        cid = r["child_id"]
        for par in (r["partner1_id"], r["partner2_id"]):
            if par and par not in included_persons:
                expandable.setdefault(cid, {"ancestors": False, "descendants": False})[
                    "ancestors"
                ] = True

    spouse_fams = conn.execute(
        f"""
        SELECT id, partner1_id, partner2_id
        FROM families
        WHERE partner1_id IN ({placeholders}) OR partner2_id IN ({placeholders})
        """,
        [*p_list, *p_list],
    ).fetchall()
    if spouse_fams:
        sf_ids = [f["id"] for f in spouse_fams]
        sf_ph = ",".join("?" for _ in sf_ids)
        sf_children: dict[str, list[str]] = {}
        for r in conn.execute(
            f"SELECT family_id, child_id FROM family_children WHERE family_id IN ({sf_ph})",
            sf_ids,
        ).fetchall():
            sf_children.setdefault(r["family_id"], []).append(r["child_id"])
        for f in spouse_fams:
            for pid in (f["partner1_id"], f["partner2_id"]):
                if not pid or pid not in included_persons:
                    continue
                other = f["partner2_id"] if pid == f["partner1_id"] else f["partner1_id"]
                has_hidden_spouse = bool(other and other not in included_persons)
                has_hidden_child = any(
                    c not in included_persons for c in sf_children.get(f["id"], [])
                )
                if has_hidden_spouse or has_hidden_child:
                    expandable.setdefault(pid, {"ancestors": False, "descendants": False})[
                        "descendants"
                    ] = True

    # Fetch all included families
    families_out: list[dict[str, Any]] = []
    if included_families:
        f_list = list(included_families)
        f_rows = conn.execute(
            f"SELECT * FROM families WHERE id IN ({','.join('?' for _ in f_list)})",
            f_list,
        ).fetchall()
        for f in f_rows:
            child_rows = conn.execute(
                "SELECT child_id FROM family_children WHERE family_id = ? ORDER BY birth_order ASC",
                (f["id"],),
            ).fetchall()
            marr = conn.execute(
                "SELECT date_raw, place FROM events WHERE family_id = ? AND event_type = 'MARR' LIMIT 1",
                (f["id"],),
            ).fetchone()
            families_out.append(
                {
                    "id": f["id"],
                    "partner1_id": f["partner1_id"] if f["partner1_id"] in persons_map else None,
                    "partner2_id": f["partner2_id"] if f["partner2_id"] in persons_map else None,
                    "relationship_type": f["relationship_type"],
                    "marriage_date": marr["date_raw"] if marr else "",
                    "marriage_place": marr["place"] if marr else "",
                    "child_ids": [c["child_id"] for c in child_rows if c["child_id"] in persons_map],
                }
            )

    return {
        "root_id": root_id,
        "persons": persons_map,
        "families": families_out,
        "expandable": expandable,
    }


def _describe_blood_relation(up: int, down: int, target_sex: str) -> str:
    """Human-readable English kinship description given generations up to LCA and down to target."""
    if up == 0 and down == 0:
        return "Self"
    if up == 1 and down == 0:
        return {"M": "Father", "F": "Mother"}.get(target_sex, "Parent")
    if up == 0 and down == 1:
        return {"M": "Son", "F": "Daughter"}.get(target_sex, "Child")
    if up > 1 and down == 0:
        prefix = "Great-" * (up - 2) if up >= 2 else ""
        base = {"M": "Grandfather", "F": "Grandmother"}.get(target_sex, "Grandparent")
        return f"{prefix}{base}" if prefix else base
    if up == 0 and down > 1:
        prefix = "Great-" * (down - 2) if down >= 2 else ""
        base = {"M": "Grandson", "F": "Granddaughter"}.get(target_sex, "Grandchild")
        return f"{prefix}{base}" if prefix else base
    if up == 1 and down == 1:
        return {"M": "Brother", "F": "Sister"}.get(target_sex, "Sibling")
    if up > 1 and down == 1:
        prefix = "Great-" * (up - 2) if up >= 3 else ""
        if up == 2:
            return {"M": "Uncle", "F": "Aunt"}.get(target_sex, "Aunt/Uncle")
        base = {"M": "Uncle", "F": "Aunt"}.get(target_sex, "Aunt/Uncle")
        return f"{prefix}{base}"
    if up == 1 and down > 1:
        prefix = "Great-" * (down - 2) if down >= 3 else ""
        if down == 2:
            return {"M": "Nephew", "F": "Niece"}.get(target_sex, "Niece/Nephew")
        base = {"M": "Nephew", "F": "Niece"}.get(target_sex, "Niece/Nephew")
        return f"{prefix}{base}"

    degree = min(up, down) - 1
    removed = abs(up - down)
    ordinal = {1: "1st", 2: "2nd", 3: "3rd"}.get(degree, f"{degree}th")
    if removed == 0:
        return f"{ordinal} Cousin"
    rem_label = {1: "once", 2: "twice", 3: "3 times"}.get(removed, f"{removed} times")
    return f"{ordinal} Cousin {rem_label} removed"


def find_relationship(
    conn: sqlite3.Connection, person_a_id: str, person_b_id: str
) -> dict[str, Any]:
    """Find shortest path between two people using BFS across parent/child/spouse edges."""
    if person_a_id == person_b_id:
        p = conn.execute("SELECT * FROM persons WHERE id = ?", (person_a_id,)).fetchone()
        if not p:
            return {"connected": False, "label": "Not found", "steps": []}
        return {
            "connected": True,
            "label": "Same person",
            "steps": [{"person": serialize_person_summaries(conn, [p])[0], "edge": "start"}],
        }

    # Build adjacency map
    adj: dict[str, list[tuple[str, str]]] = {}

    def add_edge(u: str, v: str, kind: str) -> None:
        adj.setdefault(u, []).append((v, kind))

    fams = conn.execute("SELECT id, partner1_id, partner2_id FROM families").fetchall()
    fam_parents: dict[str, list[str]] = {}
    for f in fams:
        p1, p2 = f["partner1_id"], f["partner2_id"]
        parents = [p for p in (p1, p2) if p]
        fam_parents[f["id"]] = parents
        if p1 and p2:
            add_edge(p1, p2, "spouse")
            add_edge(p2, p1, "spouse")

    fcs = conn.execute("SELECT family_id, child_id FROM family_children").fetchall()
    for fc in fcs:
        cid = fc["child_id"]
        for pid in fam_parents.get(fc["family_id"], []):
            add_edge(cid, pid, "parent")
            add_edge(pid, cid, "child")

    # BFS
    queue: deque[str] = deque([person_a_id])
    prev: dict[str, tuple[str | None, str]] = {person_a_id: (None, "start")}
    found = False
    while queue:
        curr = queue.popleft()
        if curr == person_b_id:
            found = True
            break
        for nxt, kind in adj.get(curr, []):
            if nxt not in prev:
                prev[nxt] = (curr, kind)
                queue.append(nxt)

    if not found:
        return {"connected": False, "label": "No recorded connection", "steps": []}

    # Reconstruct path
    raw_path: list[tuple[str, str]] = []
    curr: str | None = person_b_id
    while curr is not None:
        parent_node, edge = prev[curr]
        raw_path.append((curr, edge))
        curr = parent_node
    raw_path.reverse()

    node_ids = [pid for pid, _ in raw_path]
    rows = conn.execute(
        f"SELECT * FROM persons WHERE id IN ({','.join('?' for _ in node_ids)})",
        node_ids,
    ).fetchall()
    by_id = {p["id"]: p for p in serialize_person_summaries(conn, rows)}

    edges = [edge for _, edge in raw_path[1:]]
    target_sex = by_id[person_b_id]["sex"] if person_b_id in by_id else "U"

    # Check if purely blood (zero or more "parent" followed by zero or more "child")
    if all(e in ("parent", "child") for e in edges):
        # Verify monotonic up then down
        seen_down = False
        monotonic = True
        up_count = 0
        down_count = 0
        for e in edges:
            if e == "parent":
                if seen_down:
                    monotonic = False
                    break
                up_count += 1
            else:
                seen_down = True
                down_count += 1
        if monotonic:
            label = _describe_blood_relation(up_count, down_count, target_sex)
        else:
            label = f"Related ({len(edges)} steps)"
    elif edges == ["spouse"]:
        label = {"M": "Husband", "F": "Wife"}.get(target_sex, "Spouse")
    else:
        label = f"Related by marriage ({len(edges)} steps)"

    steps = [{"person": by_id[pid], "edge": edge} for pid, edge in raw_path if pid in by_id]
    return {"connected": True, "label": label, "steps": steps}


def get_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    persons_count = conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
    families_count = conn.execute("SELECT COUNT(*) FROM families").fetchone()[0]
    events_count = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    media_count = conn.execute("SELECT COUNT(*) FROM media WHERE filename != ''").fetchone()[0]
    sources_count = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    surnames = conn.execute(
        """
        SELECT surname, COUNT(*) AS count
        FROM persons
        WHERE surname != ''
        GROUP BY surname COLLATE NOCASE
        ORDER BY count DESC, surname ASC
        LIMIT 20
        """
    ).fetchall()
    earliest_birth = conn.execute(
        "SELECT MIN(date_sort) FROM events WHERE event_type = 'BIRT' AND date_sort != ''"
    ).fetchone()[0]
    tree_name_row = conn.execute(
        "SELECT value FROM tree_metadata WHERE key = 'tree_name'"
    ).fetchone()
    root_row = conn.execute(
        "SELECT id FROM persons WHERE is_root = 1 LIMIT 1"
    ).fetchone()
    labels = conn.execute("SELECT id, name, color FROM labels ORDER BY name ASC").fetchall()

    return {
        "tree_name": tree_name_row["value"] if tree_name_row else "Family Tree",
        "root_person_id": root_row["id"] if root_row else None,
        "persons": persons_count,
        "families": families_count,
        "events": events_count,
        "media": media_count,
        "sources": sources_count,
        "earliest_birth_year": earliest_birth[:4] if earliest_birth else None,
        "top_surnames": [{"surname": r["surname"], "count": r["count"]} for r in surnames],
        "labels": [dict(lbl) for lbl in labels],
    }
