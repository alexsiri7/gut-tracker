"""Owner-only access, proved against a real Supabase stack (see README.md)."""

import os
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from main import create_app

STACK = ("API_URL", "PUBLISHABLE_KEY", "DB_URL")
if missing := [name for name in STACK if name not in os.environ]:
    message = f"needs a local Supabase stack: {', '.join(missing)} not set"
    if os.environ.get("CI"):
        pytest.fail(message)
    pytest.skip(message, allow_module_level=True)

IMAGE = b"\xff\xd8\xff-meal"
TABLES_WITHOUT_RLS = """
    select relname from pg_class
    where relnamespace = 'public'::regnamespace and relkind in ('r', 'p') and not relrowsecurity
"""


@dataclass
class Person:
    id: str
    headers: dict[str, str]


@pytest.fixture(scope="module")
def supabase() -> Iterator[httpx.Client]:
    headers = {"apikey": os.environ["PUBLISHABLE_KEY"]}
    with httpx.Client(base_url=os.environ["API_URL"], headers=headers, timeout=60) as client:
        yield client


def sign_up(supabase: httpx.Client) -> Person:
    response = supabase.post(
        "/auth/v1/signup",
        json={"email": f"{uuid.uuid4()}@example.com", "password": "password-1"},
    )
    session = response.raise_for_status().json()
    return Person(session["user"]["id"], {"Authorization": f"Bearer {session['access_token']}"})


@pytest.fixture(scope="module")
def owner(supabase: httpx.Client) -> Person:
    return sign_up(supabase)


@pytest.fixture(scope="module", params=["signed out", "another user"])
def stranger(request: pytest.FixtureRequest, supabase: httpx.Client) -> dict[str, str]:
    return {} if request.param == "signed out" else sign_up(supabase).headers


def upload(supabase: httpx.Client, path: str, headers: dict[str, str]) -> httpx.Response:
    return supabase.post(
        f"/storage/v1/object/photos/{path}",
        content=IMAGE,
        headers={**headers, "Content-Type": "image/jpeg"},
    )


@pytest.fixture(scope="module")
def photo(supabase: httpx.Client, owner: Person) -> str:
    path = f"{owner.id}/meal.jpg"
    upload(supabase, path, owner.headers).raise_for_status()
    return path


def list_folder(supabase: httpx.Client, folder: str, headers: dict[str, str]) -> list[str]:
    response = supabase.post(
        "/storage/v1/object/list/photos", json={"prefix": folder}, headers=headers
    )
    return [entry["name"] for entry in response.raise_for_status().json()]


def sign_url(supabase: httpx.Client, photo: str, headers: dict[str, str]) -> httpx.Response:
    return supabase.post(
        f"/storage/v1/object/sign/photos/{photo}", json={"expiresIn": 60}, headers=headers
    )


def test_owner_reads_their_photo(supabase, owner, photo):
    response = supabase.get(f"/storage/v1/object/photos/{photo}", headers=owner.headers)
    assert response.content == IMAGE
    assert list_folder(supabase, owner.id, owner.headers) == ["meal.jpg"]


@pytest.mark.parametrize(
    "address",
    ["object", "object/public", "object/authenticated", "object/info", "render/image/public"],
)
def test_stranger_gets_nothing_from_a_photo_address(supabase, photo, stranger, address):
    response = supabase.get(f"/storage/v1/{address}/photos/{photo}", headers=stranger)
    assert response.is_client_error
    assert IMAGE not in response.content


def test_stranger_cannot_list_sign_or_add_photos(supabase, owner, photo, stranger):
    assert list_folder(supabase, owner.id, stranger) == []
    assert sign_url(supabase, photo, stranger).is_client_error
    assert upload(supabase, f"{owner.id}/planted.jpg", stranger).is_client_error
    assert list_folder(supabase, owner.id, owner.headers) == ["meal.jpg"]


def test_tables_are_closed_until_granted(supabase, owner):
    with psycopg.connect(os.environ["DB_URL"], autocommit=True) as db:
        assert db.execute(TABLES_WITHOUT_RLS).fetchall() == []
        db.execute("create table public.probe as select 1 as id")
        try:
            db.execute("notify pgrst, 'reload schema'")
            # The table check above must be able to fail.
            assert db.execute(TABLES_WITHOUT_RLS).fetchall() == [("probe",)]
            wait_until_known(supabase)
            assert supabase.get("/rest/v1/probe").status_code == 401
            assert supabase.get("/rest/v1/probe", headers=owner.headers).status_code == 403
        finally:
            db.execute("drop table public.probe")


def wait_until_known(supabase: httpx.Client) -> None:
    """Until PostgREST has reloaded, a new table is a 404 rather than a refusal."""
    deadline = time.monotonic() + 30
    while supabase.get("/rest/v1/probe").status_code == 404:
        assert time.monotonic() < deadline, "PostgREST never saw the table"
        time.sleep(0.2)


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("SUPABASE_URL", os.environ["API_URL"])
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", os.environ["PUBLISHABLE_KEY"])
    with TestClient(create_app()) as app:
        yield app


def test_stranger_cannot_read_add_or_remove_drinks(supabase, app, owner, stranger):
    def log() -> list[dict[str, str]]:
        response = app.get("/api/drinks", params={"day": "2026-01-02"}, headers=owner.headers)
        return response.raise_for_status().json()

    drink = {"kind": "coffee", "had_at": "2026-01-01T23:15:00Z", "utc_offset_minutes": 60}
    app.post("/api/drinks", json=drink, headers=owner.headers).raise_for_status()
    before = log()
    coffee = before[0]["id"]

    read = supabase.get("/rest/v1/drinks", headers=stranger)
    assert read.status_code == 401 or read.json() == []
    planted = supabase.post(
        "/rest/v1/drinks", json={**drink, "user_id": owner.id}, headers=stranger
    )
    assert planted.is_client_error
    supabase.delete("/rest/v1/drinks", params={"id": f"eq.{coffee}"}, headers=stranger)
    app.delete(f"/api/drinks/{coffee}", headers=stranger)
    assert log() == before


def test_stranger_cannot_reach_a_google_health_connection(supabase, app, owner, stranger):
    """Neither the access to Google Health nor the nights imported with it."""

    def rows(table: str) -> list[dict]:
        response = supabase.get(f"/rest/v1/{table}", headers=owner.headers)
        return response.raise_for_status().json()

    night = {
        "interval": {
            "startTime": "2026-01-01T23:00:00Z",
            "startUtcOffset": "0s",
            "endTime": "2026-01-02T07:00:00Z",
            "endUtcOffset": "0s",
        },
        "metadata": {"mainSleep": True},
        "summary": {"minutesAsleep": "440"},
    }
    points = {"data_points": [{"sleep": night}]}
    token = {"refresh_token": "google-token"}
    merge = {"Prefer": "resolution=merge-duplicates"}
    supabase.post(
        "/rest/v1/google_health", json=token, headers={**owner.headers, **merge}
    ).raise_for_status()
    supabase.post("/rest/v1/rpc/record_sleep", json=points, headers=owner.headers)
    before = rows("google_health"), rows("nights")
    assert [len(found) for found in before] == [1, 1]

    of_owner = {"user_id": f"eq.{owner.id}"}
    changes = {"google_health": {"refused": True}, "nights": {"minutes_asleep": 1}}
    for table, change in changes.items():
        address = f"/rest/v1/{table}"
        read = supabase.get(address, headers=stranger)
        assert read.status_code == 401 or read.json() == []
        planted = supabase.post(
            address, json={**rows(table)[0], **change}, headers={**stranger, **merge}
        )
        assert planted.is_client_error
        supabase.patch(address, params=of_owner, json=change, headers=stranger)
        supabase.delete(address, params=of_owner, headers=stranger)
    for name, arguments in {"record_sleep": points, "sleep_import_start": {}}.items():
        call = supabase.post(
            f"/rest/v1/rpc/{name}", json={**arguments, "owner": owner.id}, headers=stranger
        )
        assert call.is_client_error or call.json() is None
    app.delete("/api/google-health", headers=stranger)
    assert (rows("google_health"), rows("nights")) == before


def test_connection_state_does_not_show_the_google_token(supabase, app):
    person = sign_up(supabase)
    supabase.post(
        "/rest/v1/google_health", json={"refresh_token": "google-token"}, headers=person.headers
    ).raise_for_status()
    state = app.get("/api/google-health", headers=person.headers)
    assert state.json()["connected"] is True
    assert "google-token" not in state.text


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_the_refresh_of_all_users_is_closed_to_the_api(role):
    with psycopg.connect(os.environ["DB_URL"]) as db:
        reachable = db.execute("select has_schema_privilege(%s, 'private', 'usage')", (role,))
        assert reachable.fetchone() == (False,)


def test_api_refuses_a_session_that_signed_out(supabase, app):
    person = sign_up(supabase)
    assert app.get("/api/me", headers=person.headers).json()["id"] == person.id
    supabase.post("/auth/v1/logout", headers=person.headers).raise_for_status()
    assert app.get("/api/me", headers=person.headers).status_code == 401
