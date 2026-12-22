"""Connection-only secrets. No URL is serialized in navigation state."""

from sui_bot.content.models import RichText, utf16_length
from sui_bot.integrations.panel.native.subscriptions import SubscriptionURLs
from sui_bot.telegram.content import LinkDetails, document_text_body
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import can_copy, copyable_address
from sui_bot.telegram.screens import ScreenButton

PREFIX = "access.links."
PAGE_UNITS = 3000


async def pages(copy: SqlCopy, urls: SubscriptionURLs | None) -> list[RichText]:
    """Keep the app label and its entire address on the same page."""
    if urls is None:
        return [await copy.content.get("access.links.unavailable")]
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
    warning = await copy.content.get("access.commercial_actions")
    combined = document_text_body(await copy.fill("access.links.body", **fields), warning)
    if utf16_length(combined.text) <= PAGE_UNITS:
        return [combined]
    return [fields["clash"], fields["happ"]]


async def controls(
    copy: SqlCopy,
    urls: SubscriptionURLs | None,
    rows: list[tuple[ScreenButton, ...]],
    *,
    allow_import: bool,
) -> None:
    if urls is None:
        return
    for kind, url in (("clash", urls.clash), ("happ", urls.happ)):
        page = urls.import_page(kind) if allow_import else None
        buttons = []
        if page:
            buttons.append(
                ScreenButton(await copy.text("ux.import." + kind), url=page, style="primary")
            )
        if can_copy(url):
            label = "ux.import.copy" if page else "ux.copy." + kind
            buttons.append(ScreenButton(await copy.text(label), copy_text=url))
        if buttons:
            rows.append(tuple(buttons))


def layout(
    bodies: tuple[RichText, ...],
    addresses: tuple[RichText, ...] | list[RichText],
    summary: RichText,
) -> list[tuple[RichText, LinkDetails | None]]:
    """Repeat short facts on address pages without splitting an address."""
    result: list[tuple[RichText, LinkDetails | None]] = [(body, None) for body in bodies]
    for index, value in enumerate(addresses):
        details = LinkDetails(summary, value)
        if utf16_length(bodies[0].text + summary.text + value.text) > 3900:
            result.append((RichText(""), details))
        elif index:
            result.append((bodies[0], details))
        else:
            result[0] = (bodies[0], details)
    return result
