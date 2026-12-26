"""Display up to three managed subscriptions without disclosing connection data."""

from datetime import UTC, datetime

from pydantic import JsonValue

from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.content.models import RichText
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client_ip import ClientIP
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.integrations.panel.native.subscriptions import FORMAT_ORDER
from sui_bot.profiles.access import Card, observe
from sui_bot.subscriptions.catalog import (
    CatalogChanged,
    CustomerSubscriptions,
    ip_identity,
    matching_ip,
)
from sui_bot.subscriptions.reading import SubscriptionUnavailable
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import ScreenButton
from sui_bot.telegram.subscriptions import values
from sui_bot.trials.models import TrialUnavailable


async def observed_details(
    source: CustomerSubscriptions, card: Card
) -> tuple[ClientIP | None, NativeClient | None]:
    observed = await source.observed_ip(card.client)
    try:
        current = await source.panel.client(card.client.id)
    except PanelError:
        return None, None
    if current.id != card.client.id or ip_identity(current) != ip_identity(card.client):
        return None, None
    return matching_ip(card.client, current, observed), current


async def last_deliveries(copy: SqlCopy, client: NativeClient | None) -> str:
    history = None if client is None else client.subscription_fetches
    if not history:
        return await copy.text("staff.fetch.unknown")
    lines = []
    for kind in FORMAT_ORDER:
        if kind not in history:
            continue
        stamp = history[kind]
        shown = (
            await values.observed_time(copy, stamp)
            if stamp
            else await copy.text("staff.fetch.never")
        )
        line = await copy.fill(
            "staff.fetch.row", format=await copy.text("staff.fetch." + kind), date=shown
        )
        lines.append(line.text)
    if not lines:
        return await copy.text("staff.fetch.unknown")
    return (await copy.fill("staff.fetch.body", formats="\n".join(lines))).text


async def line(copy: SqlCopy, source: CustomerSubscriptions, card: Card, now: datetime) -> str:
    observation, current = await observed_details(source, card)
    # Only the identity-checked detail can confirm why S-UI paused access.
    client = current or card.client
    if client.expiry < 0:
        expiry = await copy.text("access.waiting_start")
    elif not client.expiry:
        expiry = await copy.text("access.no_expiry")
    else:
        try:
            expiry = await copy.format_time(
                datetime.fromtimestamp(client.expiry, UTC), "access.date_format"
            )
        except ValueError, OverflowError, OSError:
            expiry = await copy.text("access.unknown")
    kind = await copy.text("staff.trial" if card.trial else "staff.paid")
    body = await copy.fill(
        "staff.card", kind=kind, name=client.name, offer=card.plan, expiry=expiry
    )
    limit, active = await values.ip_fields(copy, observation)
    telemetry = await copy.fill(
        "staff.card.telemetry",
        status=await copy.text("access.status." + values.status_key(client, now)),
        ip_limit=limit,
        active_ips=active,
        last_exceeded=await values.last_exceeded(copy, observation),
        last_online=await values.observed_time(copy, client.online_at),
    )
    return body.text + "\n" + telemetry.text + "\n" + await last_deliveries(copy, current)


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
    cards = observation.cards
    count = max(1, (len(cards) + 2) // 3)
    page = min(page, count - 1)
    shown = [await line(copy, source, c, now) for c in cards[page * 3 : page * 3 + 3]]
    await controls.pages(copy, page, count, actions, rows, prefix="staff.")
    trials = sum(c.trial for c in observation.active)
    return await copy.fill(
        "staff.access",
        paid=str(len(observation.active) - trials),
        trial=str(trials),
        plans=", ".join(observation.plans) or await copy.text("staff.none"),
        date=await copy.format_time(now, "admin.profile.date_format"),
        cards="\n\n".join(shown) or await copy.text("staff.none"),
        page=str(page + 1),
        pages=str(count),
    )
