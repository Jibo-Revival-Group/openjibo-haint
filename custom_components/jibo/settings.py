"""The few BEacon settings that are useful in automations, and the robot's software version."""

import asyncio
from datetime import timedelta
import logging

import aiohttp
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

_LOGGER = logging.getLogger(__name__)
SETTINGS = ("captions", "auto-update", "wake-time", "screen")


class JiboSettings(DataUpdateCoordinator):
    """A robot with a BEacon password refuses these; then only the entities that need them are unavailable."""

    def __init__(self, hass, client, entry) -> None:
        super().__init__(hass, _LOGGER, name=f"{entry.title} settings", update_interval=timedelta(seconds=60))
        self.entry = entry
        self._client = client
        self._session = async_get_clientsession(hass)
        self._version = None

    async def _call(self, name: str, payload: dict | None = None) -> dict:
        try:
            async with self._session.request(
                "GET" if payload is None else "POST", self._client.endpoint("", api=name), json=payload,
                headers=self._client.headers(), allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=15, connect=5),
            ) as response:
                body = await response.json()
                if response.status in (401, 403):
                    raise HomeAssistantError("Jibo's BEacon password is on, so Home Assistant can't use this")
                if response.status != 200 or not isinstance(body, dict):
                    raise HomeAssistantError(str(body.get("error") if isinstance(body, dict) else None or "Jibo refused this setting"))
                return body
        except (aiohttp.ClientError, TimeoutError, ValueError):
            raise HomeAssistantError("Cannot connect to Jibo's settings") from None

    async def _async_update_data(self) -> dict:
        try:
            status = await self._call("status")
        except HomeAssistantError as error:
            raise UpdateFailed(str(error)) from None
        self._show_version(status)
        answers = await asyncio.gather(*map(self._call, SETTINGS), return_exceptions=True)
        return {name: answer for name, answer in zip(SETTINGS, answers) if isinstance(answer, dict)}

    def _show_version(self, status: dict) -> None:
        host = status.get("host")
        version = host.get("version") if isinstance(host, dict) else None
        if not isinstance(version, str) or version == self._version:
            return
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registry, self.entry.entry_id):
            registry.async_update_device(device.id, sw_version=version[:40])
            self._version = version

    async def async_set(self, name: str, payload: dict) -> None:
        answer = await self._call(name, payload)
        self.async_set_updated_data({**(self.data or {}), name: answer})
