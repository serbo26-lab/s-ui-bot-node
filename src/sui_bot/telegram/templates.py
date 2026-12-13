"""Telegram template values come from the verified bot identity, never SQL guesses."""

from aiogram import Bot

from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.rendering import VARIABLE, render


async def bot_template(bot: Bot, value: RichText) -> RichText:
    used = {match[1] for match in VARIABLE.finditer(value.text)}
    variables: dict[str, str] = {}
    if "bot_name" in used:
        variables["bot_name"] = (await bot.me()).first_name
    result = render(value, variables)
    if utf16_length(result.text) > 32768:
        raise ValueError("Rendered text exceeds the supported template size")
    return result
