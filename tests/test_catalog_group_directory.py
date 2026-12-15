"""Native names use bounded local pages and reject stale/invalid cursor positions."""

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.catalog.binding.directory import GroupDirectory
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.panel_groups import GroupServer


async def test_local_pages_keep_exact_native_names_and_use_only_existing_gets(native_settings):
    server = GroupServer(count=17)
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        groups = GroupDirectory(panel, "primary")
        first = await groups.page()
        assert first.items == tuple(server.names[:8])
        assert first.next_cursor.endswith(":8")
        second = await groups.page(first.next_cursor)
        assert second.items == tuple(server.names[8:16])
        last = await groups.page(second.next_cursor)
        assert last.items == (server.names[16],)
        assert last.next_cursor is None
        current = await groups.selected(first.items[0])
        assert current.name == first.items[0]
        assert current.locations_count == 0
        assert all(not call.url.params for call in server.calls)
        assert all("/bot/v1/" not in call.url.path for call in server.calls)


@pytest.mark.parametrize(
    "cursor",
    ["", "same", "a" * 64 + ":0", "a" * 64 + ":-1", "a" * 64 + ":" + "9" * 11, "a" * 64 + ":8٠"],
)
async def test_invalid_or_unrelated_page_position_is_rejected(native_settings, cursor):
    server = GroupServer(count=17)
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        groups = GroupDirectory(panel, "primary")
        with pytest.raises(GroupUnavailable):
            await groups.page(cursor)


async def test_directory_change_requires_refresh_instead_of_skipping_or_repeating_names(
    native_settings,
):
    server = GroupServer(count=17)
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        groups = GroupDirectory(panel, "primary")
        page = await groups.page()
        server.names.append("New Group")
        with pytest.raises(GroupUnavailable):
            await groups.page(page.next_cursor)
        assert (await groups.page()).items == page.items


@pytest.mark.parametrize("offset", [1, 24])
async def test_fingerprint_alone_cannot_authorize_unaligned_or_past_end_offset(
    native_settings, offset
):
    server = GroupServer(count=17)
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        groups = GroupDirectory(panel, "primary")
        page = await groups.page()
        invalid = page.next_cursor.rsplit(":", 1)[0] + ":" + str(offset)
        with pytest.raises(GroupUnavailable):
            await groups.page(invalid)


async def test_unicode_spaces_and_long_names_remain_exact_without_callback_encoding(
    native_settings,
):
    server = GroupServer()
    name = " Group \u03a9 / " + "g" * 180
    server.names = [name]
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        groups = GroupDirectory(panel, "primary")
        assert (await groups.page()).items == (name,)
        assert (await groups.selected(name)).name == name


async def test_empty_directory_and_failed_native_observation_are_explicit(native_settings):
    server = GroupServer(count=0)
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        groups = GroupDirectory(panel, "primary")
        assert (await groups.page()).items == ()
        server.names = ["Available name"]
        server.detail_failure = True
        with pytest.raises(PanelError):
            await groups.selected(server.names[0])


def test_local_panel_key_is_validated_without_claiming_remote_identity():
    with pytest.raises(ValidationError):
        GroupDirectory(None, "invalid key")
