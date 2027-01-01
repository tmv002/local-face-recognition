"""Source, motion and local recognition prototype options."""

import probatio as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, selector

from . import DOMAIN, resolve
from .series import FIELDS
from .history import FLAGS, LIMITS
from .settings import (
    CATEGORY_NAMES, DEFAULT_ROI, DETECTOR_SIDES, ENGINE_MODES, WORKER_MODES,
    effective_options, parse_form,
)


def _number_selector(step=0.1, minimum=0, maximum=100):
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=minimum, max=maximum, step=step, mode="box"))


def schema(options, source=False):
    current = effective_options(options)
    roi = current["roi"]
    fields = {}
    if source:
        fields[vol.Required("source")] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["camera", "image"]))
    fields[vol.Optional("motion")] = selector.EntitySelector(
        selector.EntitySelectorConfig(domain=["binary_sensor", "input_boolean"]))
    fields[vol.Required("automatic", default=current["automatic"])] = selector.BooleanSelector()
    fields[vol.Optional("engine_mode", default=current["engine_mode"])] = vol.In(ENGINE_MODES)
    fields[vol.Optional("detector_side", default=current["detector_side"])] = vol.In(DETECTOR_SIDES)
    fields[vol.Optional("mode", default=current["mode"])] = vol.In(WORKER_MODES)
    for key, fallback in (("roi_left", roi["left"]), ("roi_top", roi["top"]),
                          ("roi_right", roi["right"]), ("roi_bottom", roi["bottom"])):
        fields[vol.Optional(key, default=fallback)] = _number_selector()
    if current["threshold"] is not None:
        fields[vol.Optional("threshold", default=current["threshold"])] = _number_selector(
            step=0.01, minimum=0, maximum=1)
    else:
        fields[vol.Optional("threshold")] = _number_selector(step=0.01, minimum=0, maximum=1)
    fields[vol.Optional("margin", default=current["margin"])] = _number_selector(
        step=0.01, minimum=0, maximum=1)
    for key, (_, low, high, step) in FIELDS.items():
        fields[vol.Optional(key, default=current[key])] = _number_selector(step, low, high)
    for key in (*FLAGS, "early_stop"):
        fields[vol.Optional(key, default=current[key])] = selector.BooleanSelector()
    for key, (_, maximum) in LIMITS.items():
        fields[vol.Optional(key, default=current[key])] = _number_selector(1, 1, maximum)
    return vol.Schema(fields)


def identity(hass, entity):
    item = er.async_get(hass).async_get(entity)
    return item.id if item else entity


def validate_options(hass, data, current=None):
    parsed, errors = parse_form(data)
    motion = data.get("motion")
    automatic = bool(data.get("automatic") and motion)
    if motion and (not motion.startswith(("binary_sensor.", "input_boolean."))
                   or hass.states.get(motion) is None):
        errors["base"] = "invalid_motion"
    if data.get("automatic") and not motion:
        errors["base"] = "invalid_motion"
    options = {
        **parsed,
        "motion": identity(hass, motion) if motion else None,
        "automatic": automatic,
    }
    return options, errors


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Options()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            entity = user_input["source"]
            opts, errors = validate_options(self.hass, user_input)
            if not entity.startswith(("camera.", "image.")) or not self.hass.states.get(entity):
                errors["base"] = "invalid_source"
            if not errors:
                key = identity(self.hass, entity)
                await self.async_set_unique_id(key)
                self._abort_if_unique_id_configured()
                if any(resolve(self.hass, e.data["source"]) == entity for e in self._async_current_entries()):
                    return self.async_abort(reason="already_configured")
                return self.async_create_entry(title=entity, data={"source": key}, options=opts)
        return self.async_show_form(step_id="user", data_schema=schema({}, True), errors=errors)


class Options(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        errors = {}
        current = effective_options(self.config_entry.options)
        if user_input is not None:
            opts, errors = validate_options(self.hass, user_input, current)
            if not errors:
                return self.async_create_entry(title="", data=opts)
        suggested = {"motion": resolve(self.hass, current.get("motion"))}
        if current["threshold"] is None:
            suggested["threshold"] = None
        return self.async_show_form(
            step_id="init", errors=errors,
            data_schema=self.add_suggested_values_to_schema(schema(current), suggested))
