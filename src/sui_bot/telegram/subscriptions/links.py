"""Connection-only secrets. No URL is serialized in navigation state."""

from sui_bot.content.models import RichText, utf16_length
from sui_bot.integrations.panel.native.subscriptions import DEFAULT_VISIBLE, SubscriptionURLs
from sui_bot.telegram.content import LinkDetails, document_text_body
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import can_copy, copyable_address
from sui_bot.telegram.screens import ScreenButton

PREFIX = "access.links."
PAGE_UNITS = 3000


def display_entries(urls: SubscriptionURLs, enabled: frozenset[str]) -> tuple[tuple[str, str], ...]:
    entries = []
    for kind, address in urls.visible(enabled):
        entries.append((kind, address))
        if rules := urls.rule_address(kind):
            entries.append(("shadowrocket.rules", rules))
    return tuple(entries)


async def revealed(copy: SqlCopy, kind: str, url: str) -> RichText:
    if utf16_length(url) > PAGE_UNITS:
        return await copy.content.get("ux.links.too_long")
    return await copy.fill(PREFIX + kind + ".revealed", url=copyable_address(url))


async def pages(
    copy: SqlCopy, urls: SubscriptionURLs | None, enabled: frozenset[str] = DEFAULT_VISIBLE
) -> list[RichText]:
    """Only show enabled, available formats; retain the whole address per page."""
    if urls is None:
        return [await copy.content.get("access.links.unavailable")]
    entries = display_entries(urls, enabled)
    if not entries:
        return []
    fields = {kind: await revealed(copy, kind, url) for kind, url in entries}
    copy_note = await copy.content.get(
        "access.links.copy_note"
        if any(not can_copy(url) and utf16_length(url) <= PAGE_UNITS for _, url in entries)
        else "access.links.copy_empty"
    )
    blocks = await connection_blocks(copy, fields, copy_note)
    warning = await copy.content.get("access.commercial_actions")
    result = RichText("")
    for block in blocks:
        result = document_text_body(result, block)
    complete = document_text_body(result, warning)
    if utf16_length(complete.text) <= PAGE_UNITS:
        return [complete]
    # The combined custom two-format template can exceed the detail budget.
    # Preserve the individual label and full URL rather than split or truncate.
    return list(fields.values())


async def connection_blocks(
    copy: SqlCopy, fields: dict[str, RichText], copy_note: RichText
) -> list[RichText]:
    # Keep the existing editable two-app template when both apps are visible.
    # When one is hidden, do not render its label or any hard-coded mention
    # inside that template. Other formats are independent blocks.
    if "clash" in fields and "happ" in fields:
        combined = await copy.fill(
            "access.links.body", clash=fields["clash"], happ=fields["happ"], copy_note=copy_note
        )
        return [
            combined,
            *(value for kind, value in fields.items() if kind not in {"clash", "happ"}),
        ]
    return [*fields.values(), copy_note]


async def controls(
    copy: SqlCopy,
    urls: SubscriptionURLs | None,
    rows: list[tuple[ScreenButton, ...]],
    *,
    allow_import: bool,
    enabled: frozenset[str] = DEFAULT_VISIBLE,
) -> None:
    if urls is None:
        return
    for kind, url in urls.visible(enabled):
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
        await rules_control(copy, urls.rule_address(kind), rows)


async def rules_control(
    copy: SqlCopy, rules: str | None, rows: list[tuple[ScreenButton, ...]]
) -> None:
    if rules and can_copy(rules):
        rows.append((ScreenButton(await copy.text("ux.copy.shadowrocket.rules"), copy_text=rules),))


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
