"""MacFamilyTree (.mftpkg) Core Data SQLite package importer."""

from __future__ import annotations

import mimetypes
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from ..dates import clean_raw_date, date_to_sort_key
from ..repository import log_audit, new_id
from .gedcom import _rgb_float_to_hex, clear_tree_data


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {r[1] for r in rows}


def _col(row: sqlite3.Row, name: str, default: Any = None) -> Any:
    if name in row.keys():
        val = row[name]
        return default if val is None else val
    return default


def import_mftpkg(
    conn: sqlite3.Connection,
    mftpkg_dir: Path,
    media_dir: Path,
    actor_email: str,
    replace: bool = True,
    tree_name: str | None = None,
) -> dict[str, Any]:
    """Import a MacFamilyTree .mftpkg directory into Treewalk's SQLite database."""
    db_file = mftpkg_dir / "database"
    if not db_file.is_file():
        raise ValueError(f"Invalid .mftpkg package: missing 'database' file in {mftpkg_dir}")

    if replace:
        clear_tree_data(conn)

    media_dir.mkdir(parents=True, exist_ok=True)
    resources_dir = mftpkg_dir / "resources"

    src = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row

    counts = {
        "persons": 0,
        "families": 0,
        "events": 0,
        "media": 0,
        "sources": 0,
        "notes": 0,
        "labels": 0,
    }

    try:
        # Resolve Core Data entity numbers dynamically
        ent_by_name = {
            r["Z_NAME"]: r["Z_ENT"]
            for r in src.execute("SELECT Z_ENT, Z_NAME FROM Z_PRIMARYKEY").fetchall()
        }

        ent_person = ent_by_name.get("Person", 14)
        ent_family = ent_by_name.get("Family", 13)
        ent_person_event = ent_by_name.get("PersonEvent", 25)
        ent_family_event = ent_by_name.get("FamilyEvent", 24)
        ent_place = ent_by_name.get("Place", 28)
        ent_media_pic = ent_by_name.get("MediaPicture", 19)
        ent_media_url = ent_by_name.get("MediaURL", 20)
        ent_note = ent_by_name.get("Note", 5)
        ent_source = ent_by_name.get("Source", 10)
        ent_source_rel = ent_by_name.get("SourceRelation", 32)

        # Conclusion types (event tags & additional name types)
        conclusions: dict[int, tuple[str, str]] = {}
        for r in src.execute(
            "SELECT Z_PK, ZIDENTIFIER, ZGEDCOMTAG FROM ZCONCLUSIONTYPE"
        ).fetchall():
            conclusions[r["Z_PK"]] = (r["ZIDENTIFIER"] or "", r["ZGEDCOMTAG"] or "")

        # Places map: Z_PK -> human readable string
        places: dict[int, str] = {}
        for r in src.execute(
            "SELECT Z_PK, ZCACHED_NORMALLOCATIONSTRING, ZCACHED_STANDARDIZEDLOCATIONSTRING FROM ZBASEOBJECT WHERE Z_ENT = ?",
            (ent_place,),
        ).fetchall():
            loc = (
                _col(r, "ZCACHED_NORMALLOCATIONSTRING", "")
                or _col(r, "ZCACHED_STANDARDIZEDLOCATIONSTRING", "")
            ).strip()
            if loc:
                places[r["Z_PK"]] = loc

        # Labels
        label_map: dict[int, str] = {}
        for r in src.execute("SELECT Z_PK, ZTITLE, ZCOLORCOMPONENTSSTRING FROM ZLABEL").fetchall():
            name = (r["ZTITLE"] or f"Label {r['Z_PK']}").strip()
            color = _rgb_float_to_hex(r["ZCOLORCOMPONENTSSTRING"] or "")
            lid = new_id("lbl_")
            conn.execute(
                "INSERT OR IGNORE INTO labels (id, name, color) VALUES (?, ?, ?)",
                (lid, name, color),
            )
            row = conn.execute("SELECT id FROM labels WHERE name = ?", (name,)).fetchone()
            label_map[r["Z_PK"]] = row["id"]
            counts["labels"] += 1

        # Persons
        person_map: dict[int, str] = {}
        person_rows = src.execute(
            "SELECT * FROM ZBASEOBJECT WHERE Z_ENT = ?", (ent_person,)
        ).fetchall()

        # Pre-check which persons have a death event
        death_ct_pks = {
            pk for pk, (_, tag) in conclusions.items() if tag in ("DEAT", "BURI", "CREM")
        }
        persons_with_death: set[int] = set()
        if death_ct_pks:
            placeholders = ",".join("?" for _ in death_ct_pks)
            for r in src.execute(
                f"SELECT DISTINCT ZPERSON1 FROM ZBASEOBJECT WHERE Z_ENT = ? AND ZCONCLUSIONTYPE2 IN ({placeholders})",
                [ent_person_event, *death_ct_pks],
            ).fetchall():
                if r["ZPERSON1"] is not None:
                    persons_with_death.add(r["ZPERSON1"])

        for r in person_rows:
            pid = new_id("p_")
            zpk = r["Z_PK"]
            person_map[zpk] = pid
            ged_id = clean_raw_date(_col(r, "ZGEDCOMID", ""))
            ged_xref = f"@{ged_id}@" if ged_id else None

            gender_code = _col(r, "ZGENDER", 2)
            sex = {0: "M", 1: "F"}.get(gender_code, "U")
            is_root = 1 if _col(r, "ZISSTARTPERSON", 0) else 0
            is_private = 1 if _col(r, "ZISPRIVATE", 0) else 0

            conn.execute(
                """
                INSERT INTO persons (
                    id, gedcom_id, given_name, middle_name, surname, name_prefix, name_suffix,
                    sex, is_living, is_private, is_root, familysearch_id, bio
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    ged_xref,
                    _col(r, "ZFIRSTNAME", "").strip(),
                    _col(r, "ZNAMEMIDDLE", "").strip(),
                    _col(r, "ZLASTNAME", "").strip(),
                    _col(r, "ZNAMEPREFIX", "").strip(),
                    _col(r, "ZNAMESUFFIX", "").strip(),
                    sex,
                    0 if zpk in persons_with_death else 1,
                    is_private,
                    is_root,
                    _col(r, "ZFAMILYSEARCHID", "").strip(),
                    _col(r, "ZUSERDESCRIPTION", "").strip(),
                ),
            )
            counts["persons"] += 1

        # Additional names
        for r in src.execute("SELECT * FROM ZADDITIONALNAME").fetchall():
            pid = person_map.get(r["ZPERSON"])
            if not pid:
                continue
            _, tag = conclusions.get(r["ZCONCLUSIONTYPE"], ("", "aka"))
            given = _col(r, "ZFIRSTNAME", "").strip()
            middle = _col(r, "ZNAMEMIDDLE", "").strip()
            surname = _col(r, "ZLASTNAME", "").strip()
            full = " ".join(p for p in (given, middle, surname) if p)
            if full:
                conn.execute(
                    """
                    INSERT INTO alternate_names (id, person_id, name_type, given_name, surname, full_name)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (new_id("an_"), pid, tag or "aka", f"{given} {middle}".strip(), surname, full),
                )

        # Label relations
        for r in src.execute("SELECT ZBASEOBJECT, ZLABEL FROM ZLABELRELATION").fetchall():
            pid = person_map.get(r["ZBASEOBJECT"])
            lid = label_map.get(r["ZLABEL"])
            if pid and lid:
                conn.execute(
                    "INSERT OR IGNORE INTO person_labels (person_id, label_id) VALUES (?, ?)",
                    (pid, lid),
                )

        # Families
        family_map: dict[int, str] = {}
        for r in src.execute(
            "SELECT * FROM ZBASEOBJECT WHERE Z_ENT = ?", (ent_family,)
        ).fetchall():
            fid = new_id("f_")
            zpk = r["Z_PK"]
            p1 = person_map.get(r["ZMAN"])
            p2 = person_map.get(r["ZWOMAN"])
            ged_id = clean_raw_date(_col(r, "ZGEDCOMID", ""))
            ged_xref = f"@{ged_id}@" if ged_id else None

            # Skip completely empty ghost families with no partners and no children
            has_children = src.execute(
                "SELECT 1 FROM ZCHILDRELATION WHERE ZFAMILY = ? LIMIT 1", (zpk,)
            ).fetchone()
            if not p1 and not p2 and not has_children:
                continue

            family_map[zpk] = fid
            conn.execute(
                """
                INSERT INTO families (id, gedcom_id, partner1_id, partner2_id, relationship_type, notes)
                VALUES (?, ?, ?, ?, 'married', ?)
                """,
                (fid, ged_xref, p1, p2, _col(r, "ZUSERDESCRIPTION", "").strip()),
            )
            counts["families"] += 1

        # Child relations
        for idx, r in enumerate(
            src.execute(
                "SELECT ZCHILD, ZFAMILY, ZCUSTOMORDER FROM ZCHILDRELATION ORDER BY ZCUSTOMORDER ASC, Z_PK ASC"
            ).fetchall()
        ):
            fid = family_map.get(r["ZFAMILY"])
            cid = person_map.get(r["ZCHILD"])
            if fid and cid:
                order = int(r["ZCUSTOMORDER"]) if r["ZCUSTOMORDER"] is not None else idx
                conn.execute(
                    """
                    INSERT OR IGNORE INTO family_children (family_id, child_id, birth_order)
                    VALUES (?, ?, ?)
                    """,
                    (fid, cid, order),
                )

        # Person events
        for r in src.execute(
            "SELECT * FROM ZBASEOBJECT WHERE Z_ENT = ?", (ent_person_event,)
        ).fetchall():
            pid = person_map.get(r["ZPERSON1"])
            if not pid:
                continue
            ident, tag = conclusions.get(r["ZCONCLUSIONTYPE2"], ("", "EVEN"))
            event_type = tag or ident or "EVEN"
            raw_date = clean_raw_date(_col(r, "ZDATE2", ""))
            place = places.get(r["ZASSIGNEDPLACE"], "")
            conn.execute(
                """
                INSERT INTO events (id, person_id, event_type, date_raw, date_sort, place, description, value, cause)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("ev_"),
                    pid,
                    event_type,
                    raw_date,
                    date_to_sort_key(raw_date),
                    place,
                    _col(r, "ZUSERDESCRIPTION1", "").strip(),
                    _col(r, "ZVALUE", "").strip(),
                    _col(r, "ZCAUSE", "").strip(),
                ),
            )
            counts["events"] += 1

        # Family events
        for r in src.execute(
            "SELECT * FROM ZBASEOBJECT WHERE Z_ENT = ?", (ent_family_event,)
        ).fetchall():
            fid = family_map.get(r["ZFAMILY"])
            if not fid:
                continue
            ident, tag = conclusions.get(r["ZCONCLUSIONTYPE1"], ("", "EVEN"))
            event_type = tag or ident or "EVEN"
            if event_type == "DIV":
                conn.execute(
                    "UPDATE families SET relationship_type = 'divorced' WHERE id = ?",
                    (fid,),
                )
            raw_date = clean_raw_date(_col(r, "ZDATE2", ""))
            place = places.get(r["ZASSIGNEDPLACE"], "")
            conn.execute(
                """
                INSERT INTO events (id, family_id, event_type, date_raw, date_sort, place, description, value)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("ev_"),
                    fid,
                    event_type,
                    raw_date,
                    date_to_sort_key(raw_date),
                    place,
                    _col(r, "ZUSERDESCRIPTION1", "").strip(),
                    _col(r, "ZVALUE", "").strip(),
                ),
            )
            counts["events"] += 1

        # Media (pictures + URLs)
        media_map: dict[int, str] = {}
        for r in src.execute(
            "SELECT * FROM ZBASEOBJECT WHERE Z_ENT IN (?, ?)",
            (ent_media_pic, ent_media_url),
        ).fetchall():
            mid = new_id("med_")
            title = _col(r, "ZTITLE", "").strip()
            url = _col(r, "ZURL", "").strip()
            stored_filename = ""
            mime_type = ""
            file_size = 0

            rel_path = (
                _col(r, "ZPICTUREFILEIDENTIFIER", "")
                or _col(r, "ZORIGINALPICTUREFILEIDENTIFIER", "")
            ).strip()
            if rel_path and resources_dir.is_dir():
                src_file = resources_dir / rel_path
                if not src_file.is_file():
                    src_file = resources_dir / "pictures" / Path(rel_path).name
                if src_file.is_file():
                    ext = src_file.suffix.lower() or ".jpg"
                    stored_filename = f"{mid}{ext}"
                    dst = media_dir / stored_filename
                    shutil.copy2(src_file, dst)
                    file_size = dst.stat().st_size
                    mime_type = mimetypes.guess_type(str(dst))[0] or "image/jpeg"

            conn.execute(
                """
                INSERT INTO media (id, title, filename, mime_type, url, file_size)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (mid, title, stored_filename, mime_type, url, file_size),
            )
            media_map[r["Z_PK"]] = mid
            counts["media"] += 1

        # Media links
        order_counter: dict[str, int] = {}
        for r in src.execute(
            "SELECT ZBASEMEDIA, ZMEDIACONTAINER, ZORDER FROM ZMEDIARELATION ORDER BY ZORDER ASC, Z_PK ASC"
        ).fetchall():
            mid = media_map.get(r["ZBASEMEDIA"])
            if not mid:
                continue
            container_pk = r["ZMEDIACONTAINER"]
            if container_pk in person_map:
                pid = person_map[container_pk]
                idx = order_counter.get(pid, 0)
                order_counter[pid] = idx + 1
                conn.execute(
                    """
                    INSERT OR IGNORE INTO media_links (media_id, entity_type, entity_id, is_primary, sort_order)
                    VALUES (?, 'person', ?, ?, ?)
                    """,
                    (mid, pid, 1 if idx == 0 else 0, idx),
                )
                mrow = conn.execute(
                    "SELECT url, title FROM media WHERE id = ?", (mid,)
                ).fetchone()
                if mrow and mrow["url"] and (
                    mrow["url"].startswith("http://") or mrow["url"].startswith("https://")
                ):
                    conn.execute(
                        """
                        INSERT INTO person_links (id, person_id, url, title, link_type)
                        VALUES (?, ?, ?, ?, 'Web Home')
                        """,
                        (new_id("lnk_"), pid, mrow["url"], mrow["title"] or ""),
                    )

        # Sources
        source_map: dict[int, str] = {}
        for r in src.execute(
            "SELECT * FROM ZBASEOBJECT WHERE Z_ENT = ?", (ent_source,)
        ).fetchall():
            sid = new_id("src_")
            title = (_col(r, "ZCACHED_TITLE", "") or _col(r, "ZTITLE", "")).strip()
            text = _col(r, "ZTEXT1", "").strip()
            conn.execute(
                "INSERT INTO sources (id, title, text) VALUES (?, ?, ?)",
                (sid, title, text),
            )
            source_map[r["Z_PK"]] = sid
            counts["sources"] += 1

        for r in src.execute(
            "SELECT ZSOURCE, ZSOURCECONTAINER, ZPAGE FROM ZBASEOBJECT WHERE Z_ENT = ?",
            (ent_source_rel,),
        ).fetchall():
            sid = source_map.get(r["ZSOURCE"])
            pid = person_map.get(r["ZSOURCECONTAINER"])
            if sid and pid:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO source_links (source_id, entity_type, entity_id, page)
                    VALUES (?, 'person', ?, ?)
                    """,
                    (sid, pid, _col(r, "ZPAGE", "").strip()),
                )

        # Notes
        for r in src.execute(
            "SELECT ZOBJECT, ZTEXT FROM ZBASEOBJECT WHERE Z_ENT = ?", (ent_note,)
        ).fetchall():
            text = _col(r, "ZTEXT", "").strip()
            if not text:
                continue
            obj_pk = r["ZOBJECT"]
            if obj_pk in person_map:
                conn.execute(
                    "INSERT INTO notes (id, entity_type, entity_id, content) VALUES (?, 'person', ?, ?)",
                    (new_id("nt_"), person_map[obj_pk], text),
                )
                counts["notes"] += 1
            elif obj_pk in family_map:
                conn.execute(
                    "INSERT INTO notes (id, entity_type, entity_id, content) VALUES (?, 'family', ?, ?)",
                    (new_id("nt_"), family_map[obj_pk], text),
                )
                counts["notes"] += 1

        if tree_name:
            conn.execute(
                """
                INSERT INTO tree_metadata (key, value) VALUES ('tree_name', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                """,
                (tree_name,),
            )

        log_audit(
            conn,
            actor_email,
            "import",
            "mftpkg",
            "",
            f"Imported {counts['persons']} people, {counts['families']} families, {counts['media']} media",
        )
        return counts
    finally:
        src.close()
