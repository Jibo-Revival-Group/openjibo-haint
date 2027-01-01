"""What Jibo's body and vision services push by themselves: head touch and people in view."""

import asyncio
from collections import deque
import json
import logging
import time

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import CONF_JIBO_IP

_LOGGER = logging.getLogger(__name__)


class JiboPush(DataUpdateCoordinator):
    """One WebSocket to one of the robot's services, reconnected for as long as the entry is loaded."""

    port: int
    path: str
    silence = 20  # both services send at least once a second
    retry = 15

    def __init__(self, hass, entry) -> None:
        super().__init__(hass, _LOGGER, name=f"{entry.title} {self.path}", update_interval=None)
        self.entry = entry
        self._session = async_get_clientsession(hass)
        self.last_update_success = False

    def start(self) -> None:
        self.entry.async_create_background_task(self.hass, self._run(), f"jibo {self.path}")

    async def _run(self) -> None:
        while True:
            try:
                await self._listen()
            except (aiohttp.ClientError, TimeoutError, OSError) as error:
                _LOGGER.debug("%s: %s", self.name, error)
            if self.last_update_success:
                self.last_update_success = False
                self.async_update_listeners()
            await asyncio.sleep(self.retry)

    async def _listen(self) -> None:
        # Read on every connection: the robot reports a new address by himself.
        url = f"ws://{self.entry.data[CONF_JIBO_IP]}:{self.port}{self.path}"
        async with asyncio.timeout(10):
            socket = await self._session.ws_connect(url, max_msg_size=1024 * 1024)
        try:
            while True:
                message = await socket.receive(timeout=self.silence)
                if message.type is not aiohttp.WSMsgType.TEXT:
                    return
                self._handle(message.data)
        finally:
            await socket.close()

    def _handle(self, text: str) -> None:
        try:
            value = self.parse(json.loads(text))
        except (ValueError, KeyError, TypeError):
            return  # the vision service now and then sends a broken message
        if value != self.data or not self.last_update_success:
            self.async_set_updated_data(value)

    def parse(self, message):
        raise NotImplementedError


class JiboTouch(JiboPush):
    """True while a hand is on his head; changes arrive at once."""

    port = 8282
    path = "/touch"

    def parse(self, message):
        return any(pad is True for pad in message["pad_state"])


class JiboVision(JiboPush):
    """How many people he tracks. He sends about ten messages a second; two are enough."""

    port = 8484
    path = "/lps/visual_awareness"
    interval = 0.5
    hold = 5  # a face is lost for a moment whenever somebody looks away

    def __init__(self, hass, entry) -> None:
        super().__init__(hass, entry)
        self._seen: deque[tuple[float, int]] = deque()
        self._next = 0.0

    def _handle(self, text: str) -> None:
        now = time.monotonic()
        if now >= self._next:
            self._next = now + self.interval
            super()._handle(text)

    def parse(self, message):
        now = time.monotonic()
        self._seen.append((now, len(message["entities"])))
        while self._seen[0][0] < now - self.hold:
            self._seen.popleft()
        return max(count for _, count in self._seen)
