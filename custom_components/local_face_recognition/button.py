from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Scan(entry)])


class Scan(ButtonEntity):
    def __init__(self, entry):
        self.runtime = entry.runtime_data
        self._attr_unique_id = entry.entry_id + "_scan"
        self._attr_name = "LFR " + entry.title + " scan"

    async def async_press(self):
        result = await self.runtime.scan()
        if result["status"] in ("busy", "unavailable", "error"):
            raise HomeAssistantError(result.get("reason", result["status"]))
