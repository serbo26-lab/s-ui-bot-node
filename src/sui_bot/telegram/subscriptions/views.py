"""Customer access, subscription selection and connection instructions."""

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
from sui_bot.telegram.content import LinkDetails
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.subscriptions import links, values
from sui_bot.telegram.subscriptions.labels import compact
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS, SubscriptionParams
from sui_bot.telegram.traffic import with_sizes
from sui_bot.trials.models import TrialUnavailable

NO_ACCESS = "access.none"


def can_connect(card: SubscriptionCard) -> bool:
    return values.status_key(card.access.client, card.observed_at) in {"active", "waiting"}


def connection_title(card: SubscriptionCard) -> str:
    return "ux.connect" if can_connect(card) else "ux.links"


class SubscriptionViews:
    def __init__(self, copy: SqlCopy, subscriptions: CustomerSubscriptions | None) -> None:
        self.copy, self.subscriptions = copy, subscriptions
        self.commerce = False

    async def build(self, actor_id: int, params: SubscriptionParams) -> Screen:
        if self.subscriptions is None:
            return await self.notice(params, "access.unavailable")
        try:
            card = await self.subscriptions.read(actor_id, params.client_id)
        except PanelError, SubscriptionUnavailable, CatalogChanged, TrialUnavailable:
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
        if params.connection:
            return await self.copy.fill(
                "ux.connect.body" if can_connect(card) else "ux.connect.inactive",
                name=compact(card.access.client.name, 60),
                offer=await self.copy.text("access.trial_label")
                if card.is_trial
                else card.offer_title,
                links="",  # Older customized introductions may still contain {links}.
                notice=await self.copy.content.get("access.commercial_actions"),
            )
        client = card.access.client
        expiry, remaining = await values.expiry_fields(self.copy, client, card.observed_at)
        state = values.status_key(client, card.observed_at)
        if state == "expired":
            remaining = (await self.copy.fill("access.days", days="0")).text
        ip_limit, active_ips = await values.ip_fields(self.copy, card.client_ip)
        return await with_sizes(
            self.copy,
            "access.body",
            {"lifetime": values.lifetime_bytes(client)},
            name=client.name,
            offer=await self.copy.text("access.trial_label") if card.is_trial else card.offer_title,
            status=await self.copy.text("access.status." + state),
            expiry=expiry,
            remaining=remaining,
            traffic=await self.copy.fill(
                "access.traffic.details",
                traffic=await values.traffic(self.copy, client),
                reset=await values.reset_policy(self.copy, client),
            ),
            ip_limit=ip_limit,
            active_ips=active_ips,
            pending=await self.copy.content.get(
                "access.links.copy_empty" if card.urls else "access.links.unavailable"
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
        offers = []
        if card.is_trial:
            if flags.enabled(Feature.CATALOG):
                actions["buy"] = {}
                rows.append((await controls.button(self.copy, "menu.catalog", "buy"),))
        else:
            if flags.enabled(Feature.RENEW) and renewable(
                card.access.client.expiry, int(card.observed_at.timestamp()), days
            ):
                actions["renew"] = {}
                offers.append(
                    ScreenButton(
                        await self.copy.text("access.renew"),
                        "renew",
                        style="primary"
                        if 0 < card.access.client.expiry <= int(card.observed_at.timestamp())
                        else None,
                    )
                )
            if flags.enabled(Feature.CHANGE):
                actions["change"] = {}
                offers.append(await controls.button(self.copy, "access.change", "change"))
        if offers:
            rows.append(tuple(offers))

    async def card(self, card: SubscriptionCard, params: SubscriptionParams) -> Screen:
        body = await self.body(card, params)
        parts = (
            await links.pages(self.copy, card.urls)
            if params.connection
            else split(body, 3000) or (RichText(""),)
        )
        details = None
        page = min(params.text_page, len(parts) - 1)
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        await controls.text_pages(self.copy, page, len(parts), actions, rows, prefix="catalog")
        if params.connection:
            details = LinkDetails(await self.copy.content.get("ux.connect.details"), parts[page])
            await links.controls(self.copy, card.urls, rows)
            await self.guides(params, actions, rows)
            actions["overview"] = {"connection": False, "text_page": 0, "instructions_page": 0}
            rows.append((await controls.button(self.copy, "ux.access.back", "overview"),))
            title = await self.copy.content.get(connection_title(card))
        else:
            title = await self.overview(card, actions, rows)
        await controls.tail(self.copy, rows, back=False)
        return Screen(
            title,
            body if params.connection else parts[page],
            ViewState(
                route=SUBSCRIPTIONS,
                params=SubscriptionParams(
                    client_id=card.access.client.id,
                    text_page=page,
                    instructions_page=params.instructions_page,
                    connection=params.connection,
                ).model_dump(),
                actions=actions,
            ),
            tuple(rows),
            details=details,
        )

    async def overview(
        self,
        card: SubscriptionCard,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> RichText:
        if card.total > 1:
            arrows = []
            for name, identifier in (("previous", card.previous_id), ("next", card.next_id)):
                if identifier is not None:
                    actions[name] = {
                        "client_id": identifier,
                        "text_page": 0,
                        "instructions_page": 0,
                    }
                    arrows.append(await controls.button(self.copy, "access." + name, name))
            rows.append(tuple(arrows))
        if card.urls:
            actions["connect"] = {"connection": True, "text_page": 0}
            rows.append(
                (
                    ScreenButton(
                        await self.copy.text(connection_title(card)),
                        "connect",
                        style="primary" if can_connect(card) else None,
                    ),
                )
            )
        if self.commerce:
            await self.commercial_buttons(card, actions, rows)
        actions["refresh"] = {}
        rows.append((await controls.button(self.copy, "access.refresh", "refresh"),))
        if card.total > 1:
            return await self.copy.fill(
                "access.position", position=str(card.position), total=str(card.total)
            )
        return await self.copy.content.get("access.title")
