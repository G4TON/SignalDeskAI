"""Shared pytest fixtures with isolated SQLite WAL database and offline snapshot mode."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.session import Base, create_app_engine, get_db
from app.main import create_app
from app.services.market_data import seed_instruments_if_empty


@pytest.fixture()
def test_db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_signaldesk.sqlite3"


@pytest.fixture()
def db_session_factory(test_db_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SIGNALDESK_ENV", "test")
    monkeypatch.setenv("SIGNALDESK_MARKET_DATA_MODE", "snapshot_only")
    monkeypatch.setenv("SIGNALDESK_DATABASE_URL", f"sqlite:///{test_db_path}")
    monkeypatch.setenv("SIGNALDESK_RATE_LIMIT_PER_MINUTE", "1000")
    get_settings.cache_clear()

    engine = create_app_engine(f"sqlite:///{test_db_path}")
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with TestingSessionLocal() as db:
        seed_instruments_if_empty(db)
        db.commit()
    try:
        yield TestingSessionLocal
    finally:
        engine.dispose()
        get_settings.cache_clear()


@pytest.fixture()
def db_session(db_session_factory) -> Generator[Session, None, None]:
    db = db_session_factory()
    try:
        yield db
        db.commit()
    finally:
        db.close()


@pytest.fixture()
def client(db_session_factory) -> Generator[TestClient, None, None]:
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


def register_and_auth(
    client: TestClient, email: str, full_name: str = "Test Investor"
) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword!123", "full_name": full_name},
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
