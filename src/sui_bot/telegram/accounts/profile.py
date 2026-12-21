"""Customer status and durable invitation evidence with real Telegram deep links."""

import aiosqlite
from aiogram.utils.link import create_telegram_link
from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.profiles.commerce import commerce
from sui_bot.profiles.repository import ProfileRepository
from sui_bot.quantities import decimal_ratio
from sui_bot.referrals.service import Policy, summary
from sui_bot.subscriptions.catalog import CustomerSubscriptions
from sui_bot.telegram import controls
from sui_bot.telegram.accounts.dashboard import access_summary
from sui_bot.telegram.content import document_text_body
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import copyable_address
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.users.models import Customer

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


async def profile_identity(copy: SqlCopy, owner: Customer, discount: str, unknown: str) -> RichText:
    since = (
        await copy.format_time(owner.first_seen_at, "account.date")
        if owner.first_seen_at
        else unknown
    )
    body = await copy.fill(
        "account.body",
        actor=str(owner.telegram_id),
        date=since,
        discount=discount,
        name="@" + owner.username if owner.username else await copy.text("ux.no_username"),
    )
    name = " ".join(filter(None, (owner.first_name, owner.last_name)))
    if name:
        body = document_text_body(await copy.fill("ux.account.identity", name=name), body)
    return body


async def profile_actions(
    copy: SqlCopy,
    link: str | None,
    actions: dict[str, dict[str, JsonValue]],
    rows: list[tuple[ScreenButton, ...]],
) -> None:
    flags = await FeatureRepository(copy.content.database).get()
    if flags.root_enabled(Feature.SUBSCRIPTIONS):
        actions["subscriptions"] = {}
        rows.append(
            (ScreenButton(await copy.text("menu.subscriptions"), "subscriptions", style="primary"),)
        )
    actions.update({"payments": {}, "invites": {}})
    rows.append(
        (
            await controls.button(copy, "account.payments", "payments"),
            await controls.button(copy, "ux.invites", "invites"),
        )
    )
    if link:
        rows.append((ScreenButton(await copy.text("refs.copy"), copy_text=link),))


async def profile(
    copy: SqlCopy,
    actor: int,
    username: str | None,
    *,
    detail: bool,
    page: int = 0,
    source: CustomerSubscriptions | None = None,
) -> Screen:
    db = copy.content.database
    facts = await ProfileRepository(db).read(actor)
    owner = facts.customer
    extra = None
    if owner is None:
        raise NavigationUnavailable()
    async with db.connect() as conn:
        await conn.execute("BEGIN")
        value = await summary(conn, actor)
        totals = None if detail else await commerce(conn, actor)
        shown = min(value.invited, RECENT_INVITES)
        page = min(max(0, (shown - 1) // 10), max(0, page))
        people = await invitees(conn, actor, page) if detail else ()
    rows: list[tuple[ScreenButton, ...]] = []
    actions: dict[str, dict[str, JsonValue]] = {}
    link = create_telegram_link(username, start=f"ref_{actor}") if username else None
    if link and detail:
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
            link=copyable_address(link) if link else unknown,
            people=await invited_names(copy, people, page),
            **await conditions(copy, value.policy),
        )
    else:
        title, route, params = "menu.profile", ACCOUNT, {}
        assert totals is not None
        body = await profile_identity(copy, owner, percent(value.discount), unknown)
        body = document_text_body(body, await access_summary(copy, source, actor))
        if totals.held:
            body = document_text_body(body, await copy.content.get("ux.account.held"))
        details = await copy.fill(
            "ux.account.facts",
            **totals.fields(),
            opened=str(facts.open_tickets),
            tickets=str(facts.tickets),
            invited=str(value.invited),
            qualified=str(value.qualified),
        )
        extra = (await copy.content.get("ux.account.details"), details)
        await profile_actions(copy, link, actions, rows)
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
        details=extra,
    )
