"""Native seconds and lifetime counters retain their existing panel meaning."""

from datetime import UTC, datetime

from sui_bot.content.models import RichText
from sui_bot.integrations.panel.native.client_ip import ClientIP
from sui_bot.integrations.panel.native.models import NativeClient, NativeClientSummary
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.reminders.rendering import remaining
from sui_bot.telegram.traffic import finite_traffic

UNKNOWN = "access.unknown"
DATE_FORMAT = "access.date_format"


async def ip_fields(copy: SqlCopy, observation: ClientIP | None) -> tuple[str, str]:
    unknown = await copy.text(UNKNOWN)
    if observation is None or observation.limit is None:
        return unknown, unknown
    if not observation.enabled:
        return await copy.text("access.ip.disabled"), unknown
    limit = str(observation.limit) if observation.limit else await copy.text("access.ip.unlimited")
    count = str(observation.active_count) if observation.active_count is not None else unknown
    return limit, count


async def observed_time(copy: SqlCopy, value: int | None) -> str:
    if value is None:
        return await copy.text(UNKNOWN)
    if value == 0:
        return await copy.text("access.time.none")
    try:
        return await copy.format_time(datetime.fromtimestamp(value, UTC), DATE_FORMAT)
    except ValueError, OverflowError, OSError:
        return await copy.text(UNKNOWN)


async def last_exceeded(copy: SqlCopy, observation: ClientIP | None) -> str:
    return await observed_time(copy, observation.last_exceeded_at if observation else None)


def status_key(client: NativeClientSummary, observed: datetime) -> str:
    if client.expiry > 0 and client.expiry <= int(observed.timestamp()):
        return "expired"
    # The panel refuses imports at the last byte, even before its pause job runs.
    # An unconfirmed disable may be manual and must remain visible as such.
    exhausted = client.volume > 0 and client.up + client.down >= client.volume
    if exhausted and (client.enable or (isinstance(client, NativeClient) and client.quota_paused)):
        return "exhausted"
    if not client.enable:
        return "disabled"
    if (isinstance(client, NativeClient) and client.delay_start) or client.expiry < 0:
        return "waiting"
    return "active"


async def expiry_fields(
    copy: SqlCopy, client: NativeClientSummary, observed: datetime
) -> tuple[str, str]:
    if client.expiry < 0 or (
        (isinstance(client, NativeClient) and client.delay_start) and client.expiry == 0
    ):
        pending = await copy.text("access.waiting_start")
        return pending, await copy.text("access.remaining.waiting")
    if client.expiry == 0:
        unlimited = await copy.text("access.no_expiry")
        return unlimited, await copy.text("access.remaining.unlimited")
    try:
        expiry = datetime.fromtimestamp(client.expiry, UTC)
    except ValueError, OverflowError, OSError:
        unknown = await copy.text(UNKNOWN)
        return unknown, unknown
    return (
        await copy.format_time(expiry, DATE_FORMAT),
        await remaining(copy, client.expiry, observed),
    )


async def traffic(copy: SqlCopy, client: NativeClient) -> RichText:
    if client.volume == 0:
        return await copy.content.get("access.traffic.unlimited")
    used = client.up + client.down
    return await finite_traffic(copy, used, client.volume)


def lifetime_bytes(client: NativeClient) -> int:
    # Native TotalUp/Down accumulate completed periods; current Up/Down must
    # be added once. A reset moves current counters to totals, preserving this sum.
    return client.total_up + client.total_down + client.up + client.down


async def reset_policy(copy: SqlCopy, client: NativeClient) -> RichText:
    if client.volume == 0 or not client.auto_reset:
        return await copy.content.get("access.reset.none")
    unknown = await copy.text(UNKNOWN)
    next_reset = unknown
    if client.next_reset > 0:
        try:
            value = datetime.fromtimestamp(client.next_reset, UTC)
        except ValueError, OverflowError, OSError:
            pass
        else:
            next_reset = await copy.format_time(value, DATE_FORMAT)
    if client.reset_days <= 0:
        return await copy.fill("access.reset.unknown", interval=unknown, next_reset=next_reset)
    return await copy.fill(
        "access.reset.policy",
        days=str(client.reset_days),
        next_reset=next_reset,
    )
