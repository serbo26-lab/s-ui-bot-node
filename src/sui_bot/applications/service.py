"""Explicit one-unit execution; importing or constructing it starts no worker."""

from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from sui_bot.applications.dispatch import ApplicationDispatch
from sui_bot.applications.dispatch_models import ApplicationClaim, DispatchCode
from sui_bot.applications.outcome_models import ApplicationFundingReview, ApplicationOutcome
from sui_bot.integrations.panel.command_requests import CommandRequest
from sui_bot.integrations.panel.command_results import CommandResult
from sui_bot.integrations.panel.errors import PanelError


class CommandPanel(Protocol):
    async def execute_command(self, request: CommandRequest) -> CommandResult: ...

    async def command_status(self, request: CommandRequest) -> CommandResult: ...


def failure(selected: ApplicationClaim, error: PanelError) -> tuple[DispatchCode, bool]:
    # A scoped 404 cannot prove that the original integration's operation
    # was never committed. Do not silently re-POST or replace its identity.
    if (error.status, error.code) == (404, "resource_unavailable"):
        return DispatchCode.NOT_FOUND, True
    if error.code != "command_outcome_unknown" and not error.retryable:
        return DispatchCode.CONTRACT, True
    code = DispatchCode.UNKNOWN if selected.action == "send" else DispatchCode.LOOKUP_FAILED
    return code, False


class PaidApplicationService:
    def __init__(
        self,
        dispatch: ApplicationDispatch,
        panel: CommandPanel,
        *,
        clock: Callable[[], datetime],
    ) -> None:
        self.dispatch, self.panel, self.clock = dispatch, panel, clock

    async def run(self, order_id: str, customer_ref: str) -> ApplicationOutcome | None:
        selected = await self.dispatch.claim(order_id, customer_ref, now=self.clock())
        if selected is None:
            return None
        try:
            result = await self._exchange(selected)
        except ApplicationFundingReview:
            await self.dispatch.failed(selected, DispatchCode.FUNDING, now=self.clock())
            return None
        except PanelError as error:
            await self._failed(selected, error)
            return None
        if result is None:
            return None
        return await self.dispatch.complete(selected, result, now=self.clock())

    async def _exchange(self, selected: ApplicationClaim) -> CommandResult | None:
        if selected.action == "send":
            if not await self.dispatch.authorize_send(selected, now=self.clock()):
                return None
            return await self.panel.execute_command(selected.prepared.request)
        return await self.panel.command_status(selected.prepared.request)

    async def _failed(self, selected: ApplicationClaim, error: PanelError) -> None:
        code, review = failure(selected, error)
        await self.dispatch.failed(selected, code, now=self.clock(), review=review)
