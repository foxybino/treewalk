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


def _make_settings(tmp_path: Path, auth_mode: str = "headers", member_can_edit: bool = False) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "treewalk.db",
        media_dir=tmp_path / "data" / "media",
        static_dir=tmp_path / "no_static",
        migrations_dir=Path(__file__).resolve().parents[1] / "migrations",
        auth_mode=auth_mode,
        member_can_edit=member_can_edit,
        dev_email="dev@example.com",
        dev_roles="founder,admin",
        site_url="https://tree.example.com",
        tree_name="Test Tree",
        max_upload_mb=50,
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
