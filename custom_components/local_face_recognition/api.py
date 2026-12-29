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
    encoded = msg.get("image_base64")
    if not isinstance(encoded, str) or len(encoded) > ((MAX_BYTES + 2) // 3) * 4 + 16:
        connection.send_error(msg["id"], "invalid_image", "Image is missing or too large")
        return
    try:
        raw = b64decode(encoded, validate=True)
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
