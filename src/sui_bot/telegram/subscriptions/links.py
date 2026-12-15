"""Independent reveal and native-copy controls; URLs never enter callback state."""

from pydantic import JsonValue

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.integrations.panel.native.subscriptions import SubscriptionURLs
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import can_copy
from sui_bot.telegram.screens import ScreenButton
from sui_bot.telegram.subscriptions.params import SubscriptionParams


async def body(
    copy: SqlCopy, urls: SubscriptionURLs | None, params: SubscriptionParams
) -> RichText:
    if urls is None:
        return await copy.content.get("access.links.unavailable")
    fields: dict[str, RichText] = {}
    for kind in ("happ", "clash"):
        url = getattr(urls, kind)
        if getattr(params, "show_" + kind):
            fields[kind] = await copy.fill(
                "access.links." + kind + ".revealed",
                url=RichText(url, (Entity("code", 0, utf16_length(url)),)),
            )
        else:
            fields[kind] = await copy.content.get("access.links." + kind + ".hidden")
    fields["copy_note"] = await copy.content.get(
        "access.links.copy_note"
        if not all(can_copy(url) for url in (urls.happ, urls.clash))
        else "access.links.copy_empty"
    )
    return await copy.fill("access.links.body", **fields)


async def controls(
    copy: SqlCopy,
    urls: SubscriptionURLs | None,
    params: SubscriptionParams,
    actions: dict[str, dict[str, JsonValue]],
    rows: list[tuple[ScreenButton, ...]],
) -> None:
    if urls is None:
        return
    for kind in ("happ", "clash"):
        shown = getattr(params, "show_" + kind)
        actions[kind] = {"show_" + kind: not shown, "text_page": 0}
        reveal = ScreenButton(
            await copy.text("access.links." + kind + (".hide" if shown else ".show")), kind
        )
        url = getattr(urls, kind)
        buttons = [reveal]
        if can_copy(url):
            buttons.append(ScreenButton(await copy.text("access.links.copy"), copy_text=url))
        rows.append(tuple(buttons))
