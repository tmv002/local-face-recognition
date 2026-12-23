"""Select an existing HA source and opt in to motion."""
import probatio as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, selector

from . import DOMAIN, resolve


def schema(options, source=False):
    fields = {}
    if source:
        fields[vol.Required("source")] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["camera", "image"]))
    fields[vol.Optional("motion")] = selector.EntitySelector(
        selector.EntitySelectorConfig(domain=["binary_sensor", "input_boolean"]))
    fields[vol.Required("automatic", default=options.get("automatic", False))] = selector.BooleanSelector()
    return vol.Schema(fields)


def identity(hass, entity):
    item = er.async_get(hass).async_get(entity)
    return item.id if item else entity


def options(hass, data):
    motion = data.get("motion")
    if data["automatic"] and not motion:
        return None
    if motion and (not motion.startswith(("binary_sensor.", "input_boolean."))
                   or hass.states.get(motion) is None):
        return None
    return {"motion": identity(hass, motion) if motion else None, "automatic": data["automatic"]}


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Options()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            entity = user_input["source"]
            opts = options(self.hass, user_input)
            if not entity.startswith(("camera.", "image.")) or not self.hass.states.get(entity):
                errors["base"] = "invalid_source"
            elif opts is None:
                errors["base"] = "invalid_motion"
            else:
                key = identity(self.hass, entity)
                await self.async_set_unique_id(key)
                self._abort_if_unique_id_configured()
                if any(resolve(self.hass, e.data["source"]) == entity for e in self._async_current_entries()):
                    return self.async_abort(reason="already_configured")
                return self.async_create_entry(title=entity, data={"source":key}, options=opts)
        return self.async_show_form(step_id="user",data_schema=schema({}, True),errors=errors)


class Options(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            opts = options(self.hass, user_input)
            if opts is not None:
                return self.async_create_entry(title="",data=opts)
            errors["base"] = "invalid_motion"
        current = self.config_entry.options
        suggested = {"motion":resolve(self.hass, current.get("motion"))}
        return self.async_show_form(step_id="init",errors=errors,
            data_schema=self.add_suggested_values_to_schema(schema(current),suggested))
