"""One claimed API attempt at a time; unknown new sends are never retried blindly."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from aiogram import Bot
from aiogram.exceptions import (
    ClientDecodeError,
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)

from sui_bot.telegram.confirmations import known_message
from sui_bot.telegram.delivery.models import Claim, Job, Phase
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.requests import FIXED_TARGET, fixed_message_id, thaw


def utc_now() -> datetime:
    return datetime.now(UTC)


class DeliveryRunner:
    def __init__(
        self,
        bot: Bot,
        repository: DeliveryRepository,
        eligible: Callable[[Job], Awaitable[bool]],
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.bot, self.repository, self.eligible, self.clock = bot, repository, eligible, clock

    async def next(self, job_id: str) -> Job:
        current = await self.repository.recover(job_id, now=self.clock())
        if not await self.eligible(current):
            return current
        claim = await self.repository.claim(job_id, now=self.clock())
        if claim is None:
            return await self.repository.get(job_id)
        try:
            allowed = await self.eligible(await self.repository.get(job_id))
        except BaseException:
            await asyncio.shield(
                self.repository.release_before_send(claim, revoked=False, now=self.clock())
            )
            raise
        if not allowed:
            await self.repository.release_before_send(claim, revoked=True, now=self.clock())
            return await self.repository.get(job_id)
        if await self.repository.authorize_send(claim, now=self.clock()):
            await self._attempt(claim)
        return await self.repository.get(job_id)

    async def _attempt(self, claim: Claim) -> None:
        try:
            method = thaw(claim.request_name, claim.request_json, claim.recipient_id)
        except ValueError:
            await self.repository.finish(
                claim, "failed", "invalid_request", not_before=self.clock()
            )
            return
        try:
            result = await self.bot(method)
        except TelegramRetryAfter as error:
            await self.repository.finish(
                claim,
                "ready",
                "rate_limited",
                not_before=self.clock() + timedelta(seconds=max(1, error.retry_after)),
            )
        except TelegramBadRequest as error:
            await self._rejected(claim, error.message)
        except TelegramForbiddenError:
            await self.repository.finish(
                claim, "failed", "recipient_unreachable", not_before=self.clock()
            )
        except TelegramNetworkError, TelegramServerError, ClientDecodeError, OSError:
            await self._uncertain(claim)
        except asyncio.CancelledError:
            await asyncio.shield(self._uncertain(claim))
            raise
        except TelegramAPIError:
            await self.repository.finish(claim, "failed", "api_rejected", not_before=self.clock())
        except Exception:
            await self._uncertain(claim)
            raise
        else:
            await self._confirmed(claim, result)

    async def _uncertain(self, claim: Claim) -> None:
        phase: Phase = "ready" if claim.request_name in FIXED_TARGET else "ambiguous"
        await self.repository.finish(
            claim, phase, "unknown_outcome", not_before=self.clock() + timedelta(seconds=1)
        )

    async def _rejected(self, claim: Claim, message: str) -> None:
        unchanged = (
            claim.request_name.startswith("editMessage") and "message is not modified" in message
        )
        absent = claim.request_name == "deleteMessage" and "message to delete not found" in message
        if unchanged or absent:
            await self.repository.finish(
                claim,
                "done",
                "already_in_requested_state",
                message_id=fixed_message_id(
                    claim.request_name, claim.request_json, claim.recipient_id
                ),
                not_before=self.clock(),
            )
        else:
            await self.repository.finish(claim, "failed", "bad_request", not_before=self.clock())

    async def _confirmed(self, claim: Claim, result: Any) -> None:
        expected = (
            fixed_message_id(claim.request_name, claim.request_json, claim.recipient_id)
            if claim.request_name in FIXED_TARGET
            else None
        )
        message_id = known_message(result, claim.recipient_id, expected=expected)
        if claim.request_name == "deleteMessage" and result is True:
            message_id = expected
        if message_id is None or message_id <= 0:
            await self._uncertain(claim)
            return
        await self.repository.finish(
            claim, "done", "confirmed", message_id=message_id, not_before=self.clock()
        )
