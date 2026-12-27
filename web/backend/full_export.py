"""All of a user's data as one zip file."""

import io
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from zipfile import ZipFile


class Outbox(io.RawIOBase):
    """Holds what the zip file wrote until it is sent. It cannot seek, so nothing sent changes."""

    def __init__(self) -> None:
        self.written = bytearray()

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        self.written += data
        return len(data)

    def take(self) -> bytes:
        taken = bytes(self.written)
        self.written.clear()
        return taken


async def as_zip(
    data: dict[str, Any], photos: list[str], read_photo: Callable[[str], Awaitable[bytes]]
) -> AsyncIterator[bytes]:
    """Sends each file as soon as it is there, so that a large log needs little memory and the
    connection is never silent for long. A photo that cannot be read breaks the download off, since
    a file without it would look complete."""
    outbox = Outbox()
    with ZipFile(outbox, "w") as archive:
        archive.writestr("data.json", json.dumps(data, ensure_ascii=False, indent=2))
        yield outbox.take()
        for name in photos:
            archive.writestr(f"photos/{name}", await read_photo(name))
            yield outbox.take()
    yield outbox.take()
