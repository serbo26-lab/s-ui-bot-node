"""Customer-only summary. Neither panel credentials nor staff-only facts enter the card."""

from datetime import UTC, datetime

from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.content.models import RichText
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.profiles.access import observe
from sui_bot.subscriptions.catalog import CatalogChanged, CustomerSubscriptions
from sui_bot.subscriptions.reading import SubscriptionUnavailable
from sui_bot.telegram.content import document_text_body
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.subscriptions.labels import compact, subscription_label
from sui_bot.telegram.subscriptions.values import expiry_fields
from sui_bot.trials.models import TrialUnavailable


async def access_summary(
    copy: SqlCopy, source: CustomerSubscriptions | None, actor: int
) -> RichText:
    if source is None:
        return await copy.content.get("ux.account.offline")
    now = datetime.now(UTC)
    try:
        observation = await observe(source, actor, now)
    except (
        PanelError,
        CatalogChanged,
        SubscriptionUnavailable,
        TrialUnavailable,
        CatalogUnavailable,
    ):
        return await copy.content.get("ux.account.offline")
    if not observation.active:
        return await copy.content.get("ux.account.empty")
    lines = []
    for item in observation.active[:3]:
        expiry, _ = await expiry_fields(copy, item.client, now)
        label = await copy.text("access.trial_label") if item.trial else item.plan
        line = await copy.fill(
            "ux.account.line",
            name=subscription_label(item.client.name),
            offer=compact(label, 38),
            term=expiry,
        )
        lines.append(line.text)
    count = len(observation.active)
    if count > 3:
        lines.append((await copy.fill("ux.account.plus", count=str(count - 3))).text)
    return document_text_body(
        await copy.content.get("ux.account.status"),
        await copy.fill("ux.account.active", count=str(count), lines="\n".join(lines)),
    )
