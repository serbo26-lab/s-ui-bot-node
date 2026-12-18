"""Browse public commercial terms through the existing private navigation runtime."""

from collections.abc import Callable
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import CallbackQuery, Message
from pydantic import JsonValue

from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable
from sui_bot.catalog.queries import CatalogQueries, Page
from sui_bot.features.models import FeatureUnavailable
from sui_bot.monitoring.models import Event
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.catalog.checkout import CheckoutController
from sui_bot.telegram.catalog.params import Cursor, DirectoryParams
from sui_bot.telegram.catalog.preview import SALE_CARD, PreviewParams, PreviewViews
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.menu.guard import CATALOG_DEMO_CALLBACKS
from sui_bot.telegram.screens import Screen, ScreenButton, ScreenPublisher

PUBLIC = "customer.catalog.directory"
LABEL = "menu.catalog"


class PublicCatalog:
    def __init__(
        self,
        queries: CatalogQueries,
        views: PreviewViews,
        publisher: ScreenPublisher,
        allowed: Callable[[int], bool],
        locks: ActorLocks,
        checkout: CheckoutController | None = None,
    ) -> None:
        self.queries, self.views, self.publisher = queries, views, publisher
        self.allowed, self.locks = allowed, locks
        self.checkout = checkout

    async def directory(self, params: DirectoryParams, *, back: bool) -> Screen:
        copy = self.views.copy
        try:
            page = await self.queries.saleable(
                self.views.source.panel_key, after=params.after.value() if params.after else None
            )
        except FeatureUnavailable:
            page = Page((), 0, None)
        rows: list[tuple[ScreenButton, ...]] = []
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        for index, item in enumerate(page.items):
            action = "offer_" + str(index)
            actions[action] = {"key": item.key}
            rows.append((ScreenButton(item.title, action),))
        if page.next_position:
            cursor = Cursor(position=page.next_position.position, key=page.next_position.key)
            actions["next"] = {"page": params.page + 1, "after": cursor.model_dump()}
            rows.append((await controls.button(copy, "catalog.next", "next"),))
        rows.append((await controls.button(copy, "catalog.refresh", "refresh"),))
        await controls.tail(copy, rows, back=back)
        return Screen(
            await copy.content.get(LABEL),
            await copy.content.get(
                "catalog.public.choose" if page.items else "catalog.public.empty"
            ),
            ViewState(route=PUBLIC, params=params.model_dump(), actions=actions),
            tuple(rows),
        )

    async def open_message(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is not None and self.allowed(actor.id):
            async with self.locks.hold(actor.id):
                await self.open_directory(actor.id)

    async def open_callback(self, query: CallbackQuery) -> None:
        actor = private_actor(query)
        if actor is not None and self.allowed(actor.id) and isinstance(query.message, Message):
            async with self.locks.hold(actor.id):
                # The prototype could have sent a native rich message. Open a new
                # storefront document rather than trying to edit its message type.
                await self.open_directory(actor.id)
        await query.answer()

    async def open_directory(self, actor_id: int) -> None:
        screen = await self.directory(DirectoryParams(), back=False)
        await self.publisher.show(actor_id, screen, now=datetime.now(UTC))

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view, name = action.view, action.name
        actor, now = view.actor_id, datetime.now(UTC)
        if not self.allowed(actor):
            raise NavigationUnavailable()
        if (
            self.checkout is not None
            and view.state.route == SALE_CARD
            and name.startswith("purchase_")
        ):
            return await self.checkout.begin(action, message_id)
        if name == "close":
            await self.publisher.close(data, actor, message_id, now=now, administrator=False)
            return None
        if name == "back":
            origin = await self.publisher.navigation.parent(
                data, actor, view.chat_id, message_id, now=now, administrator=False
            )
            if origin.state.route != PUBLIC:
                raise NavigationUnavailable()
            parent = origin.parent_token
            screen = await self.directory(
                DirectoryParams.model_validate(origin.state.params), back=parent is not None
            )
        else:
            try:
                screen, parent = await self.advance(action)
            except CatalogUnavailable, CatalogConflict, FeatureUnavailable:
                return await self.views.copy.text("catalog.public.changed")
        await self.publisher.show(
            actor, screen, now=now, message_id=message_id, parent_token=parent
        )
        return None

    async def advance(self, action: ResolvedAction) -> tuple[Screen, str | None]:
        view, name = action.view, action.name
        values = {**view.state.params, **action.params}
        if view.state.route == PUBLIC and name.startswith("offer_"):
            return await self.offer(action.params), view.token
        if view.state.route == PUBLIC and name in {"next", "refresh"}:
            parent = view.token if name == "next" else view.parent_token
            screen = await self.directory(
                DirectoryParams.model_validate(values), back=parent is not None
            )
            return screen, parent
        if view.state.route == SALE_CARD and view.parent_token is not None:
            return await self.offer(values), view.parent_token
        raise NavigationUnavailable()

    async def offer(self, values: dict[str, JsonValue]) -> Screen:
        return await self.views.build(
            PreviewParams.model_validate(values),
            sale_only=True,
            purchasing=self.checkout is not None,
        )


class CatalogLabel(BaseFilter):
    def __init__(self, copy: SqlCopy) -> None:
        self.copy = copy

    async def __call__(self, message: Message) -> bool:
        return message.text is not None and message.text == await self.copy.text(LABEL)


def router(browser: PublicCatalog) -> Router:
    result = Router(name="customer_catalog")
    result.message.filter(F.chat.type == "private")
    flags = {"monitoring_event": Event.PURCHASE_OPEN}
    result.message.register(browser.open_message, Command("catalog"), flags=flags.copy())
    result.message.register(
        browser.open_message, CatalogLabel(browser.views.copy), flags=flags.copy()
    )
    result.callback_query.register(
        browser.open_callback,
        F.data.in_(CATALOG_DEMO_CALLBACKS),
        flags=flags.copy(),
    )
    return result
