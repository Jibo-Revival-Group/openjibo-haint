"""Send a message to Jibo and he says it."""

from homeassistant.components.notify import NotifyEntity
from homeassistant.exceptions import HomeAssistantError

from .const import CONF_JIBO_IP, DOMAIN
from .speech import async_speak, check_can_speak


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    if entry.data.get(CONF_JIBO_IP):
        async_add_entities([JiboSpeakEntity(entry, hass.data[DOMAIN][entry.entry_id])])


class JiboSpeakEntity(NotifyEntity):
    _attr_has_entity_name = True
    _attr_name = "Speak"
    _attr_icon = "mdi:account-voice"

    def __init__(self, entry, data) -> None:
        self._entry = entry
        self._data = data
        self._attr_unique_id = f"{entry.entry_id}_speak"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)}, "name": data["name"],
            "manufacturer": "Jibo Inc.", "model": "Jibo",
        }

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        # Read on every message: the robot reports a new address by himself.
        address = self._entry.data.get(CONF_JIBO_IP)
        if not address:
            raise HomeAssistantError("Jibo's local address is unavailable")
        check_can_speak(self._data)
        await async_speak(self.hass, [address], f"{title}. {message}" if title else message)
