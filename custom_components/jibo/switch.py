"""Captions and automatic updates."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

SWITCHES = (
    ("captions", "Captions", "mdi:closed-caption"),
    ("auto-update", "Automatic Updates", "mdi:update"),
)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    if (settings := data.get("settings")) is not None:
        async_add_entities([JiboSettingSwitch(settings, entry, data["name"], *switch) for switch in SWITCHES])


class JiboSettingSwitch(CoordinatorEntity, SwitchEntity):
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, settings, entry, name, key, label, icon) -> None:
        super().__init__(settings)
        self._key = key
        self._attr_unique_id = f"{entry.entry_id}_{key.replace('-', '_')}"
        self._attr_name = label
        self._attr_icon = icon
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)}, "name": name,
            "manufacturer": "Jibo Inc.", "model": "Jibo",
        }

    @property
    def is_on(self):
        value = (self.coordinator.data or {}).get(self._key, {}).get("enabled")
        return value if isinstance(value, bool) else None

    @property
    def available(self):
        return bool(self.coordinator.last_update_success and self.is_on is not None)

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set(self._key, {"enabled": True})

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set(self._key, {"enabled": False})
