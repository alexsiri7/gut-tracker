import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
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

HERE = Path(__file__).parent
# The Supabase projects are shared with other apps. This one's tables are here.
SCHEMA = "gut_tracker"

# Every route that returns a user's data belongs on this router.
signed_in = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


@signed_in.get("/me")
async def me(user: CurrentUser) -> User:
    return user


UtcOffsetMinutes = Annotated[int, Field(ge=-840, le=840)]


class NewDrink(BaseModel):
    kind: Literal["coffee", "water"]
    had_at: AwareDatetime
    utc_offset_minutes: UtcOffsetMinutes


class Database:
    """The tables, asked as the caller, so their policies decide what they reach."""

    def __init__(self, request: Request, token: AccessToken) -> None:
        self.supabase: httpx.AsyncClient = request.app.state.supabase
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept-Profile": SCHEMA,
            "Content-Profile": SCHEMA,
        }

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


Rating = Annotated[int, Field(ge=0, le=3)]


class Answers(BaseModel):
    """What one gut check recorded. None is a symptom not rated, or no bowel movement."""

    pain: Rating | None
    bloating: Rating | None
    urgency: Rating | None
    stool_type: Annotated[int, Field(ge=1, le=7)] | None


class NewGutCheck(Answers):
    checked_at: AwareDatetime
    utc_offset_minutes: UtcOffsetMinutes


class GutCheck(Answers):
    id: UUID
    checked_at: AwareDatetime


@signed_in.get("/gut-checks")
async def list_gut_checks(day: date, db: Db) -> list[GutCheck]:
    """The gut checks of one day of the phone's calendar, newest first."""
    response = await db.ask(
        "GET",
        "gut_checks",
        params={
            "select": "id,pain,bloating,urgency,stool_type,checked_at",
            "day": f"eq.{day}",
            "order": "checked_at.desc,id.desc",
        },
    )
    return response.json()


@signed_in.post("/gut-checks", status_code=201, response_class=Response)
async def add_gut_check(check: NewGutCheck, db: Db) -> None:
    await db.ask("POST", "gut_checks", json=check.model_dump(mode="json"))


class NewCheckIn(BaseModel):
    """A weekly check-in. None is a measure that was skipped."""

    weight_kg: Annotated[Decimal, Field(ge=20, le=400, decimal_places=1)] | None
    waist_cm: Annotated[Decimal, Field(ge=30, le=300, decimal_places=1)] | None
    measured_at: AwareDatetime
    utc_offset_minutes: UtcOffsetMinutes


class CheckIn(BaseModel):
    week: date
    day: date
    weight_kg: float | None
    waist_cm: float | None
    measured_at: AwareDatetime


@signed_in.get("/weekly-measures")
async def list_check_ins(db: Db) -> list[CheckIn]:
    """Every weekly check-in, newest first."""
    response = await db.ask(
        "GET",
        "weekly_measures",
        params={"select": "week,day,weight_kg,waist_cm,measured_at", "order": "week.desc"},
    )
    return response.json()


@signed_in.put("/weekly-measures", status_code=204)
async def save_check_in(check_in: NewCheckIn, db: Db) -> None:
    """Replaces the check-in of the same week, if there is one."""
    await db.ask(
        "POST",
        "weekly_measures",
        headers={"Prefer": "resolution=merge-duplicates"},
        json=check_in.model_dump(mode="json"),
    )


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
    allowed_emails = os.environ["ALLOWED_EMAILS"].lower().split()
    if not allowed_emails:
        raise ValueError("ALLOWED_EMAILS is empty, so nobody could use the app")
    version_file = HERE / "VERSION"
    version = version_file.read_text().strip() if version_file.exists() else "dev"

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with httpx.AsyncClient(
            base_url=supabase_url, headers={"apikey": publishable_key}, transport=transport
        ) as client:
            app.state.supabase = client
            app.state.allowed_emails = allowed_emails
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
