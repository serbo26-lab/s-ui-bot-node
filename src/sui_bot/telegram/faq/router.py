"""Use the same SQL menu label without a second FAQ content or navigation system."""

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import Message

from sui_bot.monitoring.models import Event
from sui_bot.telegram.faq.controller import FaqController


class MenuLabel(BaseFilter):
    def __init__(self, controller: FaqController) -> None:
        self.controller = controller

    async def __call__(self, message: Message) -> bool:
        return message.text is not None and message.text == await self.controller.views.label(
            "menu.faq"
        )


def router(controller: FaqController) -> Router:
    result = Router(name="faq_browser")
    result.message.filter(F.chat.type == "private")
    result.message.register(
        controller.open_message, Command("faq"), flags={"monitoring_event": Event.FAQ}
    )
    result.message.register(
        controller.open_message, MenuLabel(controller), flags={"monitoring_event": Event.FAQ}
    )
    return result
