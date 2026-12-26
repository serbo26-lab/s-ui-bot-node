"""Preview and delivery use the same rich renderer and observed remaining duration."""

from collections.abc import Callable
from datetime import UTC, datetime

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from sui_bot.content.models import RichText
from sui_bot.reminders.models import PRE_EXPIRY, Kind, QueueItem, Target
from sui_bot.reminders.settings import ReminderSettings, SettingsUnavailable
from sui_bot.reminders.templates import NoticeTemplate, notice_template
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.subscriptions.labels import subscription_label
from sui_bot.telegram.templates import PreviewUnavailable, bot_template


async def remaining(copy: SqlCopy, expiry: int, now: datetime) -> str:
    difference = expiry * 1_000_000 - to_timestamp(now)
    if difference <= 0:
        return await copy.text("reminders.remaining.expired")
    seconds = (difference + 999999) // 1_000_000
    smallest = 1
    if seconds >= 86400:
        smallest = 3600
    elif seconds >= 60:
        smallest = 60
    parts = []
    for unit, divisor in (("days", 86400), ("hours", 3600), ("minutes", 60), ("seconds", 1)):
        if divisor < smallest:
            break
        count, seconds = divmod(seconds, divisor)
        if count:
            parts.append((await copy.fill("reminders.remaining." + unit, count=str(count))).text)
    return (await copy.text("reminders.remaining.separator")).join(parts)


class ReminderRenderer:
    def __init__(
        self,
        copy: SqlCopy,
        bot: Bot,
        settings: ReminderSettings,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.copy, self.bot, self.settings, self.clock = copy, bot, settings, clock

    async def render(self, value: RichText, item: QueueItem, *, now: datetime) -> RichText:
        NoticeTemplate.for_item(item)
        if item.target.expiry <= 0:
            raise ValueError("A reminder requires a finite native expiry")
        try:
            expiry = datetime.fromtimestamp(item.target.expiry, UTC)
        except ValueError, OverflowError, OSError:
            raise ValueError("The native expiry cannot be rendered") from None
        return await bot_template(
            self.bot,
            value,
            values={
                "subscription_name": subscription_label(item.target.name),
                "tariff": await self.copy.text("access.trial_label")
                if item.target.kind == Kind.TRIAL
                else item.target.tariff,
                "expires_at": await self.copy.format_time(expiry, "access.date_format"),
                "remaining": await remaining(self.copy, item.target.expiry, now),
            },
        )

    async def preview(self, key: str, value: RichText) -> RichText:
        try:
            return await self._preview(key, value)
        except SettingsUnavailable, TelegramAPIError:
            raise PreviewUnavailable("Current preview facts could not be read") from None

    async def _preview(self, key: str, value: RichText) -> RichText:
        selected = notice_template(key)
        now = self.clock()
        observed = to_timestamp(now)
        offset = -1
        if selected.stage in PRE_EXPIRY:
            policy = (await self.settings.read()).policy
            offset = policy.intervals[PRE_EXPIRY.index(selected.stage)]
        expiry = observed // 1_000_000 + offset
        latest = to_timestamp(datetime.max.replace(tzinfo=UTC)) // 1_000_000
        if not 0 < expiry <= latest:
            raise PreviewUnavailable("The sample expiry exceeds the supported date range")
        item = QueueItem(
            Target(
                "preview",
                1,
                1,
                selected.kind,
                await self.copy.text("reminders.preview.subscription_name"),
                await self.copy.text(
                    "reminders.preview.trial"
                    if selected.kind == Kind.TRIAL
                    else "reminders.preview.tariff"
                ),
                expiry,
            ),
            selected.stage,
            selected.informational,
        )
        return await self.render(value, item, now=now)
