"""Local Face Recognition integration runtime. No cloud calls or retained frames."""

import asyncio
import hashlib
from datetime import datetime, timezone, timedelta
import logging
import threading
from pathlib import Path
from time import monotonic
from uuid import uuid4

import probatio as vol
from homeassistant.components import camera, image, frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from .series import FIELDS, Votes, settings as series_settings
from .history import History, allowed, metadata
from .engine import Diagnostic, Request, validate
from .frames import rising
from .gallery import GalleryError, GalleryStore
from .result import build_result, error_result
from .runtime import RuntimeProblem, inspect_runtime
from .settings import effective_options, migrated_options

DOMAIN = "local_face_recognition"
PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
ROOT = Path(__file__).resolve().parent
_LOGGER = logging.getLogger(__name__)


def resolve(hass, key):
    if not key or "." in key:
        return key
    entry = er.async_get(hass).async_get(key)
    return entry.entity_id if entry else None


def get_gallery_store(hass):
    data = hass.data[DOMAIN]
    with data.setdefault("gallery_init_lock", threading.Lock()):
        return _load_gallery(hass, data)


def _load_gallery(hass, data):
    if data.get("gallery_error"):
        raise GalleryError(data["gallery_error"])
    if data.get("gallery") is None:
        path = Path(hass.config.path(".storage/local_face_recognition/gallery.json"))
        try:
            data["gallery"] = GalleryStore(path)
        except GalleryError as error:
            data["gallery_error"] = error.code
            raise
    return data["gallery"]


class SourceUnavailable(Exception):
    pass


class Runtime:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.options = effective_options(entry.options)
        self.engine_mode = self.options["engine_mode"]
        self.latest = {
            "status": "idle", "count": 0, "faces_count": 0, "unknown_count": 0,
            "matches": [], "person_name": None, "category_id": None,
            "category_name": None, "score": None, "elapsed_ms": None,
            "correlation_id": None,
        }
        self.engine = None
        self.diagnostic = Diagnostic() if self.engine_mode == "diagnostic" else None
        self.runtime_info = None
        self.runtime_error = None
        self.engine_status = "diagnostic" if self.engine_mode == "diagnostic" else "unchecked"
        self.listeners = set()
        self.task = None
        self.next_motion = 0
        self.inference = None
        self.closed = False
        self.history = History(hass.config.path(".lfr_history"), entry.entry_id, self.options)
        self.history_jobs = set()
        self.history_errors = 0
        self.last_successful_scan = None

    @property
    def engine_info(self):
        return {
            "engine_mode": self.engine_mode,
            "engine_status": self.engine_status,
            "detector_side": self.options["detector_side"],
            "mode": self.options["mode"],
            "roi": dict(self.options["roi"]),
            "threshold_configured": self.options["threshold"] is not None,
            "margin": self.options["margin"],
            "runtime_reason": self.runtime_error,
        }

    @callback
    def maintain_history(self, now=None):
        if not self.closed and not self.history_jobs:
            self._queue_history(self.history.cleanup)

    def _queue_history(self, fn, *args):
        if len(self.history_jobs) >= 2:
            self.history_errors += 1
            return
        future = self.hass.async_add_executor_job(fn, *args)
        self.history_jobs.add(future)

        @callback
        def finished(done):
            self.history_jobs.discard(done)
            if done.cancelled() or done.exception() is not None:
                self.history_errors += 1
                _LOGGER.warning("LFR history operation failed")

        future.add_done_callback(finished)

    async def async_initialize(self):
        try:
            await self.hass.async_add_executor_job(self.history.cleanup)
        except Exception:
            self.history_errors += 1
            _LOGGER.warning("LFR history cleanup failed")
        if self.engine_mode == "diagnostic":
            return
        if self.options["threshold"] is None:
            self.runtime_error = "threshold_required"
            self.engine_status = "unavailable"
            return
        try:
            info = await self.hass.async_add_executor_job(inspect_runtime, ROOT)
        except RuntimeProblem as error:
            self.runtime_error = error.code
            self.engine_status = "unavailable"
            return
        def make_engine():
            from .native import NativeEngine
            return NativeEngine(
                ROOT, info, mode=self.options["mode"],
                detector_side=self.options["detector_side"], roi=self.options["roi"],
                threshold=self.options["threshold"], margin=self.options["margin"],
            )
        try:
            engine = await self.hass.async_add_executor_job(make_engine)
        except (RuntimeProblem, ImportError, OSError, ValueError) as error:
            self.runtime_error = error.code if isinstance(error, RuntimeProblem) else "runtime_dependencies"
            self.engine_status = "unavailable"
            return
        self.engine = engine
        self.runtime_info = info
        self.runtime_error = None
        self.engine_status = "ready"

    @property
    def busy(self):
        return self.task is not None or self.inference is not None

    def _finished(self, future):
        if self.inference is future:
            self.inference = None
        if not future.cancelled():
            future.exception()  # Retrieve late errors without publishing stale results.

    async def async_close(self):
        self.closed = True
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        if self.history_jobs:
            await asyncio.gather(*self.history_jobs, return_exceptions=True)
        if self.inference is not None:
            await asyncio.gather(asyncio.shield(self.inference), return_exceptions=True)
        if self.engine is not None:
            await self.hass.async_add_executor_job(self.engine.close)

    @callback
    def motion(self, event):
        before, after = event.data["old_state"], event.data["new_state"]
        if before and after and rising(before.state, after.state) and not self.closed and not self.busy and monotonic() >= self.next_motion:
            self.task = self.entry.async_create_task(self.hass, self.capture("motion", series_settings(self.options)), "motion capture")

    async def scan(self, overrides=None):
        if self.closed or self.busy:
            return {"status": "busy", "reason": "busy"}
        try:
            params = series_settings({"delay_seconds": 0, "frame_count": 1} if overrides is None
                              else {**self.options, **overrides})
        except ValueError as exc:
            raise HomeAssistantError("Invalid series settings") from exc
        trigger = "manual" if overrides is None else "action"
        self.task = self.entry.async_create_task(self.hass, self.capture(trigger, params), "LFR capture")
        return await asyncio.shield(self.task)

    async def _gallery_document(self):
        def snapshot():
            return get_gallery_store(self.hass).snapshot()
        return await self.hass.async_add_executor_job(snapshot)

    async def _native_reply(self, request, content):
        gallery = await self._gallery_document()
        future = self.hass.async_add_executor_job(self.engine.process, request, content, gallery)
        self.inference = future
        future.add_done_callback(self._finished)
        # Cancelling an asyncio wrapper cannot stop a running executor thread.
        # Keep the slot reserved until the worker's own pipe deadline expires.
        async with asyncio.timeout(15):
            reply = await asyncio.shield(future)
        if not await self.gallery_current(gallery):
            raise GalleryError("gallery_changed")
        return reply, gallery

    async def gallery_current(self, snapshot):
        def current():
            return get_gallery_store(self.hass).generation() == snapshot["generation"]
        return await self.hass.async_add_executor_job(current)

    async def _one(self, request, count, source):
        start = monotonic()
        reply = frame = gallery = None
        try:
            if self.engine_mode == "native" and self.runtime_error:
                result = error_result(request, count, self.runtime_error, status="unavailable")
            elif not source or self.hass.states.get(source) is None \
                    or self.hass.states.get(source).state in ("unknown", "unavailable"):
                raise SourceUnavailable()
            else:
                adapter = camera if source.startswith("camera.") else image
                async with asyncio.timeout(5):
                    frame = await adapter.async_get_image(self.hass, source, timeout=5)
                if self.engine_mode == "diagnostic":
                    reply = await self.hass.async_add_executor_job(
                        self.diagnostic.process, request, frame.content)
                    validate(request, reply)
                    result = build_result(request, reply, None, count=count,
                                          elapsed_ms=(monotonic() - start) * 1000)
                else:
                    reply, gallery = await self._native_reply(request, frame.content)
                    validate(request, reply)
                    result = build_result(request, reply, gallery, count=count,
                                          elapsed_ms=(monotonic() - start) * 1000)
        except TimeoutError:
            result = error_result(request, count, "timeout", status="error")
        except SourceUnavailable:
            result = error_result(request, count, "source_unavailable", status="unavailable")
        except GalleryError as error:
            status = "unavailable" if error.code in (
                "gallery_corrupt", "threshold_required", "engine_mismatch") else "error"
            result = error_result(request, count, error.code, status=status)
        except HomeAssistantError:
            result = error_result(request, count, "source_unavailable", status="unavailable")
        except ValueError as error:
            code = str(error) if str(error) in ("threshold_required",) else "invalid_image"
            result = error_result(request, count, code, status="error")
        except Exception as error:
            from .native import WorkerError
            if isinstance(error, WorkerError):
                result = error_result(request, count, error.code, status="error")
            else:
                _LOGGER.warning("Local scan failed: %s", type(error).__name__)
                result = error_result(request, count, "capture_failed", status="error")
        result["elapsed_ms"] = int((monotonic() - start) * 1000)
        if self.closed:
            raise asyncio.CancelledError
        return result, reply, frame, gallery
    async def capture(self, trigger, params):
        try:
            await asyncio.sleep(params["delay_seconds"])
            if self.engine_mode == "diagnostic" and trigger == "motion":
                params = dict(params, frame_count=1, confirmations=1)
            start = monotonic()
            series_id = uuid4()
            source = resolve(self.hass, self.entry.data["source"])
            count = int(self.latest.get("count", 0)) + 1
            votes = Votes(params["confirmations"])
            baseline = None
            stop = "limit"
            attempted = 0
            next_start = start
            for number in range(1, params["frame_count"]+1):
                if next_start >= start + 15:
                    stop = "deadline"
                    break
                await asyncio.sleep(max(0, next_start - monotonic()))
                if self.closed:
                    raise asyncio.CancelledError
                remaining = start + 15 - monotonic()
                if remaining <= 0 and attempted:
                    stop = "deadline"
                    break
                next_start = monotonic() + params["interval_ms"]/1000
                request = Request(series_id, source or "", number)
                attempted = number
                try:
                    async with asyncio.timeout(remaining):
                        result, reply, frame, gallery = await self._one(request, count, source)
                except TimeoutError:
                    result = error_result(request, count, "timeout", status="error")
                    reply = frame = gallery = None
                    stop = "deadline"
                if gallery is not None:
                    if baseline is None:
                        baseline = gallery
                    elif baseline["generation"] != gallery["generation"]:
                        result = error_result(request, count, "gallery_changed")
                        stop = "gallery_changed"
                        break
                fingerprint = None
                if result["matches"]:
                    fingerprint = await self.hass.async_add_executor_job(
                        lambda data: hashlib.sha256(data).digest(), frame.content)
                confirmed = votes.add(result, fingerprint)
                if self.options["history_enabled"]:
                    try:
                        row = metadata(result, reply, self.options, trigger)
                        row.update(frame_number=request.number, series_options=params)
                        save = allowed(self.options, result["status"], result["unknown_count"])
                        self._queue_history(self.history.write, row, frame.content if save and frame else None)
                    except Exception:
                        self.history_errors += 1
                        _LOGGER.warning("LFR history admission failed")
                if result.get("reason") == "gallery_changed":
                    stop = "gallery_changed"
                    break
                if stop == "deadline" or self.inference is not None:
                    stop = "deadline"
                    break
                if params["early_stop"] and confirmed:
                    stop = "confirmed"
                    break
            if stop != "gallery_changed":
                if attempted > 1 or params["confirmations"] > 1:
                    result = votes.finish()
                if baseline is not None and not await self.gallery_current(baseline):
                    result = error_result(request, count, "gallery_changed")
                    stop = "gallery_changed"
            if self.closed:
                raise asyncio.CancelledError
            result.update(frames_attempted=attempted, stop_reason=stop,
                          elapsed_ms=int((monotonic()-start)*1000))
            if trigger == "motion":
                self.next_motion = monotonic() + 10
            self.latest = result
            if result["status"] in ("recognized", "unknown", "nofaces", "diagnostic_only"):
                self.last_successful_scan = datetime.now(timezone.utc)
            self._publish(result)
            for listener in tuple(self.listeners):
                listener()
            return dict(result)
        finally:
            self.task = None

    def _publish(self, result):
        self.hass.bus.async_fire(DOMAIN + "_scan_completed", dict(result))
        if result["status"] == "recognized":
            for match in result.get("matches", []):
                payload = {
                    "schema_version": 1,
                    "series_id": result["series_id"],
                    "frame_id": result["frame_id"],
                    "request_id": result["request_id"],
                    "source": result["source"],
                    "observed_at": result["observed_at"],
                    "correlation_id": result["correlation_id"],
                    "person_id": match["person_id"],
                    "person_name": match["person_name"],
                    "category_id": match["category_id"],
                    "category_name": match["category_name"],
                    "score": match["score"],
                    "metric": match["metric"],
                    "confirmed_frames": match.get("confirmed_frames", 1),
                }
                for key in ("frame_id", "request_id", "observed_at", "correlation_id"):
                    payload[key] = match.get(key, payload[key])
                self.hass.bus.async_fire(DOMAIN + "_person_recognized", payload)
        if result.get("unknown_count", 0) > 0:
            self.hass.bus.async_fire(DOMAIN + "_unknown_detected", {
                "schema_version": 1,
                "series_id": result["series_id"], "frame_id": result["frame_id"],
                "request_id": result["request_id"], "source": result["source"],
                "observed_at": result["observed_at"], "correlation_id": result["correlation_id"],
                "unknown_count": result["unknown_count"], "faces_count": result["faces_count"],
            })


async def async_setup(hass, config):
    await hass.http.async_register_static_paths([
        StaticPathConfig("/local_face_recognition/preview.js",
                         str(Path(__file__).with_name("preview.js")), False),
        StaticPathConfig("/local_face_recognition/gallery.js",
                         str(Path(__file__).with_name("gallery.js")), False),
    ])
    hass.data.setdefault(DOMAIN, {"entries": set(), "gallery": None,
                                  "gallery_error": None, "ws_registered": False})

    from . import api
    api.async_register_gallery_commands(hass)

    async def scan(call):
        entity = call.data["source"]
        for entry in hass.config_entries.async_entries(DOMAIN):
            if resolve(hass, entry.data["source"]) == entity and getattr(entry, "runtime_data", None) is not None:
                if call.service == "scan_series":
                    return await entry.runtime_data.scan(call.data)
                return await entry.runtime_data.scan()
        raise HomeAssistantError("Source is not configured or loaded")

    from homeassistant.helpers.service import async_register_admin_service
    async_register_admin_service(
        hass, DOMAIN, "scan", scan,
        schema=vol.Schema({vol.Required("source"): cv.entity_id}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass, DOMAIN, "scan_series", scan,
        schema=vol.Schema({vol.Required("source"): cv.entity_id,
                           **{vol.Optional(k): vol.Any(int, float) for k in FIELDS},
                           vol.Optional("early_stop"): bool}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass, entry):
    runtime = entry.runtime_data = Runtime(hass, entry)
    await runtime.async_initialize()
    if runtime.options["history_enabled"]:
        from homeassistant.helpers.event import async_track_time_interval
        entry.async_on_unload(async_track_time_interval(
            hass, runtime.maintain_history, timedelta(hours=1)))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    data = hass.data[DOMAIN]
    if not data["entries"]:
        await panel_custom.async_register_panel(
            hass, "lfr-preview", "lfr-preview", sidebar_title="LFR Preview",
            sidebar_icon="mdi:crop", module_url="/local_face_recognition/preview.js",
            require_admin=True)
        await panel_custom.async_register_panel(
            hass, "lfr-gallery", "lfr-gallery", sidebar_title="LFR Gallery",
            sidebar_icon="mdi:account-group", module_url="/local_face_recognition/gallery.js",
            require_admin=True)
    data["entries"].add(entry.entry_id)
    motion = resolve(hass, entry.options.get("motion"))
    if motion and entry.options.get("automatic"):
        entry.async_on_unload(async_track_state_change_event(hass, [motion], runtime.motion))
    return True


async def async_unload_entry(hass, entry):
    runtime = entry.runtime_data
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await runtime.async_close()
        data = hass.data[DOMAIN]
        data["entries"].discard(entry.entry_id)
        if not data["entries"]:
            frontend.async_remove_panel(hass, "lfr-preview")
            frontend.async_remove_panel(hass, "lfr-gallery")
    return ok


async def async_remove_entry(hass, entry):
    store = History(hass.config.path(".lfr_history"), entry.entry_id, {})
    await hass.async_add_executor_job(store.clear)


async def async_migrate_entry(hass, config_entry):
    if config_entry.version > 2:
        return False
    if config_entry.version == 1:
        options = migrated_options(config_entry.options)
        hass.config_entries.async_update_entry(
            config_entry, data=dict(config_entry.data), options=options, version=2)
        _LOGGER.info("Migrated Local Face Recognition entry %s to version 2",
                     config_entry.entry_id)
    return True
