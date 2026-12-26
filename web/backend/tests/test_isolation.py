"""Owner-only access, proved against a real Supabase stack (see README.md)."""

import os
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from main import SCHEMA, create_app

STACK = ("API_URL", "PUBLISHABLE_KEY", "DB_URL")
if missing := [name for name in STACK if name not in os.environ]:
    message = f"needs a local Supabase stack: {', '.join(missing)} not set"
    if os.environ.get("CI"):
        pytest.fail(message)
    pytest.skip(message, allow_module_level=True)

IMAGE = b"\xff\xd8\xff-meal"
TABLES_WITHOUT_RLS = """
    select relname from pg_class
    where relnamespace = 'gut_tracker'::regnamespace and relkind in ('r', 'p') and not relrowsecurity
"""


@dataclass
class Person:
    id: str
    headers: dict[str, str]


@pytest.fixture(scope="module")
def supabase() -> Iterator[httpx.Client]:
    headers = {
        "apikey": os.environ["PUBLISHABLE_KEY"],
        "Accept-Profile": SCHEMA,
        "Content-Profile": SCHEMA,
    }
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
        f"/storage/v1/object/gut-tracker-photos/{path}",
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
        "/storage/v1/object/list/gut-tracker-photos", json={"prefix": folder}, headers=headers
    )
    return [entry["name"] for entry in response.raise_for_status().json()]


def sign_url(supabase: httpx.Client, photo: str, headers: dict[str, str]) -> httpx.Response:
    return supabase.post(
        f"/storage/v1/object/sign/gut-tracker-photos/{photo}",
        json={"expiresIn": 60},
        headers=headers,
    )


def test_owner_reads_their_photo(supabase, owner, photo):
    response = supabase.get(f"/storage/v1/object/gut-tracker-photos/{photo}", headers=owner.headers)
    assert response.content == IMAGE
    assert list_folder(supabase, owner.id, owner.headers) == ["meal.jpg"]


@pytest.mark.parametrize(
    "address",
    ["object", "object/public", "object/authenticated", "object/info", "render/image/public"],
)
def test_stranger_gets_nothing_from_a_photo_address(supabase, photo, stranger, address):
    response = supabase.get(f"/storage/v1/{address}/gut-tracker-photos/{photo}", headers=stranger)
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
        db.execute("create table gut_tracker.probe as select 1 as id")
        try:
            db.execute("notify pgrst, 'reload schema'")
            # The table check above must be able to fail.
            assert db.execute(TABLES_WITHOUT_RLS).fetchall() == [("probe",)]
            wait_until_known(supabase)
            assert supabase.get("/rest/v1/probe").status_code == 401
            assert supabase.get("/rest/v1/probe", headers=owner.headers).status_code == 403
        finally:
            db.execute("drop table gut_tracker.probe")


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
    monkeypatch.setenv("ALLOWED_EMAILS", "@example.com")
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


def test_stranger_cannot_read_or_add_gut_checks(supabase, app, owner, stranger):
    def log() -> list[dict[str, str | int | None]]:
        response = app.get("/api/gut-checks", params={"day": "2026-01-02"}, headers=owner.headers)
        return response.raise_for_status().json()

    answers = {"pain": None, "bloating": 2, "urgency": 0, "stool_type": 4}
    check = {**answers, "checked_at": "2026-01-01T23:15:00Z", "utc_offset_minutes": 60}
    app.post("/api/gut-checks", json=check, headers=owner.headers).raise_for_status()
    before = log()
    assert before[0].items() >= answers.items()

    read = supabase.get("/rest/v1/gut_checks", headers=stranger)
    assert read.status_code == 401 or read.json() == []
    planted = supabase.post(
        "/rest/v1/gut_checks", json={**check, "user_id": owner.id}, headers=stranger
    )
    assert planted.is_client_error
    assert log() == before


def check_ins(app: TestClient, person: Person) -> list[dict[str, Any]]:
    response = app.get("/api/weekly-measures", headers=person.headers)
    return response.raise_for_status().json()


def save_check_in(
    app: TestClient, person: Person, measured_at: str, weight: float | None, waist: float | None
) -> None:
    check_in = {
        "weight_kg": weight,
        "waist_cm": waist,
        "measured_at": measured_at,
        "utc_offset_minutes": 60,
    }
    app.put("/api/weekly-measures", json=check_in, headers=person.headers).raise_for_status()


def test_stranger_cannot_read_or_change_weekly_measures(supabase, app, owner, stranger):
    save_check_in(app, owner, "2026-03-04T08:00:00Z", 83.7, 94)
    before = check_ins(app, owner)
    assert [check_in["weight_kg"] for check_in in before] == [83.7]

    table = "/rest/v1/weekly_measures"
    read = supabase.get(table, headers=stranger)
    assert read.status_code == 401 or read.json() == []
    # One in a new week, and one that would replace the owner's.
    for measured_at in ("2026-03-11T08:00:00Z", "2026-03-04T09:00:00Z"):
        planted = supabase.post(
            table,
            json={
                "user_id": owner.id,
                "weight_kg": 50,
                "measured_at": measured_at,
                "utc_offset_minutes": 60,
            },
            headers={**stranger, "Prefer": "resolution=merge-duplicates"},
        )
        assert planted.is_client_error
    supabase.patch(
        table, params={"user_id": f"eq.{owner.id}"}, json={"weight_kg": 50}, headers=stranger
    )
    assert check_ins(app, owner) == before


@pytest.mark.parametrize(
    "measures",
    [
        {"weight_kg": 19.9},
        {"weight_kg": 400.1},
        {"waist_cm": 29.9},
        {"waist_cm": 300.1},
        {"weight_kg": None, "waist_cm": None},
    ],
)
def test_the_table_refuses_a_mistyped_or_empty_check_in(supabase, measures):
    person = sign_up(supabase)
    row = {"measured_at": "2026-03-04T08:00:00Z", "utc_offset_minutes": 60}
    table = "/rest/v1/weekly_measures"
    # Violating a check constraint is Postgres error 23514.
    refused = supabase.post(table, json={**row, **measures}, headers=person.headers)
    assert refused.json()["code"] == "23514"
    supabase.post(table, json={**row, "weight_kg": 83.7}, headers=person.headers).raise_for_status()


def test_a_week_keeps_its_last_check_in(supabase, app):
    person = sign_up(supabase)
    save_check_in(app, person, "2026-03-02T08:00:00Z", 83.7, 94)
    # Sunday 23:30 and Monday 00:30 on the phone.
    save_check_in(app, person, "2026-03-08T22:30:00Z", 82.9, None)
    save_check_in(app, person, "2026-03-08T23:30:00Z", 82.5, 93.5)
    saved = [(c["week"], c["day"], c["weight_kg"], c["waist_cm"]) for c in check_ins(app, person)]
    assert saved == [
        ("2026-03-09", "2026-03-09", 82.5, 93.5),
        ("2026-03-02", "2026-03-08", 82.9, None),
    ]


@pytest.mark.parametrize(
    "details",
    [
        {"name": ""},
        {"name": "x" * 101},
        {"foods": [""]},
        {"foods": [None]},
        {"ingredients": ["x" * 101]},
        {"ingredients": ["x"] * 51},
    ],
)
def test_the_table_refuses_a_meal_the_app_could_not_read(supabase, owner, details):
    row = {"id": str(uuid.uuid4()), "eaten_at": "2026-01-03T08:00:00Z", "utc_offset_minutes": 0}
    refused = supabase.post("/rest/v1/meals", json={**row, **details}, headers=owner.headers)
    assert refused.json()["code"] == "23514"
    largest = {"name": "x" * 100, "foods": ["x" * 100] * 50}
    supabase.post(
        "/rest/v1/meals", json={**row, **largest}, headers=owner.headers
    ).raise_for_status()


def test_stranger_cannot_read_add_or_replace_meals(supabase, app, stranger):
    owner = sign_up(supabase)
    meal_id = str(uuid.uuid4())
    address = f"/api/meals/{meal_id}"
    meal = {
        "name": "Soup",
        "foods": ["Leek soup"],
        "ingredients": ["Onion"],
        "eaten_at": "2026-01-01T23:15:00Z",
        "utc_offset_minutes": 60,
    }

    def log() -> list[dict]:
        response = app.get("/api/meals", params={"day": "2026-01-02"}, headers=owner.headers)
        return response.raise_for_status().json()

    # A save whose answer got lost is repeated.
    for _ in range(2):
        app.put(f"{address}/photo", content=IMAGE, headers=owner.headers).raise_for_status()
        app.put(address, json=meal, headers=owner.headers).raise_for_status()
    assert log() == [{"id": meal_id, **meal}]
    assert app.get(f"{address}/photo", headers=owner.headers).content == IMAGE

    assert app.get(address, headers=stranger).status_code in (401, 404)
    assert app.get(f"{address}/photo", headers=stranger).status_code in (401, 404)
    assert app.put(address, json={**meal, "name": "Mine"}, headers=stranger).is_error
    read = supabase.get("/rest/v1/meals", headers=stranger)
    assert read.status_code == 401 or read.json() == []
    planted = {**meal, "id": str(uuid.uuid4()), "user_id": owner.id}
    assert supabase.post("/rest/v1/meals", json=planted, headers=stranger).is_client_error
    supabase.patch(
        "/rest/v1/meals", params={"id": f"eq.{meal_id}"}, json={"name": "Mine"}, headers=stranger
    )
    assert log() == [{"id": meal_id, **meal}]


def test_api_refuses_a_session_that_signed_out(supabase, app):
    person = sign_up(supabase)
    assert app.get("/api/me", headers=person.headers).json()["id"] == person.id
    supabase.post("/auth/v1/logout", headers=person.headers).raise_for_status()
    assert app.get("/api/me", headers=person.headers).status_code == 401
