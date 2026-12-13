"""Bounded live group reads preserve panel identity and opaque pagination."""

from typing import Protocol

from sui_bot.catalog.binding.models import GroupReader, GroupUnavailable
from sui_bot.integrations.panel.models import AccessProfile, Page


class DirectoryReader(GroupReader, Protocol):
    async def access_profiles(
        self, *, limit: int = 20, cursor: str | None = None
    ) -> Page[AccessProfile]: ...


class GroupDirectory:
    def __init__(self, reader: DirectoryReader, panel_id: str) -> None:
        self.reader, self.panel_id = reader, panel_id

    async def _verify(self, operation: str) -> int:
        capabilities = await self.reader.capabilities()
        if capabilities.panel_id != self.panel_id:
            raise GroupUnavailable()
        capabilities.require_read(operation)
        return min(8, capabilities.max_page_size)

    async def page(self, cursor: str | None = None) -> Page[AccessProfile]:
        limit = await self._verify("access_profiles.list")
        try:
            value = await self.reader.access_profiles(limit=limit, cursor=cursor)
        except ValueError:
            raise GroupUnavailable() from None
        if (
            len(value.items) > limit
            or len({item.id for item in value.items}) != len(value.items)
            or (cursor is not None and value.next_cursor == cursor)
            or (value.next_cursor is not None and len(value.next_cursor.encode("utf-8")) > 2048)
        ):
            raise GroupUnavailable()
        return value

    async def selected(self, profile_id: str) -> AccessProfile:
        await self._verify("access_profiles.get")
        value = await self.reader.access_profile(profile_id)
        if value.id != profile_id:
            raise GroupUnavailable()
        return value
