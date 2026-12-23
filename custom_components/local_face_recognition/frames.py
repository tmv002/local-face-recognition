"""Bounded local decoding. Return dimensions only."""
from io import BytesIO

from PIL import Image, ImageOps


def dimensions(data):
    if not data or len(data) > 8 * 1024 * 1024:
        raise ValueError("size")
    with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as img:
        if img.width * img.height > 12_000_000 or getattr(img, "is_animated", False):
            raise ValueError("dimensions")
        img.load()
        return ImageOps.exif_transpose(img).size


def rising(old, new):
    return old == "off" and new == "on"
