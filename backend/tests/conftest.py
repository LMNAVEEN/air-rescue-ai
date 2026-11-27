import os
import tempfile

os.environ["DB_URL"] = "sqlite:///" + os.path.join(tempfile.gettempdir(), "air_rescue_test.db").replace("\\", "/")
os.environ["GEMINI_API_KEY"] = ""          # degraded mode: templates only (overrides any .env)
os.environ["GROQ_API_KEY"] = ""
os.environ["FEED_ENABLED"] = "false"       # tests drive the live feed explicitly

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.database.database import SessionLocal  # noqa: E402
from backend.main import app  # noqa: E402
from backend.orchestrator import workflow as wf  # noqa: E402


@pytest.fixture()
def db():
    s = SessionLocal()
    wf.demo_reset(s)
    yield s
    s.close()


def _login(c: TestClient, **body) -> dict:
    r = c.post("/auth/login", json=body)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def raw(db):
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def client(raw):
    """Controller session."""
    raw.headers.update(_login(raw, username="controller", password="control123"))
    return raw


@pytest.fixture()
def admin_headers(raw):
    return _login(raw, username="admin", password="admin123")


def passenger_headers(c: TestClient, db, passenger_id: str) -> dict:
    from backend.database.models import Passenger
    p = db.get(Passenger, passenger_id)
    return _login(c, passenger_id=p.id, surname=p.name.split()[-1])


def start(client, key: str) -> tuple[int, dict]:
    r = client.post(f"/scenarios/{key}/start")
    assert r.status_code == 200, r.text
    did = r.json()["id"]
    return did, client.get(f"/recovery/{did}/plans").json()
