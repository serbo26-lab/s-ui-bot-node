"""Block/unblock reuse shared input and confirmation receipts, never a second profile."""

from datetime import UTC, datetime

from sui_bot.content.models import RichText
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.restrictions.editing import RestrictionEdits
from sui_bot.restrictions.form_store import Form
from sui_bot.restrictions.models import RestrictionConflict, RestrictionUnavailable
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_input import Captured, InputCopy, TextFormInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.form_params import InputFormParams
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.profiles.controller import ProfileController
from sui_bot.telegram.profiles.views import PROFILE, ProfileParams
from sui_bot.telegram.restrictions.views import TargetParams, form_screen


class RestrictionForms:
    def __init__(
        self, edits: RestrictionEdits, profiles: ProfileController, copy: SqlCopy, locks: ActorLocks
    ) -> None:
        self.edits, self.profiles, self.copy = edits, profiles, copy
        self.publisher = profiles.publisher

        async def capture(
            context: InputContext, value: RichText | None, source_update: int, now: datetime
        ) -> Captured[Form]:
            return await edits.capture(
                context, value.text if value is not None else None, source_update, now=now
            )

        self.input = TextFormInput[Form](
            TextFormRuntime(self.publisher, copy, edits.inputs, locks, profiles.administrator),
            capture,
            self.show,
            InputCopy("restriction.invalid", "restriction.use_review", "restriction.unavailable"),
            (RestrictionUnavailable, RestrictionConflict),
        )

    async def begin(self, action: ResolvedAction) -> None:
        self.profiles.require(action.view.actor_id)
        if action.view.state.route != PROFILE or action.name != "restriction":
            raise NavigationUnavailable()
        subject = ProfileParams.model_validate(action.view.state.params)
        target = TargetParams.model_validate(action.params)
        try:
            form = await self.edits.begin(
                action.view,
                subject.telegram_id,
                target.blocked,
                target.revision,
                update_id(action),
                now=datetime.now(UTC),
            )
            await self.show(form)
        except RestrictionConflict, RestrictionUnavailable:
            await self.input._notice(action.view.actor_id, "restriction.unavailable")

    async def show(self, form: Form) -> None:
        origin, message_id = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.profiles.administrator
        )
        await self.publisher.show(
            form.actor_id,
            await form_screen(self.copy, form),
            now=datetime.now(UTC),
            parent_token=origin.token,
            message_id=message_id,
            requires_admin=True,
            administrator=True,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.profiles.require(action.view.actor_id)
        if not action.view.requires_admin:
            raise NavigationUnavailable()
        params = InputFormParams.model_validate(action.view.state.params)
        actor_id, now = action.view.actor_id, datetime.now(UTC)
        try:
            if action.name in {"back", "close"}:

                async def cancel() -> None:
                    await self.edits.cancel(
                        params.form_id, actor_id, params.revision, update_id(action), now=now
                    )

                await leave_form(
                    self.publisher,
                    action,
                    data,
                    message_id,
                    cancel,
                    self.profiles.restore,
                    (RestrictionUnavailable, InputUnavailable),
                )
            elif action.name == "save":
                form = await self.edits.get(params.form_id, actor_id, now=now)
                await self.edits.save(
                    form.id, actor_id, params.revision, update_id(action), now=now
                )
                origin, _ = await administrative_origin(
                    self.publisher, actor_id, form.origin_token, self.profiles.administrator
                )
                await self.profiles.restore(origin, message_id)
            elif action.name == "edit":
                await self.show(
                    await self.edits.input_again(
                        params.form_id, actor_id, params.revision, update_id(action), now=now
                    )
                )
            else:
                raise NavigationUnavailable()
        except RestrictionConflict:
            return await self.copy.text("restriction.conflict")
        except RestrictionUnavailable, InputUnavailable:
            return await self.copy.text("restriction.unavailable")
        return None
