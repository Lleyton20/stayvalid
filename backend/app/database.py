from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    """Accept the spellings hosts actually hand out.

    Some Postgres providers still give ``postgres://`` URLs, which
    SQLAlchemy 2 rejects; rewrite that scheme to ``postgresql://``.
    Everything else passes through unchanged.
    """
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://") :]
    return url


DATABASE_URL = normalize_database_url(settings.database_url)

connect_args = (
    {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
)
# pool_pre_ping keeps long-lived API/worker processes from handing
# out a connection Postgres closed while idle.
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)

    Base.metadata.create_all(bind=engine)
    _apply_lightweight_migrations()


def _apply_lightweight_migrations() -> None:
    """Add columns introduced after a database was first created.

    create_all() never alters existing tables. Until the Postgres move
    (when Alembic takes over — see ARCHITECTURE.md), this idempotent
    check keeps old SQLite files working across upgrades.
    """
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("users")}
    if "token_version" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE users ADD COLUMN token_version "
                    "INTEGER NOT NULL DEFAULT 0"
                )
            )
    if "timezone" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE users ADD COLUMN timezone "
                    "VARCHAR(64) NOT NULL DEFAULT 'UTC'"
                )
            )
    if "reminder_channel" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE users ADD COLUMN reminder_channel "
                    "VARCHAR(20) NOT NULL DEFAULT 'email'"
                )
            )
    if "quiet_start" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text("ALTER TABLE users ADD COLUMN quiet_start VARCHAR(5)")
            )
    if "quiet_end" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text("ALTER TABLE users ADD COLUMN quiet_end VARCHAR(5)")
            )
    if "totp_secret" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text("ALTER TABLE users ADD COLUMN totp_secret VARCHAR(64)")
            )
    if "totp_enabled" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE users ADD COLUMN totp_enabled "
                    "INTEGER NOT NULL DEFAULT 0"
                )
            )
    if "totp_last_step" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text("ALTER TABLE users ADD COLUMN totp_last_step INTEGER")
            )
