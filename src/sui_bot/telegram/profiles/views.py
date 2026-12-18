"""Show actual local profile facts; missing commercial projections are explicit."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.splitting import split
from sui_bot.navigation.models import ViewState
from sui_bot.payments.reading.archive import historical
from sui_bot.profiles.repository import ProfileRepository
from sui_bot.quantities import decimal_ratio
from sui_bot.referrals.service import summary
from sui_bot.restrictions.repository import Restrictions
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.catalog import CustomerSubscriptions
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.profiles.access import access
from sui_bot.telegram.restrictions.profile import details
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.users.models import TelegramId

PROFILE = "admin.customer.profile"
DATE_FORMAT = "admin.profile.date_format"


class ProfileParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    telegram_id: TelegramId
    page: int = Field(default=0, ge=0, strict=True)
    text_page: int = Field(default=0, ge=0, strict=True)


class ProfileViews:
    def __init__(
        self, profiles: ProfileRepository, copy: SqlCopy, restrictions: Restrictions | None = None
    ) -> None:
        self.profiles, self.copy = profiles, copy
        self.restrictions = restrictions
        self.source: CustomerSubscriptions | None = None
        self.direct = False

    async def commerce(self, actor: int) -> RichText:
        async with self.profiles.database.connect() as conn:
            await conn.execute("BEGIN")
            referrals = await summary(conn, actor)
            async with conn.execute(
                "SELECT b.inviter,q.invitee IS NOT NULL FROM referral_bindings b "
                "LEFT JOIN qualified_invitees q ON q.invitee=b.invitee WHERE b.invitee=?",
                (actor,),
            ) as cur:
                parent = await cur.fetchone()
            async with conn.execute(
                "SELECT count(*),count(a.order_id),"
                "coalesce(sum(CASE WHEN p.order_id IS NOT NULL THEN o.amount_minor END),0) "
                "FROM commercial_orders o JOIN customers c ON c.customer_ref=o.customer_ref "
                "LEFT JOIN payment_receipts p ON p.order_id=o.id "
                "LEFT JOIN commercial_access_applications a ON o.id=a.order_id "
                "AND a.phase='applied' "
                "WHERE c.telegram_id=?",
                (actor,),
            ) as cursor:
                row = await cursor.fetchone()
            archived = applied = paid = 0
            async for order in historical(conn, until=to_timestamp(datetime.now(UTC)), owner=actor):
                archived += 1
                applied += int(order.applied_at is not None)
                paid += order.verified_minor or 0
        if row is None:
            return await self.copy.content.get("admin.profile.unknown")
        result = await self.copy.fill(
            "admin.profile.commerce",
            orders=str(row[0] + archived),
            applied=str(row[1] + applied),
            paid=decimal_ratio(row[2] + paid, 100, 2),
            invited=str(referrals.invited),
            qualified=str(referrals.qualified),
            discount=decimal_ratio(referrals.discount, 100, 2),
        )

        if not parent:
            return result
        return await self.copy.fill(
            "staff.inviter",
            facts=result,
            inviter=user_reference(parent[0]),
            state=await self.copy.text("refs.qualified" if parent[1] else "refs.joined"),
        )

    async def build(self, params: ProfileParams, *, back: bool) -> Screen:
        profile = await self.profiles.read(params.telegram_id)
        customer = profile.customer
        unknown = await self.copy.text("admin.profile.unknown")
        body = await self.copy.fill(
            "admin.profile.body",
            tgid=user_reference(profile.telegram_id),
            username="@" + customer.username if customer and customer.username else unknown,
            name=" ".join(filter(None, (customer.first_name, customer.last_name)))
            if customer
            else unknown,
            first=await self.copy.format_time(customer.first_seen_at, DATE_FORMAT)
            if customer and customer.first_seen_at
            else unknown,
            last=await self.copy.format_time(customer.last_seen_at, DATE_FORMAT)
            if customer
            else unknown,
            tickets=str(profile.tickets),
            open_tickets=str(profile.open_tickets),
            observed=await self.copy.format_time(profile.observed_at, DATE_FORMAT),
            availability=await self.commerce(profile.telegram_id),
        )
        rows: list[tuple[ScreenButton, ...]] = [
            (ScreenButton(await self.copy.text("admin.profile.tickets"), "tickets"),),
            (ScreenButton(await self.copy.text("admin.profile.refresh"), "refresh"),),
        ]
        actions: dict[str, dict[str, JsonValue]] = {"tickets": {}, "refresh": {}}
        body, extra, restriction_button = await details(
            self.copy, self.restrictions, profile.telegram_id, customer is not None, body, unknown
        )
        actions.update(extra)
        actions["payments"] = {}
        rows.insert(1, (ScreenButton(await self.copy.text("admin.payments"), "payments"),))
        if restriction_button is not None:
            rows.insert(1, (restriction_button,))
        if self.direct:
            actions["direct_message"] = {}
            rows.append(
                (await controls.button(self.copy, "admin.direct_message", "direct_message"),)
            )
        extra_rows: list[tuple[ScreenButton, ...]] = []
        facts = await access(
            self.copy, self.source, params.telegram_id, params.page, actions, extra_rows
        )
        body = await self.copy.fill("staff.complete", profile=body, access=facts)
        title = await self.copy.content.get("admin.profile.title")
        parts = split(body, 4094 - utf16_length(title.text)) or (RichText(""),)
        index = min(params.text_page, len(parts) - 1)
        body = parts[index]
        await controls.text_pages(
            self.copy, index, len(parts), actions, extra_rows, prefix="catalog"
        )
        rows = extra_rows + rows
        if back:
            rows.append((ScreenButton(await self.copy.text("button.back"), "back"),))
        rows.append((ScreenButton(await self.copy.text("button.close"), "close"),))
        return Screen(
            title,
            body,
            ViewState(
                route=PROFILE, params=params.model_dump(exclude_defaults=True), actions=actions
            ),
            tuple(rows),
        )
