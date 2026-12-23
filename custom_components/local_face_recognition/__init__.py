"""One runtime per source. No files, names, network endpoints or frame history."""
import asyncio
from time import monotonic

import probatio as vol
from pathlib import Path
from homeassistant.components import camera, image, frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from uuid import uuid4
from .engine import Diagnostic, Request, validate
from .frames import rising

DOMAIN = "local_face_recognition"
PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def resolve(hass, key):
    if not key or "." in key:
        return key
    entry = er.async_get(hass).async_get(key)
    return entry.entity_id if entry else None


class Runtime:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.latest = {"status":"idle","count":0}
        self.engine = Diagnostic()
        self.listeners = set()
        self.task = None
        self.closed = False

    @callback
    def motion(self, event):
        before, after = event.data["old_state"], event.data["new_state"]
        if before and after and rising(before.state, after.state) and not self.closed and not self.task:
            self.task = self.entry.async_create_task(self.hass, self.capture(2), "motion capture")

    async def scan(self):
        if self.closed or self.task:
            return {"status":"busy"}
        self.task = self.entry.async_create_task(self.hass, self.capture(0), "manual capture")
        return await self.task

    async def capture(self, delay):
        try:
            await asyncio.sleep(delay)
            start = monotonic()
            source = resolve(self.hass,self.entry.data["source"])
            request = Request(uuid4(), source, 1)
            result = {**request.metadata(), "schema_version":1, "status":"error","count":self.latest["count"]+1}
            try:
                if not source or not self.hass.states.get(source) or self.hass.states.get(source).state in ("unknown","unavailable"):
                    raise HomeAssistantError()
                adapter = camera if source.startswith("camera.") else image
                async with asyncio.timeout(5):
                    frame = await adapter.async_get_image(self.hass,source,timeout=5)
                    reply = await self.hass.async_add_executor_job(self.engine.process,request,frame.content)
                    validate(request, reply)
                    if not reply.diagnostic:
                        raise ValueError("unsupported engine")
                result.update(status="diagnostic_only",width=reply.width,height=reply.height)
            except TimeoutError:
                result["reason"] = "timeout"
            except HomeAssistantError:
                result["reason"] = "source_unavailable"
            except Exception:
                result["reason"] = "capture_failed"
            result["elapsed_ms"] = int((monotonic()-start)*1000)
            if self.closed:
                raise asyncio.CancelledError
            self.latest = result
            self.hass.bus.async_fire(DOMAIN + "_scan_completed", dict(result))
            for listener in tuple(self.listeners):
                listener()
            return dict(result)
        finally:
            self.task = None


async def async_setup(hass, config):
    await hass.http.async_register_static_paths([
        StaticPathConfig("/local_face_recognition/preview.js",str(Path(__file__).with_name("preview.js")),False)
    ])
    hass.data[DOMAIN] = set()

    async def scan(call):
        entity = call.data["source"]
        for entry in hass.config_entries.async_entries(DOMAIN):
            if resolve(hass,entry.data["source"])==entity and hasattr(entry,"runtime_data"):
                return await entry.runtime_data.scan()
        raise HomeAssistantError("Source is not configured or loaded")

    from homeassistant.helpers.service import async_register_admin_service
    async_register_admin_service(hass, DOMAIN, "scan", scan,
        schema=vol.Schema({vol.Required("source"):cv.entity_id}),
        supports_response=SupportsResponse.OPTIONAL)
    return True


async def async_setup_entry(hass, entry):
    runtime = entry.runtime_data = Runtime(hass,entry)
    await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
    if not hass.data[DOMAIN]:
        await panel_custom.async_register_panel(hass,"lfr-preview","lfr-preview",
            sidebar_title="LFR Preview",sidebar_icon="mdi:crop",
            module_url="/local_face_recognition/preview.js",require_admin=True)
    hass.data[DOMAIN].add(entry.entry_id)
    motion = resolve(hass,entry.options.get("motion"))
    if motion and entry.options.get("automatic"):
        entry.async_on_unload(async_track_state_change_event(hass,[motion],runtime.motion))
    return True


async def async_unload_entry(hass, entry):
    runtime = entry.runtime_data
    runtime.closed = True
    if runtime.task:
        runtime.task.cancel()
        await asyncio.gather(runtime.task,return_exceptions=True)
    ok = await hass.config_entries.async_unload_platforms(entry,PLATFORMS)
    if ok:
        hass.data[DOMAIN].discard(entry.entry_id)
        if not hass.data[DOMAIN]:
            frontend.async_remove_panel(hass,"lfr-preview")
    runtime.closed = ok
    return ok
