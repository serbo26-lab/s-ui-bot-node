"""Private account, order inspection and reviewed service decisions."""

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import CallbackQuery, Message

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.config import TelegramSettings
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.changes import ResumeDecision
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.platega.errors import PaymentConflict, PlategaError
from sui_bot.integrations.platega.models import identifier
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.monitoring.events import Observations
from sui_bot.monitoring.models import Event
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.access.pause import PauseConflict
from sui_bot.orders.application.manual import ManualFulfillment, eligible
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.application.service import PaidPurchase
from sui_bot.orders.checkout.models import PurchaseUnavailable
from sui_bot.orders.closure.models import OrderClosureUnsafe
from sui_bot.orders.closure.service import LocalOrderClosure
from sui_bot.orders.closure.staff import close
from sui_bot.orders.models import ActiveOrderConflict, OrderUnavailable
from sui_bot.payments.models import PaymentReferenceConflict
from sui_bot.payments.reading.history import History, Record, search_query
from sui_bot.payments.recovery.models import RecoveryUnavailable
from sui_bot.payments.recovery.service import PaymentRecovery
from sui_bot.telegram.accounts.history import (
    ABANDON,
    ARCHIVE,
    CONFIRM,
    CUSTOMER_ABANDON,
    DETAIL,
    DIRECTORY,
    ENTRY,
    RECOVER,
    REGISTRY,
    RESUME,
    SEARCH,
    STAFF_ARCHIVE,
    STAFF_ENTRY,
    TIMELINE,
    ArchiveSelected,
    Events,
    PaymentViews,
    Position,
    Selected,
    can_close_invoice,
    retryable,
)
from sui_bot.telegram.accounts.invoice_cards import retire_invoice_cards
from sui_bot.telegram.accounts.profile import ACCOUNT, INVITES, profile
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.search import DirectorySearch
from sui_bot.telegram.catalog.checkout import CheckoutServices
from sui_bot.telegram.content import send_text
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_input import TextFormRuntime
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import ActionHandler, NavigationController
from sui_bot.telegram.payment_notices import OPEN, SCOPE
from sui_bot.telegram.profiles.controller import ProfileController
from sui_bot.telegram.profiles.views import PROFILE, ProfileParams
from sui_bot.telegram.screens import Screen, ScreenPublisher

STAFF = {RESUME, REGISTRY, STAFF_ENTRY, STAFF_ARCHIVE, CONFIRM, ABANDON, DETAIL, TIMELINE}


class Accounts:
    def __init__(
        self,
        copy: SqlCopy,
        publisher: ScreenPublisher,
        settings: TelegramSettings,
        profiles: ProfileController,
        locks: ActorLocks,
        checkout: CheckoutServices | None,
        panel: NativePanelClient | None,
        inputs: InputCoordinator,
    ) -> None:
        self.copy, self.publisher, self.settings = copy, publisher, settings
        self.profiles, self.locks, self.checkout = profiles, locks, checkout
        db = copy.content.database
        self.panel = panel
        self.shortcuts: dict[str, ActionHandler] = {}
        panel_key = panel.settings.key if panel else None
        profiles.open_payments = self.for_customer
        inputs.register(SEARCH)
        self.search = DirectorySearch(
            TextFormRuntime(publisher, copy, inputs, locks, settings.is_administrator),
            directory=REGISTRY,
            feature=SEARCH,
            search=SEARCH,
            prefix="history",
            parse=search_query,
            present=self.results,
            restore=self.restore,
        )
        inputs.register(RECOVER)
        self.recovery = DirectorySearch(
            TextFormRuntime(publisher, copy, inputs, locks, settings.is_administrator),
            directory=STAFF_ENTRY,
            action_name="recover",
            feature=RECOVER,
            search=RECOVER,
            prefix="recovery",
            parse=lambda raw: str(identifier(raw.strip())),
            present=self.recover,
            restore=self.restore,
        )
        self.manual = (
            ManualFulfillment(db, settings.is_administrator, panel_key) if panel_key else None
        )
        self.views = PaymentViews(
            History(db, settings.is_administrator),
            copy,
            manual=self.manual is not None,
            recovery=bool(checkout and checkout.reader),
        )

    async def for_customer(self, actor: int, owner: int, token: str, message_id: int) -> None:
        origin = await self.publisher.navigation.origin(
            token, actor, actor, now=datetime.now(UTC), administrator=True
        )
        if (
            not self.settings.is_administrator(actor)
            or not origin.requires_admin
            or origin.state.route != PROFILE
            or ProfileParams.model_validate(origin.state.params).telegram_id != owner
        ):
            raise NavigationUnavailable()
        await self.present(
            origin,
            await self.views.directory(actor, True, Position(owner=owner)),
            token,
            message_id,
        )

    async def recover(self, origin: View, query: str, message_id: int) -> None:
        if (
            not self.checkout
            or not self.checkout.reader
            or not origin.requires_admin
            or origin.state.route != STAFF_ENTRY
        ):
            raise NavigationUnavailable()
        actor = origin.actor_id
        key = Selected.model_validate(origin.state.params).order_id
        item = await self.views.history.selected(actor, key, staff=True)
        try:
            if item.value.knowledge != "outcome_unknown":
                raise RecoveryUnavailable()
            await PaymentRecovery(self.views.history.db, self.settings.is_administrator).recover(
                actor,
                key,
                item.value.order.customer_ref,
                query,
                self.checkout.reader,
                now=datetime.now(UTC),
            )
        except RecoveryUnavailable, PaymentConflict, PaymentReferenceConflict, PlategaError:
            await send_text(
                self.publisher.bot, actor, await self.copy.content.get("recovery.unverified")
            )
        await self.restore(origin, message_id)

    async def results(self, origin: View, query: str, message_id: int) -> None:
        if not origin.requires_admin or origin.state.route != REGISTRY:
            raise NavigationUnavailable()
        if not query.startswith("#"):
            pos = Position(owner=int(query))
        elif len(query) == 33:
            pos = Position(order_id=query[1:])
        else:
            pos = Position(number=query[1:])
        screen = await self.views.directory(origin.actor_id, True, pos)
        await self.present(origin, screen, origin.token, message_id)

    async def open(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is not None and self.settings.allows_customer(actor.id):
            async with self.locks.hold(actor.id):
                screen = await self.account(actor.id, False)
                await self.publisher.show(actor.id, screen, now=datetime.now(UTC))

    async def account(self, actor: int, detail: bool, page: int = 0) -> Screen:
        username = (await self.publisher.bot.me()).username
        return await profile(
            self.copy, actor, username, detail=detail, page=page, source=self.profiles.views.source
        )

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

    async def from_notice(self, query: CallbackQuery) -> None:
        await query.answer()
        actor = private_actor(query)
        if not actor or not self.settings.is_administrator(actor.id):
            return
        if not isinstance(query.message, Message) or not query.data:
            return
        key = query.data.removeprefix(OPEN)
        message = query.message.message_id
        async with self.locks.hold(actor.id):
            async with self.copy.content.database.connect() as conn:
                sent = await conn.execute_fetchall(
                    "SELECT 1 FROM telegram_delivery_jobs j JOIN telegram_delivery_steps s "
                    "ON s.job_id=j.id WHERE j.scope=? AND j.recipient_id=? "
                    "AND substr(j.reference,1,32)=? AND s.result_message_id=? AND s.phase='done'",
                    (SCOPE, actor.id, key, message),
                )
            if not sent:
                return
            item = await self.views.history.selected(actor.id, key, staff=True)
            now = datetime.now(UTC)
            home = await self.publisher.prepare(
                actor.id,
                await home_screen(self.copy.content),
                now=now,
                requires_admin=True,
                administrator=True,
            )
            await self.publisher.navigation.bind(
                home.token, actor.id, actor.id, message, now=now, administrator=True
            )
            await self.present(home, await self.views.record(item, True), home.token, message)

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        view = action.view
        if not view.requires_admin or not self.settings.is_administrator(view.actor_id):
            raise NavigationUnavailable()
        screen = await self.views.directory(view.actor_id, True, Position())
        await self.present(view, screen, view.token, message_id)
        return None

    async def restore(self, origin: View, message_id: int) -> None:
        route = origin.state.route
        if route == PROFILE and origin.requires_admin:
            await self.profiles.restore(origin, message_id)
            return
        if route == HOME and origin.requires_admin:
            screen = await home_screen(self.copy.content)
        elif route == ACCOUNT and not origin.requires_admin:
            screen = await self.account(origin.actor_id, False)
        elif route in {DIRECTORY, REGISTRY}:
            screen = await self.views.directory(
                origin.actor_id, origin.requires_admin, Position.model_validate(origin.state.params)
            )
        elif route in {ENTRY, STAFF_ENTRY}:
            record = await self.views.history.selected(
                origin.actor_id,
                Selected.model_validate(origin.state.params).order_id,
                staff=origin.requires_admin,
            )
            screen = await self.views.record(record, origin.requires_admin)
        elif route in {ARCHIVE, STAFF_ARCHIVE}:
            params = ArchiveSelected.model_validate(origin.state.params)
            item = await self.views.history.archived(
                origin.actor_id,
                params.legacy_id,
                staff=origin.requires_admin,
            )
            screen = await self.views.archived(item, origin.requires_admin, params.page)
        else:
            raise NavigationUnavailable()
        await self.present(origin, screen, origin.parent_token, message_id)

    async def return_to_parent(self, action: ResolvedAction, message_id: int) -> None:
        view = action.view
        actor, staff = view.actor_id, view.requires_admin
        if view.parent_token is None:
            raise NavigationUnavailable()
        origin = await self.publisher.navigation.origin(
            view.parent_token, actor, actor, now=datetime.now(UTC), administrator=staff
        )
        if action.name == "save":
            await self.authorize(view, origin)
        await self.restore(origin, message_id)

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
            elif view.state.route == ACCOUNT and action.name in self.shortcuts:
                return await self.shortcuts[action.name](action, data, message_id)
            elif action.name in {"back", "save"}:
                await self.return_to_parent(action, message_id)
            elif view.state.route == INVITES and action.name in {"previous", "next"}:
                page = action.params.get("page")
                if type(page) is not int:
                    raise NavigationUnavailable()
                await self.present(
                    view, await self.account(actor, True, page), view.parent_token, message_id
                )
            elif view.state.route in {ACCOUNT, DIRECTORY, REGISTRY}:
                await self.browse(action, message_id)
            else:
                await self.inspect(action, message_id)
        except (
            OrderClosureUnsafe,
            PanelError,
            GroupUnavailable,
            OrderUnavailable,
            ApplicationUnavailable,
            ActiveOrderConflict,
            PurchaseUnavailable,
        ):
            raise NavigationUnavailable() from None
        return None

    async def resume_order(self, view: View, origin: View) -> None:
        revision = view.state.actions.get("save", {}).get("revision")
        if (
            origin.state.route != STAFF_ENTRY
            or not origin.requires_admin
            or origin.state.params != view.state.params
            or not isinstance(revision, str)
        ):
            raise NavigationUnavailable()
        key = Selected.model_validate(view.state.params).order_id
        item = await self.views.history.selected(view.actor_id, key, staff=True)
        if item.value.order.snapshot.kind == "purchase" or item.value.application is not None:
            raise NavigationUnavailable()
        await self.retry(item, ResumeDecision(administrator=view.actor_id, revision=revision))

    async def authorize(self, view: View, origin: View) -> None:
        if view.state.route == RESUME:
            await self.resume_order(view, origin)
            return
        if (
            view.state.route == CUSTOMER_ABANDON
            and origin.state.route == ENTRY
            and not origin.requires_admin
            and origin.state.params == view.state.params
        ):
            key = Selected.model_validate(view.state.params).order_id
            item = await self.views.history.selected(view.actor_id, key, staff=False)
            if not can_close_invoice(item.value):
                raise NavigationUnavailable()
            await LocalOrderClosure(self.views.history.db).close_invoice(
                view.actor_id, key, now=datetime.now(UTC)
            )
            await retire_invoice_cards(self.publisher, item)
            return
        if (
            view.state.route == ABANDON
            and origin.state.route == STAFF_ENTRY
            and origin.requires_admin
            and origin.state.params == view.state.params
        ):
            key = Selected.model_validate(view.state.params).order_id
            item = await self.views.history.selected(view.actor_id, key, staff=True)
            if not can_close_invoice(item.value):
                raise NavigationUnavailable()
            await close(
                self.views.history.db,
                self.settings.is_administrator,
                view.actor_id,
                key,
                item.value.order.customer_ref,
                datetime.now(UTC),
            )
            await retire_invoice_cards(self.publisher, item)
            return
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
        if name == "search" and staff:
            await self.search.begin(action)
            return
        if name == "invites":
            if action.source_update_id is not None:
                await Observations(self.copy.content.database).record(
                    Event.REFERRALS, actor, action.source_update_id, now=datetime.now(UTC)
                )
            screen, parent = await self.account(actor, True), view.token
        elif name.startswith("order_"):
            if "legacy_id" in action.params:
                key = ArchiveSelected.model_validate(action.params).legacy_id
                archived = await self.views.history.archived(actor, key, staff=staff)
                screen = await self.views.archived(archived, staff)
            else:
                key = Selected.model_validate(action.params).order_id
                item = await self.views.history.selected(actor, key, staff=staff)
                screen = await self.views.record(item, staff)
            parent = view.token
        else:
            pos = Position.model_validate({**view.state.params, **action.params})
            screen = await self.views.directory(actor, staff, pos)
            parent = view.token if name == "payments" else view.parent_token
        await self.present(view, screen, parent, message_id)

    async def retry(self, item: Record, resume: ResumeDecision | None = None) -> None:
        if self.panel is None or not retryable(item.value):
            raise NavigationUnavailable()
        key = item.value.order.id
        db = self.views.history.db
        if item.value.order.snapshot.kind == "purchase":
            await PaidPurchase(db, self.panel, self.panel.settings.key).run(
                key, item.value.order.customer_ref
            )
        else:
            await AccessWorker(
                db,
                self.panel,
                self.panel.settings.key,
                administrator=self.settings.is_administrator,
            ).apply(key, resume=resume)

    async def retry_screen(self, item: Record, view: View) -> tuple[Screen, str | None]:
        try:
            await self.retry(item)
        except PauseConflict as conflict:
            return await self.views.resume(item, conflict.revision), view.token
        fresh = await self.views.history.selected(view.actor_id, item.value.order.id, staff=True)
        return await self.views.record(fresh, True), view.parent_token

    async def open_related(self, action: ResolvedAction, item: Record, message_id: int) -> bool:
        view, name = action.view, action.name
        actor, staff = view.actor_id, view.requires_admin
        if staff and name == "recover" and item.value.knowledge == "outcome_unknown":
            await self.recovery.begin(action)
            return True
        if staff and name == "profile":
            await self.profiles.show(
                actor,
                ProfileParams(telegram_id=item.owner),
                parent=view.token,
                message_id=message_id,
            )
            return True
        return False

    async def staff_screen(self, name: str, item: Record) -> Screen:
        if name == "manual" and self.manual and eligible(item.value):
            return await self.views.record(item, True, confirm=True)
        if name == "abandon" and can_close_invoice(item.value):
            return await self.views.record(item, True, abandon=True)
        if name in ("events", "details"):
            return await self.views.more(item, 0 if name == "events" else None)
        raise NavigationUnavailable()

    async def archive_action(self, action: ResolvedAction, message_id: int) -> bool:
        view, name = action.view, action.name
        actor = view.actor_id
        if view.state.route != STAFF_ARCHIVE:
            return False
        if name in {"previous", "next"}:
            historical_params = ArchiveSelected.model_validate(
                {**view.state.params, **action.params}
            )
            selected = await self.views.history.archived(
                actor, historical_params.legacy_id, staff=True
            )
            await self.present(
                view,
                await self.views.archived(selected, True, historical_params.page),
                view.parent_token,
                message_id,
            )
        elif name == "profile":
            legacy = await self.views.history.archived(
                actor, ArchiveSelected.model_validate(view.state.params).legacy_id, staff=True
            )
            await self.profiles.show(
                actor,
                ProfileParams(telegram_id=legacy.order.owner),
                parent=view.token,
                message_id=message_id,
            )
        else:
            raise NavigationUnavailable()
        return True

    async def inspect(self, action: ResolvedAction, message_id: int) -> None:
        view, name = action.view, action.name
        actor, staff = view.actor_id, view.requires_admin
        if await self.archive_action(action, message_id):
            return
        if view.state.route == TIMELINE and name in ("next", "previous") and staff:
            params = Events.model_validate({**view.state.params, **action.params})
            item = await self.views.history.selected(actor, params.order_id, staff=True)
            await self.present(
                view, await self.views.more(item, params.page), view.parent_token, message_id
            )
            return
        key = Selected.model_validate(view.state.params).order_id
        item = await self.views.history.selected(actor, key, staff=staff)
        parent: str | None
        if await self.open_related(action, item, message_id):
            return
        if staff and name in {"manual", "abandon", "events", "details"}:
            screen, parent = await self.staff_screen(name, item), view.token
        elif view.state.route == ENTRY and name == "abandon" and can_close_invoice(item.value):
            screen, parent = await self.views.record(item, False, abandon=True), view.token
        elif staff and name == "retry":
            screen, parent = await self.retry_screen(item, view)
        elif name in ("refresh", "check"):
            if name == "check" and self.checkout and item.value.reference:
                await self.checkout.payments.check(item.value)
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
    for route in (
        ACCOUNT,
        INVITES,
        DIRECTORY,
        ENTRY,
        ARCHIVE,
        REGISTRY,
        STAFF_ENTRY,
        STAFF_ARCHIVE,
        RESUME,
        CONFIRM,
        ABANDON,
        CUSTOMER_ABANDON,
        DETAIL,
        TIMELINE,
    ):
        navigation.register(
            route,
            accounts.act,
            requires_admin=route in STAFF,
            input_actions={REGISTRY: {"search"}, STAFF_ENTRY: {"recover"}}.get(route, set()),
        )
    navigation.register(
        RECOVER, accounts.recovery.cancel, requires_admin=True, preserves_input=True
    )
    navigation.register(SEARCH, accounts.search.cancel, requires_admin=True, preserves_input=True)
    router = Router(name="accounts")
    router.callback_query.register(accounts.from_notice, F.data.startswith(OPEN))
    router.message.filter(F.chat.type == "private")
    for guard in (Command("profile"), AccountLabel(accounts.copy)):
        router.message.register(accounts.open, guard, flags={"monitoring_event": Event.PROFILE})
    return router
