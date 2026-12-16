"""Telegram template values come from the verified bot identity, never SQL guesses."""

from collections.abc import Awaitable, Callable, Mapping

from aiogram import Bot

from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.rendering import VARIABLE, render

type TemplatePreview = Callable[[RichText], Awaitable[RichText]]


class PreviewUnavailable(RuntimeError):
    """The stored template remains valid while its preview facts are unavailable."""


async def bot_template(
    bot: Bot, value: RichText, *, values: Mapping[str, str | RichText] | None = None
) -> RichText:
    used = {match[1] for match in VARIABLE.finditer(value.text)}
    variables: dict[str, str | RichText] = dict(values or {})
    if "bot_name" in used:
        variables["bot_name"] = (await bot.me()).first_name
    result = render(value, variables)
    if utf16_length(result.text) > 32768:
        raise ValueError("Rendered text exceeds the supported template size")
    return result
