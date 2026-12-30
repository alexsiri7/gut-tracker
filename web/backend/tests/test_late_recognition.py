import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import httpx
import pytest

from database import DatabaseUnavailable, SessionRefused
from jpeg import NotJpeg
from late_recognition import LateRecognition
from photos import PhotoMissing, StorageUnavailable
from recognition import Dish, Unavailable, Unusable

MEAL_ID = UUID("7c4c9d3e-0b51-4a4e-9a3f-5a5f0a7e3c11")


class FakeDb:
    def __init__(self, fail: Exception | None = None, recognition_on: bool | None = None) -> None:
        self.fail = fail
        self.recognition_on = recognition_on
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    async def ask(self, method: str, table: str, **options: Any) -> httpx.Response | None:
        if self.fail is not None:
            raise self.fail
        if table == "photo_recognition":
            rows = [] if self.recognition_on is None else [{"enabled": self.recognition_on}]
            return httpx.Response(200, json=rows)
        self.calls.append((method, table, options))
        return None


class FakePhotos:
    def __init__(
        self,
        result: bytes | Exception = b"\xff\xd8\xff",
        started: asyncio.Event | None = None,
        gate: asyncio.Event | None = None,
    ) -> None:
        self.result = result
        self.started = started
        self.gate = gate
        self.read_names: list[str] = []

    async def read(self, name: str) -> bytes:
        self.read_names.append(name)
        if self.started is not None:
            self.started.set()
        if self.gate is not None:
            await self.gate.wait()
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeRecognition:
    def __init__(
        self,
        dish: Dish | Exception | None = None,
        turn_error: Exception | None = None,
        gate: asyncio.Event | None = None,
    ) -> None:
        self.dish = dish or Dish(
            name="Pasta",
            portion="small",
            foods=["Spaghetti"],
            visible_ingredients=["Tomato"],
            hidden_ingredients=["Garlic"],
        )
        self.turn_error = turn_error
        self.gate = gate
        self.turns: list[str] = []
        self.recognised: list[bytes] = []

    @asynccontextmanager
    async def turn(self, user_id: str) -> AsyncIterator[None]:
        self.turns.append(user_id)
        if self.turn_error is not None:
            raise self.turn_error
        yield

    async def recognise(self, jpeg: bytes) -> Dish:
        self.recognised.append(jpeg)
        if self.gate is not None:
            await self.gate.wait()
        if isinstance(self.dish, Exception):
            raise self.dish
        return self.dish


def test_recognised_meal_records_dish_and_clears_running() -> None:
    async def run() -> None:
        running: dict[UUID, asyncio.Task[bool]] = {}
        db = FakeDb()
        photos = FakePhotos()
        recognition = FakeRecognition()
        late = LateRecognition(running, "user-1", db, photos, recognition)

        assert await late.start(MEAL_ID) is True
        assert running == {}
        assert photos.read_names == [f"{MEAL_ID}.jpg"]
        assert recognition.turns == ["user-1"]
        assert db.calls == [
            (
                "POST",
                "rpc/record_recognition",
                {
                    "json": {
                        "meal_id": str(MEAL_ID),
                        "dish_name": "Pasta",
                        "dish_portion": "small",
                        "dish_foods": ["Spaghetti"],
                        "visible": ["Tomato"],
                        "hidden": ["Garlic"],
                    }
                },
            )
        ]

    asyncio.run(run())


@pytest.mark.parametrize(
    ("photo_result", "dish"),
    [
        (PhotoMissing("missing.jpg"), Dish(name="Unused")),
        (NotJpeg(), Dish(name="Unused")),
        (b"\xff\xd8\xff", Unusable()),
    ],
)
def test_permanent_failures_settle_meal_with_empty_dish(
    photo_result: bytes | Exception, dish: Dish | Exception
) -> None:
    async def run() -> None:
        running: dict[UUID, asyncio.Task[bool]] = {}
        db = FakeDb()
        late = LateRecognition(
            running, "user-1", db, FakePhotos(photo_result), FakeRecognition(dish)
        )

        assert await late.start(MEAL_ID) is True
        assert running == {}
        assert db.calls == [
            (
                "POST",
                "rpc/record_recognition",
                {
                    "json": {
                        "meal_id": str(MEAL_ID),
                        "dish_name": None,
                        "dish_portion": None,
                        "dish_foods": [],
                        "visible": [],
                        "hidden": [],
                    }
                },
            )
        ]

    asyncio.run(run())


@pytest.mark.parametrize(
    ("db", "photos", "recognition"),
    [
        (FakeDb(), FakePhotos(StorageUnavailable("503")), FakeRecognition()),
        (FakeDb(), FakePhotos(), FakeRecognition(turn_error=Unavailable("busy"))),
        (FakeDb(), FakePhotos(), FakeRecognition(dish=Unavailable("down"))),
        (FakeDb(fail=DatabaseUnavailable()), FakePhotos(), FakeRecognition()),
        (FakeDb(fail=SessionRefused()), FakePhotos(), FakeRecognition()),
    ],
)
def test_outages_leave_meal_waiting(
    db: FakeDb, photos: FakePhotos, recognition: FakeRecognition
) -> None:
    async def run() -> None:
        running: dict[UUID, asyncio.Task[bool]] = {}
        late = LateRecognition(running, "user-1", db, photos, recognition)

        assert await late.start(MEAL_ID) is False
        assert running == {}
        if db.fail is None:
            assert db.calls == []

    asyncio.run(run())


def test_second_start_joins_running_task() -> None:
    async def run() -> None:
        running: dict[UUID, asyncio.Task[bool]] = {}
        gate = asyncio.Event()
        db = FakeDb()
        recognition = FakeRecognition(gate=gate)
        late = LateRecognition(running, "user-1", db, FakePhotos(), recognition)

        first = late.start(MEAL_ID)
        second = late.start(MEAL_ID)
        assert first is second
        assert MEAL_ID in running

        await asyncio.sleep(0)
        assert late.start(MEAL_ID) is first

        gate.set()
        assert await first is True
        assert await second is True
        assert len(recognition.recognised) == 1
        assert len(db.calls) == 1
        assert running == {}

    asyncio.run(run())


def test_turning_recognition_off_during_photo_read_does_not_send_photo() -> None:
    async def run() -> None:
        running: dict[UUID, asyncio.Task[bool]] = {}
        reading = asyncio.Event()
        gate = asyncio.Event()
        db = FakeDb()
        photos = FakePhotos(started=reading, gate=gate)
        recognition = FakeRecognition()
        late = LateRecognition(running, "user-1", db, photos, recognition)

        task = late.start(MEAL_ID)
        await reading.wait()
        db.recognition_on = False
        gate.set()

        assert await task is True
        assert recognition.recognised == []
        assert db.calls == [
            (
                "POST",
                "rpc/record_recognition",
                {
                    "json": {
                        "meal_id": str(MEAL_ID),
                        "dish_name": None,
                        "dish_portion": None,
                        "dish_foods": [],
                        "visible": [],
                        "hidden": [],
                    }
                },
            )
        ]

    asyncio.run(run())
