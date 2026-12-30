"""Meal photos in Supabase Storage, asked as the caller so storage policies decide."""

import asyncio
import re
from typing import Annotated, Any
from uuid import UUID

import httpx
from fastapi import Depends, Request

from auth import AccessToken, CurrentUser
from jpeg import NotJpeg, only_image

BUCKET = "gut-tracker-photos"
PHOTOS_AT_ONCE = 1000
PHOTO_NAME = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg")


class PhotoMissing(Exception):
    """The photo is not in storage."""


class StorageUnavailable(Exception):
    """Storage could not be reached or refused the request."""


def photo_name(meal_id: UUID) -> str:
    return f"{meal_id}.jpg"


def storage_status(refusal: httpx.Response) -> int:
    """Storage answers most refusals with 400 and gives the real status in the body."""
    try:
        return int(refusal.json()["statusCode"])
    except (ValueError, KeyError):
        return refusal.status_code


class Photos:
    """The caller's folder in storage, asked as the caller, so its policies decide."""

    def __init__(self, supabase: httpx.AsyncClient, folder: str, token: str) -> None:
        self.supabase = supabase
        self.folder = folder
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
            raise StorageUnavailable(f"storage answered {storage_status(response)} on add")

    async def _get(self, name: str) -> bytes:
        response = await self._ask("GET", f"{BUCKET}/{self.folder}/{name}")
        if not response.is_success:
            status = storage_status(response)
            if status == 404:
                raise PhotoMissing(name)
            raise StorageUnavailable(f"storage answered {status} on get")
        return response.content

    async def read(self, name: str) -> bytes:
        return await asyncio.to_thread(only_image, await self._get(name))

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
                raise StorageUnavailable("storage did not delete all photos")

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
            raise StorageUnavailable(f"storage answered {storage_status(response)} on list")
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
            raise StorageUnavailable(repr(error)) from error


def user_photos(request: Request, user: CurrentUser, token: AccessToken) -> Photos:
    return Photos(request.app.state.supabase, user.id, token)


MealPhotos = Annotated[Photos, Depends(user_photos)]
