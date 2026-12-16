"""Media player (Jibo as a speaker) with HA doubles; no running HA installation required."""
from enum import IntFlag
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "jibo"


def module(name):
    return sys.modules.setdefault(name, types.ModuleType(name))


module("custom_components").__path__ = []
module("custom_components.jibo").__path__ = [str(ROOT)]
module("homeassistant").__path__ = []
module("homeassistant.components").__path__ = []
module("homeassistant.helpers").__path__ = []
module("homeassistant.util").__path__ = []


class HomeAssistantError(Exception):
    pass


class Coordinator:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, hass, logger, **kwargs):
        self.hass, self.data = hass, None

    def async_set_updated_data(self, data):
        self.data = data

    async def async_refresh(self):
        try:
            self.data = await self._async_update_data()
        except HomeAssistantError:
            pass


class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    def _handle_coordinator_update(self):
        pass


errors = module("homeassistant.exceptions")
errors.HomeAssistantError = getattr(errors, "HomeAssistantError", HomeAssistantError)
HomeAssistantError = errors.HomeAssistantError
helper = module("homeassistant.helpers.update_coordinator")
helper.DataUpdateCoordinator = getattr(helper, "DataUpdateCoordinator", Coordinator)
helper.CoordinatorEntity = getattr(helper, "CoordinatorEntity", CoordinatorEntity)
helper.UpdateFailed = getattr(helper, "UpdateFailed", HomeAssistantError)
module("homeassistant.helpers.aiohttp_client").async_get_clientsession = lambda hass: hass.session
module("homeassistant.util.dt").utcnow = lambda: "now"
module("homeassistant.util").dt = sys.modules["homeassistant.util.dt"]
player = module("homeassistant.components.media_player")
player.MediaPlayerEntity = type("MediaPlayerEntity", (), {})
player.MediaPlayerEntityFeature = IntFlag("F", "PLAY_MEDIA BROWSE_MEDIA MEDIA_ANNOUNCE PLAY PAUSE STOP VOLUME_SET VOLUME_STEP VOLUME_MUTE")
player.MediaPlayerState = types.SimpleNamespace(IDLE="idle", PLAYING="playing", PAUSED="paused", BUFFERING="buffering")
player.MediaType = types.SimpleNamespace(MUSIC="music")
player.async_process_play_media_url = lambda hass, url: url if url.startswith("http") else "http://ha.local:8123" + url + "?authSig=x"
source = module("homeassistant.components.media_source")
source.is_media_source_id = lambda media_id: media_id.startswith("media-source://")
module("homeassistant.components").media_source = source
try:
    import aiohttp
except ImportError:
    aiohttp = module("aiohttp")
    aiohttp.ClientTimeout = lambda **kwargs: kwargs
    aiohttp.ClientError = type("ClientError", (Exception,), {})

from custom_components.jibo.media_player import JiboMediaPlayer, JiboSpeaker, async_setup_entry  # noqa: E402
from custom_components.jibo.const import DOMAIN  # noqa: E402

STATUS = {"state": "playing", "title": "Song", "artist": None, "duration": 120, "position": 3.5, "volume": 1 / 3, "muted": False, "announcing": False}


class Response:
    def __init__(self, status, body):
        self.status, self.body = status, body

    async def json(self):
        return self.body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class Session:
    def __init__(self):
        self.requests, self.reply = [], (200, STATUS)

    def request(self, method, url, json=None, headers=None, **kwargs):
        self.requests.append((method, url, json, headers["Authorization"]))
        return Response(*self.reply)


class Client:
    def endpoint(self, resource, *, api):
        return f"http://192.168.7.168:8123/api/{api}/{resource}".rstrip("/")

    def headers(self):
        return {"Authorization": "Bearer secret"}


class SpeakerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = Session()
        hass = types.SimpleNamespace(session=self.session)
        self.entry = types.SimpleNamespace(entry_id="robot-1", title="Jibo", data={})
        self.speaker = JiboSpeaker(hass, Client(), self.entry)
        self.player = JiboMediaPlayer(self.speaker, self.entry, "Jibo")
        self.player.hass, self.player.entity_id = hass, "media_player.jibo"

    async def test_status_polling_and_validation(self):
        data = await self.speaker._async_update_data()
        self.assertEqual(self.session.requests, [("GET", "http://192.168.7.168:8123/api/speaker", None, "Bearer secret")])
        self.speaker.async_set_updated_data(data)
        self.player._handle_coordinator_update()
        p = self.player
        self.assertEqual((p.state, p.media_title, p.media_duration, p.media_position, p.volume_level, p.is_volume_muted),
                         ("playing", "Song", 120, 3.5, 1 / 3, False))
        self.assertEqual(p.media_position_updated_at, "now")
        self.assertEqual(p._attr_unique_id, "robot-1_speaker")
        self.assertEqual(p._attr_device_info["identifiers"], {(DOMAIN, "robot-1")})
        for bad in [{"state": "exploded"}, [], {"state": "idle", "volume": 7, "duration": float("nan")}]:
            self.session.reply = (200, bad)
            if isinstance(bad, dict) and bad.get("state") == "idle":
                data = await self.speaker._async_update_data()
                self.assertIsNone(data["volume"]); self.assertIsNone(data["duration"])
            else:
                with self.assertRaises(HomeAssistantError):
                    await self.speaker._async_update_data()

    async def test_robot_errors_are_reported(self):
        self.session.reply = (502, {"error": "Jibo could not play that audio"})
        with self.assertRaisesRegex(HomeAssistantError, "could not play"):
            await self.player.async_play_media("music", "http://example.test/x.flac")
        self.assertEqual([request[0] for request in self.session.requests], ["POST", "GET"], "a failed command re-reads Jibo's state")

    async def test_play_media_sources_relative_urls_and_announcements(self):
        resolved = types.SimpleNamespace(url="/api/tts_proxy/abc.mp3")
        source.async_resolve_media = AsyncMock(return_value=resolved)
        await self.player.async_play_media("music", "media-source://tts/cloud?message=hi", announce=True)
        source.async_resolve_media.assert_awaited_once_with(self.player.hass, "media-source://tts/cloud?message=hi", "media_player.jibo")
        await self.player.async_play_media("music", "http://example.test/My%20Song.mp3")
        await self.player.async_play_media("music", "http://example.test/a.mp3", extra={"title": "Doorbell"})
        payloads = [request[2] for request in self.session.requests]
        self.assertEqual(payloads, [
            {"action": "play", "url": "http://ha.local:8123/api/tts_proxy/abc.mp3?authSig=x", "announce": True, "title": "cloud"},
            {"action": "play", "url": "http://example.test/My%20Song.mp3", "announce": False, "title": "My Song.mp3"},
            {"action": "play", "url": "http://example.test/a.mp3", "announce": False, "title": "Doorbell"},
        ])
        self.assertEqual(self.speaker.data["state"], "playing", "the command's answer updates the entity at once")

    async def test_controls(self):
        await self.player.async_media_pause()
        await self.player.async_media_play()
        await self.player.async_media_stop()
        await self.player.async_set_volume_level(0.5)
        await self.player.async_mute_volume(True)
        self.assertEqual([request[2] for request in self.session.requests], [
            {"action": "pause"}, {"action": "resume"}, {"action": "stop"},
            {"action": "volume", "volume": 0.5}, {"action": "mute", "muted": True}])
        self.assertTrue(all(request[0] == "POST" and request[3] == "Bearer secret" for request in self.session.requests))
        features = self.player._attr_supported_features
        for name in ("PLAY_MEDIA", "MEDIA_ANNOUNCE", "VOLUME_SET", "VOLUME_MUTE", "STOP", "PAUSE", "PLAY", "BROWSE_MEDIA"):
            self.assertIn(getattr(player.MediaPlayerEntityFeature, name), features)

    async def test_browse_shows_audio_only(self):
        source.async_browse_media = AsyncMock(return_value="tree")
        self.assertEqual(await self.player.async_browse_media(None, "media-source://media_source"), "tree")
        keep = source.async_browse_media.await_args.kwargs["content_filter"]
        self.assertTrue(keep(types.SimpleNamespace(media_content_type="audio/mpeg")))
        self.assertFalse(keep(types.SimpleNamespace(media_content_type="video/mp4")))

    async def test_only_locally_paired_robots_get_a_player(self):
        added = []
        hass = types.SimpleNamespace(data={DOMAIN: {"robot-1": {"name": "Jibo"}}})
        await async_setup_entry(hass, self.entry, added.extend)
        self.assertEqual(added, [])
        hass.data[DOMAIN]["robot-1"]["speaker"] = self.speaker
        await async_setup_entry(hass, self.entry, added.extend)
        self.assertEqual(len(added), 1)


if __name__ == "__main__":
    unittest.main()
