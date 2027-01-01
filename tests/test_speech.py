"""Speaking through the robot's text-to-speech service, from the action and the notify entity."""

import types
import unittest

import aiohttp
from aiohttp import web

import test_camera_stream  # noqa: F401  (installs the homeassistant doubles)
from test_camera_stream import HomeAssistantError, module

module("homeassistant.components.notify").NotifyEntity = type("NotifyEntity", (), {})
from custom_components.jibo import notify, speech  # noqa: E402
from custom_components.jibo.const import CONF_JIBO_IP, DOMAIN  # noqa: E402


class SpeechTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.said, self.status = [], 204  # what a robot answers

        async def tts(request):
            self.said.append(await request.json())
            return web.Response(status=self.status)

        app = web.Application()
        app.router.add_post("/tts_speak", tts)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        port = self.runner.addresses[0][1]
        old, speech.TTS_PORT = speech.TTS_PORT, port
        self.addCleanup(setattr, speech, "TTS_PORT", old)
        self.hass = types.SimpleNamespace(session=aiohttp.ClientSession(), data={})
        self.entry = types.SimpleNamespace(entry_id="one", data={CONF_JIBO_IP: "127.0.0.1"})

    async def asyncTearDown(self):
        await self.hass.session.close()
        await self.runner.cleanup()

    async def entity(self, **data):
        self.hass.data[DOMAIN] = {"one": {"name": "Jibo", **data}}
        added = []
        await notify.async_setup_entry(self.hass, self.entry, added.extend)
        for entity in added:
            entity.hass = self.hass
        return added

    async def test_notify_speaks_title_and_message(self):
        (entity,) = await self.entity()
        await entity.async_send_message("The wash is done")
        await entity.async_send_message("The wash is done", title="Laundry")
        self.assertEqual([call["prompt"] for call in self.said], ["The wash is done", "Laundry. The wash is done"])

    async def test_no_entity_without_a_local_address(self):
        self.entry.data = {}
        self.assertEqual(await self.entity(), [])

    async def test_streaming_camera_keeps_him_silent(self):
        (entity,) = await self.entity(camera_stream=types.SimpleNamespace(data={"state": "streaming"}))
        with self.assertRaises(HomeAssistantError):
            await entity.async_send_message("Hello")
        self.assertEqual(self.said, [])

    async def test_failures_are_raised_after_every_robot_was_asked(self):
        with self.assertRaisesRegex(HomeAssistantError, "Cannot reach Jibo at no-such-robot.invalid"):
            await speech.async_speak(self.hass, ["no-such-robot.invalid", "127.0.0.1"], "Hello")
        self.assertEqual(len(self.said), 1)
        self.status = 500
        with self.assertRaisesRegex(HomeAssistantError, "answered 500"):
            await speech.async_speak(self.hass, ["127.0.0.1"], "Hello")


if __name__ == "__main__":
    unittest.main()
