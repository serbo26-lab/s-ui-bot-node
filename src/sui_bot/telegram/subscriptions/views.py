"""First real card and in-place arrows; unknown integrations never become fabricated facts."""

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.splitting import split
from sui_bot.faq.instructions import published
from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.models import ViewState
from sui_bot.orders.access.review import window
from sui_bot.orders.access.terms import renewable
from sui_bot.subscriptions.catalog import CatalogChanged, CustomerSubscriptions, SubscriptionCard
from sui_bot.subscriptions.reading import SubscriptionUnavailable
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.subscriptions import links, values
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS, SubscriptionParams
from sui_bot.telegram.traffic import with_sizes

NO_ACCESS = "access.none"


class SubscriptionViews:
    def __init__(self, copy: SqlCopy, subscriptions: CustomerSubscriptions | None) -> None:
        self.copy, self.subscriptions = copy, subscriptions
        self.commerce = False

    async def build(self, actor_id: int, params: SubscriptionParams) -> Screen:
        if self.subscriptions is None:
            return await self.notice(params, "access.unavailable")
        try:
            card = await self.subscriptions.read(actor_id, params.client_id)
        except PanelError, SubscriptionUnavailable, CatalogChanged:
            return await self.notice(params, "access.unavailable")
        if card is None:
            return await self.notice(params, NO_ACCESS)
        return await self.card(card, params)

    async def notice(self, params: SubscriptionParams, key: str) -> Screen:
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.copy, "access.refresh", "refresh"),)
        ]
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        if (
            key == NO_ACCESS
            and self.commerce
            and (await FeatureRepository(self.copy.content.database).get()).enabled(Feature.CATALOG)
        ):
            actions["buy"] = {}
            rows.append((await controls.button(self.copy, "menu.catalog", "buy"),))
        if key == NO_ACCESS:
            await self.guides(params, actions, rows)
        await controls.tail(self.copy, rows, back=False)
        return Screen(
            await self.copy.content.get("access.title"),
            await self.copy.content.get(key),
            ViewState(route=SUBSCRIPTIONS, params=params.model_dump(), actions=actions),
            tuple(rows),
        )

    async def guides(
        self,
        params: SubscriptionParams,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        pages = list((await published(self.copy.content.database)).items())
        index = min(params.instructions_page, max(0, (len(pages) - 1) // 8))
        for i, (identifier, title) in enumerate(pages[index * 8 : index * 8 + 8]):
            key = f"guide_{i}"
            actions[key] = {"entry_id": identifier}
            rows.append((ScreenButton(title, key),))
        arrows = []
        for key, target in (("earlier", index - 1), ("later", index + 1)):
            if target >= 0 and target * 8 < len(pages):
                actions[key] = {"instructions_page": target}
                arrows.append(await controls.button(self.copy, "guide." + key, key))
        if arrows:
            rows.append(tuple(arrows))

    async def body(self, card: SubscriptionCard, params: SubscriptionParams) -> RichText:
        client = card.access.client
        expiry, remaining = await values.expiry_fields(self.copy, client, card.observed_at)
        ip_limit, active_ips = await values.ip_fields(self.copy, card.client_ip)
        return await with_sizes(
            self.copy,
            "access.body",
            {"lifetime": values.lifetime_bytes(client)},
            name=client.name,
            offer=await self.copy.text("access.trial_label") if card.is_trial else card.offer_title,
            status=await self.copy.text(
                "access.status." + values.status_key(client, card.observed_at)
            ),
            expiry=expiry,
            remaining=remaining,
            traffic=await self.copy.fill(
                "access.traffic.details",
                traffic=await values.traffic(self.copy, client),
                reset=await values.reset_policy(self.copy, client),
            ),
            ip_limit=ip_limit,
            active_ips=active_ips,
            pending=await self.copy.fill(
                "access.details",
                commercial=await self.copy.content.get(
                    "access.commercial_actions" if self.commerce else "access.commercial_pending"
                ),
                links=await links.body(self.copy, card.urls, params),
            ),
        )

    async def commercial_buttons(
        self,
        card: SubscriptionCard,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> None:
        flags = await FeatureRepository(self.copy.content.database).get()
        async with self.copy.content.database.connect() as conn:
            _, days = await window(conn)
        if card.is_trial:
            if flags.enabled(Feature.CATALOG):
                actions["buy"] = {}
                rows.append((await controls.button(self.copy, "menu.catalog", "buy"),))
        else:
            if flags.enabled(Feature.RENEW) and renewable(
                card.access.client.expiry, int(card.observed_at.timestamp()), days
            ):
                actions["renew"] = {}
                rows.append((await controls.button(self.copy, "access.renew", "renew"),))
            if flags.enabled(Feature.CHANGE):
                actions["change"] = {}
                rows.append((await controls.button(self.copy, "access.change", "change"),))

    async def card(self, card: SubscriptionCard, params: SubscriptionParams) -> Screen:
        parts = split(await self.body(card, params), 3000) or (RichText(""),)
        page = min(params.text_page, len(parts) - 1)
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        if card.total > 1:
            arrows = []
            for name, identifier in (("previous", card.previous_id), ("next", card.next_id)):
                if identifier is not None:
                    actions[name] = {
                        "client_id": identifier,
                        "instructions_page": 0,
                        "text_page": 0,
                        "show_happ": False,
                        "show_clash": False,
                    }
                    arrows.append(await controls.button(self.copy, "access." + name, name))
            rows.append(tuple(arrows))
        await controls.text_pages(self.copy, page, len(parts), actions, rows, prefix="catalog")
        await links.controls(self.copy, card.urls, params, actions, rows)
        if self.commerce:
            await self.commercial_buttons(card, actions, rows)
        await self.guides(params, actions, rows)
        rows.append((await controls.button(self.copy, "access.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=False)
        return Screen(
            await self.copy.fill(
                "access.position", position=str(card.position), total=str(card.total)
            ),
            parts[page],
            ViewState(
                route=SUBSCRIPTIONS,
                params=SubscriptionParams(
                    client_id=card.access.client.id,
                    text_page=page,
                    instructions_page=params.instructions_page,
                    show_happ=params.show_happ,
                    show_clash=params.show_clash,
                ).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )
