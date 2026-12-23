"""Temporary integration loaded only inside the isolated CI container."""
import asyncio
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import callback

DOMAIN = "local_face_recognition"


async def async_setup(hass, config):
    @callback
    def start(event):
        hass.async_create_task(exercise(hass))
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED,start)
    return True


async def exercise(hass):
    from homeassistant.components import camera, image
    from homeassistant.config_entries import SOURCE_USER
    from homeassistant.data_entry_flow import FlowResultType

    buf = BytesIO()
    Image.new("RGB",(640,480)).save(buf,"JPEG")
    trigger = "input_boolean.fixture"
    hass.states.async_set(trigger,"off")
    for kind, adapter in (("camera",camera),("image",image)):
        source = kind+".fixture"
        hass.states.async_set(source,"idle")
        async def setup():
            form = await hass.config_entries.flow.async_init(DOMAIN,context={"source":SOURCE_USER})
            assert form["type"]==FlowResultType.FORM,form
            return await hass.config_entries.flow.async_configure(form["flow_id"],
                {"source":source,"motion":trigger,"automatic":True})
        with patch.object(adapter,"async_get_image",new=AsyncMock(
                return_value=SimpleNamespace(content=buf.getvalue()))) as get:
            result = await setup()
            assert result["type"]==FlowResultType.CREATE_ENTRY,result
            entry = result["result"]
            assert (await setup())["type"]==FlowResultType.ABORT
            assert get.await_count==0
            async def scan():
                return await hass.services.async_call(DOMAIN,"scan",{"source":source},
                    blocking=True,return_response=True)
            events = []
            from homeassistant.core import callback
            @callback
            def record(event):
                events.append(event.data)
            unsubscribe = hass.bus.async_listen(DOMAIN+"_scan_completed",record)
            reply = await scan()
            assert reply["status"]=="diagnostic_only" and reply["width"]==640,reply
            hass.states.async_set(trigger,"on")
            await asyncio.sleep(2.5)
            assert get.await_count==2 and entry.runtime_data.latest["count"]==2
            hass.states.async_set(trigger,"on",{"test":1})
            await asyncio.sleep(0.1)
            assert not entry.runtime_data.task
            get.return_value = SimpleNamespace(content=b"invalid")
            assert (await scan())["status"]=="error"
            await asyncio.sleep(0.1)
            unsubscribe()
            assert len(events)==3 and events[0]==reply and events[-1]["status"]=="error", events
            for key in ("series_id","frame_id","request_id"):
                assert len({event[key] for event in events})==3
            opt = await hass.config_entries.options.async_init(entry.entry_id)
            assert opt["type"]==FlowResultType.FORM
            saved = await hass.config_entries.options.async_configure(opt["flow_id"],{"automatic":False})
            assert saved["type"]==FlowResultType.CREATE_ENTRY
            await hass.async_block_till_done()
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.config_entries.async_remove(entry.entry_id)
            hass.states.async_set(trigger,"off")
            hass.states.async_set(trigger,"on")
            await asyncio.sleep(2.5)
            assert get.await_count==3
            hass.states.async_set(trigger,"off")
    await hass.async_add_executor_job(Path("/config/passed").touch)
