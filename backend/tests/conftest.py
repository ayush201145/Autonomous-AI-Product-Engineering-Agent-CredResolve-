from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import main as main_mod  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import Base, create_db_engine, get_db  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.db_seed import seed_initial_data  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.entities import User  # noqa: E402


@pytest.fixture()
def test_db(tmp_path: Path, monkeypatch):
    # Keep unit/integration tests deterministic and offline even when .env has live keys/remote DB
    monkeypatch.setattr(settings, "LLM_PROVIDER", "local_adapter")
    monkeypatch.setattr(settings, "LLM_MODEL", "deterministic-agent-v1")
    db_path = tmp_path / "test_resolveops.db"
    eng = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(bind=eng)
    TestingSession = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(main_mod, "engine", eng)
    monkeypatch.setattr(main_mod, "SessionLocal", TestingSession)
    session = TestingSession()
    seed_initial_data(session)
    try:
        yield session, TestingSession
    finally:
        session.close()
        eng.dispose()


@pytest.fixture()
def client(test_db):
    session, TestingSession = test_db
    app = create_app()

    def override_get_db():
        db: Session = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as tc:
        yield tc, session


def auth_headers_for(session: Session, email: str) -> dict[str, str]:
    user = session.query(User).filter(User.email == email).first()
    assert user is not None, f"Missing seeded user {email}"
    token = create_access_token(user_id=user.id, org_id=user.org_id, role_name=user.role.name)
    return {"Authorization": f"Bearer {token}"}
