"""Jibo's own voice, through the text-to-speech service on the robot."""

import asyncio

import aiohttp
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

TTS_PORT = 8089
VOICE = {
    "locale": "en-us",
    "voice": "griffin",
    "duration_stretch": 1,
    "pitch": 3,
    "pitchBandwidth": 0.4,
    "mode": "text",
    "outputMode": "stream",
    "timeout": None,
    "volume": 0,
    "whisper": "FALSE",
    "samplerate": 48000,
    "postfilter": 0.4,
    "framerate": 240,
    "unvoicedvoiced": 0.35,
    "allPass": 0.76,
    "gvMCEP": 0.9,
    "cached": "TRUE",
}


def check_can_speak(data: dict) -> None:
    """Jibo holds a silent skill while his camera streams."""
    client = data.get("camera_stream")
    if client and client.data and client.data.get("state") != "off":
        raise HomeAssistantError("Stop Jibo's camera stream before asking him to speak")


async def async_speak(hass, addresses, message: str) -> None:
    """Say it on every robot; one that fails does not keep the others quiet."""
    session = async_get_clientsession(hass)

    async def speak(address):
        try:
            async with session.post(
                f"http://{address}:{TTS_PORT}/tts_speak", json={"prompt": message, **VOICE},
                timeout=aiohttp.ClientTimeout(total=120, connect=5),
            ) as response:
                # The robot answers 204 once he has spoken.
                return None if response.ok else f"Jibo at {address} answered {response.status}"
        except (aiohttp.ClientError, TimeoutError):
            return f"Cannot reach Jibo at {address}"

    if failed := [error for error in await asyncio.gather(*map(speak, addresses)) if error]:
        raise HomeAssistantError("; ".join(failed))
