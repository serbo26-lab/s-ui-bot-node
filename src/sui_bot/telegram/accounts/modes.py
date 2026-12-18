"""A reviewed, versioned choice from the Sales menu."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from pydantic import JsonValue

from sui_bot.identifiers import Positive
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View, ViewState
from sui_bot.orders.checkout.models import PurchaseUnavailable
from sui_bot.referrals.service import Mode, Referrals, policy
from sui_bot.telegram import controls
from sui_bot.telegram.accounts.profile import conditions
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.catalog.params import SALES
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton

MODE_PREFIX = "refs.mode."

MODES = "admin.referrals"


class Choice(Params):
    revision: Positive
    mode: Mode


class ReferralModes:
    def __init__(
        self, admin: AdminScreens, copy: SqlCopy, restore: Callable[[View, int], Awaitable[None]]
    ) -> None:
        self.admin, self.copy, self.restore = admin, copy, restore
        self.service = Referrals(copy.content.database)

    async def screen(self, choice: Choice | None = None) -> Screen:
        async with self.service.database.connect() as conn:
            current = await policy(conn)
        rows: list[tuple[ScreenButton, ...]] = []
        actions: dict[str, dict[str, JsonValue]] = {}
        if choice is None:
            for mode in Mode:
                if mode != current.mode:
                    actions[mode] = {"revision": current.revision, "mode": mode.value}
                    rows.append((await controls.button(self.copy, MODE_PREFIX + mode, mode),))
            body = await self.copy.fill("refs.settings", **await conditions(self.copy, current))
        else:
            if current.revision != choice.revision:
                raise NavigationUnavailable()
            actions["save"] = choice.model_dump(mode="json")
            body = await self.copy.fill(
                "refs.confirm",
                current=await self.copy.text(MODE_PREFIX + current.mode),
                target=await self.copy.text(MODE_PREFIX + choice.mode),
            )
            rows.append((await controls.button(self.copy, "refs.save", "save"),))
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get("refs.title"),
            body,
            ViewState(route=MODES, actions=actions),
            tuple(rows),
        )

    async def open(self, action: ResolvedAction, message_id: int) -> None:
        self.admin.require(action.view)
        await self.admin.show(
            action.view.actor_id,
            await self.screen(),
            parent=action.view.token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        self.admin.require(view)
        actor, now = view.actor_id, datetime.now(UTC)
        if action.name == "close":
            await self.admin.publisher.close(data, actor, message_id, now=now, administrator=True)
            return None
        if action.name in {"back", "save"}:
            if view.parent_token is None:
                raise NavigationUnavailable()
            origin = await self.admin.publisher.navigation.origin(
                view.parent_token, actor, actor, now=datetime.now(UTC), administrator=True
            )
            if origin.state.route == SALES and action.name == "back":
                await self.restore(origin, message_id)
                return None
            if origin.state.route != MODES:
                raise NavigationUnavailable()
            if action.name == "save":
                choice = Choice.model_validate(action.params)
                try:
                    await self.service.switch(actor, choice.revision, choice.mode, now)
                except PurchaseUnavailable:
                    raise NavigationUnavailable() from None
            screen, parent = await self.screen(), origin.parent_token
        else:
            screen, parent = await self.screen(Choice.model_validate(action.params)), view.token
        await self.admin.show(actor, screen, parent=parent, message_id=message_id)
        return None
