"""Block only withdrawn root entries; explicit contextual and financial routes stay separate."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from sui_bot.content.repository import ContentRepository
from sui_bot.features.models import MENU_FEATURES, Feature, FeatureUnavailable
from sui_bot.features.repository import FeatureRepository
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.menu.keyboard import MenuKeyboard
from sui_bot.telegram.menu.receipts.models import Reason
from sui_bot.telegram.menu.refresh import MenuRefresh

ROOT_COMMANDS = {
    "/profile": Feature.PROFILE,
    "/catalog": Feature.CATALOG,
    "/proxy": Feature.PROXY,
    "/trial": Feature.TRIAL,
    "/faq": Feature.FAQ,
    "/support": Feature.SUPPORT,
    "/subscriptions": Feature.SUBSCRIPTIONS,
}
CATALOG_DEMO_CALLBACKS = frozenset(
    {
        "demo:catalog",
        "demo:text:catalog",
        "demo:invoice:month",
        "demo:invoice:year",
        "demo:text:month",
        "demo:text:year",
    }
)
ROOT_CALLBACKS = {
    **dict.fromkeys(CATALOG_DEMO_CALLBACKS, Feature.CATALOG),
    "demo:trial": Feature.TRIAL,
    "demo:proxy": Feature.PROXY,
    "demo:faq": Feature.FAQ,
    "demo:support": Feature.SUPPORT,
    "demo:subscription": Feature.SUBSCRIPTIONS,
    "demo:text:subscription": Feature.SUBSCRIPTIONS,
    "demo:links": Feature.SUBSCRIPTIONS,
}


class MenuEntryGuard(BaseMiddleware):
    def __init__(
        self,
        content: ContentRepository,
        policy: FeatureRepository,
        keyboard: MenuKeyboard,
        allowed: Callable[[int], bool],
        refresh: MenuRefresh,
    ) -> None:
        self.content, self.policy, self.keyboard, self.allowed = content, policy, keyboard, allowed
        self.refresh = refresh

    async def feature(self, event: TelegramObject) -> Feature | None:
        if isinstance(event, CallbackQuery):
            return ROOT_CALLBACKS.get(event.data or "")
        if not isinstance(event, Message) or not event.text:
            return None
        words = event.text.split(maxsplit=1)
        command = words[0].split("@", 1)[0] if words else ""
        if command in ROOT_COMMANDS:
            return ROOT_COMMANDS[command]
        labels = await self.content.get_many(tuple("menu." + item.value for item in MENU_FEATURES))
        selected = next(
            (
                item
                for item, label in zip(MENU_FEATURES, labels, strict=True)
                if event.text == label.text
            ),
            None,
        )
        # Information already owns section-wide withdrawal and its unavailable card.
        return None if selected == Feature.INFORMATION else selected

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        actor = private_actor(event)
        if actor is None or not self.allowed(actor.id):
            return await handler(event, data)
        feature = await self.feature(event)
        if feature is None:
            return await handler(event, data)
        try:
            enabled = (await self.policy.get()).root_enabled(feature)
        except FeatureUnavailable:
            enabled = False
        if enabled:
            return await handler(event, data)
        if isinstance(event, CallbackQuery):
            notice = await self.content.get("menu.callback_unavailable")
            await event.answer(notice.text, show_alert=True)
        elif isinstance(event, Message) and isinstance(update := data.get("event_update"), Update):
            notice = await self.content.get("menu.entry_unavailable")
            await self.refresh.show(
                actor.id,
                notice,
                await self.keyboard.build(actor.id),
                reason=Reason.EXPLICIT,
                update_id=update.update_id,
            )
        return None
