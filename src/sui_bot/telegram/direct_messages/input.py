"""Use the shared private/admin input guard with phase-specific SQL explanations."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.direct_messages.forms import DirectMessages
from sui_bot.direct_messages.models import DirectMessageUnavailable, Form
from sui_bot.interaction.models import InputContext
from sui_bot.telegram.direct_messages.params import PREFIX
from sui_bot.telegram.form_input import InputCopy, ReviewInput, TextFormRuntime
from sui_bot.telegram.incoming import message_text


class DirectMessageInput(ReviewInput):
    def __init__(
        self,
        runtime: TextFormRuntime,
        forms: DirectMessages,
        show: Callable[[Form], Awaitable[None]],
    ) -> None:
        super().__init__(
            runtime,
            InputCopy(PREFIX + ".query_invalid", PREFIX + ".use_controls", PREFIX + ".unavailable"),
            (DirectMessageUnavailable,),
        )
        self.forms, self.show = forms, show

    async def _capture(self, message: Message, context: InputContext, update: Update) -> None:
        if not context.awaiting:
            await super()._capture(message, context, update)
            return
        try:
            value = message_text(message)
        except ValueError:
            value = None
        result = await self.forms.capture(context, value, update.update_id, now=datetime.now(UTC))
        if result.problem is not None:
            await self._notice(context.actor_id, PREFIX + "." + result.problem)
        elif result.form is not None:
            await self.show(result.form)
