"""SQLAlchemy engine, SQLite WAL configuration, transactional sessions, and backups."""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def _configure_sqlite_pragma(dbapi_connection, _connection_record) -> None:
    """Enforce SQLite WAL mode, foreign keys, and busy timeout."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.close()


def create_app_engine(database_url: str | None = None):
    url = database_url or get_settings().database_url
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    engine = create_engine(
        url,
        connect_args=connect_args,
        future=True,
        pool_pre_ping=True,
    )
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite_pragma)
    return engine


engine = create_app_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a transactional database session."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """Context manager for programmatic database transactions."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_db_health(db: Session) -> bool:
    """Verify database connectivity."""
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def backup_sqlite_database(source_db_path: str | Path, backup_dir: str | Path) -> Path:
    """Create a consistent online SQLite backup and verify PRAGMA integrity_check."""
    src_path = Path(source_db_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Database file not found: {src_path}")

    dest_dir = Path(backup_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest_path = dest_dir / f"signaldesk_backup_{stamp}.sqlite3"

    with sqlite3.connect(src_path) as src_conn, sqlite3.connect(dest_path) as dst_conn:
        src_conn.backup(dst_conn)
        result = dst_conn.execute("PRAGMA integrity_check;").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {result}")
    return dest_path


def restore_sqlite_database(backup_path: str | Path, target_db_path: str | Path) -> bool:
    """Verify backup integrity and restore it cleanly to target path."""
    bkp = Path(backup_path)
    if not bkp.exists():
        raise FileNotFoundError(f"Backup file not found: {bkp}")

    with sqlite3.connect(bkp) as bkp_conn:
        result = bkp_conn.execute("PRAGMA integrity_check;").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError(f"Cannot restore corrupted backup: {result}")
        with sqlite3.connect(target_db_path) as dst_conn:
            bkp_conn.backup(dst_conn)
            verify = dst_conn.execute("PRAGMA integrity_check;").fetchone()
            return bool(verify and verify[0] == "ok")
