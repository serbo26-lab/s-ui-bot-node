"""Customer status and durable invitation evidence with real Telegram deep links."""

import aiosqlite
from aiogram.utils.link import create_telegram_link
from pydantic import JsonValue

from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.quantities import decimal_ratio
from sui_bot.referrals.service import Policy, summary
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.users.repository import CustomerRepository

ACCOUNT = "customer.account"
INVITES = "customer.invites"
RECENT_INVITES = 30


def percent(bp: int) -> str:
    return decimal_ratio(bp, 100, 2)


async def conditions(copy: SqlCopy, value: Policy) -> dict[str, str]:
    return {
        "first": percent(value.first),
        "step": percent(value.step),
        "cap": percent(value.cap),
        "mode": await copy.text("refs.mode." + value.mode),
    }


async def invitees(conn: aiosqlite.Connection, actor: int, page: int) -> tuple[aiosqlite.Row, ...]:
    async with conn.execute(
        "SELECT b.invitee,c.username,q.invitee IS NOT NULL FROM referral_bindings b "
        "JOIN customers c ON c.telegram_id=b.invitee "
        "LEFT JOIN qualified_invitees q ON q.invitee=b.invitee "
        "WHERE b.inviter=? ORDER BY b.bound_at DESC,b.invitee DESC LIMIT 10 OFFSET ?",
        (actor, 10 * page),
    ) as cursor:
        return tuple(await cursor.fetchall())


async def invited_names(copy: SqlCopy, people: tuple[aiosqlite.Row, ...], page: int) -> str:
    lines = []
    for index, (_, name, qualified) in enumerate(people, start=1 + page * 10):
        state = await copy.text("refs.qualified" if qualified else "refs.joined")
        lines.append(
            (
                await copy.fill(
                    "refs.person",
                    actor=str(index),
                    name="@" + name
                    if name
                    else (await copy.fill("refs.anonymous", number=str(index))).text,
                    status=state,
                )
            ).text
        )
    return "\n".join(lines) or await copy.text("refs.empty")


async def profile(
    copy: SqlCopy, actor: int, username: str | None, *, detail: bool, page: int = 0
) -> Screen:
    db = copy.content.database
    owner = await CustomerRepository(db).get(actor)
    if owner is None:
        raise NavigationUnavailable()
    async with db.connect() as conn:
        await conn.execute("BEGIN")
        value = await summary(conn, actor)
        shown = min(value.invited, RECENT_INVITES)
        page = min(max(0, (shown - 1) // 10), max(0, page))
        people = await invitees(conn, actor, page) if detail else ()
    rows: list[tuple[ScreenButton, ...]] = []
    actions: dict[str, dict[str, JsonValue]] = {}
    link = create_telegram_link(username, start=f"ref_{actor}") if username else None
    if link:
        rows.append((ScreenButton(await copy.text("refs.copy"), copy_text=link),))
    unknown = await copy.text("admin.profile.unknown")
    params: dict[str, JsonValue]
    if detail:
        title, route, params = "refs.title", INVITES, {"page": page}
        await controls.pages(copy, page, (shown + 9) // 10, actions, rows, prefix="refs.")
        body = await copy.fill(
            "refs.detail",
            discount=percent(value.discount),
            invited=str(value.invited),
            qualified=str(value.qualified),
            link=link or unknown,
            people=await invited_names(copy, people, page),
            **await conditions(copy, value.policy),
        )
    else:
        title, route, params = "menu.profile", ACCOUNT, {}
        since = (
            await copy.format_time(owner.first_seen_at, "account.date")
            if owner.first_seen_at
            else unknown
        )
        body = await copy.fill(
            "account.body",
            actor=str(actor),
            date=since,
            discount=percent(value.discount),
            name="@" + owner.username if owner.username else unknown,
        )
        for action, key in (("payments", "account.payments"), ("invites", "refs.title")):
            actions[action] = {}
            rows.append((await controls.button(copy, key, action),))
    await controls.tail(copy, rows, back=detail)
    return Screen(
        await copy.content.get(title),
        body,
        ViewState(
            route=route,
            params=params,
            actions=actions,
        ),
        tuple(rows),
    )
