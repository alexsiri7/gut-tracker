"""What a photo of a meal shows, asked of an AI model through Requesty. It gets only the photo."""

import asyncio
import base64
import logging
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Annotated, Literal

import httpx
from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict

logger = logging.getLogger(__name__)

# Both the address and the model name keep the photo in the EU.
COMPLETIONS = "https://router.eu.requesty.ai/v1/chat/completions"
MODEL = "vertex/gemini-3.8-flash@eu"
TIMEOUT_SECONDS = 45
# Every call costs money and holds a photo in memory. One opening of Today asks for up to
# late_recognition.MOST_LATE_MEALS, so more than that have to fit at once.
CALLS_AT_ONCE = 8
CALLS_A_DAY = 200
# With TIMEOUT_SECONDS, less than the phone waits (RECOGNITION_TIMEOUT in mealModel.ts).
TURN_SECONDS = 10
PROMPT = """\
Describe the food and drink in this photo for a log of possible IBS triggers.

- name: what the dish or drink is called.
- portion: small, medium or large, as one person's portion.
- foods: each food and drink you see, but no coffee and no plain water.
- coffees: how many cups of coffee of any kind you see.
- glasses_of_water: how many glasses of plain water you see.
- visible_ingredients: the likely IBS triggers you can see, such as onion, garlic, wheat, milk, \
cream, beans or sweeteners.
- hidden_ingredients: the likely IBS triggers that such a dish often has but that the photo cannot \
show, such as garlic in a sauce. List none that is in visible_ingredients.

Use short English names that start with a capital letter. List at most 20 items in each list. If \
there is no food or drink in the photo, answer with null, 0 and empty lists.\
"""
LONGEST_TEXT = 100
MOST_ITEMS = 20
MOST_DRINKS = 10
# Other refusals, such as of the key or for too many requests, are not about the photo.
REFUSES_THE_PHOTO = (400, 413, 415, 422)

Portion = Literal["small", "medium", "large"]


class Dish(BaseModel):
    """What a photo shows. The hidden ingredients are likely, but the photo cannot show them."""

    name: str | None = None
    portion: Portion | None = None
    foods: list[str] = []
    visible_ingredients: list[str] = []
    hidden_ingredients: list[str] = []


# The service's strict mode wants every field in the answer, and no other. A docstring here would be
# sent to the model as part of the schema.
class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None
    portion: Portion | None
    foods: list[str]
    coffees: int
    glasses_of_water: int
    visible_ingredients: list[str]
    hidden_ingredients: list[str]

    def dish(self) -> Dish:
        foods = tidy(self.foods)
        # The database counts drinks by these names.
        for drink, count in (("Coffee", self.coffees), ("Water", self.glasses_of_water)):
            if count > 0:
                foods = without(foods, [drink]) + [drink] * min(count, MOST_DRINKS)
        visible = tidy(self.visible_ingredients)
        return Dish(
            name=next(iter(tidy([self.name or ""])), None),
            portion=self.portion,
            foods=foods,
            visible_ingredients=visible,
            hidden_ingredients=without(tidy(self.hidden_ingredients), visible),
        )


def tidy(items: list[str]) -> list[str]:
    """The items as a meal can store them, each once."""
    cut = [item.strip()[:LONGEST_TEXT].strip() for item in items]
    once = {item.lower(): item for item in reversed(cut) if item}
    return list(reversed(once.values()))[:MOST_ITEMS]


def without(items: list[str], others: list[str]) -> list[str]:
    left_out = {other.lower() for other in others}
    return [item for item in items if item.lower() not in left_out]


class Unavailable(Exception):
    """The service cannot be asked now. The same photo may work later."""


class Unusable(Exception):
    """The service has no usable answer for this photo, and asking again would not help."""


@dataclass
class Recognition:
    client: httpx.AsyncClient
    # None until the operator has set up the service (see README.md).
    key: str | None
    places: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(CALLS_AT_ONCE))
    day: date | None = None
    calls: Counter[str] = field(default_factory=Counter)

    @property
    def is_set_up(self) -> bool:
        return bool(self.key)

    @asynccontextmanager
    async def turn(self, user_id: str) -> AsyncIterator[None]:
        """Holds one of the places for a call, and counts it for the user, who is never sent.

        The counts are in memory: they are of this process, and a release starts them again.
        """
        try:
            async with asyncio.timeout(TURN_SECONDS):
                await self.places.acquire()
        except TimeoutError:
            raise Unavailable("too many photos are being recognised") from None
        try:
            today = datetime.now(UTC).date()
            if today != self.day:
                self.day = today
                self.calls.clear()
            if self.calls[user_id] >= CALLS_A_DAY:
                raise Unavailable("the user has had all recognitions of the day")
            self.calls[user_id] += 1
            yield
        finally:
            self.places.release()

    async def recognise(self, jpeg: bytes) -> Dish:
        if not self.is_set_up:
            raise Unavailable("no key is set")
        image = f"data:image/jpeg;base64,{base64.b64encode(jpeg).decode()}"
        try:
            response = await self.client.post(
                COMPLETIONS,
                headers={"Authorization": f"Bearer {self.key}"},
                json={
                    "model": MODEL,
                    "max_tokens": 4096,
                    "reasoning_effort": "low",
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {
                            "name": "dish",
                            "strict": True,
                            "schema": Answer.model_json_schema(),
                        },
                    },
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": PROMPT},
                                {"type": "image_url", "image_url": {"url": image}},
                            ],
                        }
                    ],
                },
            )
        except httpx.RequestError as error:
            raise Unavailable(repr(error)) from error
        if response.status_code in REFUSES_THE_PHOTO:
            logger.warning("Recognition refused a photo with %s", response.status_code)
            raise Unusable
        if not response.is_success:
            raise Unavailable(f"the service answered {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
            return Answer.model_validate_json(content).dish()
        except (ValueError, LookupError, TypeError) as error:
            # The error itself would quote the answer.
            logger.warning("Recognition gave an unusable answer: %s", type(error).__name__)
            raise Unusable from None


def recognition(request: Request) -> Recognition:
    return request.app.state.recognition


PhotoRecognition = Annotated[Recognition, Depends(recognition)]
