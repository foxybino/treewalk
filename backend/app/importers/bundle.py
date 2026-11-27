"""Unified importer handling uploaded .ged files, .zip archives (GEDCOM+media or .mftpkg), and local paths."""

from __future__ import annotations

import sqlite3
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from .gedcom import import_gedcom
from .mftpkg import import_mftpkg


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    """Safely extract zip contents preventing path traversal (Zip Slip)."""
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            # Ignore macOS AppleDouble junk
            if "__MACOSX" in member.filename or Path(member.filename).name.startswith("._"):
                continue
            target = (dest_dir / member.filename).resolve()
            if not str(target).startswith(str(dest_resolved)):
                raise ValueError(f"Unsafe zip member path: {member.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, open(target, "wb") as dst:
                dst.write(src.read())


def import_uploaded_bytes(
    conn: sqlite3.Connection,
    filename: str,
    payload: bytes,
    media_dir: Path,
    actor_email: str,
    replace: bool = True,
) -> dict[str, Any]:
    """Detect format from filename/payload and import into SQLite."""
    lower = filename.lower()
    tree_name = Path(filename).stem.replace(".mftpkg", "").strip() or None

    if lower.endswith(".ged") or lower.endswith(".gedcom"):
        text = payload.decode("utf-8", errors="replace")
        counts = import_gedcom(
            conn=conn,
            gedcom_text=text,
            media_dir=media_dir,
            actor_email=actor_email,
            replace=replace,
            tree_name=tree_name,
        )
        return {"format": "gedcom", "counts": counts}

    if lower.endswith(".zip") or lower.endswith(".gdz") or lower.endswith(".mftpkg.zip"):
        with tempfile.TemporaryDirectory(prefix="treewalk_import_") as tmp:
            tmp_path = Path(tmp)
            archive_path = tmp_path / "upload.zip"
            archive_path.write_bytes(payload)
            extract_dir = tmp_path / "extracted"
            extract_dir.mkdir()
            _safe_extract_zip(archive_path, extract_dir)
            return import_from_path(
                conn=conn,
                source_path=extract_dir,
                media_dir=media_dir,
                actor_email=actor_email,
                replace=replace,
                tree_name=tree_name,
            )

    raise ValueError(
        "Unsupported file format. Upload a .ged file, a .zip/.gdz containing GEDCOM + media, or a zipped .mftpkg package."
    )


def import_from_path(
    conn: sqlite3.Connection,
    source_path: Path,
    media_dir: Path,
    actor_email: str,
    replace: bool = True,
    tree_name: str | None = None,
) -> dict[str, Any]:
    """Import from a local file or directory (supports .ged or .mftpkg)."""
    if source_path.is_file():
        if source_path.suffix.lower() in (".ged", ".gedcom"):
            text = source_path.read_text(encoding="utf-8", errors="replace")
            counts = import_gedcom(
                conn=conn,
                gedcom_text=text,
                media_dir=media_dir,
                actor_email=actor_email,
                source_media_dirs=[source_path.parent],
                replace=replace,
                tree_name=tree_name or source_path.stem,
            )
            return {"format": "gedcom", "counts": counts}
        raise ValueError(f"Unsupported file: {source_path.name}")

    if not source_path.is_dir():
        raise ValueError(f"Path not found: {source_path}")

    # Check if this directory itself or a nested directory is an .mftpkg bundle
    if (source_path / "database").is_file():
        counts = import_mftpkg(
            conn=conn,
            mftpkg_dir=source_path,
            media_dir=media_dir,
            actor_email=actor_email,
            replace=replace,
            tree_name=tree_name or source_path.stem,
        )
        return {"format": "mftpkg", "counts": counts}

    for candidate in sorted(source_path.rglob("database")):
        if candidate.is_file() and candidate.parent.name.endswith(".mftpkg"):
            counts = import_mftpkg(
                conn=conn,
                mftpkg_dir=candidate.parent,
                media_dir=media_dir,
                actor_email=actor_email,
                replace=replace,
                tree_name=tree_name or candidate.parent.stem,
            )
            return {"format": "mftpkg", "counts": counts}

    # Otherwise look for a .ged file
    ged_files = sorted(source_path.rglob("*.ged"))
    if ged_files:
        ged_file = ged_files[0]
        text = ged_file.read_text(encoding="utf-8", errors="replace")
        counts = import_gedcom(
            conn=conn,
            gedcom_text=text,
            media_dir=media_dir,
            actor_email=actor_email,
            source_media_dirs=[ged_file.parent, source_path],
            replace=replace,
            tree_name=tree_name or ged_file.stem,
        )
        return {"format": "gedcom", "counts": counts}

    raise ValueError("No .ged file or .mftpkg database found in the uploaded archive.")
