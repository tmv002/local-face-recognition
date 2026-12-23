from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Status(entry)])


class Status(SensorEntity):
    _attr_should_poll = False

    def __init__(self,entry):
        self.runtime = entry.runtime_data
        self._attr_unique_id = entry.entry_id+"_status"
        self._attr_name = "LFR "+entry.title+" status"

    async def async_added_to_hass(self):
        self.runtime.listeners.add(self.refresh)
        self.async_on_remove(lambda: self.runtime.listeners.discard(self.refresh))

    @callback
    def refresh(self):
        self.async_write_ha_state()

    @property
    def native_value(self):
        return self.runtime.latest["status"]

    @property
    def extra_state_attributes(self):
        return {k:v for k,v in self.runtime.latest.items() if k!="status"}
