"""Backup + restore drill (Phase C step 3).

The drill is the point: a backup that has never been restored is a
hope, not a backup. These tests seed a source database, back it up,
restore into a *separate* empty database, and check the restored
rows field-for-field — plus the failure modes (tampered file,
non-empty target) that must refuse loudly.
"""

import json
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine, select

from app.database import Base
from app.models import Document, Reminder, User
from app.services.backup import create_backup, restore_backup, verify_backup


def _engine(tmp_path, name):
    eng = create_engine(f"sqlite:///{tmp_path / name}")
    Base.metadata.create_all(bind=eng)
    return eng


def _seed(engine):
    from sqlalchemy.orm import Session

    with Session(engine) as session:
        user = User(
            email="student@example.edu",
            display_name="Drill Student",
            hashed_password="argon2-hash-not-a-secret",
            timezone="America/Chicago",
        )
        session.add(user)
        session.flush()
        doc = Document(
            user_id=user.id,
            type="passport",
            label="Passport",
            expiry_date=date(2027, 6, 30),
            issue_date=date(2022, 7, 1),
        )
        session.add(doc)
        session.flush()
        session.add(
            Reminder(
                user_id=user.id,
                document_id=doc.id,
                offset_days=30,
                remind_on=date(2027, 5, 31),
                status="pending",
            )
        )
        session.commit()


def test_backup_restore_round_trip(tmp_path):
    source = _engine(tmp_path, "source.db")
    _seed(source)
    path = tmp_path / "backup.json"

    manifest = create_backup(source, path)
    assert manifest["tables"] == {
        "users": 1,
        "documents": 1,
        "reminders": 1,
        "refresh_tokens": 0,
        "password_reset_tokens": 0,
        "feedback": 0,
    }
    assert verify_backup(path)["checksum"] == manifest["checksum"]

    target = _engine(tmp_path, "restored.db")
    counts = restore_backup(target, path)
    assert counts == manifest["tables"]

    from sqlalchemy.orm import Session

    with Session(target) as session:
        user = session.query(User).one()
        assert user.email == "student@example.edu"
        assert user.timezone == "America/Chicago"
        assert isinstance(user.created_at, datetime)
        doc = session.query(Document).one()
        assert doc.expiry_date == date(2027, 6, 30)
        assert isinstance(doc.expiry_date, date)
        assert not isinstance(doc.expiry_date, datetime)
        reminder = session.query(Reminder).one()
        assert reminder.remind_on == date(2027, 5, 31)
        assert reminder.document_id == doc.id


def test_restore_refuses_non_empty_target(tmp_path):
    source = _engine(tmp_path, "source.db")
    _seed(source)
    path = tmp_path / "backup.json"
    create_backup(source, path)

    target = _engine(tmp_path, "target.db")
    _seed(target)  # already holds a student — a restore must not merge
    with pytest.raises(ValueError, match="not empty"):
        restore_backup(target, path)


def test_tampered_backup_fails_verification(tmp_path):
    source = _engine(tmp_path, "source.db")
    _seed(source)
    path = tmp_path / "backup.json"
    create_backup(source, path)

    payload = json.loads(path.read_text())
    payload["tables"]["users"][0]["email"] = "attacker@example.edu"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="checksum"):
        verify_backup(path)
    target = _engine(tmp_path, "restored.db")
    with pytest.raises(ValueError, match="checksum"):
        restore_backup(target, path)


def test_wrong_format_rejected(tmp_path):
    path = tmp_path / "not-a-backup.json"
    path.write_text(json.dumps({"manifest": {"format": "other"}, "tables": {}}))
    with pytest.raises(ValueError, match="format"):
        verify_backup(path)


def test_empty_database_backup_restores(tmp_path):
    source = _engine(tmp_path, "empty.db")
    path = tmp_path / "backup.json"
    manifest = create_backup(source, path)
    assert all(count == 0 for count in manifest["tables"].values())
    target = _engine(tmp_path, "restored.db")
    assert restore_backup(target, path) == manifest["tables"]


def test_backup_file_is_atomic_and_complete(tmp_path):
    source = _engine(tmp_path, "source.db")
    _seed(source)
    path = tmp_path / "backup.json"
    create_backup(source, path)
    assert path.exists()
    assert not (tmp_path / "backup.json.tmp").exists()
    payload = json.loads(path.read_text())
    assert payload["manifest"]["created_at"]
    # Timezone-aware creation stamp, parseable back to a datetime.
    created = datetime.fromisoformat(payload["manifest"]["created_at"])
    assert created.tzinfo is not None
