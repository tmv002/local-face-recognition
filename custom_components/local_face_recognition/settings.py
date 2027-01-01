"""Pure option parsing and migration helpers for the prototype."""

import math
if __package__:
    from .history import policy
    from .series import settings
else:
    from history import policy
    from series import settings

DEFAULT_ROI = {"left": 0.0, "top": 0.0, "right": 100.0, "bottom": 100.0}
DETECTOR_SIDES = ("640", "1280")
ENGINE_MODES = ("diagnostic", "native")
WORKER_MODES = ("economy", "performance")
CATEGORY_NAMES = {"known": "Known", "well_known": "Well Known"}


def _number(value, default=None):
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValueError("number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("number")
    return number


def _roi_from(data, fallback=None):
    fallback = fallback or DEFAULT_ROI
    left = _number(data.get("roi_left"), fallback["left"])
    top = _number(data.get("roi_top"), fallback["top"])
    right = _number(data.get("roi_right"), fallback["right"])
    bottom = _number(data.get("roi_bottom"), fallback["bottom"])
    if not (0 <= left < right <= 100 and 0 <= top < bottom <= 100):
        raise ValueError("roi")
    return {"left": left, "top": top, "right": right, "bottom": bottom}


def effective_options(options):
    """Return complete v2 options for any stored entry without changing it."""
    options = options or {}
    roi = options.get("roi")
    if not isinstance(roi, dict):
        roi = dict(DEFAULT_ROI)
    else:
        try:
            roi = _roi_from({
                "roi_left": roi.get("left"), "roi_top": roi.get("top"),
                "roi_right": roi.get("right"), "roi_bottom": roi.get("bottom"),
            })
        except (TypeError, ValueError):
            roi = dict(DEFAULT_ROI)
    engine_mode = options.get("engine_mode", "diagnostic")
    if engine_mode not in ENGINE_MODES:
        engine_mode = "diagnostic"
    detector_side = str(options.get("detector_side", "640"))
    if detector_side not in DETECTOR_SIDES:
        detector_side = "640"
    mode = options.get("mode", "economy")
    if mode not in WORKER_MODES:
        mode = "economy"
    threshold = options.get("threshold")
    try:
        threshold = _number(threshold, None)
    except (TypeError, ValueError):
        threshold = None
    if threshold is not None and not (0 < threshold <= 1):
        threshold = None
    margin = options.get("margin", 0.0)
    try:
        margin = _number(margin, 0.0)
    except (TypeError, ValueError):
        margin = 0.0
    if not (0 <= margin <= 1):
        margin = 0.0
    return {
        **policy(options),
        **settings(options),
        "motion": options.get("motion"),
        "automatic": bool(options.get("automatic", False)),
        "engine_mode": engine_mode,
        "detector_side": detector_side,
        "mode": mode,
        "roi": roi,
        "threshold": threshold,
        "margin": margin,
    }


def migrated_options(options):
    """Upgrade a v0.1.x diagnostic entry without changing identity or motion."""
    current = effective_options(options)
    return {
        "motion": current["motion"],
        "automatic": current["automatic"],
        "engine_mode": "diagnostic",
        "detector_side": "640",
        "mode": "economy",
        "roi": dict(DEFAULT_ROI),
        "threshold": None,
        "margin": 0.0,
    }


def parse_form(data):
    """Parse a config/options form. Return ``(options, errors)``."""
    errors = {}
    engine_mode = data.get("engine_mode", "diagnostic")
    if engine_mode not in ENGINE_MODES:
        errors["base"] = "invalid_engine_mode"
        engine_mode = "diagnostic"
    detector_side = str(data.get("detector_side", "640"))
    if detector_side not in DETECTOR_SIDES:
        errors["base"] = "invalid_detector_side"
        detector_side = "640"
    mode = data.get("mode", "economy")
    if mode not in WORKER_MODES:
        errors["base"] = "invalid_mode"
        mode = "economy"
    try:
        roi = _roi_from(data)
    except (TypeError, ValueError):
        errors["base"] = "invalid_roi"
        roi = dict(DEFAULT_ROI)
    try:
        threshold = _number(data.get("threshold"), None)
        if threshold is not None and not (0 < threshold <= 1):
            raise ValueError("threshold")
    except (TypeError, ValueError):
        errors["base"] = "invalid_threshold"
        threshold = None
    if engine_mode == "native" and threshold is None:
        errors["base"] = "threshold_required"
    try:
        margin = _number(data.get("margin"), 0.0)
        if not (0 <= margin <= 1):
            raise ValueError("margin")
    except (TypeError, ValueError):
        errors["base"] = "invalid_margin"
        margin = 0.0
    try:
        burst = settings(data)
    except ValueError:
        errors["base"] = "invalid_series"
        burst = {}
    return {
        **burst,
        "engine_mode": engine_mode,
        "detector_side": detector_side,
        "mode": mode,
        "roi": roi,
        "threshold": threshold,
        "margin": margin,
        **policy(data),
    }, errors
