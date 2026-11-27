"""CLI helper for seeding/importing local GEDCOM or .mftpkg files into Treewalk."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import get_settings
from .db import get_db, run_migrations
from .importers.bundle import import_from_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Treewalk CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    imp = sub.add_parser("import", help="Import a local .ged file, directory, or .mftpkg bundle")
    imp.add_argument("path", type=Path, help="Path to .ged file, folder, or .mftpkg directory")
    imp.add_argument("--merge", action="store_true", help="Merge instead of replacing existing data")
    imp.add_argument("--name", type=str, default=None, help="Override tree display name")

    args = parser.parse_args()
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    run_migrations(settings.db_path, settings.migrations_dir)

    if args.cmd == "import":
        with get_db(settings) as conn:
            result = import_from_path(
                conn=conn,
                source_path=args.path,
                media_dir=settings.media_dir,
                actor_email="cli@localhost",
                replace=not args.merge,
                tree_name=args.name,
            )
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
