import asyncio
from datetime import date
from typing import Any

import httpx
import pytest

import sleep_import
from database import DatabaseUnavailable, SessionRefused
from google_health import AccessRefused, GoogleHealth, GoogleUnavailable, Tokens


class FakeResponse:
    def __init__(self, body: Any) -> None:
        self._body = body

    def json(self) -> Any:
        return self._body


class FakeDatabase:
    def __init__(
        self,
        start: str | None = "2026-01-01",
        *,
        connect_error: Exception | None = None,
        start_error: Exception | None = None,
        record_error: Exception | None = None,
    ) -> None:
        self.start = start
        self.connect_error = connect_error
        self.start_error = start_error
        self.record_error = record_error
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    async def ask(
        self, method: str, table: str, headers: dict[str, str] | None = None, **options: Any
    ) -> FakeResponse:
        if table == "google_health" and self.connect_error:
            raise self.connect_error
        if table == "rpc/sleep_import_start" and self.start_error:
            raise self.start_error
        if table == "rpc/record_sleep" and self.record_error:
            raise self.record_error
        self.calls.append((method, table, {"headers": headers, **options}))
        if table == "rpc/sleep_import_start":
            return FakeResponse(self.start)
        return FakeResponse(None)


class FakeGoogleHealth:
    def __init__(self, result: list[dict[str, Any]] | Exception) -> None:
        self.result = result
        self.asked: list[tuple[str, date]] = []

    async def sleep_since(self, access_token: str, start: date) -> list[dict[str, Any]]:
        self.asked.append((access_token, start))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


TOKENS = Tokens(access="access-token", refresh="refresh-token")


def test_connect_stores_connection_and_records_imported_sleep():
    db: Any = FakeDatabase()
    google: Any = FakeGoogleHealth([{"minutes": 420}])

    asyncio.run(sleep_import.connect(TOKENS, db, google))

    assert google.asked == [("access-token", date(2026, 1, 1))]
    assert db.calls == [
        (
            "POST",
            "google_health",
            {
                "headers": {"Prefer": "resolution=merge-duplicates"},
                "json": {"refresh_token": "refresh-token", "refused": False},
            },
        ),
        ("POST", "rpc/sleep_import_start", {"headers": None, "json": {}}),
        (
            "POST",
            "rpc/record_sleep",
            {
                "headers": None,
                "json": {"token": "refresh-token", "data_points": [{"minutes": 420}]},
            },
        ),
    ]


def test_connect_skips_import_when_nothing_is_logged_yet():
    db: Any = FakeDatabase(start=None)
    google: Any = FakeGoogleHealth([{"minutes": 420}])

    asyncio.run(sleep_import.connect(TOKENS, db, google))

    assert google.asked == []
    assert [table for _, table, _ in db.calls] == ["google_health", "rpc/sleep_import_start"]


def test_refusal_records_null_data_points():
    db: Any = FakeDatabase()
    google: Any = FakeGoogleHealth(AccessRefused())

    asyncio.run(sleep_import.connect(TOKENS, db, google))

    assert [table for _, table, _ in db.calls] == [
        "google_health",
        "rpc/sleep_import_start",
        "rpc/record_sleep",
    ]
    assert db.calls[-1][2]["json"] == {"token": "refresh-token", "data_points": None}


@pytest.mark.parametrize(
    "outage",
    [GoogleUnavailable("down"), DatabaseUnavailable(), SessionRefused()],
)
def test_outage_during_import_records_nothing_and_leaves_user_connected(outage, caplog):
    db: Any = FakeDatabase()
    google: Any = FakeGoogleHealth(outage)

    asyncio.run(sleep_import.connect(TOKENS, db, google))

    assert [table for _, table, _ in db.calls] == ["google_health", "rpc/sleep_import_start"]
    assert "refresh-token" not in caplog.text
    assert "access-token" not in caplog.text


@pytest.mark.parametrize("error", [DatabaseUnavailable(), SessionRefused()])
def test_database_outage_when_storing_connection_is_not_swallowed(error):
    db: Any = FakeDatabase(connect_error=error)
    google: Any = FakeGoogleHealth([])

    with pytest.raises(type(error)):
        asyncio.run(sleep_import.connect(TOKENS, db, google))

    assert db.calls == []


def test_database_outage_on_start_or_record_leaves_user_connected():
    for kwargs in (
        {"start_error": DatabaseUnavailable()},
        {"record_error": DatabaseUnavailable()},
        {"record_error": SessionRefused()},
    ):
        db: Any = FakeDatabase(**kwargs)
        google: Any = FakeGoogleHealth([{"minutes": 420}])
        asyncio.run(sleep_import.connect(TOKENS, db, google))
        assert db.calls[0][1] == "google_health"


def test_sleep_since_wraps_httpx_errors_as_google_unavailable():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    async def run(handler) -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            google = GoogleHealth(client, "id", "secret")
            await google.sleep_since("access-token", date(2026, 1, 1))

    with pytest.raises(GoogleUnavailable):
        asyncio.run(run(down))
    with pytest.raises(GoogleUnavailable):
        asyncio.run(run(lambda _: httpx.Response(503)))
