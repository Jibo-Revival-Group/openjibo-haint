"""The photos Jibo took, in Home Assistant's media browser."""

from http import HTTPStatus
import re

import aiohttp
from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.media_player import MediaClass
from homeassistant.components.media_source import BrowseMediaSource, MediaSource, PlayMedia, Unresolvable
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import DOMAIN

PHOTO_ID = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


async def async_get_media_source(hass):
    hass.http.register_view(JiboPhotoView(hass))
    return JiboPhotos(hass)


def _robots(hass) -> dict:
    return {key: data for key, data in hass.data.get(DOMAIN, {}).items() if data.get("camera_stream")}


def _photo_url(entry_id: str, photo_id: str) -> str:
    return f"/api/jibo/photo/{entry_id}/{photo_id}"


class JiboPhotos(MediaSource):
    name = "Jibo"

    def __init__(self, hass) -> None:
        super().__init__(DOMAIN)
        self.hass = hass

    async def async_resolve_media(self, item):
        entry_id, _, photo_id = (item.identifier or "").partition("/")
        if entry_id not in _robots(self.hass) or not PHOTO_ID.fullmatch(photo_id):
            raise Unresolvable("Unknown photo")
        return PlayMedia(_photo_url(entry_id, photo_id), "image/jpeg")

    async def async_browse_media(self, item):
        robots = _robots(self.hass)
        if not item.identifier:
            return self._folder(None, self.name, [self._folder(key, data["name"]) for key, data in robots.items()])
        if item.identifier not in robots:
            raise Unresolvable("Unknown robot")
        return self._folder(item.identifier, robots[item.identifier]["name"], await self._photos(item.identifier))

    def _folder(self, identifier, title, children=None):
        return BrowseMediaSource(
            domain=DOMAIN, identifier=identifier, media_class=MediaClass.DIRECTORY, media_content_type="",
            title=title, can_play=False, can_expand=True, children_media_class=MediaClass.IMAGE, children=children,
        )

    async def _photos(self, entry_id):
        client = _robots(self.hass)[entry_id]["camera_stream"]
        try:
            async with async_get_clientsession(self.hass).get(
                client.endpoint("", api="photos"), headers=client.headers(), allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=15, connect=5),
            ) as response:
                body = await response.json() if response.status == 200 else None
        except (aiohttp.ClientError, TimeoutError, ValueError):
            body = None
        photos = body.get("photos") if isinstance(body, dict) else None
        if not isinstance(photos, list):
            raise Unresolvable("Jibo's photos can't be read. Is he on, and his BEacon password off?")
        return [
            BrowseMediaSource(
                domain=DOMAIN, identifier=f"{entry_id}/{photo['id']}", media_class=MediaClass.IMAGE,
                media_content_type="image/jpeg", title=_title(photo.get("created")), can_play=True,
                can_expand=False, thumbnail=_photo_url(entry_id, photo["id"]),
            )
            for photo in photos
            if isinstance(photo, dict) and photo.get("available") and PHOTO_ID.fullmatch(str(photo.get("id")))
        ]


def _title(created) -> str:
    """BEacon gives milliseconds since 1970 or an ISO time."""
    try:
        when = dt_util.utc_from_timestamp(created / 1000) if isinstance(created, (int, float)) else dt_util.parse_datetime(created)
        return dt_util.as_local(when).strftime("%Y-%m-%d %H:%M")
    except (AttributeError, TypeError, ValueError, OverflowError):
        return "Photo"


class JiboPhotoView(HomeAssistantView):
    """Fetches the photo from the robot, so that only Home Assistant needs to reach him."""

    url = "/api/jibo/photo/{entry_id}/{photo_id}"
    name = "api:jibo:photo"

    def __init__(self, hass) -> None:
        self.hass = hass

    async def get(self, request, entry_id, photo_id):
        robot = _robots(self.hass).get(entry_id)
        if robot is None or not PHOTO_ID.fullmatch(photo_id):
            return web.Response(status=HTTPStatus.NOT_FOUND)
        client = robot["camera_stream"]
        try:
            async with async_get_clientsession(self.hass).get(
                client.endpoint("file", api="photos"), params={"id": photo_id}, headers=client.headers(),
                allow_redirects=False, timeout=aiohttp.ClientTimeout(total=30, connect=5),
            ) as response:
                if response.status != 200 or response.content_type != "image/jpeg":
                    return web.Response(status=HTTPStatus.NOT_FOUND)
                return web.Response(body=await response.read(), content_type="image/jpeg",
                                    headers={"Cache-Control": "private, max-age=86400"})
        except (aiohttp.ClientError, TimeoutError):
            return web.Response(status=HTTPStatus.BAD_GATEWAY)
