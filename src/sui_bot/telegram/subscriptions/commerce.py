"""Current-card access operations reuse the catalog invoice controller and service ledger."""

from datetime import UTC, datetime
from typing import Literal

import aiosqlite
from pydantic import Field, JsonValue

from sui_bot.catalog import entries
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.models import CatalogUnavailable, Offer, Period, Positive, SaleState
from sui_bot.catalog.periods.values import PeriodValues
from sui_bot.features import store as features
from sui_bot.features.models import Feature, FeatureUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.monitoring.events import Observations
from sui_bot.monitoring.models import Event
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View, ViewState
from sui_bot.orders.access.review import AccessReviews, Choice, Review, owner, price, window
from sui_bot.orders.access.terms import renewable
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.checkout.models import PurchaseUnavailable
from sui_bot.orders.models import ActiveOrderConflict, OrderDisabled, OrderKind
from sui_bot.orders.pricing import PricingUnavailable
from sui_bot.quantities import decimal_ratio
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.checkout import CheckoutController
from sui_bot.telegram.catalog.checkout_views import ReviewParams
from sui_bot.telegram.catalog.period_values import period_fields, quota_label
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.reminders.sending import NOTICE
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.subscriptions.controller import SubscriptionController
from sui_bot.telegram.subscriptions.labels import subscription_label
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS, SubscriptionParams

HISTORY_PREFIX = "history."

OPTIONS = "customer.access.options"
VERIFY = "customer.access.verify"


class Options(Params):
    client_id: Positive
    kind: Literal["renew", "change"]
    page: int = Field(default=0, strict=True, ge=0, le=1_000_000)


class AccessController:
    def __init__(
        self, reviews: AccessReviews, cards: SubscriptionController, checkout: CheckoutController
    ) -> None:
        self.reviews, self.cards, self.checkout = reviews, cards, checkout
        self.copy = cards.views.copy

    async def choices(self, actor: int, params: Options) -> list[tuple[Choice, str]]:
        now = int(datetime.now(UTC).timestamp())
        card = await self.reviews.panel.client(params.client_id)
        if card.id != params.client_id:
            raise NavigationUnavailable()
        kind = OrderKind(params.kind)
        async with self.reviews.db.connect() as conn:
            await conn.execute("BEGIN")
            if not (await features.snapshot(conn)).enabled(Feature(params.kind)):
                raise NavigationUnavailable()
            source = await entries.load(conn, await owner(conn, actor, card))
            _, days = await window(conn)
            if kind == OrderKind.RENEW:
                if not renewable(card.expiry, now, days):
                    raise ApplicationUnavailable()
                targets = [source]
            else:
                targets = await self._alternatives(conn, source.key)
        return await self._priced_choices(source, targets, card, kind, now, days)

    async def _priced_choices(
        self,
        source: Offer,
        targets: list[Offer],
        card: NativeClient,
        kind: OrderKind,
        now: int,
        days: int,
    ) -> list[tuple[Choice, str]]:
        result = []
        for target in targets:
            selected: list[str | None] = [p.key for p in target.periods if p.available]
            if kind == OrderKind.CHANGE and card.expiry > now:
                selected = [None]
            for period in selected:
                choice = Choice(client_id=card.id, kind=kind, offer=target.key, period=period)
                try:
                    _, term, charge, _ = price(source, target, card, choice, now, days)
                except ApplicationUnavailable, PricingUnavailable:
                    continue
                label = await self.copy.fill(
                    "access.option_remaining" if period is None else "access.option",
                    title=target.metadata.title,
                    days=str(term.terms.days),
                    price=decimal_ratio(charge.base_minor, 100, 2),
                )
                result.append((choice, label.text))
        return result

    @staticmethod
    async def _alternatives(conn: aiosqlite.Connection, source_key: str) -> list[Offer]:
        async with conn.execute(
            "SELECT key FROM catalog_offers WHERE key!=? AND state='published' "
            "ORDER BY position,key",
            (source_key,),
        ) as cur:
            keys = tuple(await cur.fetchall())
        return [await entries.load(conn, row[0], state=SaleState.PUBLISHED) for row in keys]

    async def options(self, actor: int, params: Options) -> Screen:
        options = await self.choices(actor, params)
        page = min(params.page, max(0, (len(options) - 1) // 6))
        params = params.model_copy(update={"page": page})
        start = page * 6
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        for index, (choice, label) in enumerate(options[start : start + 6]):
            name = f"select_{index}"
            actions[name] = choice.model_dump(mode="json")
            rows.append((ScreenButton(label, name),))
        await controls.pages(
            self.copy, params.page, (len(options) + 5) // 6, actions, rows, prefix=HISTORY_PREFIX
        )
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get(HISTORY_PREFIX + params.kind),
            await self.copy.content.get("access.choose" if options else "access.no_periods"),
            ViewState(route=OPTIONS, params=params.model_dump(), actions=actions),
            tuple(rows),
        )

    async def review(self, request: str, plan: Review) -> Screen:
        value = plan.snapshot
        charge = value.charge
        terms = await period_fields(
            self.copy,
            PeriodValues.from_period(
                Period(value.period_key, value.terms, True, 0, value.period_revision)
            ),
        )
        notice = await self.copy.content.get(
            "access.reset_warning" if plan.reset else "access.preserve_warning"
        )
        mode = "full" if plan.full else "remaining"
        if value.kind == OrderKind.RENEW:
            mode = "renew"
        expiry = await self.copy.text(
            "access.no_expiry" if plan.previous_expiry == 0 else "admin.profile.unknown"
        )
        if plan.previous_expiry > 0:
            try:
                stamp = datetime.fromtimestamp(plan.previous_expiry, UTC)
            except ValueError, OverflowError, OSError:
                pass
            else:
                expiry = await self.copy.format_time(stamp, "access.date_format")
        rows: list[tuple[ScreenButton, ...]] = [
            (
                ScreenButton(
                    await self.copy.text(
                        "access.free" if not charge.amount_minor else "checkout.confirm"
                    ),
                    "confirm",
                    style="primary",
                ),
            )
        ]
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get(HISTORY_PREFIX + value.kind),
            await self.copy.fill(
                "access.invoice_comparison",
                plan=await self.copy.fill(
                    "access.plan." + value.kind,
                    source=plan.source_title,
                    target=value.metadata.title,
                ),
                fee=await self.copy.content.get(
                    "access.fee" if charge.amount_minor else "access.free_status"
                ),
                source=plan.source_title,
                target=value.metadata.title,
                name=subscription_label(value.target.client_name or ""),
                duration=await self.copy.content.get("access.period." + mode),
                days=terms["days"],
                quota=terms["quota"],
                previous_quota=await quota_label(self.copy, plan.previous_quota),
                resulting_quota=await quota_label(self.copy, plan.resulting_quota),
                current_expiry=expiry,
                reset=terms["reset"],
                notice=notice,
                base=decimal_ratio(charge.base_minor, 100, 2),
                discount=decimal_ratio(charge.discount_minor, 100, 2),
                due=decimal_ratio(charge.amount_minor, 100, 2),
            ),
            ViewState(route=VERIFY, params={"request_key": request}, actions={"confirm": {}}),
            tuple(rows),
        )

    async def restore(self, view: View, message_id: int) -> None:
        if view.state.route in {SUBSCRIPTIONS, NOTICE}:
            params = SubscriptionParams.model_validate(view.state.params)
            await self.cards.show(view.actor_id, params, message_id)
        elif view.state.route == OPTIONS:
            screen = await self.options(view.actor_id, Options.model_validate(view.state.params))
            await self.cards.publisher.show(
                view.actor_id,
                screen,
                now=datetime.now(UTC),
                parent_token=view.parent_token,
                message_id=message_id,
            )
        else:
            raise NavigationUnavailable()

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        try:
            await self.handle(action, data, message_id)
        except (
            CatalogUnavailable,
            GroupUnavailable,
            PanelError,
            FeatureUnavailable,
            ApplicationUnavailable,
            PricingUnavailable,
            PurchaseUnavailable,
            ActiveOrderConflict,
            OrderDisabled,
        ):
            return await self.copy.text("access.cannot_bill")
        return None

    async def record(self, action: ResolvedAction, now: datetime, kind: Event) -> None:
        if action.source_update_id is not None:
            await Observations(self.reviews.db).record(
                kind, action.view.actor_id, action.source_update_id, now=now
            )

    async def confirm(self, action: ResolvedAction, message_id: int, now: datetime) -> None:
        view = action.view
        actor = view.actor_id
        key = ReviewParams.model_validate(view.state.params).request_key
        order = await self.reviews.confirm(view, key, now)
        if order.snapshot.kind == "renew":
            await self.record(action, now, Event.RENEW_PAYMENT)
        current = await self.checkout.issue(order.id, actor)
        await self.checkout.show_order(
            current, actor, message_id=message_id, parent=view.parent_token
        )

    async def preview_selection(self, action: ResolvedAction, now: datetime) -> Screen:
        choice = Choice.model_validate(action.params)
        key, plan = await self.reviews.prepare(action.view, choice, now)
        screen = await self.review(key, plan)
        if plan.choice.kind == "renew":
            await self.record(action, now, Event.RENEW_PREVIEW)
        return screen

    async def handle(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view, name = action.view, action.name
        self.reviews.require(view)
        actor, now = view.actor_id, datetime.now(UTC)
        if name == "close":
            await self.cards.publisher.close(data, actor, message_id, now=now, administrator=False)
            return
        if name == "back":
            origin = await self.cards.publisher.navigation.parent(
                data, actor, actor, message_id, now=now
            )
            await self.restore(origin, message_id)
            return

        parent: str | None = view.token
        if view.state.route == SUBSCRIPTIONS or (view.state.route == NOTICE and name == "renew"):
            params = Options.model_validate(
                {"kind": name, "client_id": view.state.params.get("client_id")}
            )
            screen = await self.options(actor, params)
            await self.record(
                action, now, Event.RENEW_OPEN if name == "renew" else Event.CHANGE_OPEN
            )
        elif view.state.route == OPTIONS and name.startswith("select_"):
            screen = await self.preview_selection(action, now)
        elif view.state.route == OPTIONS and name in {"previous", "next"}:
            params = Options.model_validate({**view.state.params, **action.params})
            screen, parent = await self.options(actor, params), view.parent_token
        elif view.state.route == VERIFY and name == "confirm":
            await self.confirm(action, message_id, now)
            return
        else:
            raise NavigationUnavailable()
        await self.cards.publisher.show(
            actor, screen, now=now, parent_token=parent, message_id=message_id
        )
