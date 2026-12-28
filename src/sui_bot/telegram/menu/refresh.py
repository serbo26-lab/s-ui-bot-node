"""Current keyboard delivery reuses actor locks, input context and shared transport."""

import logging
from collections.abc import Callable
from datetime import datetime

from aiogram import Bot
from aiogram.types import ReplyKeyboardRemove

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.content import send_text, text_methods
from sui_bot.telegram.delivery.models import DeliveryUnavailable, Job
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner, utc_now
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.menu.keyboard import MenuKeyboard, MenuPage
from sui_bot.telegram.menu.receipts.models import Keyboard, Reason, fingerprint
from sui_bot.telegram.menu.receipts.repository import MenuReceipts

LOGGER = logging.getLogger(__name__)


class MenuRefresh:
    def __init__(
        self,
        bot: Bot,
        content: ContentRepository,
        keyboard: MenuKeyboard,
        locks: ActorLocks,
        inputs: InputCoordinator,
        allowed: Callable[[int], bool],
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.bot, self.content, self.keyboard, self.locks = bot, content, keyboard, locks
        self.inputs, self.allowed, self.clock = inputs, allowed, clock
        self.receipts = MenuReceipts(content.database)
        self.delivery = DeliveryRepository(content.database)
        self.runner = DeliveryRunner(bot, self.delivery, self.eligible, clock=clock)

    async def eligible(self, job: Job) -> bool:
        if not self.allowed(job.recipient_id):
            return False
        rendered = await self.keyboard.build(job.recipient_id)
        return await self.receipts.current(job, fingerprint(rendered))

    async def show(
        self,
        actor_id: int,
        value: RichText,
        markup: Keyboard,
        *,
        reason: Reason,
        update_id: int | None = None,
    ) -> Job | None:
        if not self.allowed(actor_id):
            return None
        async with self.locks.hold(actor_id):
            methods = text_methods(actor_id, value, reply_markup=markup)
            if reason != Reason.EXPLICIT:
                for method in methods:
                    method.disable_notification = True
            try:
                job = await self.receipts.prepare(
                    actor_id,
                    markup,
                    methods,
                    reason=reason,
                    now=self.clock(),
                    update_id=update_id,
                )
            except DeliveryUnavailable:
                if reason != Reason.EXPLICIT:
                    raise
                await send_text(self.bot, actor_id, await self.content.get("menu.delivery.busy"))
                return None
            if job is not None:
                for _ in range(job.total_steps):
                    before = job.completed_steps
                    job = await self.runner.next(job.id)
                    if job.phase != "ready" or job.completed_steps == before:
                        break
            return job

    async def refresh(
        self,
        actor_id: int,
        *,
        reason: Reason,
        update_id: int | None = None,
        page: MenuPage | None = None,
    ) -> Job | None:
        if reason == Reason.EXPLICIT:
            raise ValueError("An explicit menu command must provide its own content")
        if not self.allowed(actor_id):
            return None
        async with self.locks.hold(actor_id):
            if await self.inputs.current(actor_id, now=self.clock()) is not None:
                return None
            if reason == Reason.EVENT and await self.receipts.pending(actor_id) is None:
                return None
            markup = (
                await self.keyboard.for_actor(actor_id, page.layout, page.trials)
                if page is not None
                else await self.keyboard.build(actor_id)
            )
            key = "menu.empty" if isinstance(markup, ReplyKeyboardRemove) else "menu.updated"
            return await self.show(
                actor_id,
                await self.content.get(key),
                markup,
                reason=reason,
                update_id=update_id,
            )

    async def automatic(
        self,
        actor_id: int,
        *,
        reason: Reason,
        update_id: int | None = None,
        page: MenuPage | None = None,
    ) -> bool:
        try:
            await self.refresh(actor_id, reason=reason, update_id=update_id, page=page)
        except Exception as error:
            LOGGER.warning("Menu refresh retained pending work (%s)", type(error).__name__)
            return False
        return True

    async def retry(self, job_id: str) -> None:
        job = await self.delivery.get(job_id)
        if not self.allowed(job.recipient_id):
            return
        async with self.locks.hold(job.recipient_id):
            if await self.inputs.current(job.recipient_id, now=self.clock()) is None:
                await self.runner.next(job.id)
