import os
import sys
import tempfile
from pathlib import Path

database_file = tempfile.NamedTemporaryFile(prefix="flowpilot-test-", suffix=".db", delete=False)
database_file.close()
os.environ["FLOWPILOT_DATABASE_URL"] = f"sqlite:///{database_file.name.replace(os.sep, '/')}"
os.environ["FLOWPILOT_JWT_SECRET"] = "test-only-signing-secret"
os.environ["FLOWPILOT_DISABLE_SCHEDULER"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from database import Base, engine
from main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FLOWPILOT_AI_PROVIDER", "mock")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def account(client):
    response = client.post(
        "/auth/register",
        json={"email": "builder@example.test", "name": "Builder", "password": "safe-password-123"},
    )
    return response.json()


@pytest.fixture
def auth_headers(account):
    return {"Authorization": f"Bearer {account['access_token']}"}

@pytest.fixture(scope="session", autouse=True)
def cleanup_test_database():
    yield
    engine.dispose()
    test_path = Path(database_file.name)
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{test_path}{suffix}")
        candidate.unlink(missing_ok=True)
