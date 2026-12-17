"""Reviewed renewal eligibility setting. Changes do not edit existing entitlements."""

from datetime import UTC, datetime

from pydantic import Field, JsonValue

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, ViewState
from sui_bot.orders.access.review import window
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.params import SALES
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton

WINDOW = "admin.renewal_window"


class Draft(Params):
    days: int = Field(strict=True, ge=0, le=2**63 - 1)
    revision: int = Field(strict=True, gt=0)


class RenewalWindow:
    def __init__(self, browser: CatalogController) -> None:
        self.browser, self.copy = browser, browser.views.copy
        self.db = self.copy.content.database

    async def open(self, action: ResolvedAction, message_id: int) -> None:
        self.browser.require(action.view)
        await self.browser.show(
            action.view.actor_id,
            await self.screen(),
            parent=action.view.token,
            message_id=message_id,
        )

    async def screen(self, draft: Draft | None = None) -> Screen:
        async with self.db.connect() as conn:
            revision, current = await window(conn)
        draft = draft or Draft(days=current, revision=revision)
        if draft.revision != revision:
            raise NavigationUnavailable()
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        for step in (1, 10, 100):
            buttons = []
            for delta in (-step, step):
                proposed = draft.days + delta
                if not 0 <= proposed <= 2**63 - 1:
                    continue
                name = ("plus_" if delta > 0 else "minus_") + str(step)
                actions[name] = {"days": proposed, "revision": revision}
                buttons.append(
                    ScreenButton(
                        (await self.copy.fill("window.step", delta=f"{delta:+d}")).text, name
                    )
                )
            if buttons:
                rows.append(tuple(buttons))
        if draft.days != current:
            actions["save"] = draft.model_dump()
            rows.append((await controls.button(self.copy, "window.save", "save"),))
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get("window.title"),
            await self.copy.fill("window.details", old=str(current), new=str(draft.days)),
            ViewState(route=WINDOW, actions=actions),
            tuple(rows),
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        self.browser.require(view)
        actor, now = view.actor_id, datetime.now(UTC)
        if action.name == "close":
            await self.browser.publisher.close(data, actor, message_id, now=now, administrator=True)
            return None
        if action.name == "back":
            parent = await self.browser.publisher.navigation.parent(
                data, actor, actor, message_id, now=now, administrator=True
            )
            if parent.state.route != SALES:
                raise NavigationUnavailable()
            await self.browser.restore(parent, message_id)
            return None
        draft = Draft.model_validate(action.params)
        if action.name == "save":
            async with self.db.transaction() as conn:
                self.browser.require(view)
                async with conn.execute(
                    "UPDATE renewal_policy SET days=?,revision=revision+1 WHERE revision=?",
                    (draft.days, draft.revision),
                ) as cur:
                    if cur.rowcount != 1:
                        raise NavigationUnavailable()
            frame = await self.screen()
        else:
            frame = await self.screen(draft)
        await self.browser.show(actor, frame, parent=view.parent_token, message_id=message_id)
        return None
