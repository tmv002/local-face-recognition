"""Administrator-only gallery websocket commands and reference extraction."""

from base64 import b64decode, binascii
from pathlib import Path
import probatio as vol
from homeassistant.components import websocket_api

from . import DOMAIN, get_gallery_store
from .frames import MAX_BYTES
from .gallery import GalleryError
from .native import WorkerError, extract_reference
from .runtime import RuntimeProblem, inspect_runtime

ROOT = Path(__file__).resolve().parent


def _deny(connection, msg):
    connection.send_error(msg["id"], websocket_api.const.ERR_UNAUTHORIZED,
                          "Administrator access is required")


def _is_admin(connection):
    user = getattr(connection, "user", None)
    return bool(user is not None and getattr(user, "is_admin", False))


async def _store(hass):
    return await hass.async_add_executor_job(get_gallery_store, hass)


async def handle_list(hass, connection, msg):
    if not _is_admin(connection):
        _deny(connection, msg)
        return
    try:
        store = await _store(hass)
        people = await hass.async_add_executor_job(store.listing)
        engine = await hass.async_add_executor_job(store.engine_metadata)
    except GalleryError as error:
        connection.send_error(msg["id"], error.code, "Gallery is unavailable")
        return
    try:
        await hass.async_add_executor_job(inspect_runtime, ROOT)
        runtime = {"available": True, "reason": None}
    except RuntimeProblem as error:
        runtime = {"available": False, "reason": error.code}
    connection.send_result(msg["id"], {"people": people, "engine": engine, "runtime": runtime})


async def handle_create_person(hass, connection, msg):
    if not _is_admin(connection):
        _deny(connection, msg)
        return
    try:
        store = await _store(hass)
        person = await hass.async_add_executor_job(
            lambda: store.create_person(msg["name"], msg["category_id"]))
    except GalleryError as error:
        connection.send_error(msg["id"], error.code, "Could not create person")
        return
    connection.send_result(msg["id"], {"person": person})


async def handle_update_person(hass, connection, msg):
    if not _is_admin(connection):
        _deny(connection, msg)
        return
    try:
        store = await _store(hass)
        person = await hass.async_add_executor_job(
            lambda: store.update_person(
                msg["person_id"], name=msg.get("name"),
                category_id=msg.get("category_id"), enabled=msg.get("enabled")))
    except GalleryError as error:
        connection.send_error(msg["id"], error.code, "Could not update person")
        return
    connection.send_result(msg["id"], {"person": person})


async def handle_delete_person(hass, connection, msg):
    if not _is_admin(connection):
        _deny(connection, msg)
        return
    try:
        store = await _store(hass)
        await hass.async_add_executor_job(lambda: store.delete_person(msg["person_id"]))
    except GalleryError as error:
        connection.send_error(msg["id"], error.code, "Could not delete person")
        return
    connection.send_result(msg["id"], {"deleted": msg["person_id"]})


async def handle_remove_reference(hass, connection, msg):
    if not _is_admin(connection):
        _deny(connection, msg)
        return
    try:
        store = await _store(hass)
        await hass.async_add_executor_job(
            lambda: store.remove_reference(msg["person_id"], msg["reference_id"]))
    except GalleryError as error:
        connection.send_error(msg["id"], error.code, "Could not remove reference")
        return
    connection.send_result(msg["id"], {"removed": msg["reference_id"]})


async def handle_add_reference(hass, connection, msg):
    if not _is_admin(connection):
        _deny(connection, msg)
        return
    data = hass.data[DOMAIN]
    if data.get("testing") or any(rt.busy for _, rt, _ in _sources(hass)):
        connection.send_error(msg["id"], "busy", "Recognition in progress")
        return
    import asyncio
    data["testing"] = True
    job = asyncio.create_task(_add_reference(hass, connection, msg))
    def release(done):
        data.pop("testing", None)
        if not done.cancelled():
            done.exception()
    job.add_done_callback(release)
    await asyncio.shield(job)


async def _add_reference(hass, connection, msg):
    encoded = msg.get("image_base64")
    if not isinstance(encoded, str) or len(encoded) > ((MAX_BYTES + 2) // 3) * 4 + 16:
        connection.send_error(msg["id"], "invalid_image", "Image is missing or too large")
        return
    try:
        raw = await hass.async_add_executor_job(lambda: b64decode(encoded, validate=True))
        if len(raw) > MAX_BYTES:
            raise ValueError("size")
    except (binascii.Error, ValueError):
        connection.send_error(msg["id"], "invalid_image", "Image must be valid base64 JPEG or PNG")
        return
    try:
        info = await hass.async_add_executor_job(inspect_runtime, ROOT)
    except RuntimeProblem as error:
        connection.send_error(msg["id"], error.code, "Local recognition runtime is unavailable")
        return
    try:
        vector = await hass.async_add_executor_job(extract_reference, ROOT, info, raw)
    except WorkerError as error:
        message = {
            "no_face": "No face was detected in the reference image",
            "multiple_faces": "Reference image contains multiple faces; upload one face at a time",
            "timeout": "Local worker timed out",
        }.get(error.code, "Local recognition engine failed")
        connection.send_error(msg["id"], error.code, message)
        return
    except (OSError, ValueError):
        connection.send_error(msg["id"], "invalid_image", "Image could not be decoded")
        return
    try:
        store = await _store(hass)
        reference = await hass.async_add_executor_job(
            lambda: store.add_reference(msg["person_id"], vector, info.engine))
        people = await hass.async_add_executor_job(store.listing)
    except GalleryError as error:
        connection.send_error(msg["id"], error.code, "Could not store reference")
        return
    connection.send_result(msg["id"], {"reference": reference, "people": people})


def async_register_gallery_commands(hass):
    data = hass.data[DOMAIN]
    if data.get("ws_registered"):
        return
    commands = (
        ("history_sources", {}, handle_history_sources),
        ("history", {vol.Required("entry_id"): str, vol.Optional("uid"): str,
                     vol.Optional("before"): int}, handle_history),
        ("test_sources", {}, handle_sources),
        ("test", {vol.Required("entry_id"): str, vol.Optional("image_base64"): str,
                  vol.Required("threshold"): vol.Any(int, float),
                  vol.Required("margin"): vol.Any(int, float),
                  vol.Required("side"): vol.In(["640", "1280"]),
                  vol.Required("use_roi"): bool}, handle_test),
        ("list", {}, handle_list),
        ("create_person", {vol.Required("name"): str,
                           vol.Required("category_id"): vol.In(["known", "well_known"])},
         handle_create_person),
        ("update_person", {vol.Required("person_id"): str,
                           vol.Optional("name"): str,
                           vol.Optional("category_id"): vol.In(["known", "well_known"]),
                           vol.Optional("enabled"): bool}, handle_update_person),
        ("delete_person", {vol.Required("person_id"): str}, handle_delete_person),
        ("remove_reference", {vol.Required("person_id"): str,
                              vol.Required("reference_id"): str}, handle_remove_reference),
        ("add_reference", {vol.Required("person_id"): str,
                           vol.Required("image_base64"): str}, handle_add_reference),
    )
    for name, extra, handler in commands:
        @websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/gallery/{name}", **extra})
        @websocket_api.async_response
        async def command(hass, connection, msg, _handler=handler):
            await _handler(hass, connection, msg)
        websocket_api.async_register_command(hass, command)
    data["ws_registered"] = True


def _sources(hass):
    from . import resolve
    for entry in hass.config_entries.async_entries(DOMAIN):
        runtime = getattr(entry, "runtime_data", None)
        if runtime and not runtime.closed and runtime.runtime_info:
            yield entry.entry_id, runtime, resolve(hass, entry.data["source"])


async def handle_sources(hass, connection, msg):
    if not _is_admin(connection):
        return _deny(connection, msg)
    connection.send_result(msg["id"], [
        dict(entry_id=key, source=source or "—", side=runtime.options["detector_side"],
             threshold=runtime.options["threshold"], margin=runtime.options["margin"])
        for key, runtime, source in _sources(hass)
    ])


def _probe(info, document, source, roi, msg, snapshot):
    from base64 import b64encode
    from time import monotonic
    from uuid import uuid4
    from .engine import Request
    from .native import NativeEngine, test_result

    start = monotonic()
    content = snapshot
    if "image_base64" in msg:
        encoded = msg["image_base64"]
        if len(encoded) > ((MAX_BYTES + 2) // 3) * 4:
            raise ValueError("size")
        content = b64decode(encoded, validate=True)
    request = Request(uuid4(), source or "upload", 1)
    engine = NativeEngine(ROOT, info, mode="economy", detector_side=msg["side"],
                          roi=roi, threshold=msg["threshold"], margin=msg["margin"])
    try:
        result = test_result(request, engine.process(request, content, document), document)
    finally:
        engine.close()
    result["ms"] = round((monotonic() - start) * 1000)
    if snapshot is not None:
        result["preview"] = b64encode(snapshot).decode("ascii")
    return result


async def handle_test(hass, connection, msg):
    """One disposable worker. Do not enter the live scan/event path."""
    import asyncio
    from homeassistant.components import camera, image
    if not _is_admin(connection):
        return _deny(connection, msg)
    def fail(code):
        connection.send_error(msg["id"], code, "Recognition test unavailable")
    if not (0 < msg["threshold"] <= 1 and 0 <= msg["margin"] <= 1):
        return fail("invalid_settings")
    data = hass.data[DOMAIN]
    sources = list(_sources(hass))
    if data.get("testing") or any(rt.busy for _, rt, _ in sources):
        return fail("busy")
    selected = next((row for row in sources if row[0] == msg["entry_id"]), None)
    if not selected:
        return fail("source_unavailable")
    _, runtime, source = selected
    data["testing"] = True
    future = None
    try:
        snapshot = None
        if "image_base64" not in msg:
            if not source:
                return fail("source_unavailable")
            adapter = camera if source.startswith("camera.") else image
            async with asyncio.timeout(5):
                snapshot = (await adapter.async_get_image(hass, source, timeout=5)).content
        document = await runtime._gallery_document()
        if runtime.closed or runtime.busy:
            return fail("busy")
        roi = runtime.options["roi"] if msg["use_roi"] else None
        future = hass.async_add_executor_job(
            _probe, runtime.runtime_info, document, source, roi, msg, snapshot)
        def release(done):
            data.pop("testing", None)
            if not done.cancelled():
                done.exception()
        future.add_done_callback(release)
        result = await asyncio.shield(future)
    except (ValueError, OSError, binascii.Error):
        return fail("invalid_image")
    except Exception:
        return fail("test_failed")
    finally:
        if future is None:
            data.pop("testing", None)
    if runtime.closed:
        return fail("source_unavailable")
    if not await runtime.gallery_current(document) or runtime.closed:
        return fail("gallery_changed")
    connection.send_result(msg["id"], result)


async def handle_history_sources(hass, connection, msg):
    if not _is_admin(connection):
        return _deny(connection, msg)
    entries = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        runtime = getattr(entry, "runtime_data", None)
        if runtime and not runtime.closed and runtime.options["history_enabled"]:
            entries.append({"source": entry.title, "entry_id": entry.entry_id})
    connection.send_result(msg["id"], entries)


async def handle_history(hass, connection, msg):
    if not _is_admin(connection):
        return _deny(connection, msg)
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    runtime = getattr(entry, "runtime_data", None)
    if not runtime or entry.domain != DOMAIN or runtime.closed or not runtime.options["history_enabled"]:
        return connection.send_error(msg["id"], "disabled", "History unavailable")
    try:
        result = await hass.async_add_executor_job(runtime.history.read, msg.get("uid"), msg.get("before"))
        result["errors"] = runtime.history_errors
        if runtime.closed:
            raise ValueError()
    except Exception:
        return connection.send_error(msg["id"], "unavailable", "History unavailable")
    connection.send_result(msg["id"], result)
