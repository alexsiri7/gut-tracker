"""The log as one text file, for a chat with an AI assistant that cannot use MCP."""

from collections import defaultdict
from datetime import date

from assistant_tools import (
    Day,
    Drink,
    Entry,
    Food,
    GutCheck,
    Ingredient,
    Log,
    Meal,
    Sleep,
    WeeklyMeasures,
)
from suspects import Suspect

HOW_TO_READ = """\
The user's own log of food, drinks, gut symptoms, weekly measures and sleep, kept to find what may
set off their IBS.

- Times are the user's local time where they were then.
- Coffee is one cup and water one glass of 250 ml.
- Pain, bloating and urgency go from 0 (none) to 3 (worst). "Not rated" does not mean 0, and a day
  whose symptoms are not rated is not known to be a good day.
- A stool type is the Bristol type, 1 to 7.
- "Not checked" was recognised in a photo, and may be wrong.
- "Unconfirmed" is often in such a dish, but nobody knows whether it was in this one. Do not treat it
  as eaten.
- Sleep is the night that ended on that day. "Unknown" means no data, not a short night."""

ABOUT_SUSPECTS = """\
Counted over the whole log, not only the days in this file. Each line gives how many days were bad, or
had a bad day after them, with and without that food, drink or short night. A day is bad when a symptom
was rated 2 or higher. Days without a rating are left out. Short sleep is under 6 hours. These counts
show what tends to come before bad days, not what causes them."""

NOTES = {
    "checked": "",
    "present": "",
    "unchecked": " (not checked)",
    "unconfirmed": " (unconfirmed)",
}


def as_text(first_day: date, last_day: date, log: Log, suspects: list[Suspect]) -> str:
    entries: dict[date, list[Entry]] = defaultdict(list)
    for entry in log.entries:
        entries[entry.at.date()].append(entry)
    counts = [suspect_line(suspect) for suspect in suspects] or ["There are no suspects yet."]
    parts = [
        f"gut-tracker log, {first_day} to {last_day}",
        HOW_TO_READ,
        "\n".join(["Suspects", ABOUT_SUSPECTS, *counts]),
        *(day_text(day, entries[day.date]) for day in log.days),
    ]
    return "\n\n".join(parts) + "\n"


def suspect_line(suspect: Suspect) -> str:
    line = (
        f"- {suspect.name}: bad on {suspect.bad_days_with} of {suspect.days_with} days with,"
        f" {suspect.bad_days_without} of {suspect.days_without} days without."
    )
    return f"{line} Too few days to compare." if suspect.too_few_days else line


def day_text(day: Day, entries: list[Entry]) -> str:
    return "\n".join(
        [
            f"{day.date}, {day.date:%A}",
            f"Symptoms: {'rated' if day.symptoms == 'rated' else 'not rated'}",
            f"Sleep: {day.sleep if day.sleep == 'unknown' else sleep_text(day.sleep)}",
            *(f"- {entry.at:%H:%M} {entry_text(entry)}" for entry in entries),
        ]
    )


def sleep_text(sleep: Sleep) -> str:
    asleep = f"{sleep.minutes_asleep // 60} h {sleep.minutes_asleep % 60} min"
    return f"{asleep}, {sleep.started_at:%H:%M} to {sleep.ended_at:%H:%M}"


def entry_text(entry: Entry) -> str:
    match entry:
        case Meal():
            return meal_text(entry)
        case Drink():
            return entry.kind.capitalize()
        case GutCheck():
            ratings = {"Pain": entry.pain, "Bloating": entry.bloating, "Urgency": entry.urgency}
            stool = entry.stool_type
            return "Gut check: " + ", ".join(
                [
                    *(f"{name} {or_not(value, 'rated')}" for name, value in ratings.items()),
                    "no bowel movement recorded" if stool is None else f"stool type {stool}",
                ]
            )
        case WeeklyMeasures():
            weight = or_not(entry.weight_kg, "measured", " kg")
            waist = or_not(entry.waist_cm, "measured", " cm")
            return f"Weekly measures: Weight {weight}, Waist {waist}"


def meal_text(meal: Meal) -> str:
    parts = [f"Meal: {meal.name}" if meal.name else "Meal"]
    if meal.foods:
        parts.append(f"Foods: {items_text(meal.foods)}")
    if meal.ingredients:
        parts.append(f"Ingredients: {items_text(meal.ingredients)}")
    return ". ".join(parts)


def items_text(items: list[Food] | list[Ingredient]) -> str:
    return ", ".join(item.name + NOTES[item.status] for item in items)


def or_not(value: float | None, done: str, unit: str = "") -> str:
    return f"not {done}" if value is None else f"{value:g}{unit}"
