"""Diagnostics to attach to an issue, without the pairing password, addresses or robot name."""

from homeassistant.components.diagnostics import async_redact_data

from .const import (
    CONF_COMMAND_SECRET, CONF_INSTANCE_ID, CONF_JIBO_FRIENDLY_NAME, CONF_JIBO_IP, CONF_LINK_ID,
    CONF_SERVER_URL, CONF_WEBHOOK_ID, DOMAIN,
)

TO_REDACT = {
    CONF_COMMAND_SECRET, CONF_INSTANCE_ID, CONF_JIBO_FRIENDLY_NAME, CONF_JIBO_IP, CONF_LINK_ID,
    CONF_SERVER_URL, CONF_WEBHOOK_ID, "name", "title", "artist", "url",
}


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    data = hass.data[DOMAIN][entry.entry_id]
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "robot": {
            part: {"last_update_success": data[part].last_update_success, "data": async_redact_data(data[part].data or {}, TO_REDACT)}
            for part in ("camera_stream", "telemetry", "activity", "speaker", "settings") if part in data
        },
    }
