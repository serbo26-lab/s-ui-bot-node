"""SQL-backed group cards display current native facts and honest unavailability."""

from pydantic import JsonValue

from sui_bot.catalog.binding.directory import GroupDirectory
from sui_bot.catalog.binding.interaction import GroupBindings
from sui_bot.catalog.binding.models import BindingForm, GroupUnavailable
from sui_bot.catalog.binding.transfers import Plan
from sui_bot.content.models import RichText, utf16_length
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.catalog.groups.params import GROUP_FORM, GROUPS, TRANSFER, GroupListParams
from sui_bot.telegram.catalog.params import InputFormParams
from sui_bot.telegram.catalog.views import CatalogViews
from sui_bot.telegram.screens import Screen, ScreenButton


class GroupViews:
    def __init__(
        self, catalog: CatalogViews, bindings: GroupBindings, directory: GroupDirectory | None
    ) -> None:
        self.catalog, self.bindings, self.directory = catalog, bindings, directory
        self.copy = catalog.copy

    async def facts(self, group: NativeGroupFacts) -> RichText:
        locations = str(group.locations_count)
        ip = (
            str(group.ip_limit.limit)
            if group.ip_limit.mode == "limited"
            else await self.copy.text("catalog.group.ip." + group.ip_limit.mode)
        )
        return await self.copy.fill(
            "catalog.group.facts", name=group.name, locations=locations, ip=ip
        )

    async def transfer(self, plan: Plan) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        if not plan.unsafe:
            rows.append((await self.catalog.button("transfer.confirm", "save"),))
            actions["save"] = {}
        await self.catalog.tail(rows, back=True)
        return Screen(
            await self.copy.content.get("transfer.open"),
            await self.copy.fill(
                "transfer.preview",
                old=plan.previous,
                new=plan.destination,
                count=str(plan.affected),
                unsafe=str(plan.unsafe),
            ),
            ViewState(route=TRANSFER, params=plan.model_dump(), actions=actions),
            tuple(rows),
        )

    async def current(self, key: str) -> RichText:
        binding = await self.bindings.binding(key)
        if binding is None:
            return await self.copy.content.get("catalog.group.none")
        if self.directory is not None and binding.panel_key == self.directory.panel_key:
            try:
                group = await self.directory.selected(binding.group_name)
                return await self.facts(group)
            except PanelError, GroupUnavailable:
                pass
        return await self.copy.content.get("catalog.group.current_unavailable")

    async def group_label(self, index: int, name: str) -> str:
        compact = " ".join(name.split())
        if utf16_length(compact) <= 38:
            return compact
        return (
            await self.copy.fill(
                "catalog.group.compact",
                number=str(index + 1),
                start=compact[:12],
                end=compact[-6:],
            )
        ).text

    async def directory_screen(self, params: GroupListParams, *, back: bool) -> Screen:
        offer = await self.catalog.queries.offer_header(params.key)
        selected = params.model_copy(update={"revision": offer.revision})
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        reason = "catalog.group.not_configured"
        if self.directory is not None:
            try:
                page = await self.directory.page(params.cursor)
                reason = "catalog.group.choose" if page.items else "catalog.group.empty"
                for index, name in enumerate(page.items):
                    action = "group_" + str(index)
                    actions[action] = {"group_name": name}
                    rows.append((ScreenButton(await self.group_label(index, name), action),))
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
                facts=await self.facts(form.group),
            ),
            ViewState(
                route=GROUP_FORM,
                params=InputFormParams(form_id=form.id, revision=form.revision).model_dump(),
                actions={"save": {}},
            ),
            tuple(rows),
        )
