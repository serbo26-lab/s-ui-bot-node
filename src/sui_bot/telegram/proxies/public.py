"""Every catalog presentation rechecks current visibility and subscription terms."""

from collections.abc import Callable
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import CallbackQuery, Message
from pydantic import JsonValue

from sui_bot.content.splitting import split
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.proxies.params import PAGE_SIZE, PUBLIC, PageParams
from sui_bot.telegram.proxies.views import pages
from sui_bot.telegram.screens import Screen, ScreenButton, ScreenPublisher
from sui_bot.telegram.templates import bot_template
from sui_bot.telegram_proxies.models import ProxyConflict, ProxyUnavailable
from sui_bot.telegram_proxies.reading import CustomerProxies

MENU_COPY = "menu.proxy"


class PublicProxies:
    def __init__(
        self,
        source: CustomerProxies,
        copy: SqlCopy,
        publisher: ScreenPublisher,
        allowed: Callable[[int], bool],
        locks: ActorLocks,
    ) -> None:
        self.source, self.copy, self.publisher, self.allowed, self.locks = (
            source,
            copy,
            publisher,
            allowed,
            locks,
        )

    async def screen(self, actor: int, params: PageParams) -> Screen:
        current = await self.source.read(actor, now=datetime.now(UTC))
        count = max(1, (len(current.entries) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(params.page, count - 1)
        description = await bot_template(
            self.publisher.bot, await self.copy.content.get("proxy.body")
        )
        parts = split(description, 2400) or (description,)
        text_page = min(params.text_page, len(parts) - 1)
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = [
            (ScreenButton(item.value.title, url=item.value.url),)
            for item in current.entries[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
        ]
        await pages(self.copy, page, count, actions, rows)
        await controls.text_pages(self.copy, text_page, len(parts), actions, rows, prefix="texts")
        if not current.rights_available:
            actions["refresh"] = {}
            rows.append((await controls.button(self.copy, "texts.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=False)
        notice_key = "proxy.public.available" if current.entries else "proxy.public.empty"
        if not current.rights_available:
            notice_key = "proxy.public.unreliable"
        notice = await self.copy.content.get(notice_key)
        body = (
            await self.copy.fill(
                "proxy.public.body",
                description=parts[text_page],
                status=notice,
                page=str(page + 1),
                pages=str(count),
            )
            if current.entries
            else await self.copy.fill(
                "proxy.public.no_entries", description=parts[text_page], status=notice
            )
        )
        return Screen(
            await self.copy.content.get(MENU_COPY),
            body,
            ViewState(route=PUBLIC, params={"page": page, "text_page": text_page}, actions=actions),
            tuple(rows),
        )

    async def show(self, actor: int, params: PageParams, *, message_id: int | None = None) -> None:
        try:
            frame = await self.screen(actor, params)
        except ProxyConflict, ProxyUnavailable:
            frame = Screen(
                await self.copy.content.get(MENU_COPY),
                await self.copy.content.get("proxy.public.unavailable"),
                ViewState(route=PUBLIC, actions={"refresh": {}}),
                (
                    (await controls.button(self.copy, "texts.refresh", "refresh"),),
                    (await controls.button(self.copy, "button.close", "close"),),
                ),
            )
        await self.publisher.show(actor, frame, now=datetime.now(UTC), message_id=message_id)

    async def open_message(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is not None and self.allowed(actor.id):
            async with self.locks.hold(actor.id):
                await self.show(actor.id, PageParams())

    async def open_legacy(self, query: CallbackQuery) -> None:
        actor = private_actor(query)
        if actor is None or not self.allowed(actor.id) or not isinstance(query.message, Message):
            await query.answer()
            return
        async with self.locks.hold(actor.id):
            await self.show(actor.id, PageParams(), message_id=query.message.message_id)
            await query.answer()

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        if not self.allowed(view.actor_id) or view.state.route != PUBLIC:
            raise NavigationUnavailable()
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=False
            )
        elif action.name in {"refresh", "previous", "next", "text_previous", "text_next"}:
            await self.show(
                view.actor_id,
                PageParams.model_validate({**view.state.params, **action.params}),
                message_id=message_id,
            )
        else:
            raise NavigationUnavailable()
        return None


class ProxyLabel(BaseFilter):
    def __init__(self, copy: SqlCopy) -> None:
        self.copy = copy

    async def __call__(self, message: Message) -> bool:
        return message.text is not None and message.text == await self.copy.text(MENU_COPY)


def router(controller: PublicProxies) -> Router:
    result = Router(name="telegram_proxies")
    result.message.filter(F.chat.type == "private")
    result.message.register(controller.open_message, Command("proxy"))
    result.message.register(controller.open_message, ProxyLabel(controller.copy))
    result.callback_query.register(controller.open_legacy, F.data == "demo:proxy")
    return result
