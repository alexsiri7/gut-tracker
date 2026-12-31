"""Owner-only access, proved against a real Supabase stack (see README.md)."""

import io
import json
import os
import socket
import ssl
import subprocess
import threading
import time
import uuid
from base64 import urlsafe_b64encode
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from database import SCHEMA
from google_health import GoogleHealth
from main import MOST_PHOTO_BYTES, create_app
from photos import photo_name

STACK = ("API_URL", "PUBLISHABLE_KEY", "DB_URL")
if missing := [name for name in STACK if name not in os.environ]:
    message = f"needs a local Supabase stack: {', '.join(missing)} not set"
    if os.environ.get("CI"):
        pytest.fail(message)
    pytest.skip(message, allow_module_level=True)

IMAGE = b"\xff\xd8\xff\xda\x00\x02-meal"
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


def sign_up(supabase: httpx.Client, email: str | None = None) -> Person:
    response = supabase.post(
        "/auth/v1/signup",
        json={"email": email or f"{uuid.uuid4()}@example.com", "password": "password-1"},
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
    path = f"{owner.id}/{photo_name(uuid.uuid4())}"
    upload(supabase, path, owner.headers).raise_for_status()
    return path


@pytest.mark.parametrize(
    ("content", "content_type", "stored"),
    [
        (IMAGE.ljust(MOST_PHOTO_BYTES, b"x"), "image/jpeg", True),
        (IMAGE.ljust(MOST_PHOTO_BYTES + 1, b"x"), "image/jpeg", False),
        (b"<script>", "text/html", False),
    ],
)
def test_storage_itself_takes_only_jpegs_up_to_the_limit(supabase, content, content_type, stored):
    person = sign_up(supabase)
    name = photo_name(uuid.uuid4())
    response = supabase.post(
        f"/storage/v1/object/gut-tracker-photos/{person.id}/{name}",
        content=content,
        headers={**person.headers, "Content-Type": content_type},
    )
    assert response.is_success is stored
    assert list_folder(supabase, person.id, person.headers) == ([name] if stored else [])


@pytest.mark.parametrize(
    "name",
    [
        "meal.jpg",
        f"sub/{uuid.uuid4()}.jpg",
        f"prefix-{uuid.uuid4()}.jpg",
        f"{uuid.uuid4()}.jpg/extra",
        f"{str(uuid.uuid4()).upper()}.jpg",
    ],
)
def test_storage_refuses_names_the_app_never_writes(supabase, name):
    person = sign_up(supabase)
    assert upload(supabase, f"{person.id}/{name}", person.headers).is_client_error
    assert list_folder(supabase, person.id, person.headers) == []


def test_storage_refuses_upload_into_another_users_folder_with_own_id(supabase):
    owner, other = sign_up(supabase), sign_up(supabase)
    path = f"{owner.id}/{other.id}/{photo_name(uuid.uuid4())}"
    assert upload(supabase, path, other.headers).is_client_error
    assert list_folder(supabase, owner.id, owner.headers) == []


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
    assert list_folder(supabase, owner.id, owner.headers) == [photo.rsplit("/", 1)[1]]


@pytest.mark.parametrize("address", ["object", "object/authenticated", "object/info"])
def test_owner_gets_their_photo_from_each_private_address(supabase, owner, photo, address):
    response = supabase.get(
        f"/storage/v1/{address}/gut-tracker-photos/{photo}", headers=owner.headers
    )
    assert response.is_success
    # The info address describes the photo instead of serving it.
    if address != "object/info":
        assert response.content == IMAGE


def test_owner_can_sign_a_photo_address(supabase, owner, photo):
    response = sign_url(supabase, photo, owner.headers)
    assert response.is_success
    assert supabase.get("/storage/v1" + response.json()["signedURL"]).content == IMAGE


@pytest.mark.parametrize(
    "address",
    ["object", "object/public", "object/authenticated", "object/info", "render/image/public"],
)
def test_stranger_gets_nothing_from_a_photo_address(supabase, photo, stranger, address):
    response = supabase.get(f"/storage/v1/{address}/gut-tracker-photos/{photo}", headers=stranger)
    assert response.is_client_error
    assert IMAGE not in response.content


def test_stranger_cannot_list_sign_add_or_delete_photos(supabase, owner, photo, stranger):
    assert list_folder(supabase, owner.id, stranger) == []
    assert sign_url(supabase, photo, stranger).is_client_error
    assert upload(supabase, f"{owner.id}/{photo_name(uuid.uuid4())}", stranger).is_client_error
    delete = {"prefixes": [photo]}
    supabase.request(
        "DELETE", "/storage/v1/object/gut-tracker-photos", json=delete, headers=stranger
    )
    assert list_folder(supabase, owner.id, owner.headers) == [photo.rsplit("/", 1)[1]]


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
        {"foods": ["x"] * 50, "unchecked_foods": ["x"]},
        {"ingredients": ["x"] * 50, "unconfirmed_ingredients": ["x"]},
        {"portion": "huge"},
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


NOTHING_RECOGNISED = {
    "portion": None,
    "unchecked_foods": [],
    "unchecked_ingredients": [],
    "unconfirmed_ingredients": [],
    "unchecked_name_or_portion": False,
    "awaiting_recognition": False,
    "removed_items": [],
    "coffees": 0,
    "glasses_of_water": 0,
}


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
    stored = {"id": meal_id, **meal, **NOTHING_RECOGNISED}

    def log() -> list[dict]:
        response = app.get("/api/meals", params={"day": "2026-01-02"}, headers=owner.headers)
        return response.raise_for_status().json()

    # A save whose answer got lost is repeated.
    for _ in range(2):
        app.put(f"{address}/photo", content=IMAGE, headers=owner.headers).raise_for_status()
        app.put(address, json=meal, headers=owner.headers).raise_for_status()
    assert log() == [stored]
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
    assert log() == [stored]


def test_a_late_result_keeps_what_the_user_did_and_counts_once(supabase, stranger):
    owner = sign_up(supabase)
    meal_id = str(uuid.uuid4())
    row = {
        "id": meal_id,
        "foods": ["naan"],
        "ingredients": ["Milk"],
        "eaten_at": "2026-01-03T08:00:00Z",
        "utc_offset_minutes": 0,
        "awaiting_recognition": True,
        "removed_items": ["Rice", "onion"],
    }
    supabase.post("/rest/v1/meals", json=row, headers=owner.headers).raise_for_status()

    def stored() -> dict[str, Any]:
        response = supabase.get("/rest/v1/meals", headers=owner.headers)
        [meal] = response.raise_for_status().json()
        return meal

    def record(headers: dict[str, str], name: str, foods: list[str]) -> httpx.Response:
        dish = {
            "meal_id": meal_id,
            "dish_name": name,
            "dish_portion": "large",
            "dish_foods": foods,
            "visible": ["milk", "Onion", "Cream"],
            "hidden": ["cream", "Garlic"],
        }
        return supabase.post("/rest/v1/rpc/record_recognition", json=dish, headers=headers)

    before = stored()
    record(stranger, "Mine", ["Stolen"])
    assert stored() == before

    foods = ["Curry", "rice", "Naan", "Coffee", "Coffee"]
    record(owner.headers, "Curry", foods).raise_for_status()
    after = stored()
    assert (
        after.items()
        >= {
            "name": "Curry",
            "portion": "large",
            "foods": ["naan"],
            "ingredients": ["Milk"],
            "unchecked_foods": ["Curry", "Coffee", "Coffee"],
            "unchecked_ingredients": ["Cream"],
            "unconfirmed_ingredients": ["Garlic"],
            "unchecked_name_or_portion": True,
            "awaiting_recognition": False,
            "coffees": 2,
        }.items()
    )
    record(owner.headers, "Late", ["Late"]).raise_for_status()
    assert stored() == after


@pytest.mark.parametrize(
    ("entered", "unchecked"),
    [
        ({}, True),
        ({"name": "Porridge"}, True),
        ({"portion": "small"}, True),
        ({"name": "Porridge", "portion": "small"}, False),
    ],
)
def test_a_late_name_or_portion_alone_is_unchecked(supabase, owner, entered, unchecked):
    meal_id = str(uuid.uuid4())
    row = {
        "id": meal_id,
        "foods": ["Oats"],
        "eaten_at": "2026-01-03T08:00:00Z",
        "utc_offset_minutes": 0,
        "awaiting_recognition": True,
        **entered,
    }
    supabase.post("/rest/v1/meals", json=row, headers=owner.headers).raise_for_status()
    dish = {
        "meal_id": meal_id,
        "dish_name": "Oat bowl",
        "dish_portion": "large",
        "dish_foods": ["Oats"],
        "visible": [],
        "hidden": [],
    }
    supabase.post(
        "/rest/v1/rpc/record_recognition", json=dish, headers=owner.headers
    ).raise_for_status()
    stored = supabase.get("/rest/v1/meals", params={"id": f"eq.{meal_id}"}, headers=owner.headers)
    [meal] = stored.raise_for_status().json()
    assert meal["unchecked_foods"] == []
    assert meal["unchecked_name_or_portion"] is unchecked


def sleep(start: str, end: str, *, offset: str = "0s", minutes: int = 440, **metadata: Any) -> dict:
    """A finished main sleep, as Google describes it."""
    return {
        "sleep": {
            "interval": {
                "startTime": start,
                "startUtcOffset": offset,
                "endTime": end,
                "endUtcOffset": offset,
            },
            "metadata": {"mainSleep": True, "processed": True, **metadata},
            "summary": {"minutesAsleep": str(minutes)},
        }
    }


def test_stranger_cannot_reach_a_google_health_connection(supabase, app, owner, stranger):
    """Neither the access to Google Health nor the nights imported with it."""

    def rows(table: str) -> list[dict]:
        response = supabase.get(f"/rest/v1/{table}", headers=owner.headers)
        return response.raise_for_status().json()

    points = {
        "token": "google-token",
        "data_points": [sleep("2026-01-01T23:00:00Z", "2026-01-02T07:00:00Z")],
    }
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
        assert call.is_client_error or call.text in ("", "null")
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
@pytest.mark.parametrize(
    "routine", ["secret", "seal_token", "open_token", "refresh_sleep_of", "refresh_sleep"]
)
def test_the_refresh_of_all_users_is_closed_to_the_api(role, routine):
    with psycopg.connect(os.environ["DB_URL"]) as db:
        allowed = db.execute(
            "select has_function_privilege(%s, oid, 'execute') from pg_proc"
            " where pronamespace = 'gut_tracker'::regnamespace and proname = %s",
            (role, routine),
        )
        assert allowed.fetchall() == [(False,)]


def test_google_token_is_sealed_on_connect_reconnect_and_patch(supabase, app, monkeypatch):
    person = sign_up(supabase)
    merge = {"Prefer": "resolution=merge-duplicates"}

    def stored_token() -> tuple[str, str]:
        with psycopg.connect(os.environ["DB_URL"]) as db:
            row = db.execute(
                "select refresh_token::text, gut_tracker.open_token(refresh_token, user_id)"
                " from gut_tracker.google_health where user_id = %s",
                (person.id,),
            ).fetchone()
        assert row is not None
        return row

    supabase.post(
        "/rest/v1/google_health",
        json={"refresh_token": "first-token", "refused": False},
        headers={**person.headers, **merge},
    ).raise_for_status()
    raw, opened = stored_token()
    assert "first-token" not in raw
    assert opened == "first-token"

    supabase.post(
        "/rest/v1/google_health",
        json={"refresh_token": "second-token", "refused": False},
        headers={**person.headers, **merge},
    ).raise_for_status()
    raw, opened = stored_token()
    assert "second-token" not in raw
    assert opened == "second-token"

    supabase.patch(
        "/rest/v1/google_health",
        params={"user_id": f"eq.{person.id}"},
        json={"refresh_token": "third-token"},
        headers=person.headers,
    ).raise_for_status()
    raw, opened = stored_token()
    assert "third-token" not in raw
    assert opened == "third-token"

    revoked: list[str] = []

    async def revoke(_: GoogleHealth, token: str) -> None:
        revoked.append(token)

    monkeypatch.setattr(GoogleHealth, "revoke", revoke)
    app.delete("/api/google-health", headers=person.headers).raise_for_status()
    assert revoked == ["third-token"]
    with psycopg.connect(os.environ["DB_URL"]) as db:
        assert (
            db.execute(
                "select 1 from gut_tracker.google_health where user_id = %s", (person.id,)
            ).fetchall()
            == []
        )


def test_only_the_owner_can_open_their_sealed_token_and_service_role_has_no_table_access(supabase):
    owner, other = sign_up(supabase), sign_up(supabase)
    supabase.post(
        "/rest/v1/google_health",
        json={"refresh_token": "owners-token"},
        headers=owner.headers,
    ).raise_for_status()
    with psycopg.connect(os.environ["DB_URL"]) as db:
        (sealed,) = db.execute(
            "select refresh_token::text from gut_tracker.google_health where user_id = %s",
            (owner.id,),
        ).fetchone()
        service_role_privileges = db.execute(
            "select has_schema_privilege('service_role', 'gut_tracker', 'usage'),"
            " has_table_privilege('service_role', 'gut_tracker.google_health', 'select'),"
            " has_function_privilege('service_role', 'gut_tracker.open_token(text, uuid)', 'execute'),"
            " has_function_privilege('service_role', 'gut_tracker.own_token(text)', 'execute')"
        ).fetchone()

    assert service_role_privileges == (False, False, False, False)
    assert (
        supabase.post("/rest/v1/rpc/own_token", json={"sealed": sealed}, headers=owner.headers)
        .raise_for_status()
        .json()
        == "owners-token"
    )
    assert (
        supabase.post("/rest/v1/rpc/own_token", json={"sealed": sealed}, headers=other.headers)
        .raise_for_status()
        .json()
        is None
    )
    assert supabase.post("/rest/v1/rpc/own_token", json={"sealed": sealed}).is_client_error
    assert supabase.post("/rest/v1/rpc/disconnect_google_health", json={}).is_client_error
    assert (
        supabase.post("/rest/v1/rpc/disconnect_google_health", json={}, headers=other.headers)
        .raise_for_status()
        .json()
        == []
    )


def test_previous_version_disconnect_gets_plain_token_until_release_2(supabase):
    """Temporary compatibility for the version running before sealing; remove in release 2."""
    person = sign_up(supabase)
    supabase.post(
        "/rest/v1/google_health",
        json={"refresh_token": "google-token"},
        headers=person.headers,
    ).raise_for_status()
    response = supabase.delete(
        "/rest/v1/google_health",
        headers={**person.headers, "Prefer": "return=representation"},
        params={"user_id": f"eq.{person.id}", "select": "refresh_token"},
    )
    assert response.raise_for_status().json() == [{"refresh_token": "google-token"}]


def test_sleep_refresh_skips_an_unopenable_token_without_calling_google(supabase):
    person = sign_up(supabase)
    supabase.post(
        "/rest/v1/google_health", json={"refresh_token": "google-token"}, headers=person.headers
    ).raise_for_status()
    supabase.post(
        "/rest/v1/drinks",
        json={"kind": "coffee", "had_at": "2026-01-01T12:00:00Z", "utc_offset_minutes": 0},
        headers=person.headers,
    ).raise_for_status()
    warnings: list[str] = []
    with psycopg.connect(os.environ["DB_URL"], autocommit=True) as db:
        db.add_notice_handler(
            lambda diag: warnings.append(diag.message_primary) if diag.message_primary else None
        )
        db.execute("select extensions.http_set_curlopt('CURLOPT_PROXY', 'http://127.0.0.1:1')")
        db.execute(
            "select gut_tracker.refresh_sleep_of(%s, 'not-sealed', 'id', 'secret')",
            (person.id,),
        )
        refused = db.execute(
            "select refused from gut_tracker.google_health where user_id = %s",
            (person.id,),
        ).fetchone()[0]
    assert warnings == ["the stored Google Health access cannot be opened"]
    assert refused is False


def test_disconnect_warns_and_deletes_an_unopenable_token(supabase):
    person = sign_up(supabase)
    supabase.post(
        "/rest/v1/google_health", json={"refresh_token": "google-token"}, headers=person.headers
    ).raise_for_status()
    warnings: list[str] = []
    with psycopg.connect(os.environ["DB_URL"]) as db:
        db.add_notice_handler(
            lambda diag: warnings.append(diag.message_primary) if diag.message_primary else None
        )
        db.execute("delete from vault.secrets where name = 'gut-tracker-google-health-token-key'")
        db.execute("select set_config('request.jwt.claim.sub', %s, true)", (person.id,))
        db.execute("set local role authenticated")
        tokens = db.execute("select * from gut_tracker.disconnect_google_health()").fetchall()
        remaining = db.execute("select 1 from gut_tracker.google_health").fetchall()
        db.rollback()
    assert tokens == []
    assert remaining == []
    assert len(warnings) == 1 and "google-token" not in warnings[0]


def run_sleep_refresh(
    tmp_path: Path,
    owner_id: str,
    responder: Callable[[str], tuple[int, str] | None],
) -> tuple[list[str], bool]:
    """Run refresh_sleep_of against a local HTTPS proxy and return warnings and refused state."""
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-keyout",
            key,
            "-out",
            cert,
            "-days",
            "1",
            "-nodes",
            "-subj",
            "/CN=google",
            "-addext",
            "subjectAltName=DNS:oauth2.googleapis.com,DNS:health.googleapis.com",
        ],
        check=True,
        capture_output=True,
    )
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)

    class Proxy(BaseHTTPRequestHandler):
        def do_CONNECT(self) -> None:
            self.send_response(200, "Connection Established")
            self.end_headers()
            self.connection = tls.wrap_socket(self.connection, server_side=True)
            self.rfile = self.connection.makefile("rb", self.rbufsize)
            self.wfile = self.connection.makefile("wb", self.wbufsize)
            self.close_connection = False

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            self._reply()

        def do_GET(self) -> None:
            self._reply()

        def _reply(self) -> None:
            reply = responder(urlsplit(self.path).path)
            if reply is None:
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            status, body = reply
            encoded = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Proxy) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            proxy = f"http://127.0.0.1:{server.server_address[1]}"
            warnings: list[str] = []
            with psycopg.connect(os.environ["DB_URL"], autocommit=True) as db:
                db.add_notice_handler(
                    lambda diag: (
                        warnings.append(diag.message_primary) if diag.message_primary else None
                    )
                )
                db.execute(
                    "select extensions.http_set_curlopt('CURLOPT_PROXY', %s),"
                    " extensions.http_set_curlopt('CURLOPT_CAINFO', %s)",
                    (proxy, str(cert)),
                )
                db.execute(
                    "select gut_tracker.refresh_sleep_of(user_id, refresh_token, 'id', 'secret')"
                    " from gut_tracker.google_health where user_id = %s",
                    (owner_id,),
                )
                refused = db.execute(
                    "select refused from gut_tracker.google_health where user_id = %s",
                    (owner_id,),
                ).fetchone()[0]
            return warnings, refused
        finally:
            server.shutdown()


@pytest.mark.parametrize(
    (
        "token_reply",
        "sleep_reply",
        "marker",
        "expected_parts",
        "forbidden_parts",
        "expected_refused",
    ),
    [
        (
            (400, '{"error":"invalid_grant","error_description":"secret-token-refusal"}'),
            (200, "{}"),
            "secret-token-refusal",
            ["refresh token", "400", "invalid_grant"],
            ["401"],
            True,
        ),
        (
            (400, '{"error":"invalid_client","error_description":"secret-token-other-400"}'),
            (200, "{}"),
            "secret-token-other-400",
            ["400", "token request"],
            ["refused", "invalid_grant"],
            False,
        ),
        (
            (503, '{"error":"secret-token-outage"}'),
            (200, "{}"),
            "secret-token-outage",
            ["503", "token request"],
            [],
            False,
        ),
        (
            None,
            None,
            "unused-marker",
            ["token request", "XX000"],
            [],
            False,
        ),
        (
            (200, "<html>secret-token-200-html</html>"),
            (200, "{}"),
            "secret-token-200-html",
            ["token request", "22P02"],
            [],
            False,
        ),
        (
            (
                200,
                '{"access_token": "access"}',
            ),
            (
                403,
                json.dumps(
                    {
                        "error": {
                            "message": "secret-google-body",
                            "status": "PERMISSION_DENIED",
                            "details": [
                                {"reason": "SERVICE_DISABLED"},
                                {"reason": "secret-google-body"},
                                {"reason": "ACCESS_TOKEN_SCOPE_INSUFFICIENT"},
                            ],
                        }
                    }
                ),
            ),
            "secret-google-body",
            ["403", "PERMISSION_DENIED", "SERVICE_DISABLED", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"],
            [],
            True,
        ),
        (
            (200, '{"access_token": "access"}'),
            (403, "<html>secret-non-json-refusal</html>"),
            "secret-non-json-refusal",
            ["403"],
            ["22P02"],
            True,
        ),
        (
            (200, '{"access_token": "access"}'),
            (
                401,
                '{"error":{"status":"secret-bad-shape","details":"bad","message":"secret-bad-shape"}}',
            ),
            "secret-bad-shape",
            ["401"],
            ["22P02"],
            True,
        ),
        (
            (200, '{"access_token": "access"}'),
            (503, '{"error":{"message":"secret-outage-body"}}'),
            "secret-outage-body",
            ["503"],
            [],
            False,
        ),
        (
            (200, '{"access_token": "access"}'),
            None,
            "unused-marker",
            ["sleep request", "XX000"],
            [],
            False,
        ),
        (
            (200, '{"access_token": "access"}'),
            (200, "<html>secret-sleep-200-html</html>"),
            "secret-sleep-200-html",
            ["sleep request", "22P02"],
            [],
            False,
        ),
        (
            (200, '{"access_token": "access"}'),
            (
                200,
                json.dumps(
                    {
                        "dataPoints": [
                            {
                                "sleep": {
                                    "interval": {"startTime": "secret-db-error"},
                                    "metadata": {"mainSleep": True, "processed": True},
                                    "summary": {"minutesAsleep": 60},
                                }
                            }
                        ]
                    }
                ),
            ),
            "secret-db-error",
            ["recording", "22007"],
            [],
            False,
        ),
    ],
)
def test_sleep_refresh_warnings_leave_cause_but_no_body_or_error_text(
    supabase,
    tmp_path,
    token_reply,
    sleep_reply,
    marker,
    expected_parts,
    forbidden_parts,
    expected_refused,
):
    person = sign_up(supabase)
    supabase.post(
        "/rest/v1/google_health", json={"refresh_token": "google-token"}, headers=person.headers
    ).raise_for_status()
    supabase.post(
        "/rest/v1/drinks",
        json={"kind": "coffee", "had_at": "2026-01-01T12:00:00Z", "utc_offset_minutes": 0},
        headers=person.headers,
    ).raise_for_status()

    def responder(path: str) -> tuple[int, str] | None:
        return token_reply if path == "/token" else sleep_reply

    warnings, refused = run_sleep_refresh(tmp_path, person.id, responder)
    assert len(warnings) == 1
    for part in expected_parts:
        assert part in warnings[0]
    for part in forbidden_parts:
        assert part not in warnings[0]
    assert marker not in warnings[0]
    assert refused is expected_refused


@pytest.fixture
def connected(supabase: httpx.Client) -> Person:
    """Someone whose Google Health access is `google-token`."""
    person = sign_up(supabase)
    supabase.post(
        "/rest/v1/google_health", json={"refresh_token": "google-token"}, headers=person.headers
    ).raise_for_status()
    return person


def record_sleep(
    supabase: httpx.Client, person: Person, *points: dict, token: str = "google-token"
) -> list[tuple[str, int]]:
    """The day and minutes of every night after recording what Google answered."""
    supabase.post(
        "/rest/v1/rpc/record_sleep",
        json={"token": token, "data_points": points or None},
        headers=person.headers,
    ).raise_for_status()
    nights = supabase.get(
        "/rest/v1/nights",
        params={"select": "day,minutes_asleep", "order": "day"},
        headers=person.headers,
    )
    return [(night["day"], night["minutes_asleep"]) for night in nights.raise_for_status().json()]


NIGHT = ("2026-01-01T23:00:00Z", "2026-01-02T07:00:00Z")


@pytest.mark.parametrize(
    ("change", "nights"),
    [
        ({}, [("2026-01-02", 440)]),
        ({"nap": True}, []),
        ({"processed": False}, []),
        ({"processed": None}, []),
        ({"mainSleep": False}, []),
        ({"minutes": 0}, []),
    ],
)
def test_only_a_finished_main_sleep_is_a_night(supabase, connected, change, nights):
    assert record_sleep(supabase, connected, sleep(*NIGHT, **change)) == nights


def test_a_day_has_one_night_which_a_later_import_revises(supabase, connected):
    nap = ("2026-01-02T13:00:00Z", "2026-01-02T14:00:00Z")
    first = record_sleep(
        supabase, connected, sleep(*nap, minutes=50), sleep(*NIGHT), sleep(*nap, minutes=40)
    )
    assert first == [("2026-01-02", 440)]
    assert record_sleep(supabase, connected, sleep(*NIGHT, minutes=430)) == [("2026-01-02", 430)]


def test_a_night_belongs_to_the_day_the_user_woke_where_they_were(supabase, connected):
    """Both ended on 2 January in UTC."""
    west = sleep("2026-01-01T22:00:00Z", "2026-01-02T05:00:00Z", offset="-28800s", minutes=400)
    east = sleep("2026-01-02T09:00:00Z", "2026-01-02T16:00:00Z", offset="50400s", minutes=410)
    nights = [("2026-01-01", 400), ("2026-01-03", 410)]
    assert record_sleep(supabase, connected, west, east) == nights


def test_an_answer_about_access_that_is_gone_changes_nothing(supabase, app, connected):
    def state() -> dict[str, Any]:
        return app.get("/api/google-health", headers=connected.headers).json()

    before = state()
    for points in ([], [sleep(*NIGHT)]):
        assert record_sleep(supabase, connected, *points, token="replaced") == []
    assert state() == before
    supabase.delete(
        "/rest/v1/google_health",
        params={"user_id": f"eq.{connected.id}"},
        headers=connected.headers,
    ).raise_for_status()
    assert record_sleep(supabase, connected, sleep(*NIGHT)) == []


def import_start(supabase: httpx.Client, person: Person) -> str | None:
    response = supabase.post("/rest/v1/rpc/sleep_import_start", json={}, headers=person.headers)
    return response.raise_for_status().json()


def test_a_later_import_does_not_reach_before_the_first_entry_either(supabase, connected):
    now = datetime.now(UTC)
    row = {"kind": "coffee", "had_at": now.isoformat(), "utc_offset_minutes": 0}
    supabase.post("/rest/v1/drinks", json=row, headers=connected.headers).raise_for_status()
    record_sleep(supabase, connected, sleep(*NIGHT))
    assert import_start(supabase, connected) == str(now.date())


@pytest.mark.parametrize(
    ("table", "entry", "time"),
    [
        ("drinks", {"kind": "coffee"}, "had_at"),
        ("gut_checks", {"bloating": 1}, "checked_at"),
        ("weekly_measures", {"weight_kg": 80}, "measured_at"),
        ("meals", {"id": str(uuid.uuid4())}, "eaten_at"),
    ],
)
def test_sleep_is_imported_from_the_first_entry_of_any_kind(
    supabase, connected, table, entry, time
):
    assert import_start(supabase, connected) is None
    row = {**entry, time: "2026-01-02T08:00:00Z", "utc_offset_minutes": 0}
    supabase.post(f"/rest/v1/{table}", json=row, headers=connected.headers).raise_for_status()
    assert import_start(supabase, connected) == "2026-01-02"


def log_days(supabase: httpx.Client, person: Person, table: str, time: str, *entries: dict) -> None:
    """Stores entries given with the `day` of March 2026 they belong to."""
    for entry in entries:
        day = f"2026-03-{entry['day']:02}"
        row = {**entry, time: f"{day}T12:00:00Z", "utc_offset_minutes": 0}
        del row["day"]
        supabase.post(f"/rest/v1/{table}", json=row, headers=person.headers).raise_for_status()


def rate(supabase: httpx.Client, person: Person, *checks: dict) -> None:
    log_days(supabase, person, "gut_checks", "checked_at", *checks)


def eat(supabase: httpx.Client, person: Person, *meals: dict) -> None:
    meals = [{"id": str(uuid.uuid4()), **meal} for meal in meals]
    log_days(supabase, person, "meals", "eaten_at", *meals)


def suspects(app: TestClient, person: Person) -> dict[str, tuple[int, int, int, int, bool]]:
    """Bad days and days with each, bad days and days without it, and whether they are too few."""
    response = app.get("/api/suspects", headers=person.headers)
    return {
        s["name"]: (
            s["bad_days_with"],
            s["days_with"],
            s["bad_days_without"],
            s["days_without"],
            s["too_few_days"],
        )
        for s in response.raise_for_status().json()
    }


def test_suspects_count_rated_days_that_were_bad_or_came_before_a_bad_day(supabase, app):
    person = sign_up(supabase)
    rate(
        supabase,
        person,
        {"day": 2, "bloating": 3},
        {"day": 5, "pain": 0},
        {"day": 6, "urgency": 2},
        {"day": 10, "bloating": 1},
        # Not a symptom, so the day stays unrated.
        {"day": 12, "stool_type": 7},
    )
    eat(
        supabase,
        person,
        {"day": 1, "foods": ["Onion"]},
        {"day": 5, "foods": ["Soup"], "ingredients": ["Onion"]},
        {"day": 10, "foods": ["onion"], "ingredients": ["Onion"]},
        {"day": 12, "foods": ["ONION"]},
    )
    assert suspects(app, person) == {"ONION": (1, 2, 2, 2, True), "Soup": (1, 1, 2, 3, True)}


def test_only_days_with_much_coffee_or_water_are_suspect(supabase, app):
    person = sign_up(supabase)
    rate(supabase, person, {"day": 1, "bloating": 2}, {"day": 3, "bloating": 0})
    drinks = [("coffee", 1, 3), ("coffee", 3, 2), ("water", 1, 6), ("water", 3, 5)]
    for kind, day, count in drinks:
        log_days(supabase, person, "drinks", "had_at", *[{"day": day, "kind": kind}] * count)
    counts = (1, 1, 0, 1, True)
    assert suspects(app, person) == {
        "3 or more coffees": counts,
        "1.5 L or more of water": counts,
    }


def test_coffee_and_water_of_a_meal_count_in_suspects_like_tapped_ones(supabase, app):
    person = sign_up(supabase)
    rate(supabase, person, {"day": 1, "bloating": 2}, {"day": 3, "bloating": 0})
    tapped = [{"day": 1, "kind": "coffee"}] * 2 + [{"day": 1, "kind": "water"}] * 4
    log_days(supabase, person, "drinks", "had_at", *tapped)
    meal = {"id": str(uuid.uuid4()), "day": 1}
    drinks = {"foods": ["Coffee", "Water"], "unchecked_foods": ["water"]}
    eat(supabase, person, {**meal, **drinks}, {"day": 3, "foods": ["Coffee"] * 3})
    # Checked and unchecked drinks of a meal both count, so day 1 reaches both limits only with them:
    # 2 tapped coffees + 1, and 4 tapped glasses + 1 + 1.
    assert suspects(app, person) == {
        "3 or more coffees": (1, 2, 0, 0, True),
        "1.5 L or more of water": (1, 1, 0, 1, True),
    }

    removed = {"foods": [], "unchecked_foods": ["Water"]}
    supabase.patch(
        "/rest/v1/meals", params={"id": f"eq.{meal['id']}"}, json=removed, headers=person.headers
    ).raise_for_status()
    assert suspects(app, person) == {"3 or more coffees": (0, 1, 1, 1, True)}


@pytest.mark.parametrize(
    ("days_with", "days_without", "too_few"), [(4, 5, True), (5, 4, True), (5, 5, False)]
)
def test_a_suspect_needs_five_days_with_and_five_without(
    supabase, app, days_with, days_without, too_few
):
    person = sign_up(supabase)
    days = range(1, days_with + days_without + 1)
    rate(supabase, person, *({"day": day, "bloating": 0} for day in days))
    eat(supabase, person, *({"day": day, "foods": ["Cream"]} for day in days[:days_with]))
    assert suspects(app, person) == {"Cream": (0, days_with, 0, days_without, too_few)}


def test_stranger_cannot_read_suspects(supabase, app, stranger):
    owner = sign_up(supabase)
    rate(supabase, owner, {"day": 1, "bloating": 2})
    eat(supabase, owner, {"day": 1, "foods": ["Onion"]})
    assert list(suspects(app, owner)) == ["Onion"]

    for read in (
        supabase.get("/rest/v1/suspects", headers=stranger),
        app.get("/api/suspects", headers=stranger),
    ):
        assert read.status_code == 401 or read.json() == []


REDIRECT = "https://assistant.example/callback"
VERIFIER = "v" * 43
CHALLENGE = urlsafe_b64encode(sha256(VERIFIER.encode()).digest()).decode().rstrip("=")


def register(app: TestClient, name: str = "Assistant") -> str:
    client = {"client_name": name, "redirect_uris": [REDIRECT]}
    return app.post("/oauth/register", json=client).raise_for_status().json()["client_id"]


def approve(app: TestClient, person: Person, client_id: str) -> str:
    """The code the assistant gets."""
    asked = {"client_id": client_id, "redirect_uri": REDIRECT, "code_challenge": CHALLENGE}
    approved = app.post("/api/assistants", json=asked, headers=person.headers)
    redirect_to = approved.raise_for_status().json()["redirect_to"]
    return parse_qs(urlsplit(redirect_to).query)["code"][0]


def exchange(
    app: TestClient,
    client_id: str,
    code: str,
    redirect_uri: str = REDIRECT,
    code_verifier: str = VERIFIER,
) -> httpx.Response:
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
    }
    return app.post("/oauth/token", data=form)


def connect(app: TestClient, person: Person) -> str:
    """The token of an assistant that this person approved."""
    client_id = register(app)
    code = approve(app, person, client_id)
    return exchange(app, client_id, code).raise_for_status().json()["access_token"]


def call_tool(app: TestClient, token: str, tool: str, **arguments: str) -> httpx.Response:
    return app.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        },
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
    )


def answer(response: httpx.Response) -> dict[str, Any]:
    return response.raise_for_status().json()["result"]["structuredContent"]


def test_an_assistant_reads_the_log_and_suspects_of_its_owner_only(supabase, app):
    owner, other = sign_up(supabase), sign_up(supabase)
    for person, food in ((owner, "Onion"), (other, "Garlic")):
        rate(supabase, person, {"day": 2, "bloating": 2}, {"day": 3, "stool_type": 4})
        eat(supabase, person, {"day": 2, "foods": [food]}, {"day": 5, "foods": ["Too late"]})
    token = connect(app, owner)

    log = answer(call_tool(app, token, "read_log", first_day="2026-03-01", last_day="2026-03-04"))
    assert sorted(entry["kind"] for entry in log["entries"]) == ["gut check", "gut check", "meal"]
    foods = [entry["foods"] for entry in log["entries"] if entry["kind"] == "meal"]
    assert foods == [[{"name": "Onion", "status": "checked"}]]
    assert [day["symptoms"] for day in log["days"]] == ["unrated", "rated", "unrated", "unrated"]
    assert answer(call_tool(app, token, "read_suspects"))["suspects"] == [
        {
            "name": "Onion",
            "with": {"bad_days": 1, "days": 1},
            "without": {"bad_days": 0, "days": 0},
            "too_few_days": True,
        }
    ]


def test_the_log_and_the_suspects_agree_on_which_days_are_rated(supabase, app):
    person = sign_up(supabase)
    questions = {1: "pain", 2: "bloating", 3: "urgency", 4: "stool_type"}
    rate(supabase, person, *({"day": day, question: 1} for day, question in questions.items()))
    # Eaten on one day only, so it is a suspect only if that day is rated.
    eat(
        supabase,
        person,
        *({"day": day, "foods": [question]} for day, question in questions.items()),
    )
    token = connect(app, person)

    log = answer(call_tool(app, token, "read_log", first_day="2026-03-01", last_day="2026-03-04"))
    assert [day["symptoms"] for day in log["days"]] == ["rated", "rated", "rated", "unrated"]
    counted = answer(call_tool(app, token, "read_suspects"))["suspects"]
    assert {suspect["name"] for suspect in counted} == {"pain", "bloating", "urgency"}


def test_an_assistants_token_reaches_nothing_but_the_read_functions(supabase, app, owner):
    bearer = {"Authorization": f"Bearer {connect(app, owner)}"}
    for table in ("meals", "drinks", "gut_checks", "nights", "suspects", "assistants"):
        assert supabase.get(f"/rest/v1/{table}", headers=bearer).status_code == 401
        assert supabase.get(f"/rest/v1/{table}").status_code == 401
    assert supabase.post("/rest/v1/drinks", json={}, headers=bearer).status_code == 401
    assert app.get("/api/me", headers=bearer).status_code == 401


def test_stranger_cannot_see_revoke_or_plant_an_assistant(supabase, app, stranger):
    owner = sign_up(supabase)
    token = connect(app, owner)
    listed = app.get("/api/assistants", headers=owner.headers).raise_for_status().json()
    assert [assistant["name"] for assistant in listed] == ["Assistant"]
    assistant = {"id": f"eq.{listed[0]['id']}"}

    read = supabase.get("/rest/v1/assistants", params={"select": "id"}, headers=stranger)
    assert read.status_code == 401 or read.json() == []
    app.delete(f"/api/assistants/{listed[0]['id']}", headers=stranger)
    supabase.delete("/rest/v1/assistants", params=assistant, headers=stranger)
    planted = {"name": "Mine", "code_hash": "\\x00", "user_id": owner.id}
    assert supabase.post("/rest/v1/assistants", json=planted, headers=stranger).is_client_error
    assert app.get("/api/assistants", headers=owner.headers).json() == listed
    assert call_tool(app, token, "read_suspects").status_code == 200

    app.delete(f"/api/assistants/{listed[0]['id']}", headers=owner.headers).raise_for_status()
    assert call_tool(app, token, "read_suspects").status_code == 401
    direct = supabase.post("/rest/v1/rpc/read_suspects", json={"token": token})
    assert direct.status_code == 401


def test_a_code_works_once_and_only_for_the_assistant_that_was_approved(app, owner):
    client_id = register(app)
    code = approve(app, owner, client_id)
    for refused in (
        exchange(app, register(app, "Another"), code),
        exchange(app, client_id, code, redirect_uri="https://assistant.example/other"),
        exchange(app, client_id, code, code_verifier="w" * 43),
    ):
        assert (refused.status_code, refused.json()) == (400, {"error": "invalid_grant"})
    assert exchange(app, client_id, code).status_code == 200
    assert exchange(app, client_id, code).status_code == 400


def test_a_code_expires(supabase, app):
    person = sign_up(supabase)
    client_id = register(app)
    code = approve(app, person, client_id)
    with psycopg.connect(os.environ["DB_URL"]) as db:
        db.execute(
            "update gut_tracker.assistants set approved_at = approved_at - interval '10 minutes'"
            " where user_id = %s",
            (person.id,),
        )
    assert exchange(app, client_id, code).status_code == 400
    assert app.get("/api/assistants", headers=person.headers).json() == []


def test_callers_without_a_session_can_run_only_what_checks_a_token():
    """A new function is open to `public` until revoked, and `anon` can use the schema."""
    with psycopg.connect(os.environ["DB_URL"]) as db:
        open_to_anon = db.execute(
            "select proname from pg_proc where pronamespace = 'gut_tracker'::regnamespace"
            " and has_function_privilege('anon', oid, 'execute')"
        )
        assert {name for (name,) in open_to_anon} == {
            "act_for_owner",
            "assistant_owner",
            "connect_assistant",
            "read_log",
            "read_suspects",
            # Only checks the list it is given.
            "is_list_of_items",
        }


TABLES_OF_USERS = """
    select table_name from information_schema.columns
    join information_schema.tables using (table_schema, table_name)
    where table_schema = 'gut_tracker' and column_name = 'user_id' and table_type = 'BASE TABLE'
"""


def stored(person: Person) -> dict[str, list[dict[str, Any]]]:
    """Every row of this person, by table."""
    with psycopg.connect(os.environ["DB_URL"]) as db:
        return {
            table: [
                row
                for (row,) in db.execute(
                    f"select to_jsonb(t) from gut_tracker.{table} t where user_id = %s",
                    (person.id,),
                )
            ]
            for (table,) in db.execute(TABLES_OF_USERS).fetchall()
        }


NEVER_SAVED_PHOTO = "00000000-0000-4000-8000-000000000001.jpg"


def someone_with_all_kinds_of_data(supabase: httpx.Client, app: TestClient) -> tuple[Person, str]:
    """And the token of their assistant."""
    person = sign_up(supabase)
    rate(supabase, person, {"day": 2, "bloating": 2})
    eat(supabase, person, {"day": 2, "foods": ["Onion"]})
    log_days(supabase, person, "drinks", "had_at", {"day": 2, "kind": "coffee"})
    save_check_in(app, person, "2026-03-04T08:00:00Z", 83.7, None)
    supabase.post(
        "/rest/v1/google_health", json={"refresh_token": "google-token"}, headers=person.headers
    ).raise_for_status()
    record_sleep(supabase, person, sleep(*NIGHT))
    [meal] = stored(person)["meals"]
    for name in (f"{meal['id']}.jpg", NEVER_SAVED_PHOTO):
        upload(supabase, f"{person.id}/{name}", person.headers).raise_for_status()
    return person, connect(app, person)


def test_everything_can_be_exported_and_deleted(supabase, app, monkeypatch):
    revoked = []

    async def revoke(_: GoogleHealth, token: str) -> None:
        revoked.append(token)

    monkeypatch.setattr(GoogleHealth, "revoke", revoke)
    # So that listing takes more than one page.
    monkeypatch.setattr("photos.PHOTOS_AT_ONCE", 1)
    owner, token = someone_with_all_kinds_of_data(supabase, app)
    other, others_token = someone_with_all_kinds_of_data(supabase, app)
    rows, others_rows = stored(owner), stored(other)
    assert [table for table, found in rows.items() if not found] == [], "fill in the new table"

    export = app.get("/api/export/everything", headers=owner.headers).raise_for_status()
    archive = ZipFile(io.BytesIO(export.content))
    data = json.loads(archive.read("data.json"))
    [google], [assistant] = rows.pop("google_health"), rows.pop("assistants")
    assert data.pop("google_health") == {key: google[key] for key in ("refused", "imported_at")}
    names = ("name", "approved_at", "connected")
    assert data.pop("assistants") == [{key: assistant[key] for key in names}]
    assert data == rows
    photos = {name: archive.read(name) for name in archive.namelist() if name != "data.json"}
    meal_photo = f"photos/{rows['meals'][0]['id']}.jpg"
    assert photos == {meal_photo: IMAGE, f"photos/{NEVER_SAVED_PHOTO}": IMAGE}

    app.delete("/api/everything", headers=owner.headers).raise_for_status()
    assert [table for table, found in stored(owner).items() if found] == []
    assert list_folder(supabase, owner.id, owner.headers) == []
    assert revoked == ["google-token"]
    assert call_tool(app, token, "read_suspects").status_code == 401

    assert stored(other) == others_rows
    assert len(list_folder(supabase, other.id, other.headers)) == 2
    assert call_tool(app, others_token, "read_suspects").status_code == 200


def test_stranger_cannot_export_or_delete_what_the_owner_has(supabase, app, stranger):
    owner, _ = someone_with_all_kinds_of_data(supabase, app)
    before = stored(owner)

    days = {"first_day": "-infinity", "last_day": "infinity"}
    read = supabase.post("/rest/v1/rpc/log_of_days", json=days, headers=stranger)
    assert read.status_code == 401 or not any(read.json().values())
    supabase.post("/rest/v1/rpc/delete_everything", json={}, headers=stranger)
    assert stored(owner) == before


def test_api_refuses_a_session_that_signed_out(supabase, app):
    person = sign_up(supabase)
    assert app.get("/api/me", headers=person.headers).json()["id"] == person.id
    supabase.post("/auth/v1/logout", headers=person.headers).raise_for_status()
    assert app.get("/api/me", headers=person.headers).status_code == 401


def test_only_a_confirmed_address_lets_a_user_and_their_assistant_in(supabase, app):
    person = sign_up(supabase)
    token = connect(app, person)
    assert call_tool(app, token, "read_suspects").status_code == 200

    # The local stack confirms every address at once, so this takes it back.
    with psycopg.connect(os.environ["DB_URL"]) as db:
        db.execute("update auth.users set email_confirmed_at = null where id = %s", (person.id,))
    # Supabase itself still accepts the session.
    known = supabase.get("/auth/v1/user", headers=person.headers).raise_for_status().json()
    assert known["email"].endswith("@example.com")
    assert app.get("/api/me", headers=person.headers).status_code == 403
    assert call_tool(app, token, "read_suspects").status_code == 401
    direct = supabase.post("/rest/v1/rpc/read_suspects", json={"token": token})
    assert direct.status_code == 401


POLICIES_THAT_SKIP_THE_LIST = """
    select policyname from pg_policies
    where (schemaname = 'gut_tracker' or policyname like 'gut-tracker %')
      and (coalesce(qual, 'caller_is_allowed') !~ 'caller_is_allowed'
        or coalesce(with_check, 'caller_is_allowed') !~ 'caller_is_allowed')
"""


def change_list(statement: str, *values: str) -> None:
    with psycopg.connect(os.environ["DB_URL"]) as db:
        db.execute(statement, values)


def test_every_policy_asks_whether_the_caller_may_use_the_app():
    with psycopg.connect(os.environ["DB_URL"]) as db:
        assert db.execute(POLICIES_THAT_SKIP_THE_LIST).fetchall() == []


@pytest.mark.parametrize(
    ("entry", "email", "allowed"),
    [
        ("ann@{d}", "Ann@{d}", True),
        ("ann@{d}", "bob@{d}", False),
        ("ann@{d}", "ann@{d}.evil.example", False),
        ("@{d}", "bob@{d}", True),
        ("@{d}", "bob@not-{d}", False),
        ("@{d}", "bob@sub.{d}", False),
        ("@{u}", "bob@{d}", False),
    ],
)
def test_an_entry_is_one_address_or_a_whole_domain(supabase, app, entry, email, allowed):
    domain = f"a-{uuid.uuid4().hex}.example"
    # An underscore stands for any character in a SQL pattern, but not here.
    names = {"d": domain, "u": domain.replace("-", "_")}
    change_list("insert into gut_tracker.allowed_emails values (%s)", entry.format(**names))
    person = sign_up(supabase, email.format(**names))
    assert app.get("/api/me", headers=person.headers).status_code == (200 if allowed else 403)


@pytest.mark.parametrize("entry", ["Ann@elsewhere.example", "elsewhere.example", "a@b.c d@e.f", ""])
def test_the_list_refuses_an_entry_that_would_never_match(entry):
    with pytest.raises(psycopg.errors.CheckViolation):
        change_list("insert into gut_tracker.allowed_emails values (%s)", entry)


def test_nobody_can_read_or_change_the_list_through_the_api(supabase, owner, stranger):
    table = "/rest/v1/allowed_emails"
    assert supabase.get(table, headers=stranger).status_code in (401, 403)
    new = {"entry": "mine@elsewhere.example"}
    assert supabase.post(table, json=new, headers=stranger).status_code in (401, 403)
    assert supabase.get(table, headers=owner.headers).status_code == 403
    assert supabase.post(table, json=new, headers=owner.headers).status_code == 403
    assert (
        supabase.post(
            "/rest/v1/rpc/is_allowed", json={"account": owner.id}, headers=owner.headers
        ).status_code
        == 403
    )


def refreshes(person: Person) -> bool:
    """Whether the hourly refresh gets as far as wanting Google's client for this person."""
    warnings: list[str] = []
    with psycopg.connect(os.environ["DB_URL"]) as db:
        db.add_notice_handler(lambda notice: warnings.append(notice.message_primary or ""))
        db.execute(
            "update gut_tracker.google_health set refused = true where user_id <> %s", (person.id,)
        )
        # Without a client it returns before its first commit, so all this can be undone.
        db.execute("call gut_tracker.refresh_sleep(null, null)")
        db.rollback()
    return any("no sleep refresh" in warning for warning in warnings)


def test_who_is_taken_off_the_list_loses_every_way_in_at_once(supabase, app):
    email = f"{uuid.uuid4()}@elsewhere.example"
    person = sign_up(supabase, email)
    time = "2026-01-02T08:00:00Z"
    entries = {
        "drinks": {"kind": "coffee", "had_at": time, "utc_offset_minutes": 0},
        "gut_checks": {"pain": 1, "checked_at": time, "utc_offset_minutes": 0},
        "weekly_measures": {"weight_kg": 80, "measured_at": time, "utc_offset_minutes": 0},
        "meals": {"id": str(uuid.uuid4()), "eaten_at": time, "utc_offset_minutes": 0},
        "google_health": {"refresh_token": "google-token"},
        "nights": {
            "started_at": "2026-01-01T23:00:00Z",
            "start_utc_offset_minutes": 0,
            "ended_at": "2026-01-02T07:00:00Z",
            "end_utc_offset_minutes": 0,
            "minutes_asleep": 440,
        },
        "assistants": {"name": "Helper", "code_hash": hash_of(f"first {email}")},
    }

    def add(table: str) -> httpx.Response:
        return supabase.post(f"/rest/v1/{table}", json=entries[table], headers=person.headers)

    def rows(table: str) -> int:
        read = {"params": {"select": "user_id"}, "headers": person.headers}
        return len(supabase.get(f"/rest/v1/{table}", **read).raise_for_status().json())

    def call(function: str, **arguments: str) -> httpx.Response:
        return supabase.post(f"/rest/v1/rpc/{function}", json=arguments)

    def counts() -> dict[str, int]:
        return {table: rows(table) for table in entries}

    nothing, one_each = dict.fromkeys(entries, 0), dict.fromkeys(entries, 1)
    photo = f"{person.id}/{photo_name(uuid.uuid4())}"
    days = {"first_day": "2026-01-01", "last_day": "2026-01-31"}

    # An account of another app, that was never on the list.
    assert {table: add(table).status_code for table in entries} == dict.fromkeys(entries, 403)
    assert upload(supabase, photo, person.headers).is_client_error
    assert app.get("/api/me", headers=person.headers).status_code == 403

    change_list("insert into gut_tracker.allowed_emails values (%s)", email)
    for table in entries:
        add(table).raise_for_status()
    upload(supabase, photo, person.headers).raise_for_status()
    token = call("connect_assistant", code=f"first {email}").json()
    later = {"name": "Later", "code_hash": hash_of(f"second {email}")}
    assert counts() == one_each
    supabase.post("/rest/v1/assistants", json=later, headers=person.headers).raise_for_status()
    assert app.get("/api/me", headers=person.headers).status_code == 200
    assert call("read_log", token=token, **days).json()["drinks"]
    assert refreshes(person)

    change_list("delete from gut_tracker.allowed_emails where entry = %s", email)
    assert counts() == nothing
    assert {table: add(table).status_code for table in entries} == dict.fromkeys(entries, 403)
    address = f"/storage/v1/object/gut-tracker-photos/{photo}"
    assert supabase.get(address, headers=person.headers).is_client_error
    assert sign_url(supabase, photo, person.headers).is_client_error
    assert list_folder(supabase, person.id, person.headers) == []
    other = f"{person.id}/{photo_name(uuid.uuid4())}"
    assert upload(supabase, other, person.headers).is_client_error
    supabase.request(
        "DELETE",
        "/storage/v1/object/gut-tracker-photos",
        json={"prefixes": [photo]},
        headers=person.headers,
    )
    assert app.get("/api/me", headers=person.headers).status_code == 403
    assert call("assistant_owner", token=token).json() == []
    assert call("read_log", token=token, **days).status_code == 401
    assert call("read_suspects", token=token).status_code == 401
    assert call("connect_assistant", code=f"second {email}").json() is None
    assert not refreshes(person)

    # Nothing was lost, so putting them back is enough.
    change_list("insert into gut_tracker.allowed_emails values (%s)", email)
    assert counts() == {**one_each, "assistants": 2}
    assert supabase.get(address, headers=person.headers).content == IMAGE
    assert call("read_log", token=token, **days).json()["drinks"]
    assert refreshes(person)


def hash_of(code: str) -> str:
    return f"\\x{sha256(code.encode()).hexdigest()}"
