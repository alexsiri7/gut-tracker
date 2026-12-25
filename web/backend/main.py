import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, FastAPI, Request
from pydantic import AwareDatetime, BaseModel, Field
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from auth import AccessToken, CurrentUser, User, current_user
from google_health import AccessRefused, Google, GoogleHealth, Tokens

logger = logging.getLogger(__name__)

HERE = Path(__file__).parent

# Every route that returns a user's data belongs on this router.
signed_in = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


@signed_in.get("/me")
async def me(user: CurrentUser) -> User:
    return user


class NewDrink(BaseModel):
    kind: Literal["coffee", "water"]
    had_at: AwareDatetime
    utc_offset_minutes: Annotated[int, Field(ge=-840, le=840)]


class Database:
    """The tables, asked as the caller, so their policies decide what they reach."""

    def __init__(self, request: Request, token: AccessToken) -> None:
        self.supabase: httpx.AsyncClient = request.app.state.supabase
        self.headers = {"Authorization": f"Bearer {token}"}

    async def ask(
        self, method: str, table: str, headers: dict[str, str] | None = None, **options: Any
    ) -> httpx.Response:
        try:
            response = await self.supabase.request(
                method, f"/rest/v1/{table}", headers={**(headers or {}), **self.headers}, **options
            )
        except httpx.RequestError as error:
            raise HTTPException(503) from error
        if response.status_code == 401:
            raise HTTPException(401)
        if not response.is_success:
            raise HTTPException(503)
        return response


Db = Annotated[Database, Depends()]


@signed_in.get("/drinks")
async def list_drinks(day: date, db: Db) -> list[dict[str, str]]:
    """The drinks of one day of the phone's calendar, newest first."""
    response = await db.ask(
        "GET",
        "drinks",
        params={
            "select": "id,kind,had_at",
            "day": f"eq.{day}",
            "order": "had_at.desc,id.desc",
        },
    )
    return response.json()


@signed_in.post("/drinks", status_code=201, response_class=Response)
async def add_drink(drink: NewDrink, db: Db) -> None:
    await db.ask("POST", "drinks", json=drink.model_dump(mode="json"))


@signed_in.delete("/drinks/{drink_id}", status_code=204)
async def remove_drink(drink_id: UUID, db: Db) -> None:
    await db.ask("DELETE", "drinks", params={"id": f"eq.{drink_id}"})


class GoogleHealthState(BaseModel):
    # None when the operator has not set up Google Health.
    client_id: str | None
    connected: bool
    refused: bool
    imported_at: AwareDatetime | None


class Consent(BaseModel):
    code: str
    redirect_uri: str


@signed_in.get("/google-health")
async def google_health_state(db: Db, google: Google) -> GoogleHealthState:
    response = await db.ask("GET", "google_health", params={"select": "refused,imported_at"})
    rows = response.json()
    connection = rows[0] if rows else {"refused": False, "imported_at": None}
    client_id = google.client_id if google.is_set_up else None
    return GoogleHealthState(client_id=client_id, connected=bool(rows), **connection)


@signed_in.post("/google-health", status_code=204)
async def connect_google_health(
    consent: Consent, user: CurrentUser, db: Db, google: Google
) -> None:
    if not google.is_set_up:
        raise HTTPException(503)
    tokens = await google.exchange_code(consent.code, consent.redirect_uri)
    await db.ask(
        "POST",
        "google_health",
        headers={"Prefer": "resolution=merge-duplicates"},
        json={"refresh_token": tokens.refresh, "refused": False},
    )
    try:
        await import_sleep(user, tokens, db, google)
    except (httpx.HTTPError, HTTPException) as error:
        # The user is connected all the same, and the hourly refresh tries again.
        logger.warning("The first sleep import failed: %r", error)


async def import_sleep(user: User, tokens: Tokens, db: Database, google: GoogleHealth) -> None:
    start = (await db.ask("POST", "rpc/sleep_import_start", json={})).json()
    if start is None:
        return
    try:
        points = await google.sleep_since(tokens.access, date.fromisoformat(start))
    except AccessRefused:
        await db.ask(
            "PATCH",
            "google_health",
            params={"user_id": f"eq.{user.id}"},
            json={"refused": True},
        )
    else:
        await db.ask("POST", "rpc/record_sleep", json={"data_points": points})


@signed_in.delete("/google-health", status_code=204)
async def disconnect_google_health(user: CurrentUser, db: Db, google: Google) -> None:
    response = await db.ask(
        "DELETE",
        "google_health",
        headers={"Prefer": "return=representation"},
        params={"user_id": f"eq.{user.id}", "select": "refresh_token"},
    )
    for connection in response.json():
        await google.revoke(connection["refresh_token"])


@signed_in.get("/sleep")
async def list_nights(day: date, db: Db) -> list[dict[str, Any]]:
    """The night that ended on a day of the phone's calendar. None is unknown."""
    response = await db.ask(
        "GET",
        "nights",
        params={"select": "started_at,ended_at,minutes_asleep", "day": f"eq.{day}"},
    )
    return response.json()


class WebApp(StaticFiles):
    """The built frontend. Unknown pages get the app, which routes them itself."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        top = Path(path).parts[:1]
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or top in [("api",), (".well-known",), ("assets",)]:
                raise
            response = await super().get_response("index.html", scope)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if top == ("assets",) else "no-cache"
        )
        return response


def create_app(
    static: Path = HERE / "static", transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    supabase_url = os.environ["SUPABASE_URL"]
    publishable_key = os.environ["SUPABASE_PUBLISHABLE_KEY"]
    version_file = HERE / "VERSION"
    version = version_file.read_text().strip() if version_file.exists() else "dev"

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with (
            httpx.AsyncClient(
                base_url=supabase_url, headers={"apikey": publishable_key}, transport=transport
            ) as supabase,
            httpx.AsyncClient(timeout=30, transport=transport) as google,
        ):
            app.state.supabase = supabase
            app.state.google_health = GoogleHealth(
                google,
                os.environ.get("GOOGLE_HEALTH_CLIENT_ID"),
                os.environ.get("GOOGLE_HEALTH_CLIENT_SECRET"),
            )
            yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": version}

    @app.get("/api/config")
    async def config() -> dict[str, str]:
        return {"supabaseUrl": supabase_url, "supabasePublishableKey": publishable_key}

    app.include_router(signed_in)
    # In development Vite serves the frontend and there is no build here.
    if static.is_dir():
        app.mount("/", WebApp(directory=static))
    return app
