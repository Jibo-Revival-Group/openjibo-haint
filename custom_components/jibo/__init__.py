import aiohttp
import voluptuous as vol
from aiohttp import web
from homeassistant.components import webhook
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
import logging

from .const import CONF_COMMAND_SECRET, CONF_JIBO_IP, CONF_SERVER_MODE, CONF_WEBHOOK_ID, DOMAIN, PLATFORMS, is_beefy_mode
from .camera_stream_client import CameraStreamClient
from .telemetry import JiboTelemetry, JiboActivity
from .media_player import JiboSpeaker
from .local_push import JiboTouch, JiboVision
from .say_targets import resolve_targets
from .settings import JiboSettings
from .speech import async_speak, check_can_speak
from .coordinator import JiboCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_LOGGER = logging.getLogger(__name__)

_SAY_SCHEMA = vol.Schema({
    vol.Required("message"): str,
    vol.Optional("robot"): vol.Any(str, [str]),
})


async def async_setup(hass: HomeAssistant, config: dict):
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry):
    hass.data.setdefault(DOMAIN, {})

    coordinator = JiboCoordinator(hass, entry)
    await coordinator.async_start()

    hass.data[DOMAIN][entry.entry_id] = {
        "jibo_ip": entry.data.get(CONF_JIBO_IP, ""),
        "name": entry.data.get("name", entry.title),
        "coordinator": coordinator,
    }

    if is_beefy_mode(entry.data.get(CONF_SERVER_MODE)) and entry.data.get(CONF_COMMAND_SECRET):
        camera_client = CameraStreamClient(hass, entry)
        hass.data[DOMAIN][entry.entry_id]["camera_stream"] = camera_client
        # An offline robot leaves the entities unavailable rather than failing setup.
        await camera_client.async_refresh()
        telemetry = JiboTelemetry(hass, camera_client, entry)
        hass.data[DOMAIN][entry.entry_id]["telemetry"] = telemetry
        await telemetry.async_refresh()
        activity = JiboActivity(hass, camera_client, entry)
        hass.data[DOMAIN][entry.entry_id]["activity"] = activity
        await activity.async_refresh()
        speaker = JiboSpeaker(hass, camera_client, entry)
        hass.data[DOMAIN][entry.entry_id]["speaker"] = speaker
        await speaker.async_refresh()
        settings = JiboSettings(hass, camera_client, entry)
        hass.data[DOMAIN][entry.entry_id]["settings"] = settings
        await settings.async_refresh()
        for key, push in (("touch", JiboTouch), ("vision", JiboVision)):
            hass.data[DOMAIN][entry.entry_id][key] = push(hass, entry)
            hass.data[DOMAIN][entry.entry_id][key].start()

    webhook_id = entry.data.get(CONF_WEBHOOK_ID)
    if is_beefy_mode(entry.data.get(CONF_SERVER_MODE)) and webhook_id:
        webhook.async_register(
            hass,
            DOMAIN,
            "Jibo",
            webhook_id,
            _handle_robot_webhook,
            local_only=True,
        )

    if not hass.services.has_service(DOMAIN, "say"):
        async def handle_say(call: ServiceCall):
            message = call.data["message"]
            robot_filter = call.data.get("robot")

            try:
                selected = resolve_targets(hass.data[DOMAIN], robot_filter, dr.async_get(hass))
            except ValueError as error:
                raise HomeAssistantError(str(error)) from None
            targets = list(dict.fromkeys(data["jibo_ip"] for data in selected if data.get("jibo_ip")))

            if not targets:
                names = ", ".join(d["name"] for d in hass.data[DOMAIN].values())
                raise HomeAssistantError(f"No Jibo matches {robot_filter!r}. Configured robots: {names}")
            for data in hass.data[DOMAIN].values():
                if data.get("jibo_ip") in targets:
                    check_can_speak(data)
            await async_speak(hass, targets, message)

        hass.services.async_register(DOMAIN, "say", handle_say, schema=_SAY_SCHEMA)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _handle_robot_webhook(hass: HomeAssistant, webhook_id: str, request: web.Request):
    coordinator = None
    for data in hass.data.get(DOMAIN, {}).values():
        if not isinstance(data, dict):
            continue
        candidate = data.get("coordinator")
        if candidate and candidate.entry.data.get(CONF_WEBHOOK_ID) == webhook_id:
            coordinator = candidate
            break

    if coordinator is None:
        return web.Response(status=404, text="unknown webhook")

    try:
        payload = await request.json()
    except (ValueError, aiohttp.ContentTypeError):
        return web.json_response({"status": "error", "message": "invalid_json"}, status=400)
    if not isinstance(payload, dict):
        return web.json_response({"status": "error", "message": "invalid_json"}, status=400)

    result = await coordinator.async_handle_local_request(payload)
    status = 401 if result.get("message") == "auth_failed" else 200
    return web.json_response(result, status=status)


async def async_unload_entry(hass: HomeAssistant, entry):
    webhook_id = entry.data.get(CONF_WEBHOOK_ID)
    if webhook_id:
        webhook.async_unregister(hass, webhook_id)

    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unloaded:
        entry_data = hass.data[DOMAIN].pop(entry.entry_id, None)
        if entry_data and (telemetry := entry_data.get("telemetry")):
            await telemetry.async_shutdown()
        if entry_data and (activity := entry_data.get("activity")):
            await activity.async_shutdown()
        if entry_data and (speaker := entry_data.get("speaker")):
            await speaker.async_shutdown()
        for key in ("settings", "touch", "vision"):
            if entry_data and (coordinator := entry_data.get(key)):
                await coordinator.async_shutdown()
        if entry_data and (camera_client := entry_data.get("camera_stream")):
            await camera_client.async_close()
        if entry_data and (coordinator := entry_data.get("coordinator")):
            await coordinator.async_shutdown()

        if not hass.data[DOMAIN]:
            hass.services.async_remove(DOMAIN, "say")

    return unloaded
