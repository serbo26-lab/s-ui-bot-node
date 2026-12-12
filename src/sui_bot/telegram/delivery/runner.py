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
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import Message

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
                self.repository.finish(
                    claim, "ready", "access_check_error", not_before=self.clock()
                )
            )
            raise
        if not allowed:
            await self.repository.finish(claim, "failed", "access_revoked", not_before=self.clock())
            return await self.repository.get(job_id)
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
        message_id: int | None = None
        if isinstance(result, Message) and result.chat.id == claim.recipient_id:
            message_id = result.message_id
            if claim.request_name in FIXED_TARGET and message_id != fixed_message_id(
                claim.request_name, claim.request_json, claim.recipient_id
            ):
                message_id = None
        elif claim.request_name == "deleteMessage" and result is True:
            message_id = fixed_message_id(
                claim.request_name, claim.request_json, claim.recipient_id
            )
        if message_id is None or message_id <= 0:
            await self._uncertain(claim)
            return
        await self.repository.finish(
            claim, "done", "confirmed", message_id=message_id, not_before=self.clock()
        )
