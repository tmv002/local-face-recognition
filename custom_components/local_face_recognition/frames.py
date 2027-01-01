"""Bounded local decoding, orientation and ROI helpers."""

from io import BytesIO
import math
from PIL import Image, ImageOps

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 12_000_000


def _open(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("size")
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as img:
            if img.width * img.height > MAX_PIXELS or getattr(img, "is_animated", False):
                raise ValueError("dimensions")
            img.load()
            return ImageOps.exif_transpose(img).convert("RGB")
    except OSError as error:
        raise ValueError("image") from error


def dimensions(data):
    with _open(data) as image:
        return image.size


def load_image(data):
    """Decode bounded JPEG/PNG bytes into an oriented RGB image."""
    return _open(data)


def roi_pixels(roi, width, height):
    """Convert percentage ROI to half-open source pixel bounds."""
    if not isinstance(roi, dict):
        raise ValueError("roi")
    try:
        left = float(roi["left"])
        top = float(roi["top"])
        right = float(roi["right"])
        bottom = float(roi["bottom"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("roi") from error
    if (not all(math.isfinite(v) for v in (left, top, right, bottom))
            or not (0 <= left < right <= 100 and 0 <= top < bottom <= 100)):
        raise ValueError("roi")
    x1 = max(0, min(width, math.floor(width * left / 100)))
    y1 = max(0, min(height, math.floor(height * top / 100)))
    x2 = max(0, min(width, math.ceil(width * right / 100)))
    y2 = max(0, min(height, math.ceil(height * bottom / 100)))
    if x2 <= x1 or y2 <= y1:
        raise ValueError("roi")
    return x1, y1, x2, y2


def crop_roi(image, roi):
    """Return the ROI crop and its half-open source bounds."""
    box = roi_pixels(roi, image.width, image.height)
    return image.crop(box), box


def rising(old, new):
    return old == "off" and new == "on"
