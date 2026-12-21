"""SQL-backed buttons, text pagination and exits shared by administrative features."""

from pydantic import JsonValue

from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import ScreenButton


async def button(copy: SqlCopy, key: str, action: str) -> ScreenButton:
    return ScreenButton(await copy.text(key), action)


async def payment_link(copy: SqlCopy, url: str) -> ScreenButton:
    return ScreenButton(await copy.text("checkout.pay"), url=url, style="success")


async def text_pages(
    copy: SqlCopy,
    page: int,
    count: int,
    actions: dict[str, dict[str, JsonValue]],
    rows: list[tuple[ScreenButton, ...]],
    *,
    prefix: str,
) -> None:
    buttons = []
    for action, target in (("text_previous", page - 1), ("text_next", page + 1)):
        if 0 <= target < count:
            actions[action] = {"text_page": target}
            buttons.append(await button(copy, prefix + "." + action, action))
    if buttons:
        rows.append(tuple(buttons))


async def pages(
    copy: SqlCopy,
    page: int,
    count: int,
    actions: dict[str, dict[str, JsonValue]],
    rows: list[tuple[ScreenButton, ...]],
    *,
    prefix: str,
) -> None:
    buttons = []
    for action, target in (("previous", page - 1), ("next", page + 1)):
        if 0 <= target < count:
            actions[action] = {"page": target}
            buttons.append(await button(copy, prefix + action, action))
    if buttons:
        rows.append(tuple(buttons))


async def tail(
    copy: SqlCopy,
    rows: list[tuple[ScreenButton, ...]],
    *,
    back: bool,
    back_key: str = "button.back",
) -> None:
    if back:
        rows.append((await button(copy, back_key, "back"),))
    rows.append((await button(copy, "button.close", "close"),))
