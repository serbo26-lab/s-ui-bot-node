"""Connection-only secrets. No URL is serialized in navigation state."""

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.splitting import fragment, split
from sui_bot.integrations.panel.native.subscriptions import SubscriptionURLs
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import can_copy
from sui_bot.telegram.screens import ScreenButton

PREFIX = "access.links."
PAGE_UNITS = 3000


def pages(value: RichText) -> tuple[RichText, ...]:
    """Move a complete masked address to the next page if needed."""
    result = []
    while utf16_length(value.text) > PAGE_UNITS:
        first = split(value, PAGE_UNITS)[0]
        end = utf16_length(first.text)
        for e in value.entities:
            if e.type == "spoiler" and 0 < e.offset < end < e.offset + e.length:
                end = e.offset
                break
        result.append(fragment(value, 0, end))
        value = fragment(value, end, utf16_length(value.text))
    return (*result, value)


async def body(copy: SqlCopy, urls: SubscriptionURLs | None) -> RichText:
    if urls is None:
        return await copy.content.get("access.links.unavailable")
    fields: dict[str, RichText] = {}
    for kind in ("happ", "clash"):
        url = getattr(urls, kind)
        if utf16_length(url) > PAGE_UNITS:
            fields[kind] = await copy.content.get("ux.links.too_long")
            continue
        fields[kind] = await copy.fill(
            PREFIX + kind + ".revealed",
            url=RichText(url, (Entity("spoiler", 0, utf16_length(url)),)),
        )
    fields["copy_note"] = await copy.content.get(
        "access.links.copy_note"
        if any(
            not can_copy(url) and utf16_length(url) <= PAGE_UNITS for url in (urls.happ, urls.clash)
        )
        else "access.links.copy_empty"
    )
    return await copy.fill("access.links.body", **fields)


async def controls(
    copy: SqlCopy,
    urls: SubscriptionURLs | None,
    rows: list[tuple[ScreenButton, ...]],
) -> None:
    if urls is None:
        return
    for kind, url in (("clash", urls.clash), ("happ", urls.happ)):
        if can_copy(url):
            rows.append(
                (ScreenButton(await copy.text("ux.copy." + kind), copy_text=url, style="primary"),)
            )
