"""Shared administrator editor for trial and paid profile names."""

from datetime import UTC, datetime, timedelta

import aiosqlite
from aiogram.types import Message, Update
from pydantic import JsonValue

from sui_bot import remarks
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.models import Change, InputContext, InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View, ViewState
from sui_bot.remark_batch import Updates
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.params import OFFER, OfferParams
from sui_bot.telegram.content import send_text
from sui_bot.telegram.form_navigation import administrative_origin, update_id
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.trials.settings_controller import TrialSettingsController
from sui_bot.telegram.trials.settings_views import SETTINGS
from sui_bot.trials.models import TrialUnavailable

ROUTE = "admin.profile_label"


def scope(view: View) -> str:
    if view.state.route == SETTINGS:
        return "trial"
    if view.state.route != OFFER:
        raise NavigationUnavailable()
    return "plan:" + OfferParams.model_validate(view.state.params).key


class Editor:
    def __init__(
        self,
        browser: CatalogController,
        trials: TrialSettingsController,
        inputs: InputCoordinator,
        locks: ActorLocks,
        panel: NativePanelClient | None,
    ) -> None:
        self.browser, self.trials, self.inputs, self.locks = browser, trials, inputs, locks
        self.copy = browser.views.copy
        self.db = self.copy.content.database
        self.updates = (
            Updates(self.db, panel)
            if panel and getattr(panel.settings, "conditional_client_writes", False)
            else None
        )
        inputs.register(ROUTE)

    async def current(self, origin: View) -> remarks.Label:
        self.browser.require(origin)
        async with self.db.connect() as conn:
            label = await remarks.read(conn, scope(origin))
        if not label.title:
            raise NavigationUnavailable()
        return label

    async def open(self, action: ResolvedAction, message_id: int) -> str | None:
        await self.show(action.view, message_id, await self.current(action.view))
        return None

    async def show(
        self,
        origin: View,
        message: int,
        label: remarks.Label,
        mode: str = "main",
        signature: str = "",
        **values: str,
    ) -> None:
        names = []
        if mode == "main":
            names = ["edit"]
            if label.pattern:
                names.append("clear")
            if self.updates and label.revision:
                names.append("review")
            empty = await self.copy.text("remark.empty")
            values.update(
                title=label.title,
                pattern=label.pattern or empty,
                example=label.render("preview") or empty,
            )
        elif mode == "review" and signature:
            names = ["confirm"]
        elif mode != "prompt":
            names = ["return_label"]
        actions: dict[str, dict[str, JsonValue]] = {k: {} for k in names}
        rows: list[tuple[ScreenButton, ...]] = [
            (
                await controls.button(
                    self.copy, "remark.review_button" if k == "review" else "remark." + k, k
                ),
            )
            for k in names
        ]
        await controls.tail(self.copy, rows, back=True)
        frame = Screen(
            await self.copy.content.get("remark.title"),
            await self.copy.fill("remark." + mode, **values),
            ViewState(
                route=ROUTE,
                params={"revision": label.revision, "signature": signature},
                actions=actions,
            ),
            tuple(rows),
        )
        await self.browser.show(origin.actor_id, frame, parent=origin.token, message_id=message)

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        self.browser.require(view)
        actor = view.actor_id
        publisher = self.browser.publisher
        if action.name == "close":
            await publisher.close(
                data, actor, message_id, now=datetime.now(UTC), administrator=True
            )
            return None
        origin, _ = await administrative_origin(
            publisher, actor, view.parent_token or "", self.browser.administrator
        )
        if action.name == "back":
            controller = self.trials if scope(origin) == "trial" else self.browser
            await controller.restore(origin, message_id)
            return None
        label = await self.current(origin)
        if label.revision != view.state.params.get("revision"):
            return await self.copy.text("remark.conflict")
        if action.name == "edit":
            await self.prompt(origin, message_id, label, update_id(action))
        elif action.name in {"review", "confirm"}:
            try:
                await self.batch(action, origin, message_id, label)
            except PanelError, GroupUnavailable, TrialUnavailable:
                return await self.copy.text("remark.failed")
        else:
            if action.name == "clear":
                await self.clear(label)
            await self.show(origin, message_id, await self.current(origin))
        return None

    async def clear(self, label: remarks.Label) -> None:
        async with self.db.transaction() as conn:
            if not await remarks.save(conn, label, ""):
                raise NavigationUnavailable()

    async def batch(
        self, action: ResolvedAction, origin: View, message: int, label: remarks.Label
    ) -> None:
        if not self.updates or not label.revision:
            raise NavigationUnavailable()
        batch = await self.updates.review(label)
        count = len(batch.cards)
        if action.name == "review":
            await self.show(
                origin,
                message,
                label,
                "review",
                batch.signature if count else "",
                count=str(count),
                skipped=str(batch.skipped),
                example=label.render("preview") or await self.copy.text("remark.empty"),
            )
            return
        self.browser.require(origin)
        done = await self.updates.apply(label, batch, str(action.view.state.params["signature"]))
        await self.show(origin, message, label, "done", done=str(done), failed=str(count - done))

    async def prompt(self, origin: View, message: int, label: remarks.Label, update: int) -> None:
        now = datetime.now(UTC)

        async def start(conn: aiosqlite.Connection) -> Target[None]:
            if await remarks.read(conn, label.scope) != label:
                raise NavigationUnavailable()
            return Target(
                f"{origin.token}:{label.revision}", True, now + timedelta(minutes=10), None
            )

        await self.inputs.begin(origin.actor_id, ROUTE, update, start, now=now)
        await self.show(origin, message, label, "prompt", plan="{tariff}", code="{suffix}")

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        actor = input_context.actor_id
        async with self.locks.hold(actor):
            token, revision = input_context.reference.rsplit(":", 1)
            origin, number = await administrative_origin(
                self.browser.publisher, actor, token, self.browser.administrator
            )
            label = await self.current(origin)
            pattern = (message.text or "").strip()
            if not remarks.valid(pattern):
                await send_text(
                    self.browser.publisher.bot, actor, await self.copy.content.get("remark.invalid")
                )
                return

            async def write(conn: aiosqlite.Connection, _: InputContext) -> Change[None]:
                if label.revision != int(revision) or not await remarks.save(conn, label, pattern):
                    raise InputUnavailable()
                return Change(None, None)

            try:
                await self.inputs.change(
                    input_context,
                    event_update.update_id,
                    write,
                    now=datetime.now(UTC),
                    require_input=True,
                )
            except InputUnavailable:
                await send_text(
                    self.browser.publisher.bot,
                    actor,
                    await self.copy.content.get("remark.conflict"),
                )
                return
            await self.show(origin, number, await self.current(origin))
