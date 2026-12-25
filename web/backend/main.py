import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, FastAPI, Request
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from auth import AccessToken, CurrentUser, User, current_user

HERE = Path(__file__).parent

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


Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Items = Annotated[list[Words], Field(max_length=50)]


class MealDetails(BaseModel):
    name: Words | None
    foods: Items
    ingredients: Items
    eaten_at: AwareDatetime
    utc_offset_minutes: UtcOffsetMinutes


class Meal(MealDetails):
    id: UUID


MEAL_COLUMNS = ",".join(Meal.model_fields)


class Photos:
    """The caller's folder in storage, asked as the caller, so its policies decide."""

    def __init__(self, request: Request, user: CurrentUser, token: AccessToken) -> None:
        self.supabase: httpx.AsyncClient = request.app.state.supabase
        self.folder = f"/storage/v1/object/photos/{user.id}"
        self.headers = {"Authorization": f"Bearer {token}"}

    async def add(self, meal_id: UUID, jpeg: bytes) -> None:
        """Adding it again keeps the first, so that a save can be repeated."""
        response = await self._ask("POST", meal_id, content=jpeg)
        if not response.is_success and storage_status(response) != 409:
            raise HTTPException(503)

    async def read(self, meal_id: UUID) -> bytes:
        response = await self._ask("GET", meal_id)
        if not response.is_success:
            raise HTTPException(404 if storage_status(response) == 404 else 503)
        return response.content

    async def _ask(self, method: str, meal_id: UUID, **options: Any) -> httpx.Response:
        try:
            return await self.supabase.request(
                method,
                f"{self.folder}/{meal_id}.jpg",
                headers={**self.headers, "Content-Type": "image/jpeg"},
                **options,
            )
        except httpx.RequestError as error:
            raise HTTPException(503) from error


def storage_status(refusal: httpx.Response) -> int:
    """Storage answers most refusals with 400 and gives the real status in the body."""
    try:
        return int(refusal.json()["statusCode"])
    except (ValueError, KeyError):
        return refusal.status_code


MealPhotos = Annotated[Photos, Depends()]


@signed_in.get("/meals")
async def list_meals(day: date, db: Db) -> list[Meal]:
    """The meals of one day of the phone's calendar, newest first."""
    response = await db.ask(
        "GET",
        "meals",
        params={"select": MEAL_COLUMNS, "day": f"eq.{day}", "order": "eaten_at.desc,id.desc"},
    )
    return response.json()


@signed_in.get("/meals/{meal_id}")
async def read_meal(meal_id: UUID, db: Db) -> Meal:
    response = await db.ask("GET", "meals", params={"select": MEAL_COLUMNS, "id": f"eq.{meal_id}"})
    meals = response.json()
    if not meals:
        raise HTTPException(404)
    return meals[0]


@signed_in.put("/meals/{meal_id}", status_code=204)
async def save_meal(meal_id: UUID, meal: MealDetails, db: Db) -> None:
    """Adds the meal, or replaces all of it."""
    await db.ask(
        "POST",
        "meals",
        headers={"Prefer": "resolution=merge-duplicates"},
        json={"id": str(meal_id), **meal.model_dump(mode="json")},
    )


@signed_in.put("/meals/{meal_id}/photo", status_code=204)
async def add_photo(meal_id: UUID, request: Request, photos: MealPhotos) -> None:
    await photos.add(meal_id, await request.body())


@signed_in.get("/meals/{meal_id}/photo")
async def read_photo(meal_id: UUID, photos: MealPhotos) -> Response:
    return Response(
        await photos.read(meal_id),
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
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
    version_file = HERE / "VERSION"
    version = version_file.read_text().strip() if version_file.exists() else "dev"

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with httpx.AsyncClient(
            base_url=supabase_url, headers={"apikey": publishable_key}, transport=transport
        ) as client:
            app.state.supabase = client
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
