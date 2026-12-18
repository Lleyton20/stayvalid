"""Backup CLI: ``python -m app.backup create|verify|restore``.

Examples (from the backend directory):

    python -m app.backup create --output backups/stayvalid-2027-01-15.json
    python -m app.backup verify backups/stayvalid-2027-01-15.json
    python -m app.backup restore backups/stayvalid-2027-01-15.json \
        --database-url sqlite:///./restored.db

``create``/``verify`` work on the configured database
(``STAYVALID_DATABASE_URL``). ``restore`` requires an explicit
``--database-url`` so a restore can never be aimed at the live
database by accident, and the service refuses a non-empty target.
"""

import argparse
import json
import sys

from sqlalchemy import create_engine

from .database import engine, normalize_database_url
from .services.backup import create_backup, restore_backup, verify_backup


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="app.backup")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="back up the configured database")
    create.add_argument("--output", required=True)

    verify = sub.add_parser("verify", help="checksum + count-check a backup file")
    verify.add_argument("file")

    restore = sub.add_parser("restore", help="restore into an empty database")
    restore.add_argument("file")
    restore.add_argument("--database-url", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            result = create_backup(engine, args.output)
        elif args.command == "verify":
            result = verify_backup(args.file)
        else:
            target = create_engine(normalize_database_url(args.database_url))
            result = {"restored": restore_backup(target, args.file)}
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
