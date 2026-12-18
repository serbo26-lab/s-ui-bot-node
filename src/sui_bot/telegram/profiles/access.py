"""Display up to three current subscriptions without disclosing connection data."""

from datetime import UTC, datetime

from pydantic import JsonValue

from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.content.models import RichText
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.profiles.access import Card, observe
from sui_bot.subscriptions.catalog import CatalogChanged, CustomerSubscriptions
from sui_bot.subscriptions.reading import SubscriptionUnavailable
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import ScreenButton
from sui_bot.trials.models import TrialUnavailable


async def line(copy: SqlCopy, card: Card) -> str:
    if card.client.expiry < 0:
        expiry = await copy.text("access.waiting_start")
    elif not card.client.expiry:
        expiry = await copy.text("access.no_expiry")
    else:
        try:
            expiry = await copy.format_time(
                datetime.fromtimestamp(card.client.expiry, UTC), "access.date_format"
            )
        except ValueError, OverflowError, OSError:
            expiry = await copy.text("access.unknown")
    kind = await copy.text("staff.trial" if card.trial else "staff.paid")
    return (
        await copy.fill(
            "staff.card", kind=kind, name=card.client.name, offer=card.plan, expiry=expiry
        )
    ).text


async def access(
    copy: SqlCopy,
    source: CustomerSubscriptions | None,
    actor: int,
    page: int,
    actions: dict[str, dict[str, JsonValue]],
    rows: list[tuple[ScreenButton, ...]],
) -> RichText:
    if source is None:
        return await copy.content.get("staff.offline")
    now = datetime.now(UTC)
    try:
        observation = await observe(source, actor, now)
    except (
        PanelError,
        SubscriptionUnavailable,
        CatalogChanged,
        TrialUnavailable,
        CatalogUnavailable,
    ):
        return await copy.content.get("staff.offline")
    cards = observation.active
    count = max(1, (len(cards) + 2) // 3)
    page = min(page, count - 1)
    shown = [await line(copy, c) for c in cards[page * 3 : page * 3 + 3]]
    await controls.pages(copy, page, count, actions, rows, prefix="staff.")
    trials = sum(c.trial for c in cards)
    return await copy.fill(
        "staff.access",
        paid=str(len(cards) - trials),
        trial=str(trials),
        plans=", ".join(observation.plans) or await copy.text("staff.none"),
        date=await copy.format_time(now, "admin.profile.date_format"),
        cards="\n".join(shown) or await copy.text("staff.none"),
        page=str(page + 1),
        pages=str(count),
    )
