from typing import Any

from pydantic import BaseModel


class Suspect(BaseModel):
    """Counts are of rated days. A bad day is one that was bad itself or had a bad day after it."""

    name: str
    bad_days_with: int
    days_with: int
    bad_days_without: int
    days_without: int
    too_few_days: bool


# How to ask for the rows of gut_tracker.suspects that most_suspect_first takes.
QUERY = {
    "select": ",".join(Suspect.model_fields),
    "order": "too_few_days,days_with.desc,name",
}


def most_suspect_first(rows: list[dict[str, Any]]) -> list[Suspect]:
    """Those with enough days first, by how much more often days with them were bad."""
    suspects = [Suspect(**row) for row in rows]
    enough = [suspect for suspect in suspects if not suspect.too_few_days]
    too_few = [suspect for suspect in suspects if suspect.too_few_days]
    return sorted(enough, key=difference, reverse=True) + too_few


def difference(suspect: Suspect) -> float:
    """How much more often days with it were bad. Needs days without it, so not for too few days."""
    return (
        suspect.bad_days_with / suspect.days_with - suspect.bad_days_without / suspect.days_without
    )
