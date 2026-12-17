"""The actual subscription entry supersedes the synthetic demonstration route."""

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import Message

from sui_bot.telegram.access_notices import OPEN
from sui_bot.telegram.subscriptions.controller import SubscriptionController


class SubscriptionLabel(BaseFilter):
    def __init__(self, controller: SubscriptionController) -> None:
        self.controller = controller

    async def __call__(self, message: Message) -> bool:
        return message.text is not None and message.text == await self.controller.views.copy.text(
            "menu.subscriptions"
        )


def router(controller: SubscriptionController) -> Router:
    result = Router(name="native_subscriptions")
    result.message.filter(F.chat.type == "private")
    result.message.register(controller.open_message, Command("subscriptions"))
    result.message.register(controller.open_message, SubscriptionLabel(controller))
    result.callback_query.register(
        controller.open_callback,
        F.data.in_({OPEN, "demo:subscription", "demo:text:subscription", "demo:links"}),
    )
    return result
