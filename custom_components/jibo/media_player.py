"""Jibo as a speaker: Home Assistant plays URLs, media sources and TTS on him (BEacon /api/speaker)."""

from __future__ import annotations

import math
from pathlib import PurePosixPath
from urllib.parse import unquote, urlparse

import aiohttp
from homeassistant.components import media_source
from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    async_process_play_media_url,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .telemetry import JiboTelemetry

STATES = {
    "idle": MediaPlayerState.IDLE,
    "playing": MediaPlayerState.PLAYING,
    "paused": MediaPlayerState.PAUSED,
    "buffering": MediaPlayerState.BUFFERING,
}


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value if low <= value <= high else None


def _text(value):
    return value[:200] if isinstance(value, str) and value else None


def _status(body) -> dict:
    if not isinstance(body, dict) or body.get("state") not in STATES:
        raise HomeAssistantError("Invalid Jibo speaker status")
    return {
        "state": body["state"],
        "title": _text(body.get("title")),
        "artist": _text(body.get("artist")),
        "duration": _number(body.get("duration"), 0, 1e7),
        "position": _number(body.get("position"), 0, 1e7),
        "volume": _number(body.get("volume"), 0, 1),
        "muted": body.get("muted") is True,
    }


class JiboSpeaker(JiboTelemetry):
    """Polls the robot's speaker state and sends it commands, with HA's pairing secret."""

    api = "speaker"
    interval = 5

    async def _async_update_data(self):
        try:
            return await self._call("GET")
        except HomeAssistantError as error:
            raise UpdateFailed(str(error)) from None

    async def _call(self, method: str, payload: dict | None = None) -> dict:
        try:
            async with self._session.request(
                method, self._client.endpoint("", api=self.api), json=payload, headers=self._client.headers(),
                allow_redirects=False, timeout=aiohttp.ClientTimeout(total=30, connect=5),
            ) as response:
                body = await response.json()
                if response.status != 200:
                    # BEacon errors are fixed public messages; never echo request URLs/headers.
                    message = body.get("error") if isinstance(body, dict) else None
                    raise HomeAssistantError(str(message or "Jibo speaker request failed"))
                return _status(body)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            raise HomeAssistantError("Cannot connect to Jibo's speaker") from None

    async def async_command(self, action: str, **values) -> None:
        try:
            self.async_set_updated_data(await self._call("POST", {"action": action, **values}))
        except HomeAssistantError:
            await self.async_refresh()  # e.g. a URL Jibo couldn't play leaves him idle
            raise


class JiboMediaPlayer(CoordinatorEntity, MediaPlayerEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_media_content_type = MediaType.MUSIC
    _attr_volume_step = 0.1  # one of Jibo's volume steps (0-10)
    _attr_supported_features = (
        MediaPlayerEntityFeature.PLAY_MEDIA | MediaPlayerEntityFeature.BROWSE_MEDIA
        | MediaPlayerEntityFeature.MEDIA_ANNOUNCE | MediaPlayerEntityFeature.PLAY
        | MediaPlayerEntityFeature.PAUSE | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.VOLUME_SET | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
    )

    def __init__(self, coordinator, entry, name):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_speaker"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)}, "name": name,
            "manufacturer": "Jibo Inc.", "model": "Jibo",
        }
        self._position_at = None

    def _handle_coordinator_update(self) -> None:
        self._position_at = dt_util.utcnow()
        super()._handle_coordinator_update()

    def _value(self, key):
        return self.coordinator.data.get(key) if self.coordinator.data else None

    @property
    def state(self):
        return STATES.get(self._value("state"))

    @property
    def volume_level(self):
        return self._value("volume")

    @property
    def is_volume_muted(self):
        return self._value("muted")

    @property
    def media_title(self):
        return self._value("title")

    @property
    def media_artist(self):
        return self._value("artist")

    @property
    def media_duration(self):
        return self._value("duration")

    @property
    def media_position(self):
        return self._value("position")

    @property
    def media_position_updated_at(self):
        return self._position_at if self._value("position") is not None else None

    async def async_play_media(self, media_type, media_id, **kwargs) -> None:
        title = (kwargs.get("extra") or {}).get("title") or unquote(PurePosixPath(urlparse(media_id).path).name)
        if media_source.is_media_source_id(media_id):
            media_id = (await media_source.async_resolve_media(self.hass, media_id, self.entity_id)).url
        # Relative /api/... paths (TTS, local media) become absolute and signed, so Jibo can fetch them.
        url = async_process_play_media_url(self.hass, media_id)
        await self.coordinator.async_command("play", url=url, announce=bool(kwargs.get("announce")), title=title or None)

    async def async_browse_media(self, media_content_type=None, media_content_id=None):
        return await media_source.async_browse_media(
            self.hass, media_content_id, content_filter=lambda item: item.media_content_type.startswith("audio/"))

    async def async_media_play(self) -> None:
        await self.coordinator.async_command("resume")

    async def async_media_pause(self) -> None:
        await self.coordinator.async_command("pause")

    async def async_media_stop(self) -> None:
        await self.coordinator.async_command("stop")

    async def async_set_volume_level(self, volume: float) -> None:
        await self.coordinator.async_command("volume", volume=volume)

    async def async_mute_volume(self, mute: bool) -> None:
        await self.coordinator.async_command("mute", muted=mute)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    # Like the camera and telemetry: only robots paired locally (BEacon's pairing secret).
    if data.get("speaker") is not None:
        async_add_entities([JiboMediaPlayer(data["speaker"], entry, data["name"])])
