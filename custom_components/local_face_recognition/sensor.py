from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Status(entry), Person(entry), Faces(entry),
                        ProcessingTime(entry), LastSuccessful(entry)])


class Base(SensorEntity):
    _attr_should_poll = False
    suffix = "status"

    def __init__(self, entry):
        self.runtime = entry.runtime_data
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{self.suffix}"
        self._attr_name = f"LFR {entry.title} {self.suffix.replace('_', ' ')}"

    async def async_added_to_hass(self):
        self.runtime.listeners.add(self.refresh)
        self.async_on_remove(lambda: self.runtime.listeners.discard(self.refresh))

    @callback
    def refresh(self):
        self.async_write_ha_state()


class Status(Base):
    suffix = "status"

    @property
    def native_value(self):
        return self.runtime.latest.get("status")

    @property
    def extra_state_attributes(self):
        latest = self.runtime.latest
        return {
            "count": latest.get("count"),
            "source": latest.get("source"),
            "series_id": latest.get("series_id"),
            "frames_attempted": latest.get("frames_attempted"),
            "stop_reason": latest.get("stop_reason"),
            "correlation_id": latest.get("correlation_id"),
            "faces_count": latest.get("faces_count", 0),
            "unknown_count": latest.get("unknown_count", 0),
            "elapsed_ms": latest.get("elapsed_ms"),
            "reason": latest.get("reason"),
            "engine_mode": self.runtime.engine_mode,
            "engine_status": self.runtime.engine_status,
            "detector_side": self.runtime.options["detector_side"],
            "mode": self.runtime.options["mode"],
            "roi": dict(self.runtime.options["roi"]),
            "threshold_configured": self.runtime.options["threshold"] is not None,
            "margin": self.runtime.options["margin"],
            "history_errors": self.runtime.history_errors,
            "runtime_reason": self.runtime.runtime_error,
        }


class Person(Base):
    suffix = "last_person"

    @property
    def native_value(self):
        return self.runtime.latest.get("person_name")

    @property
    def extra_state_attributes(self):
        latest = self.runtime.latest
        return {
            "category_id": latest.get("category_id"),
            "category_name": latest.get("category_name"),
            "score": latest.get("score"),
            "metric": latest.get("metric"),
            "matches": latest.get("matches", []),
            "series_id": latest.get("series_id"),
            "frames_attempted": latest.get("frames_attempted"),
            "stop_reason": latest.get("stop_reason"),
            "correlation_id": latest.get("correlation_id"),
        }


class Faces(Base):
    suffix = "faces_count"

    @property
    def native_value(self):
        return self.runtime.latest.get("faces_count", 0)

    @property
    def extra_state_attributes(self):
        latest = self.runtime.latest
        return {
            "unknown_count": latest.get("unknown_count", 0),
            "series_id": latest.get("series_id"),
            "frames_attempted": latest.get("frames_attempted"),
            "stop_reason": latest.get("stop_reason"),
            "correlation_id": latest.get("correlation_id"),
        }


class ProcessingTime(Base):
    suffix = "processing_time"
    _attr_native_unit_of_measurement = "ms"

    @property
    def native_value(self):
        return self.runtime.latest.get("elapsed_ms")


class LastSuccessful(Base):
    suffix = "last_successful_scan"
    _attr_icon = "mdi:clock-check"

    @property
    def native_value(self):
        value = self.runtime.last_successful_scan
        return value.isoformat() if value is not None else None
