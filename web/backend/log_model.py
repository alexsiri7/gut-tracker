"""The log of some days, as assistants and the export for chat tell it."""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel

MOST_DAYS = 366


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
