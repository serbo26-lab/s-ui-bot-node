"""Text and TXT input share private-admin guards and the same confirmed source draft."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, Update

from sui_bot.external_sources.edit_models import EditUnavailable, Form
from sui_bot.external_sources.editing import SourceEdits
from sui_bot.external_sources.models import Delivery, SourceConflict, SourceUnavailable
from sui_bot.external_sources.urls import is_feed_input
from sui_bot.interaction.models import InputContext
from sui_bot.telegram.external_sources.documents import incoming
from sui_bot.telegram.form_input import InputCopy, ReviewInput, TextFormRuntime


class SourceInput(ReviewInput):
    def __init__(
        self,
        runtime: TextFormRuntime,
        edits: SourceEdits,
        show: Callable[[Form], Awaitable[None]],
        checking: Callable[[Form], Awaitable[None]],
    ) -> None:
        super().__init__(
            runtime,
            InputCopy("source.invalid", "source.use_preview", "source.unavailable"),
            (EditUnavailable, SourceUnavailable, SourceConflict),
        )
        self.edits, self.show, self.checking = edits, show, checking

    async def _capture(self, message: Message, context: InputContext, update: Update) -> None:
        if not context.awaiting:
            await super()._capture(message, context, update)
            return
        form = await self.edits.get(context.reference, context.actor_id, now=datetime.now(UTC))
        try:
            value = await incoming(message, document_allowed=form.phase == "payload")
        except TelegramAPIError, TimeoutError, OSError, ValueError:
            await self.edits.capture(context, None, update.update_id, now=datetime.now(UTC))
            await self._notice(
                context.actor_id,
                "source.invalid_document" if message.document else "source.invalid",
            )
            return
        if form.phase == "payload" and self._remote(form, value):
            await self.checking(form)
        result = await self.edits.capture(context, value, update.update_id, now=datetime.now(UTC))
        if result.invalid:
            await self._notice(context.actor_id, "source.invalid")
        elif result.form is not None:
            await self.show(result.form)

    @staticmethod
    def _remote(form: Form, value: str | bytes) -> bool:
        try:
            text = value.decode("utf-8-sig") if isinstance(value, bytes) else value
        except UnicodeDecodeError:
            return False
        return form.draft.delivery == Delivery.SUB or is_feed_input(text.strip())
