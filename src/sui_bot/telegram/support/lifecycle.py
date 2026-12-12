"""Confirm explicit ticket state changes against the revision shown to the actor."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, ViewState
from sui_bot.support.models import TicketConflict, TicketRule, TicketUnavailable
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.support.controller import SupportController
from sui_bot.telegram.support.params import HistoryParams

CONFIRM = "support.lifecycle"
ADMIN_CONFIRM = "admin.support.lifecycle"


class Confirmation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    ticket_id: int = Field(strict=True, gt=0)
    revision: int = Field(strict=True, gt=0)
    operation: Literal["close_ticket", "reopen_ticket"]
    origin: str = Field(pattern=r"^[A-Za-z0-9_-]{24}$", repr=False)


class LifecycleController:
    def __init__(self, browser: SupportController) -> None:
        self.browser = browser
        self.copy = browser.directories.copy
        self.support = browser.histories.views.support

    async def begin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        actor = self.browser.actor(action.view)
        current = HistoryParams.model_validate(action.view.state.params)
        selected = Confirmation.model_validate(
            {
                "ticket_id": current.ticket_id,
                "revision": current.revision,
                "operation": action.name,
                "origin": action.view.token,
            }
        )
        await self.support.get(actor, current.ticket_id)
        screen = Screen(
            await self.copy.content.get("support.lifecycle.title"),
            await self.copy.fill(
                "support.lifecycle." + selected.operation, ticket=str(current.ticket_id)
            ),
            ViewState(
                route=ADMIN_CONFIRM if actor.administrator else CONFIRM,
                params=selected.model_dump(mode="json"),
                actions={"confirm": {}},
            ),
            (
                (ScreenButton(await self.copy.text("support.lifecycle.confirm"), "confirm"),),
                (ScreenButton(await self.copy.text("support.lifecycle.cancel"), "back"),),
            ),
        )
        await self.browser.publisher.show(
            actor.user_id,
            screen,
            now=datetime.now(UTC),
            parent_token=action.view.token,
            message_id=message_id,
            requires_admin=actor.administrator,
            administrator=self.browser.administrator(actor.user_id),
        )
        await self.browser.histories.release(action.view.token, keep_message_id=message_id)
        return None

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        actor = self.browser.actor(action.view)
        params = Confirmation.model_validate(action.view.state.params)
        if action.name == "close":
            await self.browser.publisher.close(
                data,
                actor.user_id,
                message_id,
                now=datetime.now(UTC),
                administrator=self.browser.administrator(actor.user_id),
            )
            return None
        origin = await self.browser.publisher.navigation.origin(
            params.origin,
            actor.user_id,
            actor.user_id,
            now=datetime.now(UTC),
            administrator=self.browser.administrator(actor.user_id),
        )
        if action.name == "back":
            await self.browser.restore(origin, message_id, replacing=action.view.token)
            return None
        if action.name != "confirm":
            raise NavigationUnavailable()
        operation = (
            self.support.close if params.operation == "close_ticket" else self.support.reopen
        )
        try:
            await operation(
                actor, params.ticket_id, expected_revision=params.revision, now=datetime.now(UTC)
            )
        except TicketConflict:
            await self.browser.restore(origin, message_id, replacing=action.view.token)
            return await self.copy.text("support.lifecycle.conflict")
        except TicketUnavailable:
            return await self.copy.text("support.unavailable")
        except TicketRule as error:
            if error.code == "reopen_cooldown":
                return (
                    await self.copy.fill(
                        "support.lifecycle.cooldown",
                        retry=await self.copy.stamp(error.retry_at)
                        if error.retry_at is not None
                        else "",
                    )
                ).text
            if error.code == "active_ticket":
                return await self.copy.text("support.lifecycle.active_ticket")
            return await self.browser.forms.rule(error.code, error.retry_at)
        await self.browser.restore(origin, message_id, replacing=action.view.token)
        return None
