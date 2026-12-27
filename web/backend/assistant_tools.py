"""What an approved assistant can ask for over MCP. No tool may change anything."""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Any, Literal

from fastapi import HTTPException
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

import suspects
from database import call_without_user

MOST_DAYS = 366

server = MCPServer(
    "gut-tracker",
    instructions="The user's own log of food, drinks, gut symptoms, weekly measures and sleep, kept"
    " to find what may set off their IBS. It can be read but not changed.",
    # Leaves logging as the app has it.
    log_level=None,
)
READS_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def session_manager() -> StreamableHTTPSessionManager:
    """A new one for each app, since it can run only once."""
    server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        # Otherwise only requests to localhost are answered. The check is for servers that trust
        # whoever can connect. Here each request needs a token, which no web page can add by itself.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return server.session_manager


class Food(BaseModel):
    name: str
    status: Literal["checked", "unchecked"]


class Ingredient(BaseModel):
    name: str
    status: Literal["present", "unchecked", "unconfirmed"]


class Meal(BaseModel):
    kind: Literal["meal"] = "meal"
    at: datetime
    name: str | None
    foods: list[Food]
    ingredients: list[Ingredient]


class Drink(BaseModel):
    kind: Literal["coffee", "water"]
    at: datetime


class GutCheck(BaseModel):
    kind: Literal["gut check"] = "gut check"
    at: datetime
    pain: int | None
    bloating: int | None
    urgency: int | None
    stool_type: int | None


class WeeklyMeasures(BaseModel):
    kind: Literal["weekly measures"] = "weekly measures"
    at: datetime
    weight_kg: float | None
    waist_cm: float | None


Entry = Meal | Drink | GutCheck | WeeklyMeasures


class Sleep(BaseModel):
    started_at: datetime
    ended_at: datetime
    minutes_asleep: int


class Day(BaseModel):
    date: date
    symptoms: Literal["rated", "unrated"]
    sleep: Sleep | Literal["unknown"]


class Log(BaseModel):
    entries: list[Entry]
    days: list[Day]


class Count(BaseModel):
    bad_days: int
    days: int


class Suspect(BaseModel):
    name: str
    with_it: Annotated[Count, Field(alias="with")]
    without_it: Annotated[Count, Field(alias="without")]
    too_few_days: bool


class Suspects(BaseModel):
    suspects: list[Suspect]


async def ask(context: Context, function: str, **options: Any) -> Any:
    """Calls a read function with the token the request came with."""
    request = context.request_context.request
    arguments = {"token": request.state.assistant_token, **options.pop("arguments", {})}
    try:
        return await call_without_user(request.app.state.supabase, function, arguments, **options)
    except HTTPException as error:
        raise ToolError("The log cannot be read right now. Try again later.") from error


@server.tool(annotations=READS_ONLY)
async def read_log(first_day: date, last_day: date, context: Context) -> Log:
    """Read everything the user logged from first_day to last_day, and how they slept.

    At most 366 days at a time. Times are in the user's local time where they were then.

    entries, oldest first:
    - meal: a food is "checked" by the user, or "unchecked": recognised in the photo, and perhaps
      wrong. An ingredient is "present", "unchecked", or "unconfirmed": often in such a dish, but
      nobody knows whether it was in this one, so do not treat it as eaten.
    - coffee, water: one cup or glass.
    - gut check: pain, bloating and urgency from 0 (none) to 3 (worst). stool_type is the Bristol
      type, 1 to 7. null means not rated or no bowel movement. It does not mean 0.
    - weekly measures: null means not measured.

    days, one for each day asked for:
    - symptoms: "unrated" means the user rated no symptom. It does not mean a good day.
    - sleep: the night that ended on that day. "unknown" means no data, not a short night.
    """
    count = (last_day - first_day).days + 1
    if not 1 <= count <= MOST_DAYS:
        raise ToolError(f"Ask for 1 to {MOST_DAYS} days at a time, with first_day first.")
    span = {"first_day": first_day.isoformat(), "last_day": last_day.isoformat()}
    return as_log(await ask(context, "read_log", arguments=span), first_day, last_day)


def as_log(rows: dict[str, list[dict[str, Any]]], first_day: date, last_day: date) -> Log:
    """What gut_tracker.log_of_days gives, as assistants and the export for chat tell it."""
    entries: list[Entry] = [
        *map(meal, rows["meals"]),
        *(Drink(kind=row["kind"], at=local(row, "had_at")) for row in rows["drinks"]),
        *(GutCheck(at=local(row, "checked_at"), **row) for row in rows["gut_checks"]),
        *(WeeklyMeasures(at=local(row, "measured_at"), **row) for row in rows["weekly_measures"]),
    ]
    rated = {row["day"] for row in rows["gut_checks"] if has_symptom(row)}
    nights = {row["day"]: night(row) for row in rows["nights"]}
    count = (last_day - first_day).days + 1
    days = [first_day + timedelta(days=number) for number in range(count)]
    return Log(
        entries=sorted(entries, key=lambda entry: entry.at),
        days=[
            Day(
                date=day,
                symptoms="rated" if day.isoformat() in rated else "unrated",
                sleep=nights.get(day.isoformat(), "unknown"),
            )
            for day in days
        ],
    )


def meal(row: dict[str, Any]) -> Meal:
    def items(column: str, status: str) -> list[dict[str, str]]:
        # The columns of what recognition adds to a meal come with #8.
        return [{"name": name, "status": status} for name in row.get(column, [])]

    return Meal(
        at=local(row, "eaten_at"),
        name=row["name"],
        foods=[*items("foods", "checked"), *items("unchecked_foods", "unchecked")],
        ingredients=[
            *items("ingredients", "present"),
            *items("unchecked_ingredients", "unchecked"),
            *items("unconfirmed_ingredients", "unconfirmed"),
        ],
    )


def night(row: dict[str, Any]) -> Sleep:
    return Sleep(
        started_at=local(row, "started_at", "start_utc_offset_minutes"),
        ended_at=local(row, "ended_at", "end_utc_offset_minutes"),
        minutes_asleep=row["minutes_asleep"],
    )


def has_symptom(check: dict[str, Any]) -> bool:
    """As gut_tracker.suspects decides it: a stool type alone does not rate the day."""
    return any(check[symptom] is not None for symptom in ("pain", "bloating", "urgency"))


def local(row: dict[str, Any], column: str, offset: str = "utc_offset_minutes") -> datetime:
    zone = timezone(timedelta(minutes=row[offset]))
    return datetime.fromisoformat(row[column]).astimezone(zone)


@server.tool(annotations=READS_ONLY)
async def read_suspects(context: Context) -> Suspects:
    """Read how often days were bad with and without each food, drink or short night.

    These are the counts and the order that the user sees in the app. "with" and "without" give the
    bad days among all days with and without the suspect. Only days with a rated symptom count. A day
    is bad if the user rated a symptom 2 or 3 on it or on the day after.

    too_few_days marks a suspect with too few days to compare: weak evidence, whatever its counts.
    The counts show what tends to come before bad days, not what causes them.
    """
    rows = await ask(context, "read_suspects", params=suspects.QUERY)
    return Suspects(
        suspects=[
            Suspect.model_validate(
                {
                    "name": suspect.name,
                    "with": {"bad_days": suspect.bad_days_with, "days": suspect.days_with},
                    "without": {"bad_days": suspect.bad_days_without, "days": suspect.days_without},
                    "too_few_days": suspect.too_few_days,
                }
            )
            for suspect in suspects.most_suspect_first(rows)
        ]
    )
