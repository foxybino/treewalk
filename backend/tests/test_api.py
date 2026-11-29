"""End-to-end backend tests for Treewalk: RBAC, CRUD, tree graph, kinship, import/export."""

from __future__ import annotations

import io
import json
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

SAMPLE_GEDCOM = (
    "0 HEAD\r"
    "1 GEDC\r"
    "2 VERS 5.5.1\r"
    "1 CHAR UTF-8\r"
    "0 @I1@ INDI\r"
    "1 NAME Arthur /Pendelton/\r"
    "2 GIVN Arthur\r"
    "2 SURN Pendelton\r"
    "1 SEX M\r"
    "1 BIRT\r"
    "2 DATE 14 MAY 1920\r"
    "2 PLAC Boston, Massachusetts, United States\r"
    "1 DEAT\r"
    "2 DATE 02 NOV 1998\r"
    "1 FAMS @F1@\r"
    "0 @I2@ INDI\r"
    "1 NAME Clara /Pendelton/\r"
    "2 GIVN Clara\r"
    "2 SURN Pendelton\r"
    "1 NAME Clara /Holloway/\r"
    "2 TYPE maiden\r"
    "1 SEX F\r"
    "1 BIRT\r"
    "2 DATE 1923\r"
    "1 FAMS @F1@\r"
    "0 @I3@ INDI\r"
    "1 NAME Samuel /Pendelton/\r"
    "2 GIVN Samuel\r"
    "2 SURN Pendelton\r"
    "1 SEX M\r"
    "1 BIRT\r"
    "2 DATE 10/15/1950\r"
    "1 FAMC @F1@\r"
    "0 @F1@ FAM\r"
    "1 HUSB @I1@\r"
    "1 WIFE @I2@\r"
    "1 CHIL @I3@\r"
    "1 MARR\r"
    "2 DATE 12 JUN 1945\r"
    "2 PLAC Boston, Massachusetts\r"
    "0 TRLR\r"
)


def _make_settings(
    tmp_path: Path,
    auth_mode: str = "headers",
    member_can_edit: bool = False,
    proxy_secret: str = "",
    max_upload_mb: int = 50,
) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "treewalk.db",
        media_dir=tmp_path / "data" / "media",
        static_dir=tmp_path / "no_static",
        migrations_dir=Path(__file__).resolve().parents[1] / "migrations",
        auth_mode=auth_mode,
        proxy_secret=proxy_secret,
        member_can_edit=member_can_edit,
        dev_email="dev@example.com",
        dev_roles="founder,admin",
        site_url="https://tree.example.com",
        tree_name="Test Tree",
        max_upload_mb=max_upload_mb,
    )


@pytest.fixture
def client(tmp_path: Path):
    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as c:
        yield c


ADMIN_HEADERS = {"X-Auth-Email": "founder@example.com", "X-Auth-Roles": "founder,admin"}
MEMBER_HEADERS = {"X-Auth-Email": "cousin@example.com", "X-Auth-Roles": "member"}


def test_rbac_fail_closed_and_roles(client: TestClient):
    # Health is open
    assert client.get("/api/health").status_code == 200
    # Missing headers -> 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/persons").status_code == 401

    # Member can view but cannot edit or import
    me = client.get("/api/auth/me", headers=MEMBER_HEADERS)
    assert me.status_code == 200
    assert me.json()["can_view"] is True
    assert me.json()["can_edit"] is False
    assert me.json()["can_admin"] is False

    res = client.post(
        "/api/persons",
        headers=MEMBER_HEADERS,
        json={"given_name": "Blocked", "surname": "User"},
    )
    assert res.status_code == 403

    # Founder/admin has full permissions
    me_admin = client.get("/api/auth/me", headers=ADMIN_HEADERS)
    assert me_admin.status_code == 200
    assert me_admin.json()["can_admin"] is True
    assert me_admin.json()["primary_role"] == "founder"


def test_crud_tree_and_relationship_finder(client: TestClient):
    # Create parent and child
    p1 = client.post(
        "/api/persons",
        headers=ADMIN_HEADERS,
        json={
            "given_name": "Eleanor",
            "surname": "Vance",
            "sex": "F",
            "birth_date": "1955-03-10",
            "birth_place": "Seattle, WA",
        },
    ).json()
    assert p1["full_name"] == "Eleanor Vance"

    # Quick add child
    rel = client.post(
        f"/api/persons/{p1['id']}/relatives",
        headers=ADMIN_HEADERS,
        json={
            "relation": "child",
            "new_person": {"given_name": "Liam", "surname": "Vance", "sex": "M"},
        },
    )
    assert rel.status_code == 201
    child_id = rel.json()["family"]["children"][0]["id"]

    # Quick add spouse
    sp = client.post(
        f"/api/persons/{p1['id']}/relatives",
        headers=ADMIN_HEADERS,
        json={
            "relation": "spouse",
            "new_person": {"given_name": "Marcus", "surname": "Vance", "sex": "M"},
        },
    )
    assert sp.status_code == 201

    # Tree graph
    tree = client.get(f"/api/tree?root_id={p1['id']}", headers=MEMBER_HEADERS).json()
    assert tree["root_id"] == p1["id"]
    assert child_id in tree["persons"]

    # Relationship path
    path = client.get(
        f"/api/relationships/path?person_a={child_id}&person_b={p1['id']}",
        headers=MEMBER_HEADERS,
    ).json()
    assert path["connected"] is True
    assert path["label"] == "Mother"


def test_gedcom_import_and_all_exports(client: TestClient):
    imp = client.post(
        "/api/import",
        headers=ADMIN_HEADERS,
        files={"file": ("sample.ged", SAMPLE_GEDCOM.encode("utf-8"), "text/plain")},
        data={"replace": "true"},
    )
    assert imp.status_code == 200
    body = imp.json()
    assert body["format"] == "gedcom"
    assert body["counts"]["persons"] == 3
    assert body["counts"]["families"] == 1

    # Search by maiden name works
    search = client.get("/api/persons?q=Holloway", headers=MEMBER_HEADERS).json()
    assert search["total"] == 1
    assert search["items"][0]["given_name"] == "Clara"

    # GEDCOM 5.5.1 export
    g5 = client.get("/api/export/gedcom551", headers=MEMBER_HEADERS)
    assert g5.status_code == 200
    assert "2 VERS 5.5.1" in g5.text
    assert "Arthur /Pendelton/" in g5.text

    # GEDCOM 7.0 export & GDZ zip
    g7 = client.get("/api/export/gedcom7", headers=MEMBER_HEADERS)
    assert g7.status_code == 200
    assert "2 VERS 7.0" in g7.text

    gdz = client.get("/api/export/gedcom7-zip", headers=MEMBER_HEADERS)
    assert gdz.status_code == 200
    with zipfile.ZipFile(io.BytesIO(gdz.content)) as zf:
        assert "gedcom.ged" in zf.namelist()

    # Gramps XML export
    gramps = client.get("/api/export/gramps", headers=MEMBER_HEADERS)
    assert gramps.status_code == 200
    root = ET.fromstring(gramps.content)
    assert root.tag.endswith("database")

    # GEDCOM-X JSON export
    gx = client.get("/api/export/gedcomx", headers=MEMBER_HEADERS)
    assert gx.status_code == 200
    gx_data = json.loads(gx.content)
    assert len(gx_data["persons"]) == 3
    assert len(gx_data["relationships"]) >= 2

    # CSV export
    csv_res = client.get("/api/export/csv", headers=MEMBER_HEADERS)
    assert csv_res.status_code == 200
    assert "Pendelton" in csv_res.text


def test_mftpkg_zip_import(client: TestClient, tmp_path: Path):
    """Build a minimal synthetic .mftpkg SQLite package and verify zipped import."""
    pkg_dir = tmp_path / "Sample.mftpkg"
    (pkg_dir / "resources" / "pictures").mkdir(parents=True)
    (pkg_dir / "resources" / "pictures" / "test.jpg").write_bytes(b"\xff\xd8\xff\xe0fakejpg")

    db = sqlite3.connect(str(pkg_dir / "database"))
    db.executescript(
        """
        CREATE TABLE Z_PRIMARYKEY (Z_ENT INTEGER PRIMARY KEY, Z_NAME VARCHAR);
        INSERT INTO Z_PRIMARYKEY VALUES (5, 'Note'), (10, 'Source'), (13, 'Family'),
            (14, 'Person'), (19, 'MediaPicture'), (20, 'MediaURL'), (24, 'FamilyEvent'),
            (25, 'PersonEvent'), (28, 'Place'), (32, 'SourceRelation');
        CREATE TABLE ZCONCLUSIONTYPE (Z_PK INTEGER PRIMARY KEY, ZIDENTIFIER VARCHAR, ZGEDCOMTAG VARCHAR);
        INSERT INTO ZCONCLUSIONTYPE VALUES (1, '_PersonEvent_Birth', 'BIRT'), (2, '_FamilyEvent_Marriage', 'MARR');
        CREATE TABLE ZLABEL (Z_PK INTEGER PRIMARY KEY, ZTITLE VARCHAR, ZCOLORCOMPONENTSSTRING VARCHAR);
        CREATE TABLE ZLABELRELATION (Z_PK INTEGER PRIMARY KEY, ZBASEOBJECT INTEGER, ZLABEL INTEGER);
        CREATE TABLE ZADDITIONALNAME (Z_PK INTEGER PRIMARY KEY, ZCONCLUSIONTYPE INTEGER, ZPERSON INTEGER, ZFIRSTNAME VARCHAR, ZNAMEMIDDLE VARCHAR, ZLASTNAME VARCHAR);
        CREATE TABLE ZCHILDRELATION (Z_PK INTEGER PRIMARY KEY, ZCHILD INTEGER, ZFAMILY INTEGER, ZCUSTOMORDER FLOAT);
        CREATE TABLE ZMEDIARELATION (Z_PK INTEGER PRIMARY KEY, ZBASEMEDIA INTEGER, ZMEDIACONTAINER INTEGER, ZORDER FLOAT);
        CREATE TABLE ZBASEOBJECT (
            Z_PK INTEGER PRIMARY KEY, Z_ENT INTEGER, ZGEDCOMID VARCHAR,
            ZFIRSTNAME VARCHAR, ZNAMEMIDDLE VARCHAR, ZLASTNAME VARCHAR,
            ZNAMEPREFIX VARCHAR, ZNAMESUFFIX VARCHAR, ZGENDER INTEGER,
            ZISSTARTPERSON INTEGER, ZISPRIVATE INTEGER, ZFAMILYSEARCHID VARCHAR,
            ZUSERDESCRIPTION VARCHAR, ZMAN INTEGER, ZWOMAN INTEGER,
            ZPERSON1 INTEGER, ZFAMILY INTEGER, ZCONCLUSIONTYPE1 INTEGER, ZCONCLUSIONTYPE2 INTEGER,
            ZDATE2 VARCHAR, ZASSIGNEDPLACE INTEGER, ZUSERDESCRIPTION1 VARCHAR, ZVALUE VARCHAR, ZCAUSE VARCHAR,
            ZCACHED_NORMALLOCATIONSTRING VARCHAR, ZCACHED_STANDARDIZEDLOCATIONSTRING VARCHAR,
            ZTITLE VARCHAR, ZPICTUREFILEIDENTIFIER VARCHAR, ZORIGINALPICTUREFILEIDENTIFIER VARCHAR, ZURL VARCHAR,
            ZCACHED_TITLE VARCHAR, ZTEXT1 VARCHAR, ZSOURCE INTEGER, ZSOURCECONTAINER INTEGER, ZPAGE VARCHAR,
            ZOBJECT INTEGER, ZTEXT VARCHAR
        );
        INSERT INTO ZBASEOBJECT (Z_PK, Z_ENT, ZFIRSTNAME, ZLASTNAME, ZGENDER, ZISSTARTPERSON)
            VALUES (1, 14, 'Ada', 'Lovelace', 1, 1);
        INSERT INTO ZBASEOBJECT (Z_PK, Z_ENT, ZCACHED_NORMALLOCATIONSTRING)
            VALUES (2, 28, 'London, England');
        INSERT INTO ZBASEOBJECT (Z_PK, Z_ENT, ZPERSON1, ZCONCLUSIONTYPE2, ZDATE2, ZASSIGNEDPLACE)
            VALUES (3, 25, 1, 1, '''1815''', 2);
        INSERT INTO ZBASEOBJECT (Z_PK, Z_ENT, ZTITLE, ZPICTUREFILEIDENTIFIER)
            VALUES (4, 19, 'Portrait', 'pictures/test.jpg');
        INSERT INTO ZMEDIARELATION (Z_PK, ZBASEMEDIA, ZMEDIACONTAINER, ZORDER) VALUES (1, 4, 1, 0);
        """
    )
    db.commit()
    db.close()

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        for p in pkg_dir.rglob("*"):
            if p.is_file():
                zf.write(p, arcname=str(p.relative_to(tmp_path)))

    res = client.post(
        "/api/import",
        headers=ADMIN_HEADERS,
        files={"file": ("Sample.mftpkg.zip", zip_buf.getvalue(), "application/zip")},
        data={"replace": "true"},
    )
    assert res.status_code == 200
    assert res.json()["format"] == "mftpkg"
    assert res.json()["counts"]["persons"] == 1
    assert res.json()["counts"]["media"] == 1

    persons = client.get("/api/persons", headers=MEMBER_HEADERS).json()
    assert persons["items"][0]["full_name"] == "Ada Lovelace"
    assert persons["items"][0]["birth_year"] == "1815"
    assert persons["items"][0]["photo_url"] is not None


def test_internal_rbac_settings_and_role_assignment(client: TestClient):
    # Member signs in -> recorded in app_users with default role (read-only)
    assert client.get("/api/auth/me", headers=MEMBER_HEADERS).json()["can_edit"] is False
    # Member cannot access /api/users
    assert client.get("/api/users", headers=MEMBER_HEADERS).status_code == 403

    # Founder sees both users in /api/users
    users = client.get("/api/users", headers=ADMIN_HEADERS).json()
    emails = {u["email"] for u in users}
    assert "cousin@example.com" in emails
    assert "founder@example.com" in emails

    # Founder cannot be demoted
    demote_founder = client.put(
        "/api/users/founder@example.com/role",
        headers=ADMIN_HEADERS,
        json={"app_role": "viewer"},
    )
    assert demote_founder.status_code == 400

    # Founder promotes cousin to editor -> cousin can now create records
    prom = client.put(
        "/api/users/cousin@example.com/role",
        headers=ADMIN_HEADERS,
        json={"app_role": "editor"},
    )
    assert prom.status_code == 200
    assert prom.json()["app_role"] == "editor"

    me_cousin = client.get("/api/auth/me", headers=MEMBER_HEADERS).json()
    assert me_cousin["can_edit"] is True
    assert me_cousin["can_admin"] is False
    assert me_cousin["primary_role"] == "editor"

    created = client.post(
        "/api/persons",
        headers=MEMBER_HEADERS,
        json={"given_name": "Allowed", "surname": "Edit"},
    )
    assert created.status_code == 201

    # Pre-assign super_admin to a new email before first login
    pre = client.post(
        "/api/users",
        headers=ADMIN_HEADERS,
        json={"email": "co-admin@example.com", "app_role": "super_admin"},
    )
    assert pre.status_code == 201
    co_headers = {"X-Auth-Email": "co-admin@example.com", "X-Auth-Roles": "member"}
    assert client.get("/api/auth/me", headers=co_headers).json()["can_manage_users"] is True
    assert client.get("/api/users", headers=co_headers).status_code == 200


def test_change_log_diffs_and_snapshot_rollback(client: TestClient):
    # Create a person
    p = client.post(
        "/api/persons",
        headers=ADMIN_HEADERS,
        json={"given_name": "Original", "surname": "Name", "sex": "F"},
    ).json()

    # Take a manual snapshot
    snap = client.post(
        "/api/snapshots",
        headers=ADMIN_HEADERS,
        json={"label": "Before rename"},
    )
    assert snap.status_code == 201
    snap_id = snap.json()["id"]
    assert snap.json()["person_count"] == 1

    # Mutate person (edit + delete)
    upd = client.put(
        f"/api/persons/{p['id']}",
        headers=ADMIN_HEADERS,
        json={"given_name": "Renamed"},
    )
    assert upd.status_code == 200
    assert upd.json()["given_name"] == "Renamed"

    # Verify audit log captured before/after diff
    audit = client.get("/api/audit?entity_type=person", headers=ADMIN_HEADERS).json()
    update_entry = next(e for e in audit["items"] if e["action"] == "update")
    assert json.loads(update_entry["before_json"])["given_name"] == "Original"
    assert json.loads(update_entry["after_json"])["given_name"] == "Renamed"

    # Delete the person
    assert client.delete(f"/api/persons/{p['id']}", headers=ADMIN_HEADERS).status_code == 204
    assert client.get("/api/persons", headers=ADMIN_HEADERS).json()["total"] == 0

    # Rollback to snapshot -> original person is restored, safety snapshot created, audit preserved
    restored = client.post(f"/api/snapshots/{snap_id}/restore", headers=ADMIN_HEADERS)
    assert restored.status_code == 200
    assert restored.json()["safety_snapshot"]["trigger_type"] == "auto_pre_rollback"

    after = client.get("/api/persons", headers=ADMIN_HEADERS).json()
    assert after["total"] == 1
    assert after["items"][0]["given_name"] == "Original"

    snaps = client.get("/api/snapshots", headers=ADMIN_HEADERS).json()
    assert len(snaps) == 2


def test_person_links_and_gedcom_gramps_export(client: TestClient):
    p = client.post(
        "/api/persons",
        headers=ADMIN_HEADERS,
        json={"given_name": "Grace", "surname": "Hopper", "sex": "F"},
    ).json()

    # Reject non-http(s) schemes
    bad = client.post(
        f"/api/persons/{p['id']}/links",
        headers=ADMIN_HEADERS,
        json={"url": "javascript:alert(1)", "title": "Bad"},
    )
    assert bad.status_code == 400

    # Add valid link
    lnk = client.post(
        f"/api/persons/{p['id']}/links",
        headers=ADMIN_HEADERS,
        json={
            "url": "https://en.wikipedia.org/wiki/Grace_Hopper",
            "title": "Wikipedia",
            "link_type": "Wikipedia",
        },
    )
    assert lnk.status_code == 201
    link_id = lnk.json()["id"]

    # Present in person detail
    detail = client.get(f"/api/persons/{p['id']}", headers=MEMBER_HEADERS).json()
    assert len(detail["links"]) == 1
    assert detail["links"][0]["url"] == "https://en.wikipedia.org/wiki/Grace_Hopper"

    # Present in GEDCOM 5.5.1, GEDCOM 7.0, and Gramps XML exports
    g7 = client.get("/api/export/gedcom7", headers=MEMBER_HEADERS).text
    assert "1 WWW https://en.wikipedia.org/wiki/Grace_Hopper" in g7

    gramps = client.get("/api/export/gramps", headers=MEMBER_HEADERS).text
    assert 'href="https://en.wikipedia.org/wiki/Grace_Hopper"' in gramps

    # Round-trip GEDCOM import preserves WWW link
    imp = client.post(
        "/api/import",
        headers=ADMIN_HEADERS,
        files={"file": ("roundtrip.ged", g7.encode("utf-8"), "text/plain")},
        data={"replace": "true"},
    )
    assert imp.status_code == 200
    reimported = client.get("/api/persons", headers=MEMBER_HEADERS).json()["items"][0]
    re_detail = client.get(f"/api/persons/{reimported['id']}", headers=MEMBER_HEADERS).json()
    assert re_detail["links"][0]["url"] == "https://en.wikipedia.org/wiki/Grace_Hopper"

    # Delete link
    assert client.delete(f"/api/links/{re_detail['links'][0]['id']}", headers=ADMIN_HEADERS).status_code == 204
    assert link_id != ""


def test_security_proxy_secret_media_sniffing_and_zip_limits(tmp_path: Path):
    from app.importers.bundle import _safe_extract_zip

    # 1. Shared proxy secret prevents forged X-Auth-Roles headers
    secret_app = create_app(_make_settings(tmp_path / "sec", proxy_secret="s3cr3t-token", max_upload_mb=1))
    with TestClient(secret_app) as sc:
        assert sc.get("/api/auth/me", headers=ADMIN_HEADERS).status_code == 403
        ok_headers = {**ADMIN_HEADERS, "X-Treewalk-Proxy-Secret": "s3cr3t-token"}
        assert sc.get("/api/auth/me", headers=ok_headers).status_code == 200

        p = sc.post(
            "/api/persons",
            headers=ok_headers,
            json={"given_name": "Test", "surname": "User"},
        ).json()

        # 2. Reject HTML disguised as .jpg with Content-Type: text/html
        xss = sc.post(
            f"/api/persons/{p['id']}/media",
            headers=ok_headers,
            files={"file": ("evil.jpg", b"<html><script>alert(1)</script></html>", "text/html")},
        )
        assert xss.status_code == 400

        # Valid JPEG ignores spoofed text/html MIME and serves with nosniff + sandbox CSP
        good_jpg = sc.post(
            f"/api/persons/{p['id']}/media",
            headers=ok_headers,
            files={"file": ("photo.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF", "text/html")},
        )
        assert good_jpg.status_code == 201
        assert good_jpg.json()["mime_type"] == "image/jpeg"
        served = sc.get(good_jpg.json()["file_url"], headers=ok_headers)
        assert served.status_code == 200
        assert served.headers["content-type"].startswith("image/jpeg")
        assert served.headers["x-content-type-options"] == "nosniff"
        assert "sandbox" in served.headers["content-security-policy"]

        # PDF serves as attachment
        good_pdf = sc.post(
            f"/api/persons/{p['id']}/media",
            headers=ok_headers,
            files={"file": ("doc.pdf", b"%PDF-1.7\n%test", "application/pdf")},
        )
        assert good_pdf.status_code == 201
        served_pdf = sc.get(good_pdf.json()["file_url"], headers=ok_headers)
        assert "attachment" in served_pdf.headers.get("content-disposition", "")

        # 3. Streaming upload size cap returns 413
        too_big = sc.post(
            f"/api/persons/{p['id']}/media",
            headers=ok_headers,
            files={"file": ("huge.jpg", b"\xff\xd8\xff" + b"0" * (1024 * 1024 + 10), "image/jpeg")},
        )
        assert too_big.status_code == 413

    # 4. ZIP extraction enforces total extracted size & member count caps
    zpath = tmp_path / "bomb.zip"
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", b"A" * 5000)
    with pytest.raises(ValueError, match="extracted size limit|per-file"):
        _safe_extract_zip(zpath, tmp_path / "out1", max_member_bytes=1024, max_total_bytes=2048)
    with pytest.raises(ValueError, match="file count"):
        _safe_extract_zip(zpath, tmp_path / "out2", max_members=0)


def test_event_audit_summary_edit_and_full_tree(client: TestClient):
    p = client.post(
        "/api/persons",
        headers=ADMIN_HEADERS,
        json={"given_name": "Eleanor", "surname": "Fox", "sex": "F"},
    ).json()
    ev = client.post(
        f"/api/persons/{p['id']}/events",
        headers=ADMIN_HEADERS,
        json={"event_type": "DEAT", "date_raw": "14 Nov 2026", "place": "Ridgewood, NJ"},
    )
    assert ev.status_code == 201
    ev_id = ev.json()["id"]

    # Edit the event
    upd = client.put(
        f"/api/events/{ev_id}",
        headers=ADMIN_HEADERS,
        json={"place": "Paramus, NJ", "description": "Peacefully at home"},
    )
    assert upd.status_code == 200
    assert upd.json()["place"] == "Paramus, NJ"

    # Audit log has rich human-readable summaries and before/after diffs
    audit = client.get("/api/audit?entity_type=event", headers=ADMIN_HEADERS).json()["items"]
    create_entry = next(e for e in audit if e["action"] == "create")
    update_entry = next(e for e in audit if e["action"] == "update")
    assert "Death for Eleanor Fox" in create_entry["summary"]
    assert "14 Nov 2026" in create_entry["summary"]
    assert "Paramus, NJ" in update_entry["summary"]
    assert json.loads(update_entry["before_json"])["place"] == "Ridgewood, NJ"
    assert json.loads(update_entry["after_json"])["place"] == "Paramus, NJ"

    # Full tree returns disconnected people too
    p2 = client.post(
        "/api/persons",
        headers=ADMIN_HEADERS,
        json={"given_name": "Unlinked", "surname": "Branch", "sex": "M"},
    ).json()
    full_tree = client.get(f"/api/tree?root_id={p['id']}&full=true", headers=MEMBER_HEADERS).json()
    assert p["id"] in full_tree["persons"]
    assert p2["id"] in full_tree["persons"]

    # Focused tree flags expandable branches and expands them via ?expand=
    gp = client.post(
        "/api/persons", headers=ADMIN_HEADERS, json={"given_name": "Grand", "surname": "Fox"}
    ).json()
    par = client.post(
        "/api/persons", headers=ADMIN_HEADERS, json={"given_name": "Parent", "surname": "Fox"}
    ).json()
    client.post(
        f"/api/persons/{par['id']}/relatives",
        headers=ADMIN_HEADERS,
        json={"relation": "parent", "existing_person_id": gp["id"]},
    )
    client.post(
        f"/api/persons/{p['id']}/relatives",
        headers=ADMIN_HEADERS,
        json={"relation": "parent", "existing_person_id": par["id"]},
    )
    shallow = client.get(
        f"/api/tree?root_id={p['id']}&ancestors=1&descendants=0", headers=MEMBER_HEADERS
    ).json()
    assert par["id"] in shallow["persons"]
    assert gp["id"] not in shallow["persons"]
    assert shallow["expandable"][par["id"]]["ancestors"] is True

    expanded = client.get(
        f"/api/tree?root_id={p['id']}&ancestors=1&descendants=0&expand={par['id']}",
        headers=MEMBER_HEADERS,
    ).json()
    assert gp["id"] in expanded["persons"]


def test_event_validation_custom_label_and_shared_marriage(client: TestClient):
    p = client.post(
        "/api/persons",
        headers=ADMIN_HEADERS,
        json={"given_name": "Clara", "surname": "Fox", "sex": "F", "is_living": True},
    ).json()

    # Duplicate singleton event (BIRT) rejected
    assert (
        client.post(
            f"/api/persons/{p['id']}/events",
            headers=ADMIN_HEADERS,
            json={"event_type": "BIRT", "date_raw": "1950"},
        ).status_code
        == 201
    )
    dup_birt = client.post(
        f"/api/persons/{p['id']}/events",
        headers=ADMIN_HEADERS,
        json={"event_type": "BIRT", "date_raw": "1951"},
    )
    assert dup_birt.status_code == 400

    # Death event forces is_living=False and prevents re-enabling is_living
    assert (
        client.post(
            f"/api/persons/{p['id']}/events",
            headers=ADMIN_HEADERS,
            json={"event_type": "DEAT", "date_raw": "2020"},
        ).status_code
        == 201
    )
    upd = client.put(
        f"/api/persons/{p['id']}",
        headers=ADMIN_HEADERS,
        json={"is_living": True},
    ).json()
    assert upd["is_living"] is False

    # Generic EVEN requires custom label and exports as 2 TYPE
    no_label = client.post(
        f"/api/persons/{p['id']}/events",
        headers=ADMIN_HEADERS,
        json={"event_type": "EVEN", "date_raw": "1975"},
    )
    assert no_label.status_code == 400

    custom = client.post(
        f"/api/persons/{p['id']}/events",
        headers=ADMIN_HEADERS,
        json={"event_type": "EVEN", "value": "Naturalization", "date_raw": "1975"},
    )
    assert custom.status_code == 201
    g7 = client.get("/api/export/gedcom7", headers=MEMBER_HEADERS).text
    assert "1 EVEN\n2 TYPE Naturalization" in g7


def test_removal_impact_root_guard_and_ghost_family_cleanup(client: TestClient):
    # Create root person + spouse + child
    root = client.post(
        "/api/persons",
        headers=ADMIN_HEADERS,
        json={"given_name": "Jeremiah", "surname": "Vanderbeck", "sex": "M", "is_root": True},
    ).json()
    spouse = client.post(
        "/api/persons",
        headers=ADMIN_HEADERS,
        json={"given_name": "Elmira", "surname": "Shuart", "sex": "F"},
    ).json()
    child = client.post(
        "/api/persons",
        headers=ADMIN_HEADERS,
        json={"given_name": "Charles", "surname": "Vanderbeck", "sex": "M"},
    ).json()

    fam = client.post(
        "/api/families",
        headers=ADMIN_HEADERS,
        json={"partner1_id": root["id"], "partner2_id": spouse["id"], "child_ids": [child["id"]]},
    ).json()
    client.post(
        f"/api/families/{fam['id']}/events",
        headers=ADMIN_HEADERS,
        json={"event_type": "MARR", "date_raw": "1860"},
    )

    # 1. Root person deletion is blocked while other people exist
    root_impact = client.get(
        f"/api/persons/{root['id']}/delete-impact", headers=ADMIN_HEADERS
    ).json()
    assert root_impact["blocked"] is True
    assert "Root Person" in (root_impact["block_reason"] or "")
    del_root = client.delete(f"/api/persons/{root['id']}", headers=ADMIN_HEADERS)
    assert del_root.status_code == 409

    # 2. Deleting the family warns about deleted Marriage event, unlinked child, and orphaned people
    fam_impact = client.get(
        f"/api/families/{fam['id']}/delete-impact", headers=ADMIN_HEADERS
    ).json()
    assert fam_impact["blocked"] is False
    assert fam_impact["splits_tree"] is True
    assert len(fam_impact["deleted_events"]) == 1
    assert fam_impact["deleted_events"][0]["label"] == "Marriage"
    assert len(fam_impact["unlinked_children"]) == 1
    assert len(fam_impact["orphaned_people"]) == 3
    assert any("Marriage (1860)" in w for w in fam_impact["warnings"])

    # 3. Unlinking child when it's their only connection warns about orphaning
    unlink_impact = client.get(
        f"/api/families/{fam['id']}/children/{child['id']}/unlink-impact", headers=ADMIN_HEADERS
    ).json()
    assert unlink_impact["splits_tree"] is True
    assert [p["id"] for p in unlink_impact["orphaned_people"]] == [child["id"]]

    # If a duplicate parent family exists, unlinking from one does NOT orphan the child
    dup_fam = client.post(
        "/api/families",
        headers=ADMIN_HEADERS,
        json={"partner1_id": root["id"], "partner2_id": spouse["id"], "child_ids": [child["id"]]},
    ).json()
    dup_unlink_impact = client.get(
        f"/api/families/{dup_fam['id']}/children/{child['id']}/unlink-impact",
        headers=ADMIN_HEADERS,
    ).json()
    assert dup_unlink_impact["splits_tree"] is False
    assert dup_unlink_impact["orphaned_people"] == []
    client.delete(f"/api/families/{dup_fam['id']}", headers=ADMIN_HEADERS)

    # 4. Ghost family cleanup: deleting both partners of a childless family cleans up the empty family
    p_a = client.post(
        "/api/persons", headers=ADMIN_HEADERS, json={"given_name": "Ghost", "surname": "One"}
    ).json()
    p_b = client.post(
        "/api/persons", headers=ADMIN_HEADERS, json={"given_name": "Ghost", "surname": "Two"}
    ).json()
    ghost_fam = client.post(
        "/api/families",
        headers=ADMIN_HEADERS,
        json={"partner1_id": p_a["id"], "partner2_id": p_b["id"]},
    ).json()
    assert client.delete(f"/api/persons/{p_a['id']}", headers=ADMIN_HEADERS).status_code == 204
    assert client.delete(f"/api/persons/{p_b['id']}", headers=ADMIN_HEADERS).status_code == 204
    # Ghost family should have been automatically removed
    assert client.get(f"/api/families/{ghost_fam['id']}", headers=ADMIN_HEADERS).status_code == 404







