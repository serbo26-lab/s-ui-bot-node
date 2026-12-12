"""The real support menu replaces the synthetic demonstration route."""

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import Message

from sui_bot.telegram.support.controller import SupportController


class SupportLabel(BaseFilter):
    def __init__(self, controller: SupportController) -> None:
        self.controller = controller

    async def __call__(self, message: Message) -> bool:
        return (
            message.text is not None
            and message.text == await self.controller.directories.copy.text("menu.support")
        )


def router(controller: SupportController) -> Router:
    result = Router(name="support_browser")
    result.message.filter(F.chat.type == "private")
    result.message.register(controller.open_message, Command("support"))
    result.message.register(controller.open_message, SupportLabel(controller))
    result.callback_query.register(controller.open_callback, F.data == "demo:support")
    return result
