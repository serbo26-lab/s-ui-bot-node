"""Registered SQL text cards retain native entities and honest template availability."""

from collections.abc import Mapping

from aiogram import Bot
from pydantic import JsonValue

from sui_bot.content.defaults import stock
from sui_bot.content.editing.store import template
from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.content.splitting import split
from sui_bot.content.templates import TEMPLATES
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.quantities import GIB
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.templates import PreviewUnavailable, TemplatePreview, bot_template
from sui_bot.telegram.texts.params import DIRECTORY, SLOT, SlotParams
from sui_bot.telegram.traffic import finite_traffic, size_field

SUBSCRIPTION_BODY = "access.body"


class TextViews:
    def __init__(
        self,
        bot: Bot,
        content: ContentRepository,
        copy: SqlCopy,
        *,
        entries: Mapping[str, str] | None = None,
        previews: Mapping[str, TemplatePreview] | None = None,
    ) -> None:
        self.bot, self.content, self.copy = bot, content, copy
        self.entries = dict(entries or {})
        self.previews = dict(previews or {})

    async def directory(self, *, back: bool, group: JsonValue = None) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        groups = tuple(dict.fromkeys(t.group for t in TEMPLATES.values() if t.group))
        if group is not None and group not in groups:
            raise NavigationUnavailable()
        for index, key in enumerate(TEMPLATES):
            if TEMPLATES[key].group != group or (
                not group and not TEMPLATES[key].directory_visible
            ):
                continue
            action = "slot_" + str(index)
            actions[action] = {"key": key}
            rows.append((await controls.button(self.copy, "texts.slot." + key, action),))
        if not group:
            for tag in groups:
                action = "group_" + tag
                actions[action] = {"group": tag}
                rows.append((await controls.button(self.copy, "texts.group." + tag, action),))
            for action, key in self.entries.items():
                actions[action] = {}
                rows.append((await controls.button(self.copy, key, action),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("texts.title"),
            await self.copy.content.get("texts.directory"),
            ViewState(route=DIRECTORY, params={"group": group} if group else {}, actions=actions),
            tuple(rows),
        )

    async def display(
        self, value: RichText, page: int, raw: bool, *, slot: str = "welcome"
    ) -> tuple[RichText, int, int, bool, RichText]:
        notice = await self.copy.content.get("texts.mode.template" if raw else "texts.mode.result")
        if not raw and template(slot).group and template(slot).variables:
            mode = (
                "texts.section.mode.traffic" if slot == SUBSCRIPTION_BODY else "texts.section.mode"
            )
            notice = await self.copy.content.get(mode)
        if not raw:
            try:
                value = await self.render(value, slot)
            except ValueError:
                raw = True
                notice = await self.copy.content.get(self.slot_key("texts.invalid_existing", slot))
            except PreviewUnavailable:
                raw = True
                notice = await self.copy.content.get("texts.preview_unavailable")
        parts = split(value, 2600) or (
            await self.copy.content.get(self.slot_key("texts.empty", slot)),
        )
        selected = min(page, len(parts) - 1)
        return parts[selected], selected, len(parts), raw, notice

    async def render(self, value: RichText, slot: str) -> RichText:
        spec = template(slot)
        if spec.copy_namespace == "document":
            return spec.validate(value)
        if spec.group:
            spec.validate(value)
            facts = {
                k: await self.copy.content.get("texts.section.sample." + k) for k in spec.variables
            }
            if slot == SUBSCRIPTION_BODY:
                await self.subscription_sample(value, facts)
            return await bot_template(self.bot, value, values=facts)
        preview = self.previews.get(slot)
        return await preview(value) if preview is not None else await bot_template(self.bot, value)

    async def subscription_sample(self, draft: RichText, facts: dict[str, RichText]) -> None:
        # Keep custom SQL examples. Render stock examples with the same unit
        # decisions as a live card, using only invented byte counts.
        used = 5 * (1 << 20)
        if facts["lifetime"] == stock()["texts.section.sample.lifetime"]:
            facts["lifetime"] = await size_field(
                self.copy, SUBSCRIPTION_BODY, draft, "lifetime", used
            )
        if facts["traffic"] == stock()["texts.section.sample.traffic"]:
            facts["traffic"] = await finite_traffic(self.copy, used, GIB)

    async def body(
        self, key: str, value: RichText, page: int, raw: bool, *, slot: str = "welcome"
    ) -> tuple[RichText, int, int, bool]:
        shown, page, count, raw, notice = await self.display(value, page, raw, slot=slot)
        return (
            await self.copy.fill(
                key, value=shown, page=str(page + 1), pages=str(count), mode=notice
            ),
            page,
            count,
            raw,
        )

    async def view_controls(
        self,
        page: int,
        count: int,
        raw: bool,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        await controls.text_pages(self.copy, page, count, actions, rows, prefix="texts")
        action = "result" if raw else "template"
        actions[action] = {"raw": not raw, "text_page": 0}
        rows.append((await controls.button(self.copy, "texts.show." + action, action),))

    async def slot(self, params: SlotParams, *, back: bool) -> Screen:
        template(params.key)
        current = await self.content.snapshot(params.key)
        body, page, count, raw = await self.body(
            self.slot_key("texts.slot.body", params.key),
            current.value,
            params.text_page,
            params.raw,
            slot=params.key,
        )
        selected = params.model_copy(
            update={
                "revision": current.revision,
                "text_page": page,
                "raw": raw,
            }
        )
        actions: dict[str, dict[str, JsonValue]] = {"edit": {}, "refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.copy, "texts.edit", "edit"),),
        ]
        await self.view_controls(page, count, raw, actions, rows)
        rows.append((await controls.button(self.copy, "texts.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("texts.slot." + params.key),
            body,
            ViewState(route=SLOT, params=selected.model_dump(), actions=actions),
            tuple(rows),
        )

    @staticmethod
    def slot_key(key: str, slot: str) -> str:
        return template(slot).copy_key(key)
