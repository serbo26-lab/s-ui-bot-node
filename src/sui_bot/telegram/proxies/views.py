"""SQL-backed metadata cards use native URL buttons and bounded shared navigation."""

from pydantic import JsonValue

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import InputFormParams
from sui_bot.telegram.proxies.params import (
    DETAIL,
    DIRECTORY,
    FORM,
    PAGE_SIZE,
    DetailParams,
    PageParams,
)
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram_proxies import store
from sui_bot.telegram_proxies.edit_models import GLOBAL_ACTIONS, INPUT_ACTIONS, Form
from sui_bot.telegram_proxies.models import Mode, Settings
from sui_bot.telegram_proxies.repository import ProxyCatalog


def code(value: str) -> RichText:
    return RichText(value, (Entity("code", 0, utf16_length(value)),))


async def pages(
    copy: SqlCopy,
    page: int,
    count: int,
    actions: dict[str, dict[str, JsonValue]],
    rows: list[tuple[ScreenButton, ...]],
) -> None:
    buttons = []
    for action, target in (("previous", page - 1), ("next", page + 1)):
        if 0 <= target < count:
            actions[action] = {"page": target}
            buttons.append(await controls.button(copy, "proxy." + action, action))
    if buttons:
        rows.append(tuple(buttons))


class ProxyViews:
    def __init__(self, catalog: ProxyCatalog, copy: SqlCopy) -> None:
        self.catalog, self.copy = catalog, copy

    async def setting_text(self, value: Settings) -> RichText:
        return await self.copy.fill(
            "proxy.settings",
            status=await self.copy.content.get("proxy.status." + str(int(value.enabled))),
            audience=await self.copy.content.get("proxy.mode." + value.audience),
        )

    async def directory(self, params: PageParams, *, back: bool) -> Screen:
        current = await self.catalog.read()
        count = max(1, (len(current.entries) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(params.page, count - 1)
        actions: dict[str, dict[str, JsonValue]] = {
            "refresh": {},
            "add": {"revision": current.revision},
            "global_enabled": {"revision": current.revision},
        }
        rows: list[tuple[ScreenButton, ...]] = []
        for index, item in enumerate(current.entries[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]):
            action = "entry_" + str(index)
            actions[action] = {"identifier": item.id}
            label = await self.copy.fill(
                "proxy.row",
                title=item.value.title,
                status=await self.copy.content.get("proxy.status." + str(int(item.value.enabled))),
            )
            rows.append((ScreenButton(label.text, action),))
        await pages(self.copy, page, count, actions, rows)
        rows.append((await controls.button(self.copy, "proxy.add", "add"),))
        rows.append((await controls.button(self.copy, "proxy.global_enabled", "global_enabled"),))
        for audience in ("paid_only", "paid_or_trial"):
            action = "audience_" + audience
            actions[action] = {"revision": current.revision, "audience": audience}
            rows.append((await controls.button(self.copy, "proxy.audience." + audience, action),))
        rows.append((await controls.button(self.copy, "texts.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("admin.proxies"),
            await self.copy.fill(
                "proxy.directory",
                settings=await self.setting_text(current.settings),
                count=str(len(current.entries)),
                page=str(page + 1),
                pages=str(count),
            ),
            ViewState(route=DIRECTORY, params={"page": page}, actions=actions),
            tuple(rows),
        )

    async def detail(self, identifier: int, *, back: bool) -> Screen:
        current = await self.catalog.read()
        item = store.selected(current, identifier)
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        for action in ("title", "url", "enabled", "remove"):
            actions[action] = {}
            rows.append((await controls.button(self.copy, "proxy." + action, action),))
        for mode in Mode:
            action = "mode_" + mode.value
            actions[action] = {"mode": mode.value}
            rows.append((await controls.button(self.copy, "proxy.mode." + mode.value, action),))
        index = current.entries.index(item)
        for action, available in (("up", index > 0), ("down", index < len(current.entries) - 1)):
            if available:
                actions[action] = {}
                rows.append((await controls.button(self.copy, "proxy." + action, action),))
        rows.append((await controls.button(self.copy, "texts.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("proxy.detail.title"),
            await self.copy.fill(
                "proxy.detail",
                title=item.value.title,
                url=code(item.value.url),
                status=await self.copy.content.get("proxy.status." + str(int(item.value.enabled))),
                mode=await self.copy.content.get("proxy.mode." + item.value.mode),
                settings=await self.setting_text(current.settings),
            ),
            ViewState(
                route=DETAIL,
                params=DetailParams(identifier=identifier, revision=current.revision).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

    async def form(self, form: Form) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        if form.phase in {"title", "url"}:
            body = await self.copy.content.get("proxy.prompt." + form.phase)
        else:
            if form.request.action in GLOBAL_ACTIONS:
                value = await self.setting_text(form.draft.settings())
            else:
                item = form.draft.value()
                value = await self.copy.fill(
                    "proxy.preview.value",
                    title=item.title,
                    url=code(item.url),
                    status=await self.copy.content.get("proxy.status." + str(int(item.enabled))),
                    mode=await self.copy.content.get("proxy.mode." + item.mode),
                )
            body = await self.copy.fill(
                "proxy.preview",
                value=value,
                operation=await self.copy.content.get("proxy.operation." + form.request.action),
            )
            actions["save"] = {}
            rows.append((await controls.button(self.copy, "proxy.save", "save"),))
            if form.request.action in INPUT_ACTIONS:
                actions["edit"] = {}
                rows.append((await controls.button(self.copy, "texts.edit_again", "edit"),))
        await controls.tail(self.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            await self.copy.content.get("proxy.form.title"),
            body,
            ViewState(
                route=FORM,
                params=InputFormParams(form_id=form.id, revision=form.revision).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )
