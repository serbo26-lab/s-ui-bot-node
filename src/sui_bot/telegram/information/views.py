"""Current flags gate SQL copy, document links and separately configured feedback."""

from aiogram import Bot
from pydantic import JsonValue

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.splitting import split
from sui_bot.content.templates import TEMPLATES
from sui_bot.information.contacts import PublicContacts
from sui_bot.information.models import Information, InformationUnavailable
from sui_bot.information.repository import InformationRepository
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.information.params import (
    ADMIN,
    CONFIRM,
    FEEDBACK,
    PUBLIC,
    BrowseParams,
    SettingsParams,
)
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.templates import bot_template

INFO_PREFIX = "information."

DOCUMENTS = ("privacy", "agreement")
REFRESH_COPY = "texts.refresh"


class InformationViews:
    def __init__(
        self, bot: Bot, repository: InformationRepository, copy: SqlCopy, contacts: PublicContacts
    ) -> None:
        self.bot, self.repository, self.copy, self.contacts = bot, repository, copy, contacts

    async def unavailable(self) -> Screen:
        return Screen(
            await self.copy.content.get("information.title"),
            await self.copy.content.get("information.unavailable"),
            ViewState(route=PUBLIC, params=BrowseParams().model_dump(), actions={"refresh": {}}),
            (
                (await controls.button(self.copy, REFRESH_COPY, "refresh"),),
                (await controls.button(self.copy, "button.close", "close"),),
            ),
        )

    async def build(self, params: BrowseParams, *, feedback: bool) -> Screen:
        current = await self.repository.get(public=True)
        if feedback and not current.visibility.feedback_enabled:
            raise InformationUnavailable()
        key = "information.feedback.body" if feedback else "information.body"
        try:
            value = await bot_template(self.bot, await self.copy.content.get(key))
        except ValueError, KeyError:
            raise InformationUnavailable() from None
        parts = split(value, 2200) or (await self.copy.content.get("information.empty"),)
        page = min(params.text_page, len(parts) - 1)
        link_pages = max(1, (len(current.links) + 7) // 8)
        link_page = min(params.links_page, link_pages - 1)
        params = params.model_copy(update={"text_page": page, "links_page": link_page})
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        if feedback:
            body = await self.copy.fill(
                "information.feedback.content",
                value=parts[page],
                contacts=await self.feedback_contacts(),
                page=str(page + 1),
                pages=str(len(parts)),
            )
        else:
            body = await self.copy.fill(
                "information.public.body",
                value=parts[page],
                page=str(page + 1),
                pages=str(len(parts)),
                link_page=str(link_page + 1),
                link_pages=str(link_pages),
            )
            await self.link_controls(current, link_page, link_pages, actions, rows)
        await controls.text_pages(self.copy, page, len(parts), actions, rows, prefix="texts")
        rows.append((await controls.button(self.copy, REFRESH_COPY, "refresh"),))
        await controls.tail(self.copy, rows, back=feedback)
        return Screen(
            await self.copy.content.get(
                "information.feedback" if feedback else "information.title"
            ),
            body,
            ViewState(
                route=FEEDBACK if feedback else PUBLIC, params=params.model_dump(), actions=actions
            ),
            tuple(rows),
        )

    async def link_controls(
        self,
        current: Information,
        page: int,
        pages: int,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        for name in DOCUMENTS:
            key = INFO_PREFIX + name + ".url"
            try:
                address = TEMPLATES[key].validate(await self.copy.content.get(key))
            except KeyError, ValueError:
                continue
            if address.text:
                rows.append(
                    (ScreenButton(await self.copy.text(INFO_PREFIX + name), url=address.text),)
                )
        rows.extend(
            (ScreenButton(item.value.label, url=item.value.url),)
            for item in current.links[page * 8 : (page + 1) * 8]
        )
        for name, target in (("links_previous", page - 1), ("links_next", page + 1)):
            if 0 <= target < pages:
                actions[name] = {"links_page": target}
                rows.append((await controls.button(self.copy, INFO_PREFIX + name, name),))
        if current.visibility.feedback_enabled:
            actions["feedback"] = {}
            rows.append((await controls.button(self.copy, "information.feedback", "feedback"),))

    async def feedback_contacts(self) -> RichText:
        parts: list[RichText] = []
        if self.contacts.telegram_username is not None:
            label = "@" + self.contacts.telegram_username
            parts.append(
                await self.copy.fill(
                    "information.contact.telegram",
                    value=RichText(
                        label,
                        (
                            Entity(
                                "text_link",
                                0,
                                utf16_length(label),
                                {"url": "tg://resolve?domain=" + self.contacts.telegram_username},
                            ),
                        ),
                    ),
                )
            )
        if self.contacts.email is not None:
            value = self.contacts.email
            parts.append(
                await self.copy.fill(
                    "information.contact.email",
                    value=RichText(value, (Entity("email", 0, utf16_length(value)),)),
                )
            )
        if not parts:
            return await self.copy.content.get("information.contacts.empty")
        if len(parts) == 1:
            return parts[0]
        return await self.copy.fill("information.contacts", telegram=parts[0], email=parts[1])

    async def settings(self, *, back: bool) -> Screen:
        current = await self.repository.get()
        params = SettingsParams(revision=current.revision, visibility=current.visibility)
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.copy, "information.link.menu", "links"),),
            (await controls.button(self.copy, "information.privacy", "privacy"),),
            (await controls.button(self.copy, "information.agreement", "agreement"),),
            (await controls.button(self.copy, "information.setting.menu", "menu"),),
            (await controls.button(self.copy, "information.setting.feedback", "feedback"),),
            (await controls.button(self.copy, "texts.slot.information.body", "body"),),
            (
                await controls.button(
                    self.copy, "texts.slot.information.feedback.body", "feedback_body"
                ),
            ),
            (await controls.button(self.copy, REFRESH_COPY, "refresh"),),
        ]
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("information.admin.title"),
            await self.copy.fill(
                "information.settings",
                menu=await self.status(current.visibility.enabled),
                feedback=await self.status(current.visibility.feedback_enabled),
                count=str(len(current.links)),
            ),
            ViewState(
                route=ADMIN,
                params=params.model_dump(),
                actions={
                    key: {}
                    for key in (
                        *DOCUMENTS,
                        "links",
                        "menu",
                        "feedback",
                        "body",
                        "feedback_body",
                        "refresh",
                    )
                },
            ),
            tuple(rows),
        )

    async def status(self, value: bool) -> RichText:
        return await self.copy.content.get(
            "information.enabled" if value else "information.disabled"
        )

    async def confirmation(self, params: SettingsParams) -> Screen:
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.copy, "information.confirm", "confirm"),)
        ]
        await controls.tail(self.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            await self.copy.content.get("information.confirm.title"),
            await self.copy.fill(
                "information.confirm.body",
                menu=await self.status(params.visibility.enabled),
                feedback=await self.status(params.visibility.feedback_enabled),
            ),
            ViewState(route=CONFIRM, params=params.model_dump(), actions={"confirm": {}}),
            tuple(rows),
        )
