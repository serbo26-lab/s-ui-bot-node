"""Bound late album parts reach their saved ticket before any newer input feature."""

from collections.abc import Callable

from aiogram import Router
from aiogram.filters import BaseFilter
from aiogram.types import Message

from sui_bot.support.album_models import AlbumSource
from sui_bot.support.albums import SupportAlbums
from sui_bot.support.media import stored_media
from sui_bot.support.models import Actor, TicketConflict, TicketUnavailable
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.incoming import support_message
from sui_bot.telegram.locks import ActorLocks


class BoundAlbum(BaseFilter):
    def __init__(
        self,
        albums: SupportAlbums,
        allowed: Callable[[int], bool],
        administrator: Callable[[int], bool],
    ) -> None:
        self.albums, self.allowed, self.administrator = albums, allowed, administrator

    async def __call__(self, message: Message) -> bool:
        user = private_actor(message)
        if user is None or not self.allowed(user.id) or message.media_group_id is None:
            return False
        try:
            return await self.albums.bound(
                Actor(user.id, self.administrator(user.id)),
                AlbumSource(user.id, message.media_group_id, message.message_id),
            )
        except TicketUnavailable:
            # A revoked sender's file must not become an unrelated form's input.
            return True

    async def append(self, message: Message) -> None:
        user = private_actor(message)
        if user is None or message.media_group_id is None:
            return
        try:
            payload = support_message(message).payload
            part = stored_media(
                payload.content_type,
                payload.body,
                payload.file_id,
                payload.file_name,
                payload.mime_type,
            )[0]
            await self.albums.append(
                Actor(user.id, self.administrator(user.id)),
                AlbumSource(user.id, message.media_group_id, message.message_id),
                part,
            )
        except ValueError, TicketConflict, TicketUnavailable:
            return


def router(
    albums: SupportAlbums,
    allowed: Callable[[int], bool],
    administrator: Callable[[int], bool],
    locks: ActorLocks,
) -> Router:
    binding = BoundAlbum(albums, allowed, administrator)

    async def append(message: Message) -> None:
        user = private_actor(message)
        if user is not None:
            async with locks.hold(user.id):
                await binding.append(message)

    result = Router(name="support_bound_albums")
    result.message.register(append, binding)
    return result
