"""Connects Google Health and runs the first sleep import."""

import logging
from datetime import date

from database import Database, DatabaseError
from google_health import AccessRefused, GoogleHealth, GoogleUnavailable, Tokens

# Kept on the "main" logger so existing filters and log levels for this warning still match.
logger = logging.getLogger("main")


async def connect(tokens: Tokens, db: Database, google: GoogleHealth) -> None:
    """Stores the connection and imports sleep. An outage leaves the user connected."""
    await db.ask(
        "POST",
        "google_health",
        headers={"Prefer": "resolution=merge-duplicates"},
        json={"refresh_token": tokens.refresh, "refused": False},
    )
    try:
        await import_sleep(tokens, db, google)
    except (GoogleUnavailable, DatabaseError) as error:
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
