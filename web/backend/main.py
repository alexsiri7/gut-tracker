import asyncio
import logging
import os
import re
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, FastAPI, Query, Request
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from starlette.exceptions import HTTPException
from starlette.responses import PlainTextResponse, Response, StreamingResponse
from starlette.routing import Route
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

import assistants
import chat_export
import full_export
import suspects
from assistants import AccessRequest
from auth import AccessToken, CurrentUser, User, current_user
from database import Database, Db
from google_health import AccessRefused, Google, GoogleHealth, Tokens
from jpeg import NotJpeg, only_image
from limits import Checks
from log_model import as_log
from recognition import (
    TIMEOUT_SECONDS,
    Dish,
    PhotoRecognition,
    Portion,
    Recognition,
    Unavailable,
    Unusable,
)
from response_headers import ResponseHeaders
from suspects import Suspect

logger = logging.getLogger(__name__)

HERE = Path(__file__).parent
BUCKET = "gut-tracker-photos"
PHOTOS_AT_ONCE = 1000
# Bodies are held in memory, and some are read before sign-in is checked, so every route has a
# limit.
MOST_BYTES = 256 * 1024
MOST_PHOTO_BYTES = 10 * 1024 * 1024  # As in the bucket.

# Every route that returns a user's data belongs on this router. The one exception is /mcp, where
# assistants.McpEndpoint checks the assistant's token and that its owner is an allowed user.
signed_in = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


@signed_in.get("/me")
async def me(user: CurrentUser) -> User:
    return user


UtcOffsetMinutes = Annotated[int, Field(ge=-840, le=840)]


class NewDrink(BaseModel):
    kind: Literal["coffee", "water"]
    had_at: AwareDatetime
    utc_offset_minutes: UtcOffsetMinutes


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


Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Items = Annotated[list[Words], Field(max_length=50)]


class MealDetails(BaseModel):
    name: Words | None
    foods: Items
    ingredients: Items
    eaten_at: AwareDatetime
    utc_offset_minutes: UtcOffsetMinutes
    # A page loaded before a release that added these saves without them.
    portion: Portion | None = None
    unchecked_foods: Items = []
    unchecked_ingredients: Items = []
    unconfirmed_ingredients: Items = []
    unchecked_name_or_portion: bool = False
    awaiting_recognition: bool = False
    removed_items: Items = []


class Meal(MealDetails):
    id: UUID
    coffees: int
    glasses_of_water: int


MEAL_COLUMNS = ",".join(Meal.model_fields)


async def jpeg_body(request: Request) -> bytes:
    try:
        return await asyncio.to_thread(only_image, await request.body())
    except NotJpeg:
        raise HTTPException(415) from None


JpegBody = Annotated[bytes, Depends(jpeg_body)]


PHOTO_NAME = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg")


def photo_name(meal_id: UUID) -> str:
    return f"{meal_id}.jpg"


class Photos:
    """The caller's folder in storage, asked as the caller, so its policies decide."""

    def __init__(self, request: Request, user: CurrentUser, token: AccessToken) -> None:
        self.supabase: httpx.AsyncClient = request.app.state.supabase
        self.folder = user.id
        self.headers = {"Authorization": f"Bearer {token}"}

    async def add(self, meal_id: UUID, jpeg: bytes) -> None:
        """Adding it again keeps the first, so that a save can be repeated."""
        response = await self._ask(
            "POST",
            f"{BUCKET}/{self.folder}/{photo_name(meal_id)}",
            headers={"Content-Type": "image/jpeg"},
            content=jpeg,
        )
        if not response.is_success and storage_status(response) != 409:
            raise HTTPException(503)

    async def _get(self, name: str) -> bytes:
        response = await self._ask("GET", f"{BUCKET}/{self.folder}/{name}")
        if not response.is_success:
            raise HTTPException(404 if storage_status(response) == 404 else 503)
        return response.content

    async def read(self, name: str) -> bytes:
        try:
            return await asyncio.to_thread(only_image, await self._get(name))
        except NotJpeg:
            raise HTTPException(415) from None

    async def read_for_export(self, name: str) -> bytes:
        content = await self._get(name)
        try:
            return await asyncio.to_thread(only_image, content)
        except NotJpeg:
            return content

    async def names(self) -> list[str]:
        """Every app-written photo name in the folder, also of one whose meal was never saved."""
        names: list[str] = []
        offset = 0
        while page := await self._page(offset):
            offset += len(page)
            names.extend(
                entry["name"]
                for entry in page
                if entry.get("id") and PHOTO_NAME.fullmatch(entry["name"])
            )
        return names

    async def delete_all(self) -> None:
        while page := await self._page(0):
            response = await self._ask(
                "DELETE",
                BUCKET,
                json={"prefixes": [f"{self.folder}/{entry['name']}" for entry in page]},
                timeout=60,
            )
            # Storage lists what it deleted. If that is nothing, asking again would never end.
            if not response.is_success or not response.json():
                raise HTTPException(503)

    async def _page(self, offset: int) -> list[dict[str, Any]]:
        response = await self._ask(
            "POST",
            f"list/{BUCKET}",
            json={
                "prefix": self.folder,
                "limit": PHOTOS_AT_ONCE,
                "offset": offset,
                "sortBy": {"column": "name", "order": "asc"},
            },
        )
        if not response.is_success:
            raise HTTPException(503)
        return response.json()

    async def _ask(
        self, method: str, path: str, headers: dict[str, str] | None = None, **options: Any
    ) -> httpx.Response:
        try:
            return await self.supabase.request(
                method,
                f"/storage/v1/object/{path}",
                headers={**(headers or {}), **self.headers},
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


class LateRecognition:
    """Fills in meals that were saved before their photo was recognised.

    It goes on after the request that started it. A meal it cannot fill in now keeps waiting, and
    the phone asks again when it opens Today.
    """

    def __init__(
        self,
        request: Request,
        user: CurrentUser,
        db: Db,
        photos: MealPhotos,
        recognition: PhotoRecognition,
    ) -> None:
        self.running: dict[UUID, asyncio.Task[bool]] = request.app.state.recognising
        self.user = user
        self.db = db
        self.photos = photos
        self.recognition = recognition

    def start(self, meal_id: UUID) -> asyncio.Task[bool]:
        """Joins the task of a meal that is already being recognised."""
        if meal_id not in self.running:
            task = asyncio.create_task(self._fill_in(meal_id))
            self.running[meal_id] = task
            task.add_done_callback(lambda _: self.running.pop(meal_id))
        return self.running[meal_id]

    async def _fill_in(self, meal_id: UUID) -> bool:
        """Whether the meal no longer waits."""
        try:
            dish = await self._dish(meal_id)
            await self.db.ask(
                "POST",
                "rpc/record_recognition",
                json={
                    "meal_id": str(meal_id),
                    "dish_name": dish.name,
                    "dish_portion": dish.portion,
                    "dish_foods": dish.foods,
                    "visible": dish.visible_ingredients,
                    "hidden": dish.hidden_ingredients,
                },
            )
        except (Unavailable, HTTPException) as error:
            logger.warning("A saved meal still awaits recognition: %r", error)
            return False
        return True

    async def _dish(self, meal_id: UUID) -> Dish:
        """An empty one if this photo can never be recognised, so that it is not tried forever."""
        try:
            # Before the photo is read, so that waiting meals hold none in memory.
            async with self.recognition.turn(self.user.id):
                return await self.recognition.recognise(await self.photos.read(photo_name(meal_id)))
        except Unusable:
            return Dish()
        except HTTPException as error:
            if error.status_code in (404, 415):
                return Dish()
            raise


Late = Annotated[LateRecognition, Depends()]
# How many waiting meals one request takes on, and how long it waits for them.
MOST_LATE_MEALS = 5
LATE_SECONDS = 50


@signed_in.post("/recognitions", max_body_size=MOST_PHOTO_BYTES)
async def recognise_photo(jpeg: JpegBody, user: CurrentUser, recognition: PhotoRecognition) -> Dish:
    """What a photo shows, for a meal that is not saved yet. Nothing is stored."""
    try:
        async with recognition.turn(user.id):
            return await recognition.recognise(jpeg)
    except Unavailable as error:
        logger.warning("A photo could not be recognised: %r", error)
        raise HTTPException(503) from error
    except Unusable as error:
        raise HTTPException(502) from error


@signed_in.post("/meals/recognition")
async def finish_recognition(db: Db, recognition: PhotoRecognition, late: Late) -> list[UUID]:
    """Fills in the caller's meals that still wait, of any day, and returns those it settled."""
    if not recognition.is_set_up:
        return []
    response = await db.ask(
        "GET",
        "meals",
        params={
            "select": "id",
            "awaiting_recognition": "is.true",
            "order": "eaten_at.desc,id.desc",
            "limit": MOST_LATE_MEALS,
        },
    )
    tasks = {meal_id: late.start(meal_id) for meal_id in (UUID(m["id"]) for m in response.json())}
    if not tasks:
        return []
    # Unlike wait_for, this leaves what is not done in time running.
    await asyncio.wait(tasks.values(), timeout=LATE_SECONDS)
    return [meal_id for meal_id, task in tasks.items() if task.done() and task.result()]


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
async def save_meal(
    meal_id: UUID, meal: MealDetails, db: Db, recognition: PhotoRecognition, late: Late
) -> None:
    """Adds the meal, or replaces all of it."""
    awaiting = meal.awaiting_recognition and recognition.is_set_up
    await db.ask(
        "POST",
        "meals",
        headers={"Prefer": "resolution=merge-duplicates"},
        json={
            "id": str(meal_id),
            **meal.model_dump(mode="json"),
            "awaiting_recognition": awaiting,
        },
    )
    if awaiting:
        late.start(meal_id)


@signed_in.put("/meals/{meal_id}/photo", status_code=204, max_body_size=MOST_PHOTO_BYTES)
async def add_photo(meal_id: UUID, jpeg: JpegBody, photos: MealPhotos) -> None:
    await photos.add(meal_id, jpeg)


@signed_in.get("/meals/{meal_id}/photo")
async def read_photo(meal_id: UUID, photos: MealPhotos) -> Response:
    return Response(
        await photos.read(photo_name(meal_id)),
        media_type="image/jpeg",
    )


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
async def connect_google_health(consent: Consent, db: Db, google: Google) -> None:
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
        await import_sleep(tokens, db, google)
    except (httpx.HTTPError, HTTPException) as error:
        # The user is connected all the same, and the hourly refresh tries again.
        logger.warning("The first sleep import failed: %r", error)


async def import_sleep(tokens: Tokens, db: Database, google: GoogleHealth) -> None:
    start = (await db.ask("POST", "rpc/sleep_import_start", json={})).json()
    if start is None:
        return
    try:
        points = await google.sleep_since(tokens.access, date.fromisoformat(start))
    except AccessRefused:
        points = None
    await db.ask("POST", "rpc/record_sleep", json={"token": tokens.refresh, "data_points": points})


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


class Night(BaseModel):
    started_at: AwareDatetime
    ended_at: AwareDatetime
    minutes_asleep: int


@signed_in.get("/sleep")
async def list_nights(day: date, db: Db) -> list[Night]:
    """The night that ended on a day of the phone's calendar. None is unknown."""
    response = await db.ask(
        "GET",
        "nights",
        params={"select": "started_at,ended_at,minutes_asleep", "day": f"eq.{day}"},
    )
    return response.json()


@signed_in.get("/suspects")
async def list_suspects(db: Db) -> list[Suspect]:
    return await all_suspects(db)


class AskingAssistant(BaseModel):
    name: str
    returns_to: str


@signed_in.get("/assistants/request")
async def describe_access_request(asked: Annotated[AccessRequest, Query()]) -> AskingAssistant:
    """Who asks for access, for the user to decide."""
    return AskingAssistant(name=asked.client.client_name, returns_to=asked.returns_to)


@signed_in.post("/assistants")
async def approve_assistant(asked: AccessRequest, db: Db) -> dict[str, str]:
    """Where to send the user, so that the assistant gets its code."""
    code = secrets.token_urlsafe(32)
    await db.ask("POST", "assistants", json=asked.approval(code))
    return {"redirect_to": asked.answer(code)}


class ConnectedAssistant(BaseModel):
    id: UUID
    name: str
    approved_at: AwareDatetime
    last_used_at: AwareDatetime | None
    access_ends_at: AwareDatetime


@signed_in.get("/assistants")
async def list_assistants(db: Db) -> list[ConnectedAssistant]:
    """Approved assistants, including ones whose access has ended, newest first."""
    response = await db.ask(
        "GET",
        "assistants",
        params={
            "select": ",".join(ConnectedAssistant.model_fields),
            "connected": "is.true",
            "order": "approved_at.desc,id",
        },
    )
    return response.json()


@signed_in.delete("/assistants/{assistant_id}", status_code=204)
async def revoke_assistant(assistant_id: UUID, db: Db) -> None:
    await db.ask("DELETE", "assistants", params={"id": f"eq.{assistant_id}"})


async def log_of_days(db: Database, first_day: str, last_day: str) -> dict[str, Any]:
    span = {"first_day": first_day, "last_day": last_day}
    return (await db.ask("POST", "rpc/log_of_days", json=span)).json()


async def all_suspects(db: Database) -> list[Suspect]:
    response = await db.ask("GET", "suspects", params=suspects.QUERY)
    return suspects.most_suspect_first(response.json())


@signed_in.get("/export/chat")
async def export_for_chat(first_day: date, last_day: date, db: Db) -> Response:
    """The entries of these days and all suspects, as an assistant gets them, to read as text."""
    if last_day < first_day:
        raise HTTPException(422)
    rows = await log_of_days(db, first_day.isoformat(), last_day.isoformat())
    text = chat_export.as_text(
        first_day, last_day, as_log(rows, first_day, last_day), await all_suspects(db)
    )
    return PlainTextResponse(text)


@signed_in.get("/export/everything")
async def export_everything(db: Db, photos: MealPhotos) -> Response:
    """All the user's data as a zip file. Not the Google token or the assistants' hashes: whoever
    gets hold of the file must not get access with it."""
    google = await db.ask("GET", "google_health", params={"select": "refused,imported_at"})
    approved = await db.ask(
        "GET",
        "assistants",
        params={
            "select": "name,approved_at,connected,last_used_at,access_ends_at",
            "order": "approved_at,id",
        },
    )
    data = {
        **await log_of_days(db, "-infinity", "infinity"),
        "google_health": next(iter(google.json()), None),
        "assistants": approved.json(),
    }
    return StreamingResponse(
        full_export.as_zip(data, await photos.names(), photos.read_for_export),
        media_type="application/zip",
    )


@signed_in.delete("/everything", status_code=204)
async def delete_everything(db: Db, photos: MealPhotos, google: Google) -> None:
    """Deletes all the user's data but not the account, which other apps share. Can be repeated."""
    # Before the log, so that the app does not look empty while photos are left.
    await photos.delete_all()
    google_tokens = (await db.ask("POST", "rpc/delete_everything", json={})).json()
    for token in google_tokens:
        await google.revoke(token)
    # One may have been added meanwhile.
    await photos.delete_all()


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
    address_file = HERE / "APP_URL"
    address = address_file.read_text().strip().rstrip("/") if address_file.exists() else None

    mcp = assistants.McpEndpoint()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with (
            httpx.AsyncClient(
                base_url=supabase_url, headers={"apikey": publishable_key}, transport=transport
            ) as supabase,
            httpx.AsyncClient(timeout=30, transport=transport) as google,
            httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=transport) as requesty,
        ):
            app.state.supabase = supabase
            app.state.allowed_emails = allowed_emails
            app.state.checks = Checks()
            app.state.address = address
            app.state.google_health = GoogleHealth(
                google,
                os.environ.get("GOOGLE_HEALTH_CLIENT_ID"),
                os.environ.get("GOOGLE_HEALTH_CLIENT_SECRET"),
            )
            app.state.recognition = Recognition(requesty, os.environ.get("REQUESTY_API_KEY"))
            recognising: dict[UUID, asyncio.Task[bool]] = {}
            app.state.recognising = recognising
            async with mcp.sessions.run():
                yield
            unfinished = list(recognising.values())
            for task in unfinished:
                task.cancel()
            await asyncio.gather(*unfinished, return_exceptions=True)

    app = FastAPI(
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
        max_body_size=MOST_BYTES,
    )
    app.add_middleware(ResponseHeaders, supabase_url=supabase_url)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": version}

    @app.get("/api/config")
    async def config() -> dict[str, str]:
        return {"supabaseUrl": supabase_url, "supabasePublishableKey": publishable_key}

    app.include_router(signed_in)
    app.include_router(assistants.oauth)
    app.router.routes.append(Route(assistants.MCP_PATH, mcp))
    # In development Vite serves the frontend and there is no build here.
    if static.is_dir():
        app.mount("/", WebApp(directory=static))
    return app
