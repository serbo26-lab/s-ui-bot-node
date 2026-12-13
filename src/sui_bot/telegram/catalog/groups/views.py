"""SQL-backed group cards display current native facts and honest unavailability."""

from pydantic import JsonValue

from sui_bot.catalog.binding.directory import GroupDirectory
from sui_bot.catalog.binding.interaction import GroupBindings
from sui_bot.catalog.binding.models import BindingForm, GroupUnavailable
from sui_bot.content.models import RichText
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.models import AccessProfile
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.catalog.groups.params import GROUP_FORM, GROUPS, GroupListParams
from sui_bot.telegram.catalog.params import InputFormParams
from sui_bot.telegram.catalog.views import CatalogViews
from sui_bot.telegram.screens import Screen, ScreenButton


class GroupViews:
    def __init__(
        self, catalog: CatalogViews, bindings: GroupBindings, directory: GroupDirectory | None
    ) -> None:
        self.catalog, self.bindings, self.directory = catalog, bindings, directory
        self.copy = catalog.copy

    async def facts(self, profile: AccessProfile) -> RichText:
        locations = (
            str(profile.locations.count)
            if profile.locations.availability == "available"
            else await self.copy.text("catalog.group.unknown")
        )
        ip = (
            str(profile.ip_limit.limit)
            if profile.ip_limit.mode == "limited"
            else await self.copy.text("catalog.group.ip." + profile.ip_limit.mode)
        )
        return await self.copy.fill(
            "catalog.group.facts", name=profile.name, locations=locations, ip=ip
        )

    async def current(self, key: str) -> RichText:
        binding = await self.bindings.binding(key)
        if binding is None:
            return await self.copy.content.get("catalog.group.none")
        if self.directory is not None and binding.panel_id == self.directory.panel_id:
            try:
                profile = await self.directory.selected(binding.profile_id)
                if profile.enabled:
                    return await self.facts(profile)
            except PanelError, GroupUnavailable:
                pass
        return await self.copy.content.get("catalog.group.current_unavailable")

    async def directory_screen(self, params: GroupListParams, *, back: bool) -> Screen:
        offer = await self.catalog.queries.header(params.key)
        selected = params.model_copy(update={"revision": offer.revision})
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        reason = "catalog.group.not_configured"
        if self.directory is not None:
            try:
                page = await self.directory.page(params.cursor)
                reason = "catalog.group.choose" if page.items else "catalog.group.empty"
                for index, profile in enumerate(page.items):
                    action = "group_" + str(index)
                    actions[action] = {"profile_id": profile.id}
                    rows.append((ScreenButton(profile.name, action),))
                if page.next_cursor is not None:
                    actions["next"] = {"cursor": page.next_cursor, "page": params.page + 1}
                    rows.append((await self.catalog.button("catalog.next", "next"),))
            except PanelError, GroupUnavailable:
                reason = "catalog.group.read_failed"
        rows.append((await self.catalog.button("catalog.refresh", "refresh"),))
        await self.catalog.tail(rows, back=back)
        return Screen(
            await self.copy.content.get("catalog.group.title"),
            await self.copy.fill(
                "catalog.group.directory",
                title=offer.metadata.title,
                current=await self.current(params.key),
                page=str(params.page),
                instruction=await self.copy.text(reason),
            ),
            ViewState(route=GROUPS, params=selected.model_dump(), actions=actions),
            tuple(rows),
        )

    async def review(self, form: BindingForm) -> Screen:
        offer = await self.catalog.queries.header(form.offer_key)
        rows: list[tuple[ScreenButton, ...]] = [
            (await self.catalog.button("catalog.group.save", "save"),),
        ]
        await self.catalog.tail(rows, back=True, back_key="catalog.form.cancel")
        return Screen(
            await self.copy.content.get("catalog.form.preview_title"),
            await self.copy.fill(
                "catalog.group.preview",
                title=offer.metadata.title,
                facts=await self.facts(form.profile),
            ),
            ViewState(
                route=GROUP_FORM,
                params=InputFormParams(form_id=form.id, revision=form.revision).model_dump(),
                actions={"save": {}},
            ),
            tuple(rows),
        )
