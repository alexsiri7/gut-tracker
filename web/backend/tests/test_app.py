import asyncio
import io
import json
import struct
from base64 import b64decode, urlsafe_b64encode
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zipfile import ZipFile

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jpeg import NotJpeg, only_image
from main import create_app
from photos import photo_name

BEARER = {"Authorization": "Bearer token"}
JPEG = b"\xff\xd8\xff"
# The frontend takes its types of /api/config and /api/assistants/request from these files.
EXAMPLE_CONFIG = Path(__file__).parents[2] / "frontend/src/config.example.json"
EXAMPLE_ASKING_ASSISTANT = Path(__file__).parents[2] / "frontend/src/askingAssistant.example.json"


@pytest.fixture
def app_for(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.test")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "publishable")
    monkeypatch.setenv("ALLOWED_EMAILS", "a@example.com @family.example")
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("the app")
    (static / "assets" / "app.js").write_text("script")
    (tmp_path / "main.py").write_text("source")

    def make(supabase: Callable[[httpx.Request], Any]) -> FastAPI:
        return create_app(static, httpx.MockTransport(supabase))

    return make


@pytest.fixture
def client_for(app_for):
    @contextmanager
    def make(supabase: Callable[[httpx.Request], httpx.Response]) -> Iterator[TestClient]:
        with TestClient(app_for(supabase)) as client:
            yield client

    return make


def account(id: str = "1", email: str = "a@example.com", **details: Any) -> httpx.Response:
    """What Supabase answers about the session of a user who confirmed their address."""
    confirmed = {"email_confirmed_at": "2026-01-01T00:00:00Z"}
    return httpx.Response(200, json={"id": id, "email": email, **confirmed, **details})


def supabase_down(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("down", request=request)


def test_config_is_what_the_frontend_expects(client_for):
    with client_for(supabase_down) as client:
        assert client.get("/api/config").json() == json.loads(EXAMPLE_CONFIG.read_text())


def test_me_returns_the_user_supabase_names(client_for):
    def supabase(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://supabase.test/auth/v1/user"
        assert request.headers["apikey"] == "publishable"
        assert request.headers["authorization"] == "Bearer token"
        return account(role="x")

    with client_for(supabase) as client:
        assert client.get("/api/me", headers=BEARER).json() == {"id": "1", "email": "a@example.com"}


@pytest.mark.parametrize(
    ("email", "status"),
    [
        ("A@Example.com", 200),
        ("b@family.example", 200),
        ("b@example.com", 403),
        ("a@example.com.evil.example", 403),
        ("b@not-family.example", 403),
    ],
)
def test_only_allowed_accounts_are_let_in(client_for, email, status):
    with client_for(lambda _: account(email=email)) as client:
        assert client.get("/api/me", headers=BEARER).status_code == status


@pytest.mark.parametrize(
    "user",
    [
        {"id": "1", "email": "a@example.com"},
        {"id": "1", "email": "a@example.com", "email_confirmed_at": None},
        {"id": "1", "is_anonymous": True},
    ],
)
def test_an_account_without_a_confirmed_address_is_refused(client_for, user):
    with client_for(lambda _: httpx.Response(200, json=user)) as client:
        assert client.get("/api/me", headers=BEARER).status_code == 403


def test_does_not_start_without_allowed_accounts(client_for, monkeypatch):
    monkeypatch.setenv("ALLOWED_EMAILS", " ")
    with pytest.raises(ValueError, match="ALLOWED_EMAILS"), client_for(supabase_down):
        pass


def test_no_token_is_refused(client_for):
    with client_for(supabase_down) as client:
        assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize(("supabase_status", "status"), [(401, 401), (403, 401), (500, 503)])
def test_only_a_refusal_from_supabase_reads_as_signed_out(client_for, supabase_status, status):
    with client_for(lambda _: httpx.Response(supabase_status)) as client:
        assert client.get("/api/me", headers=BEARER).status_code == status


def test_unreachable_supabase_is_an_outage(client_for):
    with client_for(supabase_down) as client:
        assert client.get("/api/me", headers=BEARER).status_code == 503


@pytest.mark.parametrize("supabase_status", [403, 500])
def test_a_drink_supabase_does_not_store_is_not_reported_as_saved(client_for, supabase_status):
    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return account()
        return httpx.Response(supabase_status)

    drink = {"kind": "coffee", "had_at": "2026-01-01T08:10:00Z", "utc_offset_minutes": 0}
    with client_for(supabase) as client:
        assert client.post("/api/drinks", json=drink, headers=BEARER).status_code == 503


def test_suspects_with_enough_days_come_first_by_how_much_worse_their_days_were(client_for):
    def suspect(name: str, with_it: tuple[int, int], without_it: tuple[int, int], too_few: bool):
        return {
            "name": name,
            "bad_days_with": with_it[0],
            "days_with": with_it[1],
            "bad_days_without": without_it[0],
            "days_without": without_it[1],
            "too_few_days": too_few,
        }

    # As the database orders them. Rice has more bad days than onion, but as many without it.
    rice = suspect("Rice", (10, 20), (4, 8), False)
    onion = suspect("Onion", (5, 7), (5, 21), False)
    salt = suspect("Salt", (28, 28), (0, 0), True)

    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return account()
        return httpx.Response(200, json=[rice, onion, salt])

    with client_for(supabase) as client:
        assert client.get("/api/suspects", headers=BEARER).json() == [onion, rice, salt]


CHECK_IN = {
    "weight_kg": 83.7,
    "waist_cm": 94,
    "measured_at": "2026-01-01T08:10:00Z",
    "utc_offset_minutes": 0,
}


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({}, 204),
        ({"weight_kg": 20, "waist_cm": 30}, 204),
        ({"weight_kg": 400, "waist_cm": 300}, 204),
        ({"weight_kg": 19.9}, 422),
        ({"weight_kg": 400.1}, 422),
        ({"weight_kg": 83.75}, 422),
        ({"waist_cm": 29.9}, 422),
        ({"waist_cm": 300.1}, 422),
        ({"waist_cm": 94.05}, 422),
    ],
)
def test_a_mistyped_check_in_is_refused(client_for, change, status):
    def supabase(request: httpx.Request) -> httpx.Response:
        return account()

    with client_for(supabase) as client:
        response = client.put("/api/weekly-measures", json={**CHECK_IN, **change}, headers=BEARER)
        assert response.status_code == status


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (httpx.Response(200, json={}), 204),
        # Storage gives most refusals as a 400 that states the actual status.
        (httpx.Response(400, json={"statusCode": "409"}), 204),
        (httpx.Response(400, json={"statusCode": "403"}), 503),
        (httpx.Response(400, json={"statusCode": "413"}), 503),
        (httpx.Response(400, text="?"), 503),
        (httpx.Response(500), 503),
    ],
)
def test_a_photo_counts_as_stored_only_if_storage_has_it(client_for, answer, status):
    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return account()
        return answer

    address = "/api/meals/7c4c9d3e-0b51-4a4e-9a3f-5a5f0a7e3c11/photo"
    with client_for(supabase) as client:
        assert client.put(address, content=JPEG, headers=BEARER).status_code == status


def test_a_code_google_refuses_is_not_reported_as_connected(client_for, monkeypatch):
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_SECRET", "secret")
    stored = []

    def internet(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return account()
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(400, json={"error": "invalid_grant"})
        stored.append(request.url)
        return httpx.Response(201)

    consent = {"code": "used", "redirect_uri": "https://app.test/settings"}
    with client_for(internet) as client:
        response = client.post("/api/google-health", json=consent, headers=BEARER)
    assert response.status_code == 502
    assert stored == []


@pytest.mark.parametrize(
    ("status", "recorded"), [(200, [["a night"]]), (401, [None]), (403, [None]), (503, [])]
)
def test_the_first_import_records_a_refusal_but_not_an_outage(
    client_for, monkeypatch, status, recorded
):
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_SECRET", "secret")
    calls = []

    def internet(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "access", "refresh_token": "refresh"})
        if request.url.host == "health.googleapis.com":
            return httpx.Response(status, json={"dataPoints": ["a night"]})
        if request.url.path == "/rest/v1/rpc/sleep_import_start":
            return httpx.Response(200, json="2026-01-01")
        if request.url.path == "/rest/v1/rpc/record_sleep":
            calls.append(json.loads(request.content))
        return account()

    consent = {"code": "code", "redirect_uri": "https://app.test/settings"}
    with client_for(internet) as client:
        response = client.post("/api/google-health", json=consent, headers=BEARER)
    assert response.status_code == 204
    assert calls == [{"token": "refresh", "data_points": points} for points in recorded]


@pytest.mark.parametrize(
    ("status", "reply", "expected_codes"),
    [
        (
            401,
            {
                "json": {
                    "error": {
                        "code": 401,
                        "message": "secret-google-body",
                        "status": "UNAUTHENTICATED",
                    }
                }
            },
            ["UNAUTHENTICATED"],
        ),
        (
            403,
            {
                "json": {
                    "error": {
                        "code": 403,
                        "message": "secret-google-body",
                        "status": "PERMISSION_DENIED",
                        "details": [
                            {"reason": "SERVICE_DISABLED"},
                            {"reason": "secret-google-body"},
                            {"reason": "ACCESS_TOKEN_SCOPE_INSUFFICIENT"},
                        ],
                    }
                }
            },
            ["PERMISSION_DENIED", "SERVICE_DISABLED", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"],
        ),
        (403, {"content": b"<html>secret-google-body</html>"}, []),
        (403, {"json": {"error": ["secret-google-body"]}}, []),
    ],
)
def test_a_refused_sleep_import_leaves_its_status_but_no_body_in_the_log(
    client_for, monkeypatch, caplog, status, reply, expected_codes
):
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_SECRET", "secret")
    marker = "secret-google-body"
    recorded = []

    def internet(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "access", "refresh_token": "refresh"})
        if request.url.host == "health.googleapis.com":
            return httpx.Response(status, **reply)
        if request.url.path == "/rest/v1/rpc/sleep_import_start":
            return httpx.Response(200, json="2026-01-01")
        if request.url.path == "/rest/v1/rpc/record_sleep":
            recorded.append(json.loads(request.content))
        return account()

    consent = {"code": "code", "redirect_uri": "https://app.test/settings"}
    with client_for(internet) as client:
        assert client.post("/api/google-health", json=consent, headers=BEARER).status_code == 204
    causes = [record.getMessage() for record in caplog.records if record.name == "google_health"]
    assert len(causes) == 1
    assert str(status) in causes[0]
    for code in expected_codes:
        assert code in causes[0]
    assert marker not in caplog.text
    assert recorded == [{"token": "refresh", "data_points": None}]


MEAL_ID = "7c4c9d3e-0b51-4a4e-9a3f-5a5f0a7e3c11"
MEAL = {
    "name": None,
    "foods": [],
    "ingredients": [],
    "eaten_at": "2026-01-01T12:00:00Z",
    "utc_offset_minutes": 0,
    "awaiting_recognition": True,
}
DISH = {
    "name": "Coffee and cake",
    "portion": "small",
    "foods": ["Cake", " cake ", "coffee", ""],
    "coffees": 2,
    "glasses_of_water": 0,
    "visible_ingredients": ["Cream"],
    "hidden_ingredients": ["cream", "Wheat"],
}


NOT_CHOSEN = httpx.Response(200, json=[])
CHOICE_PATH = "/rest/v1/photo_recognition"


def completion(content: str | None) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


@pytest.fixture
def recognising(client_for, monkeypatch):
    """The app with a stored meal photo, and the bodies it sends to the tables of meals."""
    monkeypatch.setenv("REQUESTY_API_KEY", "key")

    @contextmanager
    def make(
        answer: httpx.Response,
        photo: httpx.Response | None = None,
        choice: httpx.Response = NOT_CHOSEN,
    ) -> Iterator[tuple]:
        sent: dict[str, list[dict]] = {"requesty": [], "meals": [], "record_recognition": []}

        def internet(request: httpx.Request) -> httpx.Response:
            if request.url.host == "router.eu.requesty.ai":
                sent["requesty"].append(json.loads(request.content))
                return answer
            if request.url.path == CHOICE_PATH:
                return choice
            if request.url.path == "/auth/v1/user":
                return account()
            if request.url.path.startswith("/storage/"):
                return photo or httpx.Response(200, content=JPEG)
            if request.method == "GET":
                return httpx.Response(200, json=[{"id": MEAL_ID}])
            sent[request.url.path.rpartition("/")[2]].append(json.loads(request.content))
            return httpx.Response(201)

        with client_for(internet) as client:
            yield client, sent

    return make


def test_a_recognised_dish_is_tidied_and_lists_each_coffee(recognising):
    with recognising(completion(json.dumps(DISH))) as (client, _):
        dish = client.post("/api/recognitions", content=JPEG, headers=BEARER).json()
    assert dish == {
        "name": "Coffee and cake",
        "portion": "small",
        "foods": ["Cake", "Coffee", "Coffee"],
        "visible_ingredients": ["Cream"],
        "hidden_ingredients": ["Wheat"],
    }


@pytest.mark.parametrize(
    ("answer", "photo", "settled"),
    [
        (completion(json.dumps(DISH)), None, True),
        # Trying these again could work.
        (httpx.Response(401), None, False),
        (httpx.Response(402), None, False),
        (httpx.Response(429), None, False),
        (httpx.Response(503), None, False),
        (completion(json.dumps(DISH)), httpx.Response(500), False),
        # These would fail, and cost, every time.
        (httpx.Response(400), None, True),
        (completion("a cake"), None, True),
        (completion(None), None, True),
        (completion(json.dumps(DISH)), httpx.Response(400, json={"statusCode": "404"}), True),
    ],
)
def test_a_saved_meal_waits_through_an_outage_only(recognising, answer, photo, settled):
    with recognising(answer, photo) as (client, sent):
        response = client.post("/api/meals/recognition", headers=BEARER)
    assert response.json() == ([MEAL_ID] if settled else [])
    assert len(sent["record_recognition"]) == settled


@pytest.mark.parametrize(
    ("choice", "status", "settled"),
    [
        (httpx.Response(200, json=[{"enabled": False}]), 409, [MEAL_ID]),
        # Unknown, so nothing may be sent, but the meal can still be recognised later.
        (httpx.Response(503), 503, []),
    ],
)
def test_no_photo_is_sent_unless_recognition_is_known_to_be_on(
    recognising, choice, status, settled
):
    with recognising(completion(json.dumps(DISH)), choice=choice) as (client, sent):
        photo = client.post("/api/recognitions", content=JPEG, headers=BEARER)
        late = client.post("/api/meals/recognition", headers=BEARER)
    assert photo.status_code == status
    assert late.json() == settled
    assert sent["requesty"] == []
    nothing = {"dish_name": None, "dish_portion": None, "dish_foods": []}
    empty = {"meal_id": MEAL_ID, **nothing, "visible": [], "hidden": []}
    assert sent["record_recognition"] == [empty for _ in settled]


def test_without_a_key_a_meal_is_saved_to_fill_in_by_hand(recognising, monkeypatch):
    monkeypatch.delenv("REQUESTY_API_KEY")
    with recognising(completion(json.dumps(DISH))) as (client, sent):
        photo = client.post("/api/recognitions", content=JPEG, headers=BEARER)
        assert photo.status_code == 503
        saved = client.put(f"/api/meals/{MEAL_ID}", json=MEAL, headers=BEARER)
        assert saved.status_code == 204
        assert client.post("/api/meals/recognition", headers=BEARER).json() == []
    assert [meal["awaiting_recognition"] for meal in sent["meals"]] == [False]


REDIRECT = "https://assistant.example/callback"


def ask_mcp(client: TestClient, method: str = "tools/list", **params) -> httpx.Response:
    call = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    accept = {"Accept": "application/json, text/event-stream"}
    return client.post("/mcp", json=call, headers={**BEARER, **accept})


def owned_by(email: str) -> httpx.Response:
    return httpx.Response(200, json=[{"id": "1", "email": email}])


def test_an_assistant_is_refused_once_its_owner_is_no_longer_allowed(client_for):
    with client_for(lambda _: owned_by("a@example.com")) as client:
        assert ask_mcp(client).status_code == 200
    with client_for(lambda _: owned_by("former@example.com")) as client:
        response = ask_mcp(client)
    assert response.status_code == 401
    # Where an assistant finds out how to ask for access.
    metadata = "http://testserver/.well-known/oauth-protected-resource/mcp"
    assert f'resource_metadata="{metadata}"' in response.headers["www-authenticate"]


def test_a_release_gives_assistants_its_own_address_whatever_the_request_says(
    client_for, monkeypatch, tmp_path
):
    (tmp_path / "APP_URL").write_text("https://app.test/\n")
    monkeypatch.setattr("main.HERE", tmp_path)
    resource_metadata = "/.well-known/oauth-protected-resource/mcp"
    with client_for(supabase_down) as client:
        client.headers["Host"] = "evil.example"
        resource = client.get(resource_metadata)
        authorization = client.get("/.well-known/oauth-authorization-server")
        refusal = client.post("/mcp")
    assert resource.json()["resource"] == "https://app.test/mcp"
    assert resource.json()["authorization_servers"] == ["https://app.test"]
    assert authorization.json()["issuer"] == "https://app.test"
    assert f'"https://app.test{resource_metadata}"' in refusal.headers["www-authenticate"]
    for answer in (resource, authorization, refusal):
        assert "evil.example" not in answer.text
        assert answer.headers["cache-control"] == "no-store"


def test_an_outage_does_not_make_assistants_ask_for_approval_again(client_for):
    with client_for(supabase_down) as client:
        assert ask_mcp(client).status_code == 503


@pytest.mark.parametrize(
    ("redirect", "status"),
    [
        (REDIRECT, 201),
        ("http://localhost:3118/callback", 201),
        ("http://127.0.0.1:3118/callback", 201),
        ("http://[::1]:3118/callback", 201),
        ("http://assistant.example/callback", 400),
        ("http://localhost.evil.example/callback", 400),
        ("javascript:alert(1)", 400),
        ("cursor://callback", 400),
        ("https://assistant.example/callback#part", 400),
    ],
)
def test_an_assistant_gets_its_code_only_at_a_safe_address(client_for, redirect, status):
    # The client id is not signed, so the assistant can also make one up without registering.
    client_id = urlsafe_b64encode(json.dumps({"redirect_uris": [redirect]}).encode()).decode()
    asked = {"client_id": client_id, "redirect_uri": redirect, "code_challenge": "c" * 43}
    with client_for(lambda _: account()) as c:
        assert c.post("/oauth/register", json={"redirect_uris": [redirect]}).status_code == status
        approved = c.post("/api/assistants", json=asked, headers=BEARER)
        assert approved.status_code == (200 if status == 201 else 422)


@pytest.mark.parametrize(
    ("redirect", "host", "address"),
    [
        ("https://claude.ai@evil.example/cb", "evil.example", "https://evil.example/cb"),
        (
            "https://evil.example\\@assistant.example/callback",
            "evil.example",
            "https://evil.example/@assistant.example/callback",
        ),
        ("http://localhost:8080/cb", "localhost", "http://localhost:8080/cb"),
        ("http://[::1]:8080/cb", "[::1]", "http://[::1]:8080/cb"),
        ("https://claude.example/cb?app=1", "claude.example", "https://claude.example/cb?app=1"),
        (
            "https://claude.ai@evil.example:8443/cb?app=1",
            "evil.example",
            "https://evil.example:8443/cb?app=1",
        ),
        # Left as they are, these would lead to a page of the app itself.
        ("https:claude.example", "claude.example", "https://claude.example/"),
        ("https:/claude.example/cb", "claude.example", "https://claude.example/cb"),
    ],
)
def test_the_browser_goes_to_the_address_the_user_is_told(client_for, redirect, host, address):
    example = json.loads(EXAMPLE_ASKING_ASSISTANT.read_text())
    with client_for(lambda _: account()) as c:
        client = c.post("/oauth/register", json={"client_name": "X", "redirect_uris": [redirect]})
        asked = {
            "client_id": client.json()["client_id"],
            "redirect_uri": redirect,
            "code_challenge": "c" * 43,
        }
        shown = c.get("/api/assistants/request", params=asked, headers=BEARER)
        shown_body = shown.json()
        assert shown_body == {"name": "X", "returns_to": host, "return_address": address}
        assert {k: type(v) for k, v in shown_body.items()} == {
            k: type(v) for k, v in example.items()
        }
        approved = c.post("/api/assistants", json=asked, headers=BEARER)
        separator = "&" if "?" in address else "?"
        sent_to, found, _code = approved.json()["redirect_to"].partition(f"{separator}code=")
        assert found
        assert sent_to.replace("claude.ai@", "") == address
        asked["redirect_uri"] = REDIRECT
        for refused in (
            c.get("/api/assistants/request", params=asked, headers=BEARER),
            c.post("/api/assistants", json=asked, headers=BEARER),
        ):
            assert refused.status_code == 422


def read_log(client: TestClient, first_day: str, last_day: str) -> dict:
    arguments = {"first_day": first_day, "last_day": last_day}
    return ask_mcp(client, "tools/call", name="read_log", arguments=arguments).json()["result"]


# With a recognised dish of which the user checked and confirmed only a part.
PASTA = {
    "day": "2026-01-02",
    "name": "Pasta",
    "foods": ["Spaghetti"],
    "unchecked_foods": ["Salad"],
    "ingredients": ["Tomato"],
    "unchecked_ingredients": ["Onion"],
    "unconfirmed_ingredients": ["Garlic"],
    "eaten_at": "2026-01-01T23:15:00+00:00",
    "utc_offset_minutes": 60,
}
LOG = {"meals": [PASTA], "drinks": [], "gut_checks": [], "weekly_measures": [], "nights": []}


def test_an_assistant_is_told_what_the_user_has_not_checked_or_confirmed(client_for):
    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/rest/v1/rpc/read_log":
            return httpx.Response(200, json=LOG)
        return owned_by("a@example.com")

    with client_for(supabase) as client:
        result = read_log(client, "2026-01-02", "2026-01-02")
    assert result["structuredContent"]["entries"] == [
        {
            "kind": "meal",
            "at": "2026-01-02T00:15:00+01:00",
            "name": "Pasta",
            "foods": [
                {"name": "Spaghetti", "status": "checked"},
                {"name": "Salad", "status": "unchecked"},
            ],
            "ingredients": [
                {"name": "Tomato", "status": "present"},
                {"name": "Onion", "status": "unchecked"},
                {"name": "Garlic", "status": "unconfirmed"},
            ],
        }
    ]


def test_the_export_for_chat_tells_what_is_not_known(client_for):
    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return account()
        return httpx.Response(200, json=LOG if request.url.path.endswith("log_of_days") else [])

    def export(first_day: str, last_day: str) -> httpx.Response:
        days = {"first_day": first_day, "last_day": last_day}
        return client.get("/api/export/chat", params=days, headers=BEARER)

    with client_for(supabase) as client:
        text = export("2026-01-01", "2026-01-02").text
        assert export("2026-01-02", "2026-01-01").status_code == 422
    *_, empty_day, day = text.split("\n\n")
    assert empty_day.splitlines() == [
        "2026-01-01, Thursday",
        "Symptoms: not rated",
        "Sleep: unknown",
    ]
    assert day.splitlines()[-1] == (
        "- 00:15 Meal: Pasta. Foods: Spaghetti, Salad (not checked)."
        " Ingredients: Tomato, Onion (not checked), Garlic (unconfirmed)"
    )


@pytest.mark.parametrize(
    ("last_day", "status"),
    [("2026-01-01", 200), ("2027-01-01", 200), ("2027-01-02", 422), ("2025-12-31", 422)],
)
def test_the_export_for_chat_allows_at_most_a_leap_year_at_once(client_for, last_day, status):
    asked = []

    def supabase(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        if request.url.path == "/auth/v1/user":
            return account()
        return httpx.Response(200, json=LOG if request.url.path.endswith("log_of_days") else [])

    days = {"first_day": "2026-01-01", "last_day": last_day}
    with client_for(supabase) as client:
        response = client.get("/api/export/chat", params=days, headers=BEARER)
    assert response.status_code == status
    assert ("/rest/v1/rpc/log_of_days" in asked) is (status == 200)


def test_an_export_without_all_photos_does_not_arrive_as_complete(client_for):
    photo = f"{MEAL_ID}.jpg"

    def supabase(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/auth/v1/user":
            return account()
        if path.endswith("log_of_days"):
            return httpx.Response(200, json=LOG)
        if "/object/list/" in path:
            first_page = json.loads(request.content)["offset"] == 0
            return httpx.Response(200, json=[{"id": "1", "name": photo}] if first_page else [])
        return httpx.Response(500) if path.endswith(photo) else httpx.Response(200, json=[])

    # The server ends the connection on an error after the answer has started.
    with client_for(supabase) as client, pytest.raises(RuntimeError, match="already started"):
        client.get("/api/export/everything", headers=BEARER)


def test_an_export_keeps_only_app_written_photos_across_pages(client_for, monkeypatch):
    monkeypatch.setattr("photos.PHOTOS_AT_ONCE", 2)
    first_photo = photo_name(UUID(MEAL_ID))
    second_photo = "11111111-1111-4111-8111-111111111111.jpg"
    folder_like = "22222222-2222-4222-8222-222222222222.jpg"
    scan = b"\xff\xd8\xff\xda\x00\x02"
    offsets, fetched = [], []

    def supabase(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/auth/v1/user":
            return account()
        if path.endswith("log_of_days"):
            return httpx.Response(200, json=LOG)
        if "/object/list/" in path:
            pages = {
                0: [{"id": "0", "name": f"../{MEAL_ID}.jpg"}, {"id": "1", "name": first_photo}],
                2: [{"id": None, "name": folder_like}, {"id": "2", "name": f"sub/{MEAL_ID}.jpg"}],
                4: [
                    {"id": "3", "name": f"{MEAL_ID}.jpg/../data.json"},
                    {"id": "4", "name": "meal.jpg"},
                ],
                6: [{"id": "5", "name": second_photo}],
            }
            offset = json.loads(request.content)["offset"]
            offsets.append(offset)
            return httpx.Response(200, json=pages.get(offset, []))
        if "/storage/v1/object/" in path:
            fetched.append(path)
            return httpx.Response(200, content=scan + path.encode())
        return httpx.Response(200, json=[])

    with client_for(supabase) as client:
        response = client.get("/api/export/everything", headers=BEARER)
    assert response.status_code == 200
    assert offsets == [0, 2, 4, 6, 7]
    assert fetched == [
        f"/storage/v1/object/gut-tracker-photos/1/{first_photo}",
        f"/storage/v1/object/gut-tracker-photos/1/{second_photo}",
    ]
    archive = ZipFile(io.BytesIO(response.content))
    assert archive.namelist() == ["data.json", f"photos/{first_photo}", f"photos/{second_photo}"]
    assert archive.read(f"photos/{first_photo}") == scan + fetched[0].encode()
    assert archive.read(f"photos/{second_photo}") == scan + fetched[1].encode()


def test_deleting_everything_removes_files_with_any_name(client_for):
    files = [
        {"id": "0", "name": "../data.json"},
        {"id": "1", "name": "meal.jpg"},
        {"id": "2", "name": f"{MEAL_ID}.jpg"},
    ]
    deleted_prefixes = []

    def supabase(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/auth/v1/user":
            return account()
        if path == "/rest/v1/rpc/delete_everything":
            return httpx.Response(200, json=[])
        if "/object/list/" in path:
            return httpx.Response(200, json=files)
        if request.method == "DELETE":
            deleted_prefixes.extend(json.loads(request.content)["prefixes"])
            deleted = [*files]
            files.clear()
            return httpx.Response(200, json=deleted)
        return httpx.Response(200, json=[])

    with client_for(supabase) as client:
        assert client.delete("/api/everything", headers=BEARER).status_code == 204
    assert deleted_prefixes == [
        "1/../data.json",
        "1/meal.jpg",
        f"1/{MEAL_ID}.jpg",
    ]


@pytest.mark.parametrize(
    ("storage", "google", "status", "log_deleted"),
    [
        (httpx.Response(500), 200, 503, False),
        # Storage leaves out what it did not delete.
        (httpx.Response(200, json=[]), 200, 503, False),
        (None, 400, 204, True),
    ],
)
def test_a_deletion_is_confirmed_only_when_nothing_is_left(
    client_for, storage, google, status, log_deleted
):
    """storage is its answer to a request to delete. None deletes the photo."""
    photos = [{"name": "meal.jpg"}]
    asked = []

    def internet(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(google)
        if request.url.path == "/auth/v1/user":
            return account()
        if request.url.path == "/rest/v1/rpc/delete_everything":
            return httpx.Response(200, json=["google-token"])
        if request.method == "DELETE":
            if storage:
                return storage
            deleted = [*photos]
            photos.clear()
            return httpx.Response(200, json=deleted)
        return httpx.Response(200, json=photos)

    with client_for(internet) as client:
        assert client.delete("/api/everything", headers=BEARER).status_code == status
    assert ("/rest/v1/rpc/delete_everything" in asked) is log_deleted
    assert ("/revoke" in asked) is log_deleted


@pytest.mark.parametrize(
    ("last_day", "refused"), [("2027-01-01", False), ("2027-01-02", True), ("2025-12-31", True)]
)
def test_an_assistant_reads_at_most_a_leap_year_at_once(client_for, last_day, refused):
    kinds = ("meals", "drinks", "gut_checks", "weekly_measures", "nights")

    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/rest/v1/rpc/read_log":
            return httpx.Response(200, json={kind: [] for kind in kinds})
        return owned_by("a@example.com")

    with client_for(supabase) as client:
        assert read_log(client, "2026-01-01", last_day)["isError"] is refused


def test_a_failed_read_leaves_its_cause_but_no_token_in_the_log(client_for, caplog):
    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/assistant_owner"):
            return owned_by("a@example.com")
        token = json.loads(request.content)["token"]
        proxy_status = {"Proxy-Status": "PostgREST; error=PGRST202"}
        return httpx.Response(404, json={"message": token}, headers=proxy_status)

    with client_for(supabase) as client:
        failed = ask_mcp(client, "tools/call", name="read_suspects", arguments={})
    assert failed.json()["result"]["isError"]
    causes = [record.getMessage() for record in caplog.records if record.name == "database"]
    assert len(causes) == 1
    assert all(part in causes[0] for part in ("404", "read_suspects", "PGRST202"))
    assert BEARER["Authorization"].split()[1] not in caplog.text


@pytest.mark.parametrize("page", ["/", "/suspects", "/photos/someone/meal.jpg"])
def test_pages_get_the_app(client_for, page):
    with client_for(supabase_down) as client:
        response = client.get(page)
        assert response.text == "the app"
        assert response.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/", "/assets/app.js", "/api/me", "/api/none", "/mcp"])
def test_every_answer_limits_what_the_browser_does_with_it(client_for, path):
    with client_for(supabase_down) as client:
        headers = client.get(path).headers
    policy = dict(rule.split(" ", 1) for rule in headers["content-security-policy"].split("; "))
    assert policy["default-src"] == policy["frame-ancestors"] == "'none'"
    assert policy["script-src"] == "'self'"
    assert policy["connect-src"] == "'self' https://supabase.test"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["strict-transport-security"] == "max-age=31536000"


def test_domain_errors_keep_their_status_json_body_and_security_headers(client_for, monkeypatch):
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_SECRET", "secret")
    monkeypatch.setattr("limits.monotonic", lambda: 1000.0)

    def assert_headers(response: httpx.Response, status: int, detail: str) -> None:
        assert response.status_code == status
        assert response.json() == {"detail": detail}
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "content-security-policy" in response.headers

    # 401 SessionRefused from PostgREST after /auth/v1/user succeeded
    with client_for(
        lambda r: account() if r.url.path == "/auth/v1/user" else httpx.Response(401)
    ) as client:
        assert_headers(
            client.get("/api/drinks?day=2026-01-01", headers=BEARER), 401, "Unauthorized"
        )

    # 502 ConsentRefused and 503 GoogleUnavailable from exchange_code
    consent = {"code": "code", "redirect_uri": "https://app.test/settings"}
    for reply, status, detail in [
        (httpx.Response(400), 502, "Bad Gateway"),
        (None, 503, "Service Unavailable"),
    ]:

        def google_reply(request: httpx.Request, reply=reply) -> httpx.Response:
            if request.url.path == "/auth/v1/user":
                return account()
            if reply is None:
                raise httpx.ConnectError("down", request=request)
            return reply

        with client_for(google_reply) as client:
            assert_headers(
                client.post("/api/google-health", json=consent, headers=BEARER), status, detail
            )

    # 429 TooManyRefusals
    with client_for(lambda _: httpx.Response(401)) as client:
        for n in range(60):
            client.get("/api/me", headers=session_of(f"stranger-{n}"))
        assert_headers(
            client.get("/api/me", headers=session_of("stranger-60")), 429, "Too Many Requests"
        )

    # 503 DatabaseUnavailable on /mcp
    with client_for(supabase_down) as client:
        assert_headers(ask_mcp(client), 503, "Service Unavailable")


@pytest.mark.parametrize("status", [401, 503])
def test_mcp_tool_returns_fixed_message_on_database_error(client_for, status):
    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/assistant_owner"):
            return owned_by("a@example.com")
        return httpx.Response(status)

    with client_for(supabase) as client:
        result = ask_mcp(client, "tools/call", name="read_suspects", arguments={}).json()["result"]
    assert result["isError"] is True
    assert "The log cannot be read right now. Try again later." in result["content"][0]["text"]


def test_a_users_data_is_not_kept_by_the_browser(client_for):
    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return account()
        return httpx.Response(200, json=[])

    with client_for(supabase) as client:
        for path in ("/api/me", "/api/drinks?day=2026-01-01", "/api/suspects"):
            response = client.get(path, headers=BEARER)
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
    with client_for(lambda _: owned_by("a@example.com")) as client:
        response = ask_mcp(client)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"


def test_built_assets_are_cached_for_good(client_for):
    with client_for(supabase_down) as client:
        response = client.get("/assets/app.js")
        assert response.text == "script"
        assert "immutable" in response.headers["cache-control"]


@pytest.mark.parametrize("path", ["/api/none", "/.well-known/none", "/assets/none"])
def test_missing_files_are_not_the_app(client_for, path):
    with client_for(supabase_down) as client:
        assert client.get(path).status_code == 404


def test_files_outside_the_build_are_not_served(client_for):
    with client_for(supabase_down) as client:
        assert client.get("/..%2fmain.py").text == "the app"


KB = 1024
PHOTO = f"/api/meals/{MEAL_ID}/photo"


# Without a declared length, or with one that is no number, only counting what arrives stops it.
@pytest.mark.parametrize("length", [{}, {"Content-Length": "abc"}, None])
@pytest.mark.parametrize(
    ("method", "path", "size"),
    [
        ("POST", "/oauth/register", 17 * KB),
        ("POST", "/oauth/token", 257 * KB),
        ("POST", "/api/drinks", 257 * KB),
        ("PUT", PHOTO, 11 * KB * KB),
        ("POST", "/api/recognitions", 11 * KB * KB),
    ],
)
def test_a_body_beyond_the_limit_is_refused(client_for, method, path, size, length):
    def supabase(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/auth/v1/user", "the body was passed on"
        return account()

    form = {"Content-Type": "application/x-www-form-urlencoded"} if "token" in path else {}
    body = b"x" * size if length is None else iter([b"x" * KB] * (size // KB))
    with client_for(supabase) as client:
        headers = {**BEARER, **form, **(length or {})}
        assert client.request(method, path, content=body, headers=headers).status_code == 413


def test_the_largest_photo_is_stored(client_for):
    photo = b"\xff\xd8\xff\xda\x00\x02".ljust(10 * KB * KB, b"x")

    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return account()
        assert request.content == photo
        return httpx.Response(200)

    with client_for(supabase) as client:
        assert client.put(PHOTO, content=photo, headers=BEARER).status_code == 204


def test_the_largest_photo_is_recognised(recognising):
    photo = JPEG.ljust(10 * KB * KB, b"x")
    with recognising(completion(json.dumps(DISH))) as (client, _):
        assert client.post("/api/recognitions", content=photo, headers=BEARER).status_code == 200


def session_of(user: str, part: str = "") -> dict[str, str]:
    claims = urlsafe_b64encode(json.dumps({"sub": user}).encode()).decode().rstrip("=")
    return {"Authorization": f"Bearer header.{claims}.{part}"}


def exchange(client: TestClient | httpx.AsyncClient, code: str) -> Any:
    return client.post("/oauth/token", data={"grant_type": "authorization_code", "code": code})


@pytest.fixture
def refusing(client_for, monkeypatch):
    """The app with a clock that stands still, where only tokens and codes with "good" work."""
    clock = [1000.0]
    monkeypatch.setattr("limits.monotonic", lambda: clock[0])
    asked: list[httpx.Request] = []

    def supabase(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        path = request.url.path
        if path == "/auth/v1/user":
            if not request.headers["authorization"].endswith("good"):
                return httpx.Response(401)
            return account()
        good = b"good" in request.content
        if path.endswith("/connect_assistant"):
            return httpx.Response(200, text='"token"' if good else "null")
        return owned_by("a@example.com") if good else httpx.Response(200, json=[])

    with client_for(supabase) as client:
        yield client, asked, clock


def as_assistant(client: TestClient | httpx.AsyncClient, token: str) -> Any:
    return client.post("/mcp", json=TOOLS, headers={**ACCEPT, "Authorization": f"Bearer {token}"})


ACCEPT = {"Accept": "application/json, text/event-stream"}
TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
WAYS_IN = {
    "session": (lambda c, n: c.get("/api/me", headers=session_of(f"made up {n}")), 401),
    "assistant": (lambda c, n: as_assistant(c, f"made up {n}"), 401),
    "code": (lambda c, n: exchange(c, f"made up {n}"), 400),
}


@pytest.mark.parametrize("way", WAYS_IN)
def test_a_flood_of_made_up_credentials_stops_reaching_supabase(refusing, way):
    client, asked, clock = refusing
    attempt, refusal = WAYS_IN[way]
    answers = [attempt(client, n) for n in range(61)]
    assert [answer.status_code for answer in answers] == [refusal] * 60 + [429]
    assert "www-authenticate" not in answers[-1].headers
    # They share one allowance, so changing the way in does not help.
    assert [other(client, 0).status_code for other, _ in WAYS_IN.values()] == [429] * 3
    assert len(asked) == 60
    clock[0] += 1
    assert attempt(client, 0).status_code == refusal
    assert attempt(client, 0).status_code == 429


@pytest.mark.parametrize(
    ("attempt", "supabase", "status"),
    [
        (lambda c: c.get("/api/me", headers=session_of("outsider")), supabase_down, 503),
        (
            lambda c: c.get("/api/me", headers=session_of("outsider")),
            lambda _: httpx.Response(500),
            503,
        ),
        (
            lambda c: c.get("/api/me", headers=session_of("outsider")),
            lambda _: account("outsider", email="outsider@example.com"),
            403,
        ),
        (lambda c: as_assistant(c, "former"), lambda _: owned_by("former@example.com"), 401),
        (lambda c: as_assistant(c, "former"), supabase_down, 503),
        (lambda c: exchange(c, "code"), supabase_down, 503),
    ],
)
def test_checks_that_do_not_let_the_caller_in_still_use_up_the_limit(
    client_for, monkeypatch, attempt, supabase, status
):
    monkeypatch.setattr("limits.monotonic", lambda: 1000.0)
    asked = 0

    def counting(request: httpx.Request) -> httpx.Response:
        nonlocal asked
        asked += 1
        return supabase(request)

    with client_for(counting) as client:
        answers = [attempt(client).status_code for _ in range(61)]
    assert answers == [status] * 60 + [429]
    assert asked == 60


@pytest.mark.parametrize("way", WAYS_IN)
def test_simultaneous_made_up_credentials_stop_reaching_supabase(app_for, monkeypatch, way):
    monkeypatch.setattr("limits.monotonic", lambda: 1000.0)
    attempt, refusal = WAYS_IN[way]

    async def run() -> tuple[list[int], int]:
        asked = 0
        release = asyncio.Event()

        async def supabase(request: httpx.Request) -> httpx.Response:
            nonlocal asked
            asked += 1
            if asked > 60:
                release.set()
            await release.wait()
            if request.url.path == "/auth/v1/user":
                return httpx.Response(401)
            if request.url.path.endswith("/connect_assistant"):
                return httpx.Response(200, text="null")
            return httpx.Response(200, json=[])

        app = app_for(supabase)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as client,
        ):
            tasks = [asyncio.create_task(attempt(client, n)) for n in range(61)]
            # Correctly limited, the first to finish is the one refused while 60 are held.
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            release.set()
            return [r.status_code for r in await asyncio.gather(*tasks)], asked

    answers, asked = asyncio.run(run())
    assert sorted(answers) == sorted([refusal] * 60 + [429])
    assert asked == 60


def test_a_flood_does_not_lock_out_who_was_let_in_before(refusing):
    client, _, _ = refusing
    assert client.get("/api/me", headers=session_of("1", "good")).status_code == 200
    assert as_assistant(client, "good").status_code == 200
    for n in range(61):
        flooded = client.get("/api/me", headers=session_of(f"made up {n}"))
    assert flooded.status_code == 429
    # The phone's token changes every hour.
    assert client.get("/api/me", headers=session_of("1", "new-good")).status_code == 200
    assert as_assistant(client, "good").status_code == 200


def test_use_that_is_let_in_is_not_limited(refusing):
    client, _, _ = refusing
    me = session_of("1", "good")
    assert {client.get("/api/me", headers=me).status_code for _ in range(200)} == {200}
    assert {as_assistant(client, "good").status_code for _ in range(200)} == {200}
    assert {exchange(client, "good").status_code for _ in range(200)} == {200}


def test_naming_a_known_user_does_not_get_around_the_limit(refusing):
    client, asked, _ = refusing
    assert client.get("/api/me", headers=session_of("1", "good")).status_code == 200
    forged = [client.get("/api/me", headers=session_of("1", "bad")).status_code for _ in range(61)]
    assert forged == [401] * 60 + [429]
    assert len(asked) == 61


@pytest.mark.parametrize("body", [b"", b"text", b"\xff\xd8", b"\x89PNG\r\n\x1a\n"])
@pytest.mark.parametrize(("method", "path"), [("PUT", PHOTO), ("POST", "/api/recognitions")])
def test_only_a_jpeg_is_taken_as_a_photo(client_for, method, path, body):
    def supabase(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/auth/v1/user", "the body was passed on"
        return account()

    # What the request says of itself does not count.
    headers = {**BEARER, "Content-Type": "image/jpeg"}
    with client_for(supabase) as client:
        assert client.request(method, path, content=body, headers=headers).status_code == 415


def test_a_browser_does_not_guess_what_a_photo_is(recognising):
    with recognising(completion(None)) as (client, _):
        response = client.get(PHOTO, headers=BEARER)
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    ("storage", "status", "detail"),
    [
        (httpx.Response(400, json={"statusCode": "404"}), 404, "Not Found"),
        (httpx.Response(200, content=b"not-a-jpeg"), 415, "Unsupported Media Type"),
        (httpx.Response(500), 503, "Service Unavailable"),
        (None, 503, "Service Unavailable"),
    ],
)
def test_photo_read_maps_storage_errors_without_changing_status_or_body(
    client_for, storage, status, detail
):
    def supabase(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return account()
        if storage is None:
            raise httpx.ConnectError("down", request=request)
        return storage

    with client_for(supabase) as client:
        response = client.get(PHOTO, headers=BEARER)
    assert response.status_code == status
    assert response.json() == {"detail": detail}


def test_a_user_gets_a_number_of_recognitions_a_day(client_for, monkeypatch):
    now = datetime(2026, 1, 1, 23, 59, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr("recognition.datetime", Clock)
    monkeypatch.setenv("REQUESTY_API_KEY", "key")
    monkeypatch.setattr("recognition.CALLS_A_DAY", 2)
    asked = []

    def internet(request: httpx.Request) -> httpx.Response:
        if request.url.host == "router.eu.requesty.ai":
            asked.append(request)
            return completion(json.dumps(DISH))
        if request.url.path == CHOICE_PATH:
            return NOT_CHOSEN
        if request.url.path == "/auth/v1/user":
            user = request.headers["authorization"].removeprefix("Bearer ")
            return account(user)
        if request.url.path.startswith("/storage/"):
            return httpx.Response(200, content=JPEG)
        return httpx.Response(200, json=[{"id": MEAL_ID}])

    with client_for(internet) as client:

        def recognise(user: str) -> int:
            headers = {"Authorization": f"Bearer {user}"}
            return client.post("/api/recognitions", content=JPEG, headers=headers).status_code

        def settled(user: str) -> list[str]:
            headers = {"Authorization": f"Bearer {user}"}
            return client.post("/api/meals/recognition", headers=headers).json()

        assert recognise("1") == 200
        assert settled("1") == [MEAL_ID]
        assert recognise("1") == 503
        # The meal still waits, for another day.
        assert settled("1") == []
        assert len(asked) == 2
        assert recognise("2") == 200
        now += timedelta(minutes=1)
        assert settled("1") == [MEAL_ID]


def test_waiting_meals_are_recognised_a_few_at_a_time(client_for, monkeypatch):
    monkeypatch.setenv("REQUESTY_API_KEY", "key")
    monkeypatch.setattr("recognition.CALLS_AT_ONCE", 2)
    meals = [str(UUID(int=number)) for number in range(5)]
    photos_held = most_held = 0

    async def internet(request: httpx.Request) -> httpx.Response:
        nonlocal photos_held, most_held
        if request.url.host == "router.eu.requesty.ai":
            await asyncio.sleep(0.02)
            photos_held -= 1
            return completion(json.dumps(DISH))
        if request.url.path == CHOICE_PATH:
            return NOT_CHOSEN
        if request.url.path == "/auth/v1/user":
            return account()
        if request.url.path.startswith("/storage/"):
            photos_held += 1
            most_held = max(most_held, photos_held)
            return httpx.Response(200, content=JPEG)
        return httpx.Response(200, json=[{"id": meal} for meal in meals])

    with client_for(internet) as client:
        assert client.post("/api/meals/recognition", headers=BEARER).json() == meals
    assert most_held == 2


def test_recognition_gives_up_when_too_many_run_at_once(client_for, monkeypatch):
    monkeypatch.setenv("REQUESTY_API_KEY", "key")
    monkeypatch.setattr("recognition.CALLS_AT_ONCE", 0)
    monkeypatch.setattr("recognition.TURN_SECONDS", 0)

    def internet(request: httpx.Request) -> httpx.Response:
        assert request.url.host != "router.eu.requesty.ai"
        assert not request.url.path.startswith("/storage/")
        if request.url.path == "/auth/v1/user":
            return account()
        return httpx.Response(200, json=[{"id": MEAL_ID}])

    with client_for(internet) as client:
        assert client.post("/api/recognitions", content=JPEG, headers=BEARER).status_code == 503
        assert client.post("/api/meals/recognition", headers=BEARER).json() == []


def test_a_refused_or_failed_recognition_frees_its_place(client_for, monkeypatch):
    monkeypatch.setenv("REQUESTY_API_KEY", "key")
    monkeypatch.setattr("recognition.CALLS_AT_ONCE", 1)
    monkeypatch.setattr("recognition.CALLS_A_DAY", 1)
    monkeypatch.setattr("recognition.TURN_SECONDS", 0)
    replies = iter(
        [
            completion(json.dumps(DISH)),
            httpx.Response(500),
            httpx.Response(400),
            completion(json.dumps(DISH)),
        ]
    )

    def internet(request: httpx.Request) -> httpx.Response:
        if request.url.host == "router.eu.requesty.ai":
            return next(replies)
        if request.url.path == CHOICE_PATH:
            return NOT_CHOSEN
        user = request.headers["authorization"].removeprefix("Bearer ")
        return account(user)

    with client_for(internet) as client:

        def recognise(user: str) -> int:
            headers = {"Authorization": f"Bearer {user}"}
            return client.post("/api/recognitions", content=JPEG, headers=headers).status_code

        assert recognise("1") == 200
        # Refused by the daily quota without calling Requesty.
        assert recognise("1") == 503
        assert recognise("2") == 503
        assert recognise("3") == 502
        assert recognise("4") == 200
    assert next(replies, None) is None


def segment(code: int, content: bytes) -> bytes:
    return bytes([0xFF, code]) + (len(content) + 2).to_bytes(2) + content


def exif(order: str, *entries: tuple[int, int, int, int]) -> bytes:
    """Each entry is a tag, its type, its count and its value."""
    tiff = struct.pack(f"{order}2sHIH", b"II" if order == "<" else b"MM", 42, 8, len(entries))
    for tag, kind, count, value in entries:
        tiff += struct.pack(f"{order}HHIHH", tag, kind, count, value, 0)
    return segment(0xE1, b"Exif\0\0" + tiff + bytes(4))


ORIENTATION = (0x0112, 3, 1, 6)
MAKER = (0x010F, 2, 2, 0x4100)
GPS = (0x8825, 4, 1, 99)
JFIF = segment(0xE0, b"JFIF\0\1\1\0\0\1\0\1\0\0")
# Two scans, with an FF that is data and a restart marker.
SCANS = (
    segment(0xDA, b"a") + b"1\xff\x002\xff\xd03" + segment(0xC4, b"b") + segment(0xDA, b"c") + b"4"
)
COLOURS = segment(0xE2, b"ICC_PROFILE\0\1\1p") + segment(0xEE, b"Adobe\0d\0\0\0\0\1")


@pytest.mark.parametrize("order", ["<", ">"])
def test_only_the_image_of_a_photo_is_sent_stored_shown_and_exported(
    client_for, monkeypatch, order
):
    """Whatever sent the photo, also if it went to storage without the backend."""
    monkeypatch.setenv("REQUESTY_API_KEY", "key")
    photo = b"".join(
        [
            b"\xff\xd8",
            JFIF,
            segment(0xE0, b"JFXX\0\x10thumb"),
            segment(0xE1, b"Exif\0\0II"),
            segment(0xE1, b"Exif\0\0MM\x00*\x00\x00\x00\x08\x00\x05"),
            exif(order, MAKER, ORIENTATION, GPS),
            segment(0xE1, b"http://ns.adobe.com/xap/1.0/\0<x exif:GPSLatitude='51'/>"),
            segment(0xE2, b"MPF\0second"),
            segment(0xED, b"Photoshop 3.0\0London"),
            segment(0xEE, b"other"),
            segment(0xFE, b"London"),
            COLOURS,
            SCANS,
            b"\xff\xd9",
            b"\xff\xd8" + exif(order, GPS) + b"\xff\xd9",
        ]
    )
    image = b"\xff\xd8" + JFIF + exif(">", ORIENTATION) + COLOURS + SCANS + b"\xff\xd9"
    recognised, added = [], []

    def internet(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "router.eu.requesty.ai":
            content = json.loads(request.content)["messages"][0]["content"]
            recognised.append(b64decode(content[1]["image_url"]["url"].partition(",")[2]))
            return completion(json.dumps(DISH))
        if path == CHOICE_PATH:
            return NOT_CHOSEN
        if path == "/auth/v1/user":
            return account()
        if "/object/list/" in path:
            first_page = json.loads(request.content)["offset"] == 0
            return httpx.Response(
                200, json=[{"id": "1", "name": f"{MEAL_ID}.jpg"}] if first_page else []
            )
        if path.startswith("/storage/"):
            if request.method == "POST":
                added.append(request.content)
            return httpx.Response(200, content=photo)
        if path.endswith("log_of_days"):
            return httpx.Response(200, json=LOG)
        return httpx.Response(200, json=[{"id": MEAL_ID}])

    with client_for(internet) as client:
        client.post("/api/recognitions", content=photo, headers=BEARER).raise_for_status()
        settled = client.post("/api/meals/recognition", headers=BEARER)
        client.put(PHOTO, content=photo, headers=BEARER).raise_for_status()
        shown = client.get(PHOTO, headers=BEARER)
        export = client.get("/api/export/everything", headers=BEARER)
    assert settled.json() == [MEAL_ID]
    assert recognised == [image, image]
    assert added == [image]
    assert shown.content == image
    assert ZipFile(io.BytesIO(export.content)).read(f"photos/{MEAL_ID}.jpg") == image


def test_a_stored_non_jpeg_is_not_sent_or_shown_but_is_exported_as_stored(client_for, monkeypatch):
    monkeypatch.setenv("REQUESTY_API_KEY", "key")
    # Synthetic non-JPEG carrying markers and location bytes that a blind parser would keep.
    stored = b"\x89PNG\r\n\x1a\n" + SCANS + b"GPS:51\xff\xd9"
    with pytest.raises(NotJpeg):
        only_image(stored)
    jpeg = b"\xff\xd8" + exif("<", GPS) + SCANS + b"\xff\xd9"
    other = "11111111-1111-4111-8111-111111111111.jpg"
    recognised, recorded = [], []

    def internet(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "router.eu.requesty.ai":
            recognised.append(request)
            return completion(json.dumps(DISH))
        if path == CHOICE_PATH:
            return NOT_CHOSEN
        if path == "/auth/v1/user":
            return account()
        if "/object/list/" in path:
            first_page = json.loads(request.content)["offset"] == 0
            files = [{"id": "1", "name": f"{MEAL_ID}.jpg"}, {"id": "2", "name": other}]
            return httpx.Response(200, json=files if first_page else [])
        if path.endswith(f"/{MEAL_ID}.jpg"):
            return httpx.Response(200, content=stored)
        if path.endswith(f"/{other}"):
            return httpx.Response(200, content=jpeg)
        if path.endswith("log_of_days"):
            return httpx.Response(200, json=LOG)
        if path.endswith("record_recognition"):
            recorded.append(json.loads(request.content))
            return httpx.Response(201)
        return httpx.Response(200, json=[{"id": MEAL_ID}])

    with client_for(internet) as client:
        settled = client.post("/api/meals/recognition", headers=BEARER)
        shown = client.get(PHOTO, headers=BEARER)
        export = client.get("/api/export/everything", headers=BEARER)
    assert settled.json() == [MEAL_ID]
    assert recognised == []
    assert recorded == [
        {
            "meal_id": MEAL_ID,
            "dish_name": None,
            "dish_portion": None,
            "dish_foods": [],
            "visible": [],
            "hidden": [],
        }
    ]
    assert shown.status_code == 415
    archive = ZipFile(io.BytesIO(export.content))
    assert archive.read(f"photos/{MEAL_ID}.jpg") == stored
    assert archive.read(f"photos/{other}") == b"\xff\xd8" + SCANS + b"\xff\xd9"
