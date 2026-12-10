"""Run with:  python -m pytest -q   (uses a temporary SQLite database)"""
import importlib
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def make_app(db_path):
    os.environ.pop("DB_HOST", None)
    os.environ["SQLITE_PATH"] = str(db_path)
    os.environ["SECRET_KEY"] = "test"
    import app as app_module
    importlib.reload(app_module)
    a = app_module.app
    a.config["TESTING"] = True
    return a


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def client(db_path):
    return make_app(db_path).test_client()


def create_poll(client, **overrides):
    data = {
        "title": "Project sync",
        "description": "Weekly check-in",
        "organizer": "Cole",
        "duration": "30",
        "slot": ["2026-12-01T10:00", "2026-12-01T14:00", "2026-12-02T09:00"],
    }
    data.update(overrides)
    resp = client.post("/polls", data=data)
    assert resp.status_code == 302, resp.data
    return re.search(r"/p/([^/]+)/created", resp.headers["Location"]).group(1)


def slot_ids(client, poll_id):
    html = client.get(f"/p/{poll_id}").get_data(as_text=True)
    return re.findall(r'name="slot" value="(\d+)"', html)


def test_home_and_health(client):
    assert client.get("/").status_code == 200
    data = client.get("/healthz").get_json()
    assert data["status"] == "ok" and data["database"] == "sqlite"


def test_full_flow(client):
    poll_id = create_poll(client)
    created = client.get(f"/p/{poll_id}/created").get_data(as_text=True)
    assert f"/p/{poll_id}" in created  # shareable link shown

    ids = slot_ids(client, poll_id)
    assert len(ids) == 3
    r = client.post(f"/p/{poll_id}/respond", data={"name": "Alex", "slot": ids[:2]})
    assert r.status_code == 302
    client.post(f"/p/{poll_id}/respond", data={"name": "Jordan", "slot": [ids[1]]})

    html = client.get(f"/p/{poll_id}/results").get_data(as_text=True)
    assert "Alex" in html and "Jordan" in html
    assert "2 / 2" in html and "1 / 2" in html and "0 / 2" in html


def test_same_name_updates_response(client):
    poll_id = create_poll(client)
    ids = slot_ids(client, poll_id)
    client.post(f"/p/{poll_id}/respond", data={"name": "Alex", "slot": ids})
    client.post(f"/p/{poll_id}/respond", data={"name": "alex", "slot": [ids[0]]})
    html = client.get(f"/p/{poll_id}/results").get_data(as_text=True)
    assert "1 participant so far" in html


def test_validation(client):
    assert client.post("/polls", data={"title": "", "slot": ["2026-12-01T10:00"]}).status_code == 400
    assert client.post("/polls", data={"title": "x", "slot": []}).status_code == 400
    assert client.post("/polls", data={"title": "x", "slot": ["not-a-date"]}).status_code == 400
    poll_id = create_poll(client)
    assert client.post(f"/p/{poll_id}/respond", data={"name": "  "}).status_code == 400


def test_unknown_poll_404(client):
    assert client.get("/p/nope").status_code == 404


def test_escapes_html(client):
    poll_id = create_poll(client, title="<script>alert(1)</script>")
    html = client.get(f"/p/{poll_id}").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html


def test_data_survives_restart(db_path):
    """Simulates an app restart/redeploy: a brand-new app instance sees the old data."""
    first = make_app(db_path).test_client()
    poll_id = create_poll(first)
    first.post(f"/p/{poll_id}/respond", data={"name": "Alex", "slot": slot_ids(first, poll_id)})

    second = make_app(db_path).test_client()
    html = second.get(f"/p/{poll_id}/results").get_data(as_text=True)
    assert "Alex" in html
