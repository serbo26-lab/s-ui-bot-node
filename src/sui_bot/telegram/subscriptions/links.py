"""Connection-only secrets. No URL is serialized in navigation state."""

from sui_bot.content.models import RichText, utf16_length
from sui_bot.integrations.panel.native.subscriptions import SubscriptionURLs
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import can_copy, copyable_address
from sui_bot.telegram.screens import ScreenButton

PREFIX = "access.links."
PAGE_UNITS = 3000


async def pages(copy: SqlCopy, urls: SubscriptionURLs | None) -> tuple[RichText, ...]:
    """Keep the app label and its entire address on the same page."""
    if urls is None:
        return (await copy.content.get("access.links.unavailable"),)
    fields: dict[str, RichText] = {}
    for kind in ("clash", "happ"):
        url = getattr(urls, kind)
        if utf16_length(url) > PAGE_UNITS:
            fields[kind] = await copy.content.get("ux.links.too_long")
            continue
        fields[kind] = await copy.fill(PREFIX + kind + ".revealed", url=copyable_address(url))
    fields["copy_note"] = await copy.content.get(
        "access.links.copy_note"
        if any(
            not can_copy(url) and utf16_length(url) <= PAGE_UNITS for url in (urls.happ, urls.clash)
        )
        else "access.links.copy_empty"
    )
    combined = await copy.fill("access.links.body", **fields)
    if utf16_length(combined.text) <= PAGE_UNITS:
        return (combined,)
    return (fields["clash"], fields["happ"])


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
