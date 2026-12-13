"""Directory boundaries reject identity, pagination and unavailable transport failures."""

import httpx
import pytest

from sui_bot.catalog.binding.directory import GroupDirectory
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.client import PanelClient
from tests.support.panel_groups import GroupServer
from tests.test_panel_client import fixture as fixture
from tests.test_panel_client import settings as settings


async def test_directory_respects_smaller_panel_limit_and_reads_current_profile(settings, fixture):
    server = GroupServer(fixture, count=3)
    server.capabilities["max_page_size"] = 1
    async with PanelClient(settings, transport=httpx.MockTransport(server)) as panel:
        groups = GroupDirectory(panel, settings.expected_panel_id)
        page = await groups.page()
        assert len(page.items) == 1
        assert page.next_cursor == "after-1"
        assert server.calls[-1].url.params["limit"] == "1"
        current = await groups.selected("profile-0")
        assert current == page.items[0]
        assert (await groups.page(page.next_cursor)).items[0].id == "profile-1"


@pytest.mark.parametrize("case", ["oversized", "duplicate", "same_cursor", "cursor_bytes"])
async def test_invalid_page_does_not_create_controls_or_unbounded_navigation(
    settings, fixture, case
):
    server = GroupServer(fixture, count=9)

    def handle(request):
        if request.url.path.endswith("/access-profiles"):
            items = server.profiles if case == "oversized" else server.profiles[:2]
            if case == "duplicate":
                items = [items[0], items[0]]
            cursor = {"same_cursor": "same", "cursor_bytes": "😀" * 600}.get(case)
            return httpx.Response(200, json={"items": items, "next_cursor": cursor})
        return server(request)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as panel:
        groups = GroupDirectory(panel, settings.expected_panel_id)
        with pytest.raises(GroupUnavailable):
            await groups.page("same" if case == "same_cursor" else None)


async def test_directory_checks_configured_identity_independently_of_adapter(settings, fixture):
    server = GroupServer(fixture)
    async with PanelClient(settings, transport=httpx.MockTransport(server)) as panel:
        groups = GroupDirectory(panel, "another-configured-panel")
        with pytest.raises(GroupUnavailable):
            await groups.page()
    assert len(server.calls) == 1


async def test_capability_change_during_page_validation_is_an_unavailable_result(settings, fixture):
    server = GroupServer(fixture)
    async with PanelClient(settings, transport=httpx.MockTransport(server)) as panel:
        groups = GroupDirectory(panel, settings.expected_panel_id)

        async def changed(**kwargs):
            raise ValueError("Synthetic capability size changed")

        panel.access_profiles = changed
        with pytest.raises(GroupUnavailable):
            await groups.page()
