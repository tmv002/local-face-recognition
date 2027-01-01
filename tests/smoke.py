"""Integration smoke loaded only inside the isolated CI container."""
import asyncio
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import callback

DOMAIN = "local_face_recognition"


class Connection:
    def __init__(self, admin=True):
        self.user = SimpleNamespace(is_admin=admin)
        self.result = None
        self.error = None

    def send_result(self, message_id, data):
        self.result = (message_id, data)

    def send_error(self, message_id, code, message):
        self.error = (message_id, code, message)


async def async_setup(hass, config):
    @callback
    def start(event):
        hass.async_create_task(exercise(hass))
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, start)
    return True


async def exercise(hass):
    from homeassistant.components import camera, image
    from homeassistant.config_entries import SOURCE_USER
    from homeassistant.data_entry_flow import FlowResultType
    import importlib
    integration = importlib.import_module("custom_components.local_face_recognition")
    api = importlib.import_module("custom_components.local_face_recognition.api")
    async_migrate_entry = integration.async_migrate_entry
    migrated_options = importlib.import_module(
        "custom_components.local_face_recognition.settings").migrated_options

    buf = BytesIO()
    Image.new("RGB", (640, 480)).save(buf, "JPEG")
    trigger = "input_boolean.fixture"
    hass.states.async_set(trigger, "off")
    for kind, adapter in (("camera", camera), ("image", image)):
        source = kind + ".fixture"
        hass.states.async_set(source, "idle")

        async def setup():
            form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
            assert form["type"] == FlowResultType.FORM, form
            return await hass.config_entries.flow.async_configure(form["flow_id"], {
                "source": source, "motion": trigger, "automatic": True,
            })

        with patch.object(adapter, "async_get_image", new=AsyncMock(
                return_value=SimpleNamespace(content=buf.getvalue()))) as get:
            result = await setup()
            assert result["type"] == FlowResultType.CREATE_ENTRY, result
            entry = result["result"]
            assert entry.version == 2, entry.version
            assert (await setup())["type"] == FlowResultType.ABORT
            assert get.await_count == 0

            async def scan():
                return await hass.services.async_call(DOMAIN, "scan", {"source": source},
                                                      blocking=True, return_response=True)

            events = []
            recognized = []
            unknown = []

            @callback
            def record(event):
                events.append(event.data)

            @callback
            def record_person(event):
                recognized.append(event.data)

            @callback
            def record_unknown(event):
                unknown.append(event.data)

            unsubscribe = hass.bus.async_listen(DOMAIN + "_scan_completed", record)
            unsub_person = hass.bus.async_listen(DOMAIN + "_person_recognized", record_person)
            unsub_unknown = hass.bus.async_listen(DOMAIN + "_unknown_detected", record_unknown)
            reply = await scan()
            assert reply["status"] == "diagnostic_only" and reply["width"] == 640, reply
            assert reply["faces_count"] == 0 and reply["matches"] == [], reply
            assert reply["correlation_id"] == reply["request_id"]
            await asyncio.sleep(0.05)
            status_states = [state for state in hass.states.async_all("sensor")
                             if state.entity_id.startswith("sensor.lfr_" + kind + "_fixture")]
            assert any(state.state == "diagnostic_only" for state in status_states), status_states
            hass.states.async_set(trigger, "on")
            await asyncio.sleep(2.5)
            assert get.await_count == 2 and entry.runtime_data.latest["count"] == 2
            hass.states.async_set(trigger, "on", {"test": 1})
            await asyncio.sleep(0.1)
            assert not entry.runtime_data.task
            get.return_value = SimpleNamespace(content=b"invalid")
            failed = await scan()
            assert failed["status"] == "error" and failed["reason"] == "invalid_image", failed
            assert failed["person_name"] is None and failed["matches"] == []
            await asyncio.sleep(0.1)
            assert len(events) == 3 and events[0] == reply and events[-1]["status"] == "error", events
            assert recognized == [] and unknown == []
            for key in ("series_id", "frame_id", "request_id"):
                assert len({event[key] for event in events}) == 3

            # Source unavailable is an explicit status and clears any previous result.
            get.return_value = SimpleNamespace(content=buf.getvalue())
            hass.states.async_set(source, "unavailable")
            unavailable = await scan()
            assert unavailable["status"] == "unavailable", unavailable
            assert unavailable["reason"] == "source_unavailable", unavailable
            assert unavailable["person_name"] is None
            hass.states.async_set(source, "idle")

            await asyncio.sleep(0.1)
            total = len(events)
            burst = asyncio.create_task(hass.services.async_call(DOMAIN, "scan_series",
                {"source":source, "delay_seconds":0, "frame_count":3, "interval_ms":100},
                blocking=True, return_response=True))
            await asyncio.sleep(0.05)
            assert (await scan())["status"] == "busy"
            summary = await burst
            await asyncio.sleep(0.1)
            assert summary["frames_attempted"] == 3 and get.await_count == 6
            assert len(events) == total + 1 and summary["stop_reason"] == "limit"
            # Options flow validates ROI/threshold fields and persists new prototype settings.
            opt = await hass.config_entries.options.async_init(entry.entry_id)
            assert opt["type"] == FlowResultType.FORM
            bad = await hass.config_entries.options.async_configure(opt["flow_id"], {
                "automatic": True, "motion": trigger,
                "roi_left": 80, "roi_right": 20,
            })
            assert bad["type"] == FlowResultType.FORM and bad["errors"], bad
            opt = await hass.config_entries.options.async_init(entry.entry_id)
            saved = await hass.config_entries.options.async_configure(opt["flow_id"], {
                "automatic": True, "motion": trigger, "engine_mode": "diagnostic",
                "detector_side": "1280", "mode": "performance",
                "roi_left": 10, "roi_top": 10, "roi_right": 90, "roi_bottom": 90,
                "margin": 0.05, "history_enabled": True,
            })
            assert saved["type"] == FlowResultType.CREATE_ENTRY, saved
            await hass.async_block_till_done()
            assert await hass.config_entries.async_reload(entry.entry_id)
            assert entry.runtime_data.options["detector_side"] == "1280"
            assert entry.runtime_data.options["mode"] == "performance"
            assert entry.runtime_data.options["roi"] == {
                "left": 10.0, "top": 10.0, "right": 90.0, "bottom": 90.0}
            assert entry.runtime_data.options["margin"] == 0.05
            assert entry.runtime_data.options["threshold"] is None

            runtime = entry.runtime_data
            assert runtime.options["history_enabled"]
            runtime._queue_history(runtime.history.write, {"correlation_id": "sample",
                "status": "nofaces", "unknown_count": 0}, None)
            await hass.async_block_till_done()
            history_conn = Connection()
            await api.handle_history(hass, history_conn, {"id": 52, "entry_id": entry.entry_id})
            assert history_conn.result[1]["rows"][0]["correlation_id"] == "sample"
            assert not history_conn.result[1]["rows"][0]["photo"]
            # Legacy v1 entry data migrates to v2 without changing source or motion identity.
            legacy = migrated_options({"motion": trigger, "automatic": True})
            assert legacy["engine_mode"] == "diagnostic" and legacy["threshold"] is None
            hass.config_entries.async_update_entry(
                entry, version=1, options={"motion": trigger, "automatic": True})
            assert await async_migrate_entry(hass, entry)
            assert entry.version == 2
            assert entry.options["detector_side"] == "640"
            assert entry.options["roi"]["right"] == 100.0
            assert entry.options["motion"] == trigger

            # Gallery websocket handlers are administrator-only and persist outside the component.
            conn = Connection(admin=True)
            msg = {"id": 1}
            await api.handle_list(hass, conn, msg)
            assert conn.result and conn.result[1]["people"] == [], conn.result
            await api.handle_create_person(hass, conn, {
                "id": 2, "name": "Synthetic One", "category_id": "known"})
            assert conn.result and conn.result[1]["person"]["name"] == "Synthetic One"
            person = conn.result[1]["person"]
            await api.handle_list(hass, conn, {"id": 3})
            assert len(conn.result[1]["people"]) == 1
            assert "vector" not in str(conn.result[1])
            await api.handle_update_person(hass, conn, {
                "id": 4, "person_id": person["person_id"], "enabled": False,
                "category_id": "well_known"})
            assert conn.result[1]["person"]["enabled"] is False
            await api.handle_delete_person(hass, conn, {
                "id": 5, "person_id": person["person_id"]})
            assert conn.result[1]["deleted"] == person["person_id"]
            await api.handle_list(hass, conn, {"id": 6})
            assert conn.result[1]["people"] == []
            gallery_path = Path(hass.config.path(".storage/local_face_recognition/gallery.json"))
            assert gallery_path.is_file()
            assert "custom_components" not in gallery_path.as_posix()
            # Without the private runtime, adding a reference fails explicitly.
            await api.handle_create_person(hass, conn, {
                "id": 7, "name": "Needs Runtime", "category_id": "known"})
            person = conn.result[1]["person"]
            import base64
            conn.error = None
            await api.handle_add_reference(hass, conn, {
                "id": 8, "person_id": person["person_id"],
                "image_base64": base64.b64encode(buf.getvalue()).decode("ascii")})
            assert conn.error and conn.error[1] == "runtime_missing", conn.error
            conn.error = None
            await api.handle_add_reference(hass, conn, {
                "id": 9, "person_id": person["person_id"], "image_base64": "not-base64!"})
            assert conn.error and conn.error[1] == "invalid_image", conn.error
            await api.handle_delete_person(hass, conn, {
                "id": 10, "person_id": person["person_id"]})
            assert conn.result[1]["deleted"] == person["person_id"]
            denied = Connection(admin=False)
            await api.handle_list(hass, denied, {"id": 11})
            assert denied.error and denied.error[1] == "unauthorized", denied.error

            for handler in (api.handle_history, api.handle_history_sources, api.handle_sources, api.handle_test, api.handle_add_reference):
                denied = Connection(admin=False)
                await handler(hass, denied, {"id": 12})
                assert denied.error[1] == "unauthorized"

            # A failed platform unload must leave the old entry usable.
            runtime = integration.Runtime(hass, entry)
            fake_entry = SimpleNamespace(runtime_data=runtime)
            with patch.object(type(hass.config_entries), "async_unload_platforms",
                              new=AsyncMock(return_value=False)):
                assert not await integration.async_unload_entry(hass, fake_entry)
                assert not runtime.closed

            # Cancellation cannot mark a running executor job as free.
            pending = asyncio.get_running_loop().create_future()
            runtime.engine = SimpleNamespace(process=lambda: None)
            with patch.object(runtime, "_gallery_document", new=AsyncMock(return_value={})), \
                    patch.object(type(hass), "async_add_executor_job", return_value=pending):
                task = asyncio.create_task(runtime._native_reply(None, b""))
                await asyncio.sleep(0)
                assert runtime.busy
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                assert not pending.cancelled() and runtime.busy
                assert (await runtime.scan())["status"] == "busy"
                pending.set_exception(ValueError("late"))
                await asyncio.sleep(0)
                assert not runtime.busy

            unsubscribe()
            unsub_person()
            unsub_unknown()
            await hass.config_entries.async_remove(entry.entry_id)
            hass.states.async_set(trigger, "off")
            hass.states.async_set(trigger, "on")
            await asyncio.sleep(2.5)
            assert get.await_count == 6
            hass.states.async_set(trigger, "off")
    await hass.async_add_executor_job(Path("/config/passed").touch)
