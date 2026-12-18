"""One-shot support forms delegate all saved-message rules to SupportInputs."""

from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.content.models import RichText
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.support.forms.interaction import SupportInputs
from sui_bot.support.forms.models import Form, FormKind, FormPhase, FormUnavailable
from sui_bot.support.models import Actor, TicketRule, TicketUnavailable
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.content import send_text
from sui_bot.telegram.incoming import support_message
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.support.forms.binding import confirmed_mode
from sui_bot.telegram.support.forms.presenter import SenderPresenter
from sui_bot.telegram.support.forms.prompts import Prompts
from sui_bot.telegram.support.forms.retirement import clear_before_replacement, retire_notes
from sui_bot.telegram.support.forms.views import ADMIN_FORM, FormParams, FormViews, prompt_key
from sui_bot.telegram.support.params import HistoryParams


class FormController:
    def __init__(
        self,
        inputs: SupportInputs,
        views: FormViews,
        screens: ScreenPublisher,
        sender: SenderPresenter,
        locks: ActorLocks,
        allowed: Callable[[int], bool],
        administrator: Callable[[int], bool],
    ) -> None:
        self.inputs, self.views, self.screens, self.sender = inputs, views, screens, sender
        self.locks, self.allowed, self.administrator = locks, allowed, administrator
        self.prompts = Prompts(screens.navigation)

    async def begin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        if action.source_update_id is None or not self.allowed(action.view.actor_id):
            raise NavigationUnavailable()
        kinds = {"create": FormKind.CREATE, "reply": FormKind.REPLY, "note": FormKind.NOTE}
        kind = kinds.get(action.name)
        if kind is None:
            raise NavigationUnavailable()
        administrative = action.view.requires_admin and self.administrator(action.view.actor_id)
        if kind == FormKind.NOTE and not administrative:
            raise NavigationUnavailable()
        try:
            form = await self.inputs.begin(
                Actor(action.view.actor_id, administrative),
                kind,
                ticket_id=None
                if kind == FormKind.CREATE
                else HistoryParams.model_validate(action.view.state.params).ticket_id,
                origin_token=action.view.token,
                after_message_id=message_id,
                update_id=action.source_update_id,
                now=datetime.now(UTC),
            )
            if form.requires_admin and kind == FormKind.REPLY:
                await retire_notes(self.screens, form, datetime.now(UTC))
            await self.prompt(form)
        except TicketRule as error:
            return await self.rule(error.code, error.retry_at)
        return None

    async def rule(self, code: str, retry_at: datetime | None) -> str:
        key = {
            "mode_unconfirmed": "mode_unconfirmed",
            "private_controls": "private_controls",
            "active_ticket": "active",
            "creation_cooldown": "cooldown",
            "ticket_closed": "closed",
            "note_not_allowed": "unavailable",
        }.get(code, "unavailable")
        return (
            await self.views.copy.fill(
                "support.input.rule." + key,
                retry=await self.views.copy.stamp(retry_at) if retry_at is not None else "",
            )
        ).text

    async def prompt(self, form: Form, *, invalid: bool = False) -> None:
        if form.kind != FormKind.CREATE:
            await self.sender.controls.show(
                form, await self.views.build(form, invalid=invalid, inline=True)
            )
            return
        known = await self.prompts.current(
            form, now=datetime.now(UTC), administrator=self.administrator(form.actor_id)
        )
        view = await self.screens.show(
            form.actor_id,
            await self.views.build(form, invalid=invalid),
            now=datetime.now(UTC),
            parent_token=form.origin_token,
            requires_admin=form.requires_admin,
            administrator=self.administrator(form.actor_id),
            message_id=known.message_id if known is not None else None,
        )
        await self.prompts.remember(form, view)

    async def cancel(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        if not self.allowed(action.view.actor_id) or action.source_update_id is None:
            raise NavigationUnavailable()
        params = FormParams.model_validate(action.view.state.params)
        actor = Actor(
            action.view.actor_id,
            action.view.state.route == ADMIN_FORM and self.administrator(action.view.actor_id),
        )
        if action.name == "help":
            form = await self.inputs.get(params.form_id, actor, now=datetime.now(UTC))
            return await self.views.copy.text("support.input." + prompt_key(form))
        if action.name != "close":
            raise NavigationUnavailable()
        with suppress(FormUnavailable, InputUnavailable):
            await self.inputs.cancel(
                params.form_id, actor, action.source_update_id, now=datetime.now(UTC)
            )
        if params.inline:
            if actor.administrator:
                await clear_before_replacement(
                    self.screens, actor.user_id, params.form_id, message_id
                )
            await self._restore(action, message_id)
            return None
        await self.screens.close(
            data,
            actor.user_id,
            message_id,
            now=datetime.now(UTC),
            administrator=self.administrator(actor.user_id),
        )
        return None

    async def _restore(self, action: ResolvedAction, message_id: int) -> None:
        if action.view.parent_token is None:
            raise NavigationUnavailable()
        origin = await self.screens.navigation.origin(
            action.view.parent_token,
            action.view.actor_id,
            action.view.actor_id,
            now=datetime.now(UTC),
            administrator=self.administrator(action.view.actor_id),
        )
        await self.sender.histories.show(
            Actor(origin.actor_id, origin.requires_admin),
            HistoryParams.model_validate(origin.state.params),
            message_id,
            parent_token=origin.parent_token,
            replaces_token=origin.token,
        )

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        user = private_actor(message)
        if user is None or user.id != input_context.actor_id or not self.allowed(user.id):
            return
        async with self.locks.hold(user.id):
            try:
                result = await self.inputs.capture(
                    input_context,
                    Actor(user.id, self.administrator(user.id)),
                    event_update.update_id,
                    message.message_id,
                    lambda: support_message(message).payload,
                    group_id=message.media_group_id,
                    confirmed=confirmed_mode(message),
                    now=datetime.now(UTC),
                )
                if result.rejection is not None:
                    await self._tell(user.id, await self.rule(result.rejection, result.retry_at))
                elif result.invalid or result.form.phase == FormPhase.MESSAGE:
                    await self.prompt(result.form, invalid=result.invalid)
                elif result.form.phase == FormPhase.SAVED:
                    intent = await self.sender.intents.get(result.form.id, user.id)
                    row = await self.sender.show(intent)
                    if row is None or row.phase in {"failed", "ambiguous", "abandoned"}:
                        await send_text(
                            self.screens.bot,
                            user.id,
                            await self.views.copy.content.get("support.input.saved_pending"),
                        )
            except InputUnavailable:
                return
            except FormUnavailable, NavigationUnavailable, TicketUnavailable:
                await self._tell(user.id, await self.rule("unavailable", None))

    async def _tell(self, actor_id: int, text: str) -> None:
        await send_text(self.screens.bot, actor_id, RichText(text))
