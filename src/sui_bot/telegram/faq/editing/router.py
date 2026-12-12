"""Administrative entry and draft input; callbacks use the common dispatcher."""

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import Message

from sui_bot.telegram.faq.editing.controller import AdminFaqController


class AdminMenu(BaseFilter):
    def __init__(self, controller: AdminFaqController) -> None:
        self.controller = controller

    async def __call__(self, message: Message) -> bool:
        return message.text is not None and message.text == await self.controller.views.label(
            "menu.admin"
        )


def router(controller: AdminFaqController) -> Router:
    result = Router(name="faq_administration")
    result.message.filter(F.chat.type == "private")
    result.message.register(controller.open_message, Command("admin"))
    result.message.register(controller.open_message, AdminMenu(controller))
    return result
