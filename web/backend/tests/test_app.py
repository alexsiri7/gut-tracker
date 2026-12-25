import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from main import create_app

BEARER = {"Authorization": "Bearer token"}
# The frontend takes its type of /api/config from this file.
EXAMPLE_CONFIG = Path(__file__).parents[2] / "frontend/src/config.example.json"


@pytest.fixture
def client_for(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.test")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "publishable")
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("the app")
    (static / "assets" / "app.js").write_text("script")
    (tmp_path / "main.py").write_text("source")

    @contextmanager
    def make(supabase: Callable[[httpx.Request], httpx.Response]) -> Iterator[TestClient]:
        with TestClient(create_app(static, httpx.MockTransport(supabase))) as client:
            yield client

    return make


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
        return httpx.Response(200, json={"id": "1", "email": "a@example.com", "role": "x"})

    with client_for(supabase) as client:
        assert client.get("/api/me", headers=BEARER).json() == {"id": "1", "email": "a@example.com"}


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
            return httpx.Response(200, json={"id": "1", "email": "a@example.com"})
        return httpx.Response(supabase_status)

    drink = {"kind": "coffee", "had_at": "2026-01-01T08:10:00Z", "utc_offset_minutes": 0}
    with client_for(supabase) as client:
        assert client.post("/api/drinks", json=drink, headers=BEARER).status_code == 503


def test_a_code_google_refuses_is_not_reported_as_connected(client_for, monkeypatch):
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_HEALTH_CLIENT_SECRET", "secret")
    stored = []

    def internet(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return httpx.Response(200, json={"id": "1", "email": "a@example.com"})
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(400, json={"error": "invalid_grant"})
        stored.append(request.url)
        return httpx.Response(201)

    consent = {"code": "used", "redirect_uri": "https://app.test/settings"}
    with client_for(internet) as client:
        response = client.post("/api/google-health", json=consent, headers=BEARER)
    assert response.status_code == 502
    assert stored == []


@pytest.mark.parametrize("page", ["/", "/suspects", "/photos/someone/meal.jpg"])
def test_pages_get_the_app(client_for, page):
    with client_for(supabase_down) as client:
        response = client.get(page)
        assert response.text == "the app"
        assert response.headers["cache-control"] == "no-cache"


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
