import os
import tempfile

# Point the app at a throwaway database before importing it.
_fd, _path = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["STAYVALID_DATABASE_URL"] = f"sqlite:///{_path}"
os.environ["STAYVALID_SECRET_KEY"] = "test-secret-key-at-least-32-bytes-long"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine, init_db
from app.main import app
from app.ratelimit import limiter


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    init_db()
    limiter.reset()  # rate-limit state is per-process; isolate tests
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def auth_headers(client):
    response = client.post(
        "/auth/register",
        json={
            "email": "student@example.edu",
            "password": "correct-horse-9",
            "display_name": "Test Student",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
