"""Head touch, people in view, settings, screen and photos, against a local stand-in for the robot."""

import asyncio
from datetime import datetime, time, timezone
import json
import types
import unittest
from unittest.mock import patch

import aiohttp
from aiohttp import web

import test_camera_stream  # noqa: F401  (installs the homeassistant doubles)
from test_camera_stream import Coordinator, CoordinatorEntity, HomeAssistantError, module


def update_listeners(self):
    for listener in getattr(self, "listeners", []):
        listener()


def set_updated_data(self, data):
    self.data, self.last_update_success = data, True
    update_listeners(self)


class MediaNode:
    def __init__(self, **values):
        self.__dict__.update(values)


class MediaSource:
    def __init__(self, domain):
        self.domain = domain


# Other test files install their own doubles in the same run.
helper = module("homeassistant.helpers.update_coordinator")
helper.DataUpdateCoordinator, helper.CoordinatorEntity, helper.UpdateFailed = Coordinator, CoordinatorEntity, HomeAssistantError
module("homeassistant.exceptions").HomeAssistantError = HomeAssistantError
module("homeassistant.helpers.aiohttp_client").async_get_clientsession = lambda hass: hass.session
module("homeassistant.components.event").EventEntity = type("EventEntity", (), {})
module("homeassistant.components.switch").SwitchEntity = type("SwitchEntity", (), {})
module("homeassistant.components.time").TimeEntity = type("TimeEntity", (), {})
module("homeassistant.const").EntityCategory = types.SimpleNamespace(DIAGNOSTIC="diagnostic", CONFIG="config")
module("homeassistant.core").callback = lambda function: function
module("homeassistant.components.http").HomeAssistantView = type("HomeAssistantView", (), {})
module("homeassistant.components.media_player").MediaClass = types.SimpleNamespace(DIRECTORY="directory", IMAGE="image")
source = module("homeassistant.components.media_source")
source.BrowseMediaSource, source.MediaSource = MediaNode, MediaSource
source.PlayMedia = lambda url, mime: (url, mime)
source.Unresolvable = type("Unresolvable", (Exception,), {})
module("homeassistant.util").__path__ = []
dt_util = module("homeassistant.util.dt")
dt_util.utc_from_timestamp = lambda value: datetime.fromtimestamp(value, timezone.utc)
dt_util.parse_datetime = datetime.fromisoformat
dt_util.as_local = lambda value: value
module("homeassistant.util").dt = dt_util
registry = module("homeassistant.helpers.device_registry")
module("homeassistant.helpers").device_registry = registry

from custom_components.jibo import event, local_push, media_source, settings, switch  # noqa: E402
from custom_components.jibo import time as wake_time  # noqa: E402
from custom_components.jibo.camera import JiboScreen  # noqa: E402
from custom_components.jibo.const import CONF_JIBO_IP, DOMAIN  # noqa: E402

PHOTO = "0f8fad5b-d9cb-469f-a165-70867728950e"


class LocalFeatures(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for name, value in (("async_set_updated_data", set_updated_data), ("async_update_listeners", update_listeners)):
            old = getattr(Coordinator, name, None)
            setattr(Coordinator, name, value)
            self.addCleanup(setattr, Coordinator, name, old)
        for name, value in (("async_get", lambda hass: hass.registry),
                            ("async_entries_for_config_entry", lambda registry, entry_id: registry.devices)):
            patcher = patch.object(settings.dr, name, value, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.locked, self.posts, self.sockets, self.messages = False, [], 0, asyncio.Queue()
        app = web.Application()
        app.router.add_get("/touch", self.push)
        app.router.add_get("/api/photos/file", self.photo)
        app.router.add_get("/api/screen.jpg", self.picture)
        app.router.add_route("*", "/api/{name}", self.setting)
        self.runner = web.AppRunner(app, shutdown_timeout=0.1)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", 0).start()
        self.port = self.runner.addresses[0][1]
        self.versions = []
        self.hass = types.SimpleNamespace(
            session=aiohttp.ClientSession(), data={},
            registry=types.SimpleNamespace(
                devices=[types.SimpleNamespace(id="device")],
                async_update_device=lambda device, sw_version: self.versions.append((device, sw_version))))
        self.entry = types.SimpleNamespace(
            entry_id="one", title="Jibo", data={CONF_JIBO_IP: "127.0.0.1"},
            async_create_background_task=lambda hass, job, name: asyncio.create_task(job))
        self.client = types.SimpleNamespace(
            headers=lambda: {"Authorization": "Bearer secret"},
            endpoint=lambda resource, api: f"http://127.0.0.1:{self.port}/api/{api}/{resource}".rstrip("/"))

    async def asyncTearDown(self):
        await self.hass.session.close()
        await self.runner.cleanup()

    async def push(self, request):
        self.sockets += 1
        socket = web.WebSocketResponse()
        await socket.prepare(request)
        while (message := await self.messages.get()) is not None:
            await socket.send_str(message)
        await socket.close()
        return socket

    async def setting(self, request):
        name = request.match_info["name"]
        if name == "status":
            return web.json_response({"host": {"version": "3.3.0"}})
        if self.locked:
            return web.json_response({"error": "password"}, status=401)
        if request.method == "POST":
            body = await request.json()
            self.posts.append((name, body))
            return web.json_response(body)
        return web.json_response({
            "captions": {"enabled": False}, "auto-update": {"enabled": True}, "screen": {"available": True},
            "wake-time": {"time": "06:45", "isDefault": True},
            "photos": {"photos": [{"id": PHOTO, "created": 0, "available": True}, {"id": PHOTO, "available": False},
                                  {"id": "../../etc/passwd", "available": True}]},
        }[name])

    async def photo(self, request):
        return web.Response(body=b"jpeg" + request.query["id"].encode(), content_type="image/jpeg")

    async def picture(self, request):
        return web.Response(body=b"face", content_type="image/jpeg")

    async def until(self, check):
        async with asyncio.timeout(5):
            while not check():
                await asyncio.sleep(0.01)

    async def test_head_touch_events_and_reconnection(self):
        touch = local_push.JiboTouch(self.hass, self.entry)
        touch.port, touch.retry, touch.listeners = self.port, 0.01, []
        entity, events = event.JiboHeadTouch(touch, self.entry, "Jibo"), []
        entity._trigger_event, entity.async_write_ha_state = events.append, lambda: None
        touch.listeners.append(entity._handle_coordinator_update)
        job = asyncio.create_task(touch._run())
        for message in ({"pad_state": [False] * 6}, {"pad_state": [False, True] * 3}, "broken", {"pad_state": [False] * 6}):
            self.messages.put_nowait(json.dumps(message))
        await self.until(lambda: len(events) == 2)
        self.assertEqual(events, ["touched", "released"])
        self.messages.put_nowait(None)
        await self.until(lambda: self.sockets == 2)
        # A hand already there when the connection comes back is not a new touch.
        self.messages.put_nowait(json.dumps({"pad_state": [True] * 6}))
        await self.until(lambda: touch.data is True)
        self.assertEqual(events, ["touched", "released"])
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)

    async def test_people_are_held_while_a_face_is_lost_for_a_moment(self):
        vision, now = local_push.JiboVision(self.hass, self.entry), [100.0]
        old, local_push.time = local_push.time, types.SimpleNamespace(monotonic=lambda: now[0])
        self.addCleanup(setattr, local_push, "time", old)
        seen = []
        for moment, people in ((100, 0), (100.1, 3), (101, 2), (102, 0), (105.9, 0), (106.5, 0)):
            now[0] = moment
            vision._handle(json.dumps({"entities": [{}] * people}))
            seen.append(vision.data)
        self.assertEqual(seen, [0, 0, 2, 2, 2, 0])

    async def test_settings_version_and_controls(self):
        data = settings.JiboSettings(self.hass, self.client, self.entry)
        await data.async_refresh()
        await data.async_refresh()
        self.assertEqual(self.versions, [("device", "3.3.0")])
        captions = switch.JiboSettingSwitch(data, self.entry, "Jibo", *switch.SWITCHES[0])
        self.assertEqual((captions.available, captions.is_on), (True, False))
        await captions.async_turn_on()
        self.assertTrue(captions.is_on)
        wake = wake_time.JiboWakeTime(data, self.entry, "Jibo")
        self.assertEqual(wake.native_value, time(6, 45))
        await wake.async_set_value(time(7, 30))
        self.assertEqual(wake.native_value, time(7, 30))
        with self.assertRaises(HomeAssistantError):
            await wake.async_set_value(time(12))
        self.assertEqual(self.posts, [("captions", {"enabled": True}), ("wake-time", {"time": "07:30"})])

    async def test_beacon_password_only_makes_these_unavailable(self):
        self.locked = True
        data = settings.JiboSettings(self.hass, self.client, self.entry)
        await data.async_refresh()
        self.assertTrue(data.last_update_success)
        captions = switch.JiboSettingSwitch(data, self.entry, "Jibo", *switch.SWITCHES[0])
        self.assertFalse(captions.available)
        self.assertFalse(wake_time.JiboWakeTime(data, self.entry, "Jibo").available)
        self.assertFalse(JiboScreen(data, self.client, self.entry, "Jibo").available)
        with self.assertRaisesRegex(HomeAssistantError, "password"):
            await captions.async_turn_on()

    async def test_screen_picture(self):
        data = settings.JiboSettings(self.hass, self.client, self.entry)
        await data.async_refresh()
        screen = JiboScreen(data, self.client, self.entry, "Jibo")
        screen.hass = self.hass
        self.assertTrue(screen.available)
        self.assertEqual(await screen.async_camera_image(), b"face")

    async def test_photos_browse_resolve_and_proxy(self):
        self.hass.data[DOMAIN] = {"one": {"name": "Jibo", "camera_stream": self.client}}
        photos = media_source.JiboPhotos(self.hass)
        item = lambda identifier: types.SimpleNamespace(identifier=identifier)
        root = await photos.async_browse_media(item(None))
        self.assertEqual([child.title for child in root.children], ["Jibo"])
        folder = await photos.async_browse_media(item("one"))
        self.assertEqual([(child.identifier, child.title) for child in folder.children], [(f"one/{PHOTO}", "1970-01-01 00:00")])
        self.assertEqual(await photos.async_resolve_media(item(f"one/{PHOTO}")), (f"/api/jibo/photo/one/{PHOTO}", "image/jpeg"))
        for wrong in ("one/../secret", f"two/{PHOTO}", ""):
            with self.assertRaises(source.Unresolvable):
                await photos.async_resolve_media(item(wrong))
        view = media_source.JiboPhotoView(self.hass)
        self.assertEqual((await view.get(None, "one", PHOTO)).body, b"jpeg" + PHOTO.encode())
        self.assertEqual((await view.get(None, "one", "../status")).status, 404)


if __name__ == "__main__":
    unittest.main()
