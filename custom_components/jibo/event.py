"""A touch on Jibo's head, as an event for automations."""

from homeassistant.components.event import EventEntity
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    if (touch := data.get("touch")) is not None:
        async_add_entities([JiboHeadTouch(touch, entry, data["name"])])


class JiboHeadTouch(CoordinatorEntity, EventEntity):
    _attr_has_entity_name = True
    _attr_name = "Head Touch"
    _attr_icon = "mdi:hand-wave"
    _attr_event_types = ["touched", "released"]

    def __init__(self, touch, entry, name) -> None:
        super().__init__(touch)
        self._attr_unique_id = f"{entry.entry_id}_head_touch_event"
        self._touched = touch.data
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)}, "name": name,
            "manufacturer": "Jibo Inc.", "model": "Jibo",
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        touched = self.coordinator.data if self.coordinator.last_update_success else None
        # The first message after connecting only says how things are.
        if touched is not None and self._touched is not None and touched != self._touched:
            self._trigger_event("touched" if touched else "released")
        self._touched = touched
        self.async_write_ha_state()
