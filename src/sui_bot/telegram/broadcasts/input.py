"""Native photo/text input uses the shared private administrator guard and ordering."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.broadcasts.forms import BroadcastForms
from sui_bot.broadcasts.models import BroadcastUnavailable, Form
from sui_bot.interaction.models import InputContext
from sui_bot.telegram.broadcasts.messages import capture
from sui_bot.telegram.form_input import InputCopy, ReviewInput, TextFormRuntime


class BroadcastInput(ReviewInput):
    def __init__(
        self,
        runtime: TextFormRuntime,
        forms: BroadcastForms,
        show: Callable[[Form], Awaitable[None]],
    ) -> None:
        super().__init__(
            runtime,
            InputCopy("broadcast.invalid_body", "broadcast.use_controls", "broadcast.unavailable"),
            (BroadcastUnavailable,),
        )
        self.forms, self.show = forms, show

    async def _capture(self, message: Message, context: InputContext, update: Update) -> None:
        if not context.awaiting:
            await super()._capture(message, context, update)
            return
        form = await self.forms.get(context.reference, context.actor_id, now=datetime.now(UTC))
        try:
            value = capture(message)
        except ValueError:
            value = None
        buttons = message.text if message.media_group_id is None else None
        result = await self.forms.capture(
            context, value, buttons, update.update_id, now=datetime.now(UTC)
        )
        if result.invalid:
            await self._notice(
                context.actor_id,
                "broadcast.invalid_buttons"
                if form.phase == "buttons"
                else "broadcast.invalid_body",
            )
        elif result.form is not None:
            await self.show(result.form)
