"""Private account, order inspection and reviewed service decisions."""

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import Message

from sui_bot.config import TelegramSettings
from sui_bot.monitoring.events import Observations
from sui_bot.monitoring.models import Event
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.orders.application.manual import ManualFulfillment, eligible
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.checkout.models import PurchaseUnavailable
from sui_bot.orders.models import ActiveOrderConflict, OrderUnavailable
from sui_bot.payments.obligations.models import PaidObligationConflict
from sui_bot.payments.reading.history import History
from sui_bot.telegram.accounts.history import (
    CONFIRM,
    DIRECTORY,
    ENTRY,
    REGISTRY,
    STAFF_ENTRY,
    PaymentViews,
    Position,
    Selected,
)
from sui_bot.telegram.accounts.profile import ACCOUNT, INVITES, profile
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.catalog.checkout import CheckoutServices
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.profiles.controller import ProfileController
from sui_bot.telegram.profiles.views import ProfileParams
from sui_bot.telegram.screens import Screen, ScreenPublisher

STAFF = {REGISTRY, STAFF_ENTRY, CONFIRM}


class Accounts:
    def __init__(
        self,
        copy: SqlCopy,
        publisher: ScreenPublisher,
        settings: TelegramSettings,
        profiles: ProfileController,
        locks: ActorLocks,
        checkout: CheckoutServices | None,
        panel_key: str | None,
    ) -> None:
        self.copy, self.publisher, self.settings = copy, publisher, settings
        self.profiles, self.locks, self.checkout = profiles, locks, checkout
        db = copy.content.database
        self.manual = (
            ManualFulfillment(db, settings.is_administrator, panel_key) if panel_key else None
        )
        self.views = PaymentViews(
            History(db, settings.is_administrator), copy, manual=self.manual is not None
        )

    async def open(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is not None and self.settings.is_allowed_test_actor(actor.id):
            async with self.locks.hold(actor.id):
                screen = await self.account(actor.id, False)
                await self.publisher.show(actor.id, screen, now=datetime.now(UTC))

    async def account(self, actor: int, detail: bool) -> Screen:
        username = (await self.publisher.bot.me()).username
        return await profile(self.copy, actor, username, detail=detail)

    async def present(
        self, view: View, screen: Screen, parent: str | None, message_id: int
    ) -> None:
        await self.publisher.show(
            view.actor_id,
            screen,
            now=datetime.now(UTC),
            message_id=message_id,
            parent_token=parent,
            requires_admin=view.requires_admin,
            administrator=self.settings.is_administrator(view.actor_id),
        )

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        view = action.view
        if not view.requires_admin or not self.settings.is_administrator(view.actor_id):
            raise NavigationUnavailable()
        screen = await self.views.directory(view.actor_id, True, Position())
        await self.present(view, screen, view.token, message_id)
        return None

    async def restore(self, origin: View, message_id: int) -> None:
        route = origin.state.route
        if route == HOME and origin.requires_admin:
            screen = await home_screen(self.copy.content)
        elif route == ACCOUNT and not origin.requires_admin:
            screen = await self.account(origin.actor_id, False)
        elif route in {DIRECTORY, REGISTRY}:
            screen = await self.views.directory(
                origin.actor_id, origin.requires_admin, Position.model_validate(origin.state.params)
            )
        elif route == STAFF_ENTRY and origin.requires_admin:
            record = await self.views.history.selected(
                origin.actor_id, Selected.model_validate(origin.state.params).order_id, staff=True
            )
            screen = await self.views.record(record, True)
        else:
            raise NavigationUnavailable()
        await self.present(origin, screen, origin.parent_token, message_id)

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        actor, staff = view.actor_id, view.requires_admin
        if staff != (view.state.route in STAFF) or (
            staff and not self.settings.is_administrator(actor)
        ):
            raise NavigationUnavailable()
        try:
            if action.name == "close":
                await self.publisher.close(
                    data, actor, message_id, now=datetime.now(UTC), administrator=staff
                )
            elif action.name in {"back", "save"}:
                if view.parent_token is None:
                    raise NavigationUnavailable()
                origin = await self.publisher.navigation.origin(
                    view.parent_token, actor, actor, now=datetime.now(UTC), administrator=staff
                )
                if action.name == "save":
                    await self.authorize(view, origin)
                await self.restore(origin, message_id)
            elif view.state.route in {ACCOUNT, DIRECTORY, REGISTRY}:
                await self.browse(action, message_id)
            else:
                await self.inspect(action, message_id)
        except (
            OrderUnavailable,
            ApplicationUnavailable,
            ActiveOrderConflict,
            PaidObligationConflict,
            PurchaseUnavailable,
        ):
            raise NavigationUnavailable() from None
        return None

    async def authorize(self, view: View, origin: View) -> None:
        if (
            self.manual is None
            or view.state.route != CONFIRM
            or origin.state.route != STAFF_ENTRY
            or origin.state.params != view.state.params
        ):
            raise NavigationUnavailable()
        key = Selected.model_validate(view.state.params).order_id
        item = await self.views.history.selected(view.actor_id, key, staff=True)
        await self.manual.authorize(view.actor_id, item.value.order, now=datetime.now(UTC))

    async def browse(self, action: ResolvedAction, message_id: int) -> None:
        view, name = action.view, action.name
        actor, staff = view.actor_id, view.requires_admin
        parent: str | None
        if name == "invites":
            if action.source_update_id is not None:
                await Observations(self.copy.content.database).record(
                    Event.REFERRALS, actor, action.source_update_id, now=datetime.now(UTC)
                )
            screen, parent = await self.account(actor, True), view.token
        elif name.startswith("order_"):
            key = Selected.model_validate(action.params).order_id
            item = await self.views.history.selected(actor, key, staff=staff)
            screen, parent = await self.views.record(item, staff), view.token
        else:
            pos = Position.model_validate({**view.state.params, **action.params})
            screen = await self.views.directory(actor, staff, pos)
            parent = view.token if name == "payments" else view.parent_token
        await self.present(view, screen, parent, message_id)

    async def inspect(self, action: ResolvedAction, message_id: int) -> None:
        view, name = action.view, action.name
        actor, staff = view.actor_id, view.requires_admin
        key = Selected.model_validate(view.state.params).order_id
        item = await self.views.history.selected(actor, key, staff=staff)
        parent: str | None
        if staff and name == "profile":
            await self.profiles.show(
                actor,
                ProfileParams(telegram_id=item.owner),
                parent=view.token,
                message_id=message_id,
            )
            return
        if name == "manual" and staff and self.manual and eligible(item.value):
            screen, parent = await self.views.record(item, True, confirm=True), view.token
        elif name == "refresh":
            if self.checkout and item.value.reference:
                self.checkout.payments.wake(item.value.reference.expected.transaction_id)
            screen, parent = await self.views.record(item, staff), view.parent_token
        else:
            raise NavigationUnavailable()
        await self.present(view, screen, parent, message_id)


class AccountLabel(BaseFilter):
    def __init__(self, copy: SqlCopy) -> None:
        self.copy = copy

    async def __call__(self, message: Message) -> bool:
        return bool(message.text and message.text == await self.copy.text("menu.profile"))


def register(accounts: Accounts, navigation: NavigationController) -> Router:
    for route in (ACCOUNT, INVITES, DIRECTORY, ENTRY, REGISTRY, STAFF_ENTRY, CONFIRM):
        navigation.register(route, accounts.act, requires_admin=route in STAFF)
    router = Router(name="accounts")
    router.message.filter(F.chat.type == "private")
    for guard in (Command("profile"), AccountLabel(accounts.copy)):
        router.message.register(accounts.open, guard, flags={"monitoring_event": Event.PROFILE})
    return router
