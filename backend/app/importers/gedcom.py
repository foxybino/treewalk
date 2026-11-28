"""GEDCOM 5.5.1 / 7.0 parser and SQLite importer."""

from __future__ import annotations

import mimetypes
import re
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..dates import clean_raw_date, date_to_sort_key
from ..repository import log_audit, new_id

PERSON_EVENT_TAGS = {
    "BIRT", "DEAT", "CHR", "BAPM", "BURI", "CREM", "ADOP", "BARM", "BASM",
    "BLES", "CHRA", "CONF", "FCOM", "ORDN", "NATU", "EMIG", "IMMI", "CENS",
    "PROB", "WILL", "GRAD", "RETI", "RESI", "OCCU", "EDUC", "NATI", "RELI",
    "TITL", "EVEN", "FACT", "MILI", "FUNE",
}

FAMILY_EVENT_TAGS = {
    "MARR", "MARB", "MARC", "MARL", "MARS", "DIV", "DIVF", "ANUL", "ENGA",
    "CENS", "EVEN", "_SEP", "_PRS", "MRCI", "MRRE",
}


@dataclass
class GedNode:
    level: int
    tag: str
    xref: str = ""
    value: str = ""
    children: list[GedNode] = field(default_factory=list)

    def first(self, tag: str) -> GedNode | None:
        for child in self.children:
            if child.tag == tag:
                return child
        return None

    def all(self, tag: str) -> list[GedNode]:
        return [c for c in self.children if c.tag == tag]

    def text_value(self) -> str:
        """Return value with CONT/CONC child lines joined."""
        parts = [self.value] if self.value else []
        for c in self.children:
            if c.tag == "CONC":
                if parts:
                    parts[-1] += c.value
                else:
                    parts.append(c.value)
            elif c.tag == "CONT":
                parts.append(c.value)
        return "\n".join(parts)


LINE_RE = re.compile(r"^(\d+)\s+(?:(@[^@]+@)\s+)?([A-Za-z0-9_]+)(?:\s(.*))?$")


def parse_gedcom(raw_text: str) -> list[GedNode]:
    """Parse GEDCOM text (supporting CRLF, CR, and LF line endings) into a tree of GedNodes."""
    if raw_text.startswith("\ufeff"):
        raw_text = raw_text[1:]
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")

    roots: list[GedNode] = []
    stack: list[GedNode] = []

    for line in normalized.split("\n"):
        line = line.strip()
        if not line:
            continue
        m = LINE_RE.match(line)
        if not m:
            continue
        level = int(m.group(1))
        xref = (m.group(2) or "").strip()
        tag = m.group(3).upper()
        value = (m.group(4) or "").rstrip()

        node = GedNode(level=level, tag=tag, xref=xref, value=value)
        if level == 0:
            roots.append(node)
            stack = [node]
        else:
            while len(stack) > level:
                stack.pop()
            if stack:
                stack[-1].children.append(node)
            stack.append(node)

    return roots


def _parse_gedcom_name(node: GedNode) -> tuple[str, str, str, str, str]:
    """Return (given, middle, surname, prefix, suffix) from a NAME node."""
    givn_node = node.first("GIVN")
    surn_node = node.first("SURN")
    npfx_node = node.first("NPFX")
    nsfx_node = node.first("NSFX")

    raw = node.value.strip()
    given = givn_node.value.strip() if givn_node else ""
    surname = surn_node.value.strip() if surn_node else ""
    prefix = npfx_node.value.strip() if npfx_node else ""
    suffix = nsfx_node.value.strip() if nsfx_node else ""

    if not given and not surname and raw:
        m = re.match(r"^(.*?)/([^/]*)/(.*)$", raw)
        if m:
            given = m.group(1).strip()
            surname = m.group(2).strip()
            if not suffix and m.group(3).strip():
                suffix = m.group(3).strip()
        else:
            parts = raw.split()
            if len(parts) == 1:
                given = parts[0]
            elif len(parts) > 1:
                given = " ".join(parts[:-1])
                surname = parts[-1]

    # Split middle name only if GIVN has multiple tokens? Keep GIVN intact in given_name
    # so we don't accidentally mangle double first names like "Mary Jane".
    return given, "", surname, prefix, suffix


def _rgb_float_to_hex(raw: str) -> str:
    parts = [p.strip() for p in raw.split(";")]
    if len(parts) >= 3:
        try:
            r, g, b = [max(0, min(255, int(round(float(x) * 255)))) for x in parts[:3]]
            return f"#{r:02x}{g:02x}{b:02x}"
        except ValueError:
            pass
    return "#4f46e5"


def clear_tree_data(conn: sqlite3.Connection) -> None:
    """Wipe all genealogy records while preserving schema_migrations and audit_log."""
    for table in (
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
    ):
        conn.execute(f"DELETE FROM {table}")


def _find_media_file(media_dirs: list[Path], filename: str) -> Path | None:
    if not filename:
        return None
    base = Path(filename.replace("\\", "/")).name
    for d in media_dirs:
        if not d.exists():
            continue
        direct = d / filename
        if direct.is_file():
            return direct
        by_name = d / base
        if by_name.is_file():
            return by_name
        for candidate in d.rglob(base):
            if candidate.is_file():
                return candidate
    return None


def import_gedcom(
    conn: sqlite3.Connection,
    gedcom_text: str,
    media_dir: Path,
    actor_email: str,
    source_media_dirs: list[Path] | None = None,
    replace: bool = True,
    tree_name: str | None = None,
) -> dict[str, Any]:
    """Import parsed GEDCOM records into Treewalk's SQLite database."""
    nodes = parse_gedcom(gedcom_text)
    if not nodes:
        raise ValueError("GEDCOM file appears empty or invalid.")

    if replace:
        clear_tree_data(conn)

    media_dir.mkdir(parents=True, exist_ok=True)
    search_dirs = source_media_dirs or []

    # Index top-level records by xref
    note_texts: dict[str, str] = {}
    source_map: dict[str, str] = {}  # xref -> internal source id
    media_map: dict[str, str] = {}   # xref -> internal media id
    label_map: dict[str, str] = {}   # xref -> internal label id
    person_map: dict[str, str] = {}  # xref -> internal person id
    family_map: dict[str, str] = {}  # xref -> internal family id

    counts = {
        "persons": 0,
        "families": 0,
        "events": 0,
        "media": 0,
        "sources": 0,
        "notes": 0,
        "labels": 0,
    }

    # Pass 1: NOTE, LABL, OBJE, SOUR
    for n in nodes:
        if n.tag == "NOTE" and n.xref:
            note_texts[n.xref] = n.text_value()
        elif n.tag == "LABL" and n.xref:
            titl = n.first("TITL")
            colr = n.first("COLR")
            name = titl.value.strip() if titl else n.xref.strip("@")
            color = _rgb_float_to_hex(colr.value) if colr else "#4f46e5"
            lid = new_id("lbl_")
            conn.execute(
                "INSERT OR IGNORE INTO labels (id, gedcom_id, name, color) VALUES (?, ?, ?, ?)",
                (lid, n.xref, name, color),
            )
            row = conn.execute("SELECT id FROM labels WHERE name = ?", (name,)).fetchone()
            label_map[n.xref] = row["id"]
            counts["labels"] += 1
        elif n.tag == "OBJE" and n.xref:
            file_node = n.first("FILE")
            url_node = n.first("URL")
            titl_node = n.first("TITL")
            mid = new_id("med_")
            title = titl_node.value.strip() if titl_node else ""
            url = url_node.value.strip() if url_node else ""
            stored_filename = ""
            mime_type = ""
            file_size = 0

            if file_node and file_node.value.strip():
                orig_name = file_node.value.strip()
                src_path = _find_media_file(search_dirs, orig_name)
                if src_path and src_path.is_file():
                    ext = src_path.suffix.lower() or ".bin"
                    stored_filename = f"{mid}{ext}"
                    dst = media_dir / stored_filename
                    shutil.copy2(src_path, dst)
                    file_size = dst.stat().st_size
                    mime_type = mimetypes.guess_type(str(dst))[0] or "application/octet-stream"
                else:
                    mime_type = mimetypes.guess_type(orig_name)[0] or ""

            conn.execute(
                """
                INSERT INTO media (id, gedcom_id, title, filename, mime_type, url, file_size)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (mid, n.xref, title, stored_filename, mime_type, url, file_size),
            )
            media_map[n.xref] = mid
            counts["media"] += 1

    # Sources (may link to OBJE and NOTE)
    for n in nodes:
        if n.tag == "SOUR" and n.xref:
            sid = new_id("src_")
            titl = n.first("TITL")
            auth = n.first("AUTH")
            publ = n.first("PUBL")
            text = n.first("TEXT")
            url = ""
            for obje in n.all("OBJE"):
                if obje.value in media_map:
                    mrow = conn.execute(
                        "SELECT url FROM media WHERE id = ?", (media_map[obje.value],)
                    ).fetchone()
                    if mrow and mrow["url"]:
                        url = mrow["url"]
            conn.execute(
                """
                INSERT INTO sources (id, gedcom_id, title, author, publication, text, url)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    n.xref,
                    titl.text_value().strip() if titl else "",
                    auth.text_value().strip() if auth else "",
                    publ.text_value().strip() if publ else "",
                    text.text_value().strip() if text else "",
                    url,
                ),
            )
            source_map[n.xref] = sid
            counts["sources"] += 1

    # Pass 2: INDI
    for n in nodes:
        if n.tag != "INDI" or not n.xref:
            continue
        pid = new_id("p_")
        person_map[n.xref] = pid

        name_nodes = n.all("NAME")
        if name_nodes:
            given, middle, surname, prefix, suffix = _parse_gedcom_name(name_nodes[0])
        else:
            given = middle = surname = prefix = suffix = ""

        sex_node = n.first("SEX")
        sex = (sex_node.value.strip().upper()[:1] if sex_node and sex_node.value else "U")
        if sex not in ("M", "F", "X", "U"):
            sex = "U"

        fid_node = n.first("_FID")
        fs_id = fid_node.value.strip() if fid_node else ""
        has_death = n.first("DEAT") is not None or n.first("BURI") is not None

        conn.execute(
            """
            INSERT INTO persons (
                id, gedcom_id, given_name, middle_name, surname, name_prefix, name_suffix,
                sex, is_living, familysearch_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pid,
                n.xref,
                given,
                middle,
                surname,
                prefix,
                suffix,
                sex,
                0 if has_death else 1,
                fs_id,
            ),
        )
        counts["persons"] += 1

        # Alternate names
        for alt in name_nodes[1:]:
            ag, _, asurn, _, _ = _parse_gedcom_name(alt)
            ntype_node = alt.first("TYPE")
            ntype = ntype_node.value.strip() if ntype_node else "aka"
            full = f"{ag} {asurn}".strip()
            if full:
                conn.execute(
                    """
                    INSERT INTO alternate_names (id, person_id, name_type, given_name, surname, full_name)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (new_id("an_"), pid, ntype, ag, asurn, full),
                )

        # Person events, media, notes, sources, labels
        media_order = 0
        for child in n.children:
            if child.tag in PERSON_EVENT_TAGS:
                date_node = child.first("DATE")
                plac_node = child.first("PLAC")
                caus_node = child.first("CAUS")
                type_node = child.first("TYPE")
                raw_date = clean_raw_date(date_node.value if date_node else "")
                place = plac_node.value.strip() if plac_node else ""
                desc = type_node.value.strip() if type_node else ""
                val = child.value.strip() if child.value.strip() not in ("Y", "") else ""
                cause = caus_node.value.strip() if caus_node else ""
                conn.execute(
                    """
                    INSERT INTO events (id, person_id, event_type, date_raw, date_sort, place, description, value, cause)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id("ev_"),
                        pid,
                        child.tag,
                        raw_date,
                        date_to_sort_key(raw_date),
                        place,
                        desc,
                        val,
                        cause,
                    ),
                )
                counts["events"] += 1
            elif child.tag == "OBJE":
                ref = child.value.strip()
                if ref in media_map:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO media_links (media_id, entity_type, entity_id, is_primary, sort_order)
                        VALUES (?, 'person', ?, ?, ?)
                        """,
                        (media_map[ref], pid, 1 if media_order == 0 else 0, media_order),
                    )
                    media_order += 1
            elif child.tag == "NOTE":
                ref = child.value.strip()
                content = note_texts.get(ref, child.text_value()).strip()
                if content:
                    conn.execute(
                        """
                        INSERT INTO notes (id, gedcom_id, entity_type, entity_id, content)
                        VALUES (?, ?, 'person', ?, ?)
                        """,
                        (new_id("nt_"), ref if ref.startswith("@") else None, pid, content),
                    )
                    counts["notes"] += 1
            elif child.tag == "SOUR":
                ref = child.value.strip()
                if ref in source_map:
                    page_node = child.first("PAGE")
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO source_links (source_id, entity_type, entity_id, page)
                        VALUES (?, 'person', ?, ?)
                        """,
                        (source_map[ref], pid, page_node.value.strip() if page_node else ""),
                    )
            elif child.tag in ("LABL", "_LABL"):
                ref = child.value.strip()
                if ref in label_map:
                    conn.execute(
                        "INSERT OR IGNORE INTO person_labels (person_id, label_id) VALUES (?, ?)",
                        (pid, label_map[ref]),
                    )
            elif child.tag == "WWW":
                url = child.value.strip()
                if url.startswith("http://") or url.startswith("https://"):
                    titl_node = child.first("TITL")
                    type_node = child.first("TYPE")
                    conn.execute(
                        """
                        INSERT INTO person_links (id, person_id, url, title, link_type)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            new_id("lnk_"),
                            pid,
                            url,
                            titl_node.value.strip() if titl_node else "",
                            type_node.value.strip() if type_node else "Web Home",
                        ),
                    )

    # Pass 3: FAM
    for n in nodes:
        if n.tag != "FAM" or not n.xref:
            continue
        fid = new_id("f_")
        family_map[n.xref] = fid
        husb = n.first("HUSB")
        wife = n.first("WIFE")
        p1 = person_map.get(husb.value.strip()) if husb else None
        p2 = person_map.get(wife.value.strip()) if wife else None

        rel_type = "married"
        if n.first("DIV") is not None:
            rel_type = "divorced"

        conn.execute(
            """
            INSERT INTO families (id, gedcom_id, partner1_id, partner2_id, relationship_type)
            VALUES (?, ?, ?, ?, ?)
            """,
            (fid, n.xref, p1, p2, rel_type),
        )
        counts["families"] += 1

        for idx, chil in enumerate(n.all("CHIL")):
            cid = person_map.get(chil.value.strip())
            if cid:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO family_children (family_id, child_id, birth_order)
                    VALUES (?, ?, ?)
                    """,
                    (fid, cid, idx),
                )

        for child in n.children:
            if child.tag in FAMILY_EVENT_TAGS:
                date_node = child.first("DATE")
                plac_node = child.first("PLAC")
                raw_date = clean_raw_date(date_node.value if date_node else "")
                place = plac_node.value.strip() if plac_node else ""
                conn.execute(
                    """
                    INSERT INTO events (id, family_id, event_type, date_raw, date_sort, place)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id("ev_"),
                        fid,
                        child.tag,
                        raw_date,
                        date_to_sort_key(raw_date),
                        place,
                    ),
                )
                counts["events"] += 1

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
        "gedcom",
        "",
        f"Imported {counts['persons']} people, {counts['families']} families, {counts['media']} media",
    )
    return counts
