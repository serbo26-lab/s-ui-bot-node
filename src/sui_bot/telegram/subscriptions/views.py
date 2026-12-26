"""Customer access, subscription selection and connection instructions."""

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.splitting import split
from sui_bot.faq.instructions import published
from sui_bot.features.models import SUBSCRIPTION_FEATURES, Feature, FeatureUnavailable
from sui_bot.features.repository import FeatureRepository
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.models import ViewState
from sui_bot.orders.access.review import window
from sui_bot.orders.access.terms import renewable
from sui_bot.subscriptions.catalog import CatalogChanged, CustomerSubscriptions, SubscriptionCard
from sui_bot.subscriptions.reading import SubscriptionUnavailable
from sui_bot.telegram import controls
from sui_bot.telegram.content import document_text_body
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.subscriptions import links, values
from sui_bot.telegram.subscriptions.labels import subscription_label
from sui_bot.telegram.subscriptions.notes import Notes
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS, SubscriptionParams
from sui_bot.telegram.traffic import with_sizes
from sui_bot.trials.models import TrialUnavailable

NO_ACCESS = "access.none"


class SubscriptionViews:
    def __init__(
        self, copy: SqlCopy, subscriptions: CustomerSubscriptions | None, panel_key: str
    ) -> None:
        self.copy, self.subscriptions = copy, subscriptions
        self.commerce = False
        self.notes = Notes(copy.content.database, panel_key)

    async def lookup(self, actor_id: int, client: int) -> SubscriptionCard | None:
        if self.subscriptions is None:
            return None
        try:
            return await self.subscriptions.read(actor_id, client, formats=frozenset())
        except PanelError, SubscriptionUnavailable, CatalogChanged, TrialUnavailable:
            return None

    async def build(self, actor_id: int, params: SubscriptionParams) -> Screen:
        if self.subscriptions is None:
            return await self.notice(params, "access.unavailable")
        try:
            enabled = await self.enabled_formats()
            card = await self.subscriptions.read(actor_id, params.client_id, formats=enabled)
        except PanelError, SubscriptionUnavailable, CatalogChanged, TrialUnavailable:
            return await self.notice(params, "access.unavailable")
        if card is None:
            return await self.notice(params, NO_ACCESS)
        return await self.card(actor_id, card, params, enabled)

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

    async def body(self, card: SubscriptionCard, state: str, *, unavailable: bool) -> RichText:
        client = card.access.client
        expiry, remaining = await values.expiry_fields(self.copy, client, card.observed_at)
        if state == "expired":
            remaining = (await self.copy.fill("access.days", days="0")).text
        ip_limit, active_ips = await values.ip_fields(self.copy, card.client_ip)
        body = await with_sizes(
            self.copy,
            "access.body",
            {"lifetime": values.lifetime_bytes(client)},
            name=subscription_label(client.name),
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
                "access.links.unavailable" if unavailable else "access.links.copy_empty"
            ),
        )
        return document_text_body(
            body,
            await self.copy.fill(
                "access.ip.last_exceeded",
                date=await values.last_exceeded(self.copy, card.client_ip),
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

    async def enabled_formats(self) -> frozenset[str]:
        try:
            flags = await FeatureRepository(self.copy.content.database).get()
        except FeatureUnavailable:
            return frozenset()
        return frozenset(
            kind for kind, feature in SUBSCRIPTION_FEATURES.items() if flags.enabled(feature)
        )

    async def card(
        self,
        actor_id: int,
        card: SubscriptionCard,
        params: SubscriptionParams,
        enabled: frozenset[str],
    ) -> Screen:
        client_id = card.access.client.id
        state = values.status_key(card.access.client, card.observed_at)
        allow_import = state in {"active", "waiting"}
        addresses = await links.pages(self.copy, card.urls, enabled)
        body = await self.body(card, state, unavailable=bool(enabled) and not addresses)
        note = await self.notes.read(actor_id, client_id)
        if note:
            body = document_text_body(body, await self.copy.fill("access.note.line", note=note))
        if addresses and not allow_import:
            body = document_text_body(body, await self.copy.content.get("access.note.inactive"))
        bodies = split(body, 3000) or (RichText(""),)
        summary = await self.copy.content.get("ux.connect.details")
        pages = links.layout(bodies, addresses, summary)
        page = min(params.text_page, len(pages) - 1)
        shown, details = pages[page]
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        await controls.text_pages(self.copy, page, len(pages), actions, rows, prefix="catalog")
        title = await self.overview(card, actions, rows, allow_import=allow_import, enabled=enabled)
        await self.guides(params, actions, rows)
        await controls.tail(self.copy, rows, back=False)
        return Screen(
            title,
            shown,
            ViewState(
                route=SUBSCRIPTIONS,
                params=SubscriptionParams(
                    client_id=client_id,
                    text_page=page,
                    instructions_page=params.instructions_page,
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
        *,
        allow_import: bool,
        enabled: frozenset[str],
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
        await links.controls(self.copy, card.urls, rows, allow_import=allow_import, enabled=enabled)
        if self.commerce:
            await self.commercial_buttons(card, actions, rows)
        actions["refresh"] = {}
        actions["note"] = {}
        rows.append(
            (
                await controls.button(self.copy, "access.note.button", "note"),
                await controls.button(self.copy, "access.refresh", "refresh"),
            )
        )
        if card.total > 1:
            return await self.copy.fill(
                "access.position", position=str(card.position), total=str(card.total)
            )
        return await self.copy.content.get("access.title")
