"""Exporters to standardized genealogical formats:
- GEDCOM 5.5.1 (.ged)
- GEDCOM 7.0 (.ged & .gdz with media)
- Gramps XML 1.7.1 (.gramps / .xml)
- GEDCOM-X JSON (.json)
- CSV (.csv)
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .dates import to_gedcom_date
from .repository import format_full_name


def _xref(prefix: str, idx: int) -> str:
    return f"@{prefix}{idx}@"


def _load_full_tree(conn: sqlite3.Connection) -> dict[str, Any]:
    persons = [dict(r) for r in conn.execute("SELECT * FROM persons ORDER BY id").fetchall()]
    alt_names = [dict(r) for r in conn.execute("SELECT * FROM alternate_names").fetchall()]
    families = [dict(r) for r in conn.execute("SELECT * FROM families ORDER BY id").fetchall()]
    fam_children = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM family_children ORDER BY family_id, birth_order ASC"
        ).fetchall()
    ]
    events = [dict(r) for r in conn.execute("SELECT * FROM events ORDER BY date_sort ASC").fetchall()]
    notes = [dict(r) for r in conn.execute("SELECT * FROM notes ORDER BY created_at ASC").fetchall()]
    media = [dict(r) for r in conn.execute("SELECT * FROM media ORDER BY created_at ASC").fetchall()]
    media_links = [
        dict(r) for r in conn.execute("SELECT * FROM media_links ORDER BY sort_order ASC").fetchall()
    ]
    sources = [dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY created_at ASC").fetchall()]
    source_links = [dict(r) for r in conn.execute("SELECT * FROM source_links").fetchall()]
    person_links = [dict(r) for r in conn.execute("SELECT * FROM person_links ORDER BY created_at ASC").fetchall()]
    tree_name_row = conn.execute(
        "SELECT value FROM tree_metadata WHERE key = 'tree_name'"
    ).fetchone()
    return {
        "tree_name": tree_name_row["value"] if tree_name_row else "Treewalk Family Tree",
        "persons": persons,
        "alt_names": alt_names,
        "families": families,
        "fam_children": fam_children,
        "events": events,
        "notes": notes,
        "media": media,
        "media_links": media_links,
        "sources": sources,
        "source_links": source_links,
        "person_links": person_links,
    }


def _emit_multiline(lines: list[str], level: int, tag: str, text: str) -> None:
    parts = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not parts:
        return
    lines.append(f"{level} {tag} {parts[0]}" if parts[0] else f"{level} {tag}")
    for cont in parts[1:]:
        lines.append(f"{level + 1} CONT {cont}" if cont else f"{level + 1} CONT")


def export_gedcom(conn: sqlite3.Connection, version: str = "5.5.1") -> str:
    """Export database to GEDCOM 5.5.1 or GEDCOM 7.0 UTF-8 string."""
    data = _load_full_tree(conn)
    is_v7 = version.startswith("7")
    now = datetime.now(timezone.utc)

    p_xref = {p["id"]: _xref("I", i + 1) for i, p in enumerate(data["persons"])}
    f_xref = {f["id"]: _xref("F", i + 1) for i, f in enumerate(data["families"])}
    m_xref = {m["id"]: _xref("O", i + 1) for i, m in enumerate(data["media"])}
    s_xref = {s["id"]: _xref("S", i + 1) for i, s in enumerate(data["sources"])}

    # Index relationships
    alt_by_p: dict[str, list[dict[str, Any]]] = {}
    for an in data["alt_names"]:
        alt_by_p.setdefault(an["person_id"], []).append(an)

    events_by_p: dict[str, list[dict[str, Any]]] = {}
    events_by_f: dict[str, list[dict[str, Any]]] = {}
    for ev in data["events"]:
        if ev["person_id"]:
            events_by_p.setdefault(ev["person_id"], []).append(ev)
        if ev["family_id"]:
            events_by_f.setdefault(ev["family_id"], []).append(ev)

    notes_by_entity: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for nt in data["notes"]:
        notes_by_entity.setdefault((nt["entity_type"], nt["entity_id"]), []).append(nt)

    media_by_entity: dict[tuple[str, str], list[str]] = {}
    for ml in data["media_links"]:
        media_by_entity.setdefault((ml["entity_type"], ml["entity_id"]), []).append(ml["media_id"])

    sources_by_entity: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for sl in data["source_links"]:
        sources_by_entity.setdefault((sl["entity_type"], sl["entity_id"]), []).append(sl)

    links_by_p: dict[str, list[dict[str, Any]]] = {}
    for lnk in data["person_links"]:
        links_by_p.setdefault(lnk["person_id"], []).append(lnk)

    fams_by_p: dict[str, list[str]] = {}
    for f in data["families"]:
        for pid in (f["partner1_id"], f["partner2_id"]):
            if pid:
                fams_by_p.setdefault(pid, []).append(f["id"])

    famc_by_p: dict[str, list[str]] = {}
    children_by_f: dict[str, list[str]] = {}
    for fc in data["fam_children"]:
        famc_by_p.setdefault(fc["child_id"], []).append(fc["family_id"])
        children_by_f.setdefault(fc["family_id"], []).append(fc["child_id"])

    links_by_p: dict[str, list[dict[str, Any]]] = {}
    for lnk in data["person_links"]:
        links_by_p.setdefault(lnk["person_id"], []).append(lnk)

    lines: list[str] = [
        "0 HEAD",
        "1 GEDC",
        f"2 VERS {'7.0' if is_v7 else '5.5.1'}",
    ]
    if not is_v7:
        lines.append("2 FORM LINEAGE-LINKED")
        lines.append("1 CHAR UTF-8")
    lines.extend(
        [
            "1 SOUR TREEWALK",
            "2 NAME Treewalk",
            "2 VERS 1.0.0",
            "2 CORP foxybino (https://github.com/foxybino/treewalk)",
            f"1 DATE {now.strftime('%d %b %Y').upper()}",
            f"2 TIME {now.strftime('%H:%M:%S')}",
            "1 SUBM @SUBM1@",
            "0 @SUBM1@ SUBM",
            "1 NAME Treewalk Export",
        ]
    )

    # INDI records
    for p in data["persons"]:
        pid = p["id"]
        lines.append(f"0 {p_xref[pid]} INDI")
        given = " ".join(x for x in (p["given_name"], p["middle_name"]) if x).strip()
        surname = p["surname"].strip()
        lines.append(f"1 NAME {given} /{surname}/".strip())
        if given:
            lines.append(f"2 GIVN {given}")
        if surname:
            lines.append(f"2 SURN {surname}")
        if p["name_prefix"]:
            lines.append(f"2 NPFX {p['name_prefix']}")
        if p["name_suffix"]:
            lines.append(f"2 NSFX {p['name_suffix']}")

        for an in alt_by_p.get(pid, []):
            lines.append(f"1 NAME {an['given_name']} /{an['surname']}/".strip())
            if an["name_type"]:
                lines.append(f"2 TYPE {an['name_type']}")

        if p["sex"] in ("M", "F", "X", "U"):
            lines.append(f"1 SEX {p['sex']}")

        for ev in events_by_p.get(pid, []):
            tag = ev["event_type"].upper()
            if tag == "EVEN":
                lines.append("1 EVEN")
                if ev["value"]:
                    lines.append(f"2 TYPE {ev['value']}")
            else:
                val = f" {ev['value']}" if ev["value"] else ""
                lines.append(f"1 {tag}{val}")
            if ev["date_raw"]:
                lines.append(f"2 DATE {to_gedcom_date(ev['date_raw'])}")
            if ev["place"]:
                lines.append(f"2 PLAC {ev['place']}")
            if ev["cause"]:
                lines.append(f"2 CAUS {ev['cause']}")
            if ev["description"]:
                _emit_multiline(lines, 2, "NOTE", ev["description"])

        for fid in fams_by_p.get(pid, []):
            lines.append(f"1 FAMS {f_xref[fid]}")
        for fid in famc_by_p.get(pid, []):
            lines.append(f"1 FAMC {f_xref[fid]}")

        if p["bio"]:
            _emit_multiline(lines, 1, "NOTE", p["bio"])
        for nt in notes_by_entity.get(("person", pid), []):
            _emit_multiline(lines, 1, "NOTE", nt["content"])
        for mid in media_by_entity.get(("person", pid), []):
            if mid in m_xref:
                lines.append(f"1 OBJE {m_xref[mid]}")
        for sl in sources_by_entity.get(("person", pid), []):
            if sl["source_id"] in s_xref:
                lines.append(f"1 SOUR {s_xref[sl['source_id']]}")
                if sl["page"]:
                    lines.append(f"2 PAGE {sl['page']}")
        if p["familysearch_id"]:
            lines.append(f"1 {'EXID' if is_v7 else '_FID'} {p['familysearch_id']}")
        for lnk in links_by_p.get(pid, []):
            lines.append(f"1 WWW {lnk['url']}")

    # FAM records
    for f in data["families"]:
        fid = f["id"]
        lines.append(f"0 {f_xref[fid]} FAM")
        if f["partner1_id"] and f["partner1_id"] in p_xref:
            lines.append(f"1 HUSB {p_xref[f['partner1_id']]}")
        if f["partner2_id"] and f["partner2_id"] in p_xref:
            lines.append(f"1 WIFE {p_xref[f['partner2_id']]}")
        for cid in children_by_f.get(fid, []):
            if cid in p_xref:
                lines.append(f"1 CHIL {p_xref[cid]}")
        for ev in events_by_f.get(fid, []):
            tag = ev["event_type"].upper()
            lines.append(f"1 {tag}")
            if ev["date_raw"]:
                lines.append(f"2 DATE {to_gedcom_date(ev['date_raw'])}")
            if ev["place"]:
                lines.append(f"2 PLAC {ev['place']}")
        if f["notes"]:
            _emit_multiline(lines, 1, "NOTE", f["notes"])

    # SOUR records
    for s in data["sources"]:
        lines.append(f"0 {s_xref[s['id']]} SOUR")
        if s["title"]:
            _emit_multiline(lines, 1, "TITL", s["title"])
        if s["author"]:
            _emit_multiline(lines, 1, "AUTH", s["author"])
        if s["publication"]:
            _emit_multiline(lines, 1, "PUBL", s["publication"])
        if s["text"]:
            _emit_multiline(lines, 1, "TEXT", s["text"])

    # OBJE records
    for m in data["media"]:
        lines.append(f"0 {m_xref[m['id']]} OBJE")
        if m["filename"]:
            lines.append(f"1 FILE media/{m['filename']}")
            if m["mime_type"]:
                lines.append(f"2 FORM {m['mime_type']}")
        elif m["url"]:
            lines.append(f"1 FILE {m['url']}")
        if m["title"]:
            lines.append(f"1 TITL {m['title']}")

    lines.append("0 TRLR")
    return "\n".join(lines) + "\n"


def export_gedcom_zip(
    conn: sqlite3.Connection, media_dir: Path, version: str = "7.0"
) -> bytes:
    """Export GEDCOM + media files into a .gdz (GEDCOM 7) or .zip (GEDCOM 5.5.1) archive."""
    ged_text = export_gedcom(conn, version=version)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        ged_name = "gedcom.ged" if version.startswith("7") else "family-tree.ged"
        zf.writestr(ged_name, ged_text.encode("utf-8"))
        for row in conn.execute("SELECT filename FROM media WHERE filename != ''").fetchall():
            fpath = media_dir / row["filename"]
            if fpath.is_file():
                zf.write(fpath, arcname=f"media/{row['filename']}")
    return buf.getvalue()


def export_gramps_xml(conn: sqlite3.Connection) -> str:
    """Export database to Gramps XML 1.7.1 format."""
    data = _load_full_tree(conn)
    ns = "http://gramps-project.org/xml/1.7.1/"
    ET.register_namespace("", ns)

    root = ET.Element(f"{{{ns}}}database")
    header = ET.SubElement(root, f"{{{ns}}}header")
    created = ET.SubElement(
        header,
        f"{{{ns}}}created",
        {"date": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "version": "5.1.6"},
    )
    created.text = None

    events_el = ET.SubElement(root, f"{{{ns}}}events")
    people_el = ET.SubElement(root, f"{{{ns}}}people")
    families_el = ET.SubElement(root, f"{{{ns}}}families")

    event_handles: dict[str, str] = {}
    for idx, ev in enumerate(data["events"]):
        handle = f"_ev_{idx:05d}"
        event_handles[ev["id"]] = handle
        e_el = ET.SubElement(
            events_el, f"{{{ns}}}event", {"handle": handle, "id": f"E{idx+1:04d}"}
        )
        ET.SubElement(e_el, f"{{{ns}}}type").text = ev["event_type"]
        if ev["date_raw"]:
            ET.SubElement(e_el, f"{{{ns}}}dateval", {"val": ev["date_raw"]})
        if ev["description"]:
            ET.SubElement(e_el, f"{{{ns}}}description").text = ev["description"]

    p_handles = {p["id"]: f"_p_{i:05d}" for i, p in enumerate(data["persons"])}
    f_handles = {f["id"]: f"_f_{i:05d}" for i, f in enumerate(data["families"])}

    events_by_p: dict[str, list[str]] = {}
    events_by_f: dict[str, list[str]] = {}
    for ev in data["events"]:
        if ev["person_id"]:
            events_by_p.setdefault(ev["person_id"], []).append(ev["id"])
        if ev["family_id"]:
            events_by_f.setdefault(ev["family_id"], []).append(ev["id"])

    fams_by_p: dict[str, list[str]] = {}
    for f in data["families"]:
        for pid in (f["partner1_id"], f["partner2_id"]):
            if pid:
                fams_by_p.setdefault(pid, []).append(f["id"])

    famc_by_p: dict[str, list[str]] = {}
    children_by_f: dict[str, list[str]] = {}
    for fc in data["fam_children"]:
        famc_by_p.setdefault(fc["child_id"], []).append(fc["family_id"])
        children_by_f.setdefault(fc["family_id"], []).append(fc["child_id"])

    links_by_p: dict[str, list[dict[str, Any]]] = {}
    for lnk in data["person_links"]:
        links_by_p.setdefault(lnk["person_id"], []).append(lnk)

    for idx, p in enumerate(data["persons"]):
        pid = p["id"]
        p_el = ET.SubElement(
            people_el,
            f"{{{ns}}}person",
            {"handle": p_handles[pid], "id": f"I{idx+1:04d}"},
        )
        ET.SubElement(p_el, f"{{{ns}}}gender").text = p["sex"]
        name_el = ET.SubElement(p_el, f"{{{ns}}}name", {"type": "Birth Name"})
        first = " ".join(x for x in (p["given_name"], p["middle_name"]) if x).strip()
        if first:
            ET.SubElement(name_el, f"{{{ns}}}first").text = first
        if p["surname"]:
            ET.SubElement(name_el, f"{{{ns}}}surname").text = p["surname"]
        for ev_id in events_by_p.get(pid, []):
            ET.SubElement(
                p_el,
                f"{{{ns}}}eventref",
                {"hlink": event_handles[ev_id], "role": "Primary"},
            )
        for fid in famc_by_p.get(pid, []):
            ET.SubElement(p_el, f"{{{ns}}}childof", {"hlink": f_handles[fid]})
        for fid in fams_by_p.get(pid, []):
            ET.SubElement(p_el, f"{{{ns}}}parentin", {"hlink": f_handles[fid]})
        for lnk in links_by_p.get(pid, []):
            attrs = {"href": lnk["url"], "type": lnk["link_type"] or "Web Home"}
            if lnk["title"]:
                attrs["description"] = lnk["title"]
            ET.SubElement(p_el, f"{{{ns}}}url", attrs)

    for idx, f in enumerate(data["families"]):
        fid = f["id"]
        f_el = ET.SubElement(
            families_el,
            f"{{{ns}}}family",
            {"handle": f_handles[fid], "id": f"F{idx+1:04d}"},
        )
        ET.SubElement(f_el, f"{{{ns}}}rel", {"type": f["relationship_type"].title()})
        if f["partner1_id"] in p_handles:
            ET.SubElement(f_el, f"{{{ns}}}father", {"hlink": p_handles[f["partner1_id"]]})
        if f["partner2_id"] in p_handles:
            ET.SubElement(f_el, f"{{{ns}}}mother", {"hlink": p_handles[f["partner2_id"]]})
        for ev_id in events_by_f.get(fid, []):
            ET.SubElement(
                f_el,
                f"{{{ns}}}eventref",
                {"hlink": event_handles[ev_id], "role": "Family"},
            )
        for cid in children_by_f.get(fid, []):
            if cid in p_handles:
                ET.SubElement(f_el, f"{{{ns}}}childref", {"hlink": p_handles[cid]})

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def export_gedcomx_json(conn: sqlite3.Connection) -> str:
    """Export database to FamilySearch GEDCOM-X JSON standard."""
    data = _load_full_tree(conn)
    events_by_p: dict[str, list[dict[str, Any]]] = {}
    for ev in data["events"]:
        if ev["person_id"]:
            events_by_p.setdefault(ev["person_id"], []).append(ev)

    gender_uris = {
        "M": "http://gedcomx.org/Male",
        "F": "http://gedcomx.org/Female",
        "U": "http://gedcomx.org/Unknown",
        "X": "http://gedcomx.org/Unknown",
    }
    fact_uris = {
        "BIRT": "http://gedcomx.org/Birth",
        "DEAT": "http://gedcomx.org/Death",
        "BURI": "http://gedcomx.org/Burial",
        "CHR": "http://gedcomx.org/Christening",
        "RESI": "http://gedcomx.org/Residence",
        "OCCU": "http://gedcomx.org/Occupation",
        "CENS": "http://gedcomx.org/Census",
    }

    gx_persons = []
    for p in data["persons"]:
        facts = []
        for ev in events_by_p.get(p["id"], []):
            fact: dict[str, Any] = {
                "type": fact_uris.get(ev["event_type"], f"data:,{ev['event_type']}")
            }
            if ev["date_raw"]:
                fact["date"] = {"original": ev["date_raw"]}
            if ev["place"]:
                fact["place"] = {"original": ev["place"]}
            facts.append(fact)
        gx_persons.append(
            {
                "id": p["id"],
                "living": bool(p["is_living"]),
                "gender": {"type": gender_uris.get(p["sex"], "http://gedcomx.org/Unknown")},
                "names": [
                    {
                        "nameForms": [
                            {
                                "fullText": format_full_name(p),
                                "parts": [
                                    *(
                                        [{"type": "http://gedcomx.org/Given", "value": p["given_name"]}]
                                        if p["given_name"]
                                        else []
                                    ),
                                    *(
                                        [{"type": "http://gedcomx.org/Surname", "value": p["surname"]}]
                                        if p["surname"]
                                        else []
                                    ),
                                ],
                            }
                        ]
                    }
                ],
                "facts": facts,
            }
        )

    gx_relationships = []
    children_by_f: dict[str, list[str]] = {}
    for fc in data["fam_children"]:
        children_by_f.setdefault(fc["family_id"], []).append(fc["child_id"])

    for f in data["families"]:
        if f["partner1_id"] and f["partner2_id"]:
            gx_relationships.append(
                {
                    "type": "http://gedcomx.org/Couple",
                    "person1": {"resourceId": f["partner1_id"]},
                    "person2": {"resourceId": f["partner2_id"]},
                }
            )
        for cid in children_by_f.get(f["id"], []):
            for pid in (f["partner1_id"], f["partner2_id"]):
                if pid:
                    gx_relationships.append(
                        {
                            "type": "http://gedcomx.org/ParentChild",
                            "person1": {"resourceId": pid},
                            "person2": {"resourceId": cid},
                        }
                    )

    doc = {
        "description": data["tree_name"],
        "persons": gx_persons,
        "relationships": gx_relationships,
    }
    return json.dumps(doc, indent=2)


def export_csv(conn: sqlite3.Connection) -> str:
    """Export individuals table to CSV."""
    data = _load_full_tree(conn)
    vitals: dict[str, dict[str, str]] = {}
    for ev in data["events"]:
        pid = ev["person_id"]
        if not pid:
            continue
        v = vitals.setdefault(pid, {})
        if ev["event_type"] == "BIRT" and "birth_date" not in v:
            v["birth_date"] = ev["date_raw"]
            v["birth_place"] = ev["place"]
        elif ev["event_type"] == "DEAT" and "death_date" not in v:
            v["death_date"] = ev["date_raw"]
            v["death_place"] = ev["place"]

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "given_name",
            "middle_name",
            "surname",
            "sex",
            "birth_date",
            "birth_place",
            "death_date",
            "death_place",
            "familysearch_id",
        ]
    )
    for p in data["persons"]:
        v = vitals.get(p["id"], {})
        writer.writerow(
            [
                p["id"],
                p["given_name"],
                p["middle_name"],
                p["surname"],
                p["sex"],
                v.get("birth_date", ""),
                v.get("birth_place", ""),
                v.get("death_date", ""),
                v.get("death_place", ""),
                p["familysearch_id"],
            ]
        )
    return buf.getvalue()
