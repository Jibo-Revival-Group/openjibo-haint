"""When Jibo wakes up in the morning."""

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    if (settings := data.get("settings")) is not None:
        async_add_entities([JiboWakeTime(settings, entry, data["name"])])


class JiboWakeTime(CoordinatorEntity, TimeEntity):
    _attr_has_entity_name = True
    _attr_name = "Wake-up Time"
    _attr_icon = "mdi:weather-sunset-up"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, settings, entry, name) -> None:
        super().__init__(settings)
        self._attr_unique_id = f"{entry.entry_id}_wake_time"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)}, "name": name,
            "manufacturer": "Jibo Inc.", "model": "Jibo",
        }

    @property
    def native_value(self):
        try:
            return time.fromisoformat((self.coordinator.data or {})["wake-time"]["time"])
        except (KeyError, TypeError, ValueError):
            return None

    @property
    def available(self):
        return bool(self.coordinator.last_update_success and self.native_value is not None)

    async def async_set_value(self, value: time) -> None:
        if not time(2) <= value <= time(11):
            raise HomeAssistantError("Jibo can wake up between 2:00 and 11:00")
        await self.coordinator.async_set("wake-time", {"time": value.strftime("%H:%M")})
