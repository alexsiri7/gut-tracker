"""Background recognition for meals saved before their photo was recognised."""

import asyncio
import logging
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from auth import CurrentUser
from database import Database, DatabaseError, Db
from jpeg import NotJpeg
from photos import MealPhotos, PhotoMissing, Photos, StorageUnavailable, photo_name
from recognition import Dish, PhotoRecognition, Recognition, Unavailable, Unusable

logger = logging.getLogger(__name__)

# How many waiting meals one request takes on, and how long it waits for them.
MOST_LATE_MEALS = 5
LATE_SECONDS = 50


async def recognition_is_on(db: Database) -> bool:
    """Whether the caller's photos may be sent to the service: until they turn it off."""
    rows = (await db.ask("GET", "photo_recognition", params={"select": "enabled"})).json()
    return rows[0]["enabled"] if rows else True


class LateRecognition:
    """Fills in meals that were saved before their photo was recognised.

    It goes on after the request that started it. A meal it cannot fill in now keeps waiting, and
    the phone asks again when it opens Today.
    """

    def __init__(
        self,
        running: dict[UUID, asyncio.Task[bool]],
        user_id: str,
        db: Database,
        photos: Photos,
        recognition: Recognition,
    ) -> None:
        self.running = running
        self.user_id = user_id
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
        except (Unavailable, StorageUnavailable, DatabaseError) as error:
            logger.warning("A saved meal still awaits recognition: %r", error)
            return False
        return True

    async def _dish(self, meal_id: UUID) -> Dish:
        """An empty one if this photo can never be recognised or recognition is off, so that it is
        not tried forever.
        """
        try:
            # Before the photo is read, so that waiting meals hold none in memory.
            async with self.recognition.turn(self.user_id):
                photo = await self.photos.read(photo_name(meal_id))
                if not await recognition_is_on(self.db):
                    return Dish()
                return await self.recognition.recognise(photo)
        except (Unusable, PhotoMissing, NotJpeg):
            return Dish()


def late_recognition(
    request: Request,
    user: CurrentUser,
    db: Db,
    photos: MealPhotos,
    recognition: PhotoRecognition,
) -> LateRecognition:
    return LateRecognition(request.app.state.recognising, user.id, db, photos, recognition)


Late = Annotated[LateRecognition, Depends(late_recognition)]
