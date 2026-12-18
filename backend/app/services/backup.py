"""Portable database backup + verified restore (Phase C step 3).

A backup is one JSON file holding every row of every table, plus a
manifest (per-table row counts) and a SHA-256 checksum over the
canonical form of the table data. It is a *logical* backup: it goes
through SQLAlchemy, so the same file can be created from SQLite and
restored into Postgres (or the reverse) — that is also the SQLite →
Postgres data-migration route DEPLOYMENT.md promised.

Safety rules:

- ``verify_backup`` recomputes the checksum and the row counts; a
  file that was truncated, edited, or corrupted fails loudly instead
  of restoring partial data.
- ``restore_backup`` refuses a non-empty target. A restore is a
  disaster-recovery action onto a fresh database, never a merge —
  merging two students' date sets silently would be worse than
  failing.
- Dates and datetimes are tagged in the file so they restore as real
  date/datetime values, not strings.

What a backup contains is exactly what the database contains: dates,
labels, and account fields — never document numbers, because the
schema has no column for them (see models.py). Treat the file as
sensitive anyway: it holds students' email addresses and password
hashes.
"""

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import func, select

from ..database import Base

FORMAT = "stayvalid-backup"
VERSION = 1


def _encode(value):
    if isinstance(value, datetime):
        return {"__type": "datetime", "value": value.isoformat()}
    if isinstance(value, date):
        return {"__type": "date", "value": value.isoformat()}
    return value


def _decode(value):
    if isinstance(value, dict) and set(value) == {"__type", "value"}:
        if value["__type"] == "datetime":
            return datetime.fromisoformat(value["value"])
        if value["__type"] == "date":
            return date.fromisoformat(value["value"])
    return value


def _checksum(tables: dict) -> str:
    canonical = json.dumps(tables, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create_backup(engine, output_path) -> dict:
    """Write every table's rows to ``output_path``; return the manifest."""
    from .. import models  # noqa: F401  (register tables on Base)

    tables: dict[str, list[dict]] = {}
    with engine.connect() as conn:
        for table in Base.metadata.sorted_tables:
            rows = conn.execute(select(table)).mappings().all()
            tables[table.name] = [
                {key: _encode(value) for key, value in row.items()}
                for row in rows
            ]
    manifest = {
        "format": FORMAT,
        "version": VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "tables": {name: len(rows) for name, rows in tables.items()},
        "checksum": _checksum(tables),
    }
    payload = {"manifest": manifest, "tables": tables}
    path = Path(output_path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)  # atomic: a crashed backup never leaves a partial file
    return manifest


def load_backup(input_path) -> dict:
    """Read a backup file and verify its checksum + row counts."""
    payload = json.loads(Path(input_path).read_text(encoding="utf-8"))
    manifest = payload.get("manifest", {})
    if manifest.get("format") != FORMAT or manifest.get("version") != VERSION:
        raise ValueError("not a StayValid backup file (format/version mismatch)")
    tables = payload.get("tables")
    if not isinstance(tables, dict):
        raise ValueError("backup file has no table data")
    if _checksum(tables) != manifest.get("checksum"):
        raise ValueError("backup checksum mismatch — file is corrupt or was edited")
    counts = {name: len(rows) for name, rows in tables.items()}
    if counts != manifest.get("tables"):
        raise ValueError("backup row counts do not match its manifest")
    return payload


def verify_backup(input_path) -> dict:
    """Return the manifest of a backup that passes every check."""
    return load_backup(input_path)["manifest"]


def restore_backup(engine, input_path) -> dict:
    """Restore a verified backup into an EMPTY database.

    Creates the schema if needed, inserts in foreign-key dependency
    order inside one transaction, then re-counts every table: the
    restore only succeeds when the target holds exactly the rows the
    backup promised. Returns the per-table counts.
    """
    from .. import models  # noqa: F401  (register tables on Base)

    payload = load_backup(input_path)
    tables = payload["tables"]
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            existing = conn.execute(
                select(func.count()).select_from(table)
            ).scalar_one()
            if existing:
                raise ValueError(
                    f"restore target is not empty: table {table.name!r} "
                    f"already holds {existing} row(s); refusing to merge"
                )
        for table in Base.metadata.sorted_tables:
            rows = [
                {key: _decode(value) for key, value in row.items()}
                for row in tables.get(table.name, [])
            ]
            if rows:
                conn.execute(table.insert(), rows)
        for table in Base.metadata.sorted_tables:
            restored = conn.execute(
                select(func.count()).select_from(table)
            ).scalar_one()
            expected = payload["manifest"]["tables"].get(table.name, 0)
            if restored != expected:
                raise ValueError(
                    f"restore verification failed for {table.name!r}: "
                    f"{restored} row(s) restored, backup promised {expected}"
                )
    return dict(payload["manifest"]["tables"])
