"""What a JPEG says besides its image, such as where it was taken."""

import re
import struct

# A marker is FF and a code. In a scan FF00 is data and FFD0 to FFD7 only divide it.
MARKER = re.compile(rb"\xff([^\x00\xd0-\xd7\xff])", re.DOTALL)
JPEG_START = b"\xff\xd8\xff"
SOI, EOI, SOS, EXIF = 0xD8, 0xD9, 0xDA, 0xE1
# Tables, frames and scans.
IMAGE = {*range(0xC0, 0xD0), *range(0xDA, 0xE0)}
# These say how to turn the image into colours.
COLOURS = {0xE0: b"JFIF\0", 0xE2: b"ICC_PROFILE\0", 0xEE: b"Adobe"}


class NotJpeg(ValueError):
    """The bytes do not begin as a JPEG."""


def only_image(jpeg: bytes) -> bytes:
    """The same image without anything not needed to show it. It is not encoded again.

    Copies only what it knows, so a kind of metadata it does not know is left out too. So is what
    follows the image: phones add a second photo or a video there, with a location of its own.
    """
    if not jpeg.startswith(JPEG_START):
        raise NotJpeg
    kept = [b"\xff\xd8"]
    turned = False
    position = 2
    while marker := MARKER.search(jpeg, position):
        code, position = marker[1][0], marker.end()
        if code == EOI:
            kept.append(marker[0])
            break
        end = position + int.from_bytes(jpeg[position : position + 2])
        if code in (SOI, 0x01) or end < position + 2:
            continue
        content = jpeg[position + 2 : end]
        if code == SOS:
            following = MARKER.search(jpeg, end)
            end = following.start() if following else len(jpeg)
        if code in IMAGE or (code in COLOURS and content.startswith(COLOURS[code])):
            kept.append(jpeg[marker.start() : end])
        elif code == EXIF and not turned and (orientation := orientation_in(content)):
            kept.append(exif_with(orientation))
            turned = True
        position = end
    return b"".join(kept)


def orientation_in(exif: bytes) -> int | None:
    """How to turn the image to show it upright, if it has to be turned."""
    if not exif.startswith(b"Exif\0\0"):
        return None
    tiff = exif[6:]
    order = "<" if tiff.startswith(b"II") else ">"
    try:
        [start] = struct.unpack_from(f"{order}I", tiff, 4)
        [entries] = struct.unpack_from(f"{order}H", tiff, start)
        for entry in range(start + 2, start + 2 + 12 * entries, 12):
            tag, kind, count, value = struct.unpack_from(f"{order}HHIH", tiff, entry)
            if (tag, kind, count) == (0x0112, 3, 1):
                return value if 2 <= value <= 8 else None
    except struct.error:
        pass
    return None


def exif_with(orientation: int) -> bytes:
    tiff = struct.pack(">2sHIHHHIHHI", b"MM", 42, 8, 1, 0x0112, 3, 1, orientation, 0, 0)
    return b"\xff\xe1" + struct.pack(">H", 8 + len(tiff)) + b"Exif\0\0" + tiff
