"""The real trial entry replaces the earlier interface demonstration."""

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import Message

from sui_bot.telegram.trials.controller import TrialController


class TrialLabel(BaseFilter):
    def __init__(self, controller: TrialController) -> None:
        self.controller = controller

    async def __call__(self, message: Message) -> bool:
        return message.text is not None and message.text == await self.controller.views.copy.text(
            "menu.trial"
        )


def router(controller: TrialController) -> Router:
    result = Router(name="new_trials")
    result.message.filter(F.chat.type == "private")
    result.message.register(controller.open_message, Command("trial"))
    result.message.register(controller.open_message, TrialLabel(controller))
    result.callback_query.register(controller.open_callback, F.data == "demo:trial")
    return result
