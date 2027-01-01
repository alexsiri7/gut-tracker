"""Whether the user lets their meal photos go to the recognition service."""

from pydantic import BaseModel

from database import Database


class RecognitionChoice(BaseModel):
    enabled: bool


async def stored_choice(db: Database) -> RecognitionChoice | None:
    """None until the user has chosen."""
    response = await db.ask("GET", "photo_recognition", params={"select": "enabled"})
    rows = response.json()
    return RecognitionChoice.model_validate(rows[0]) if rows else None


async def is_turned_on(db: Database) -> bool:
    """To ask right before a photo is sent. If it raises, the choice is unknown: send nothing."""
    choice = await stored_choice(db)
    return choice is None or choice.enabled
