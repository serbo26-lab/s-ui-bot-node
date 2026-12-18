"""Native seconds and lifetime counters retain their existing panel meaning."""

from datetime import UTC, datetime

from sui_bot.content.models import RichText
from sui_bot.integrations.panel.native.client_ip import ClientIP
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.quantities import GIB, decimal_ratio
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.reminders.rendering import remaining

UNKNOWN = "access.unknown"


async def ip_fields(copy: SqlCopy, observation: ClientIP | None) -> tuple[str, str]:
    unknown = await copy.text(UNKNOWN)
    if observation is None:
        return unknown, unknown
    if not observation.enabled:
        return await copy.text("access.ip.disabled"), unknown
    limit = str(observation.limit) if observation.limit else await copy.text("access.ip.unlimited")
    count = str(observation.active_count) if observation.active_count is not None else unknown
    return limit, count


def status_key(client: NativeClient, observed: datetime) -> str:
    if client.expiry > 0 and client.expiry <= int(observed.timestamp()):
        return "expired"
    if not client.enable:
        return "disabled"
    if client.delay_start or client.expiry < 0:
        return "waiting"
    return "active"


async def expiry_fields(copy: SqlCopy, client: NativeClient, observed: datetime) -> tuple[str, str]:
    if client.expiry < 0 or (client.delay_start and client.expiry == 0):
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
        await copy.format_time(expiry, "access.date_format"),
        await remaining(copy, client.expiry, observed),
    )


async def traffic(copy: SqlCopy, client: NativeClient) -> RichText:
    if client.volume == 0:
        return await copy.content.get("access.traffic.unlimited")
    used = client.up + client.down
    filled = min(10, used * 10 // client.volume)
    graph = (await copy.text("access.traffic.filled")) * filled
    graph += (await copy.text("access.traffic.empty")) * (10 - filled)
    return await copy.fill(
        "access.traffic.finite",
        used=decimal_ratio(used, GIB, 2),
        limit=decimal_ratio(client.volume, GIB, 2),
        graph=graph,
    )


def lifetime(client: NativeClient) -> str:
    # Native TotalUp/Down accumulate completed periods; current Up/Down must
    # be added once. A reset moves current counters to totals, preserving this sum.
    return decimal_ratio(client.total_up + client.total_down + client.up + client.down, GIB, 2)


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
            next_reset = await copy.format_time(value, "access.date_format")
    if client.reset_days <= 0:
        return await copy.fill("access.reset.unknown", interval=unknown, next_reset=next_reset)
    return await copy.fill(
        "access.reset.policy",
        days=str(client.reset_days),
        next_reset=next_reset,
    )
