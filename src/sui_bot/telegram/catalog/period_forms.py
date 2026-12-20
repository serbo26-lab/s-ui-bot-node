"""Period buttons stage independent terms through the shared form/input lifecycle."""

from collections.abc import Callable
from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.catalog.models import (
    CatalogConflict,
    CatalogUnavailable,
    LastAvailablePeriod,
    PriceBelowMinimum,
)
from sui_bot.catalog.periods.interaction import PeriodEdits
from sui_bot.catalog.periods.models import PeriodEditUnavailable, PeriodForm
from sui_bot.catalog.periods.values import PeriodField, PeriodValues
from sui_bot.content.models import RichText
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.catalog.params import (
    PERIOD,
    PERIODS,
    InputFormParams,
    NewPeriodParams,
    PeriodListParams,
    PeriodParams,
)
from sui_bot.telegram.catalog.period_controller import PeriodController
from sui_bot.telegram.catalog.period_form_views import PeriodFormViews
from sui_bot.telegram.form_input import Captured, InputCopy, TextFormInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.locks import ActorLocks

FIELDS = frozenset(selected.value for selected in PeriodField)
TRANSFORMS: dict[str, Callable[[PeriodValues], PeriodValues]] = {
    "review": lambda values: values,
    "unlimited": PeriodValues.unlimited,
    "reset_on": lambda values: values.reset(True),
    "reset_off": lambda values: values.reset(False),
    "enable": lambda values: values.changed(enabled=True),
    "disable": lambda values: values.changed(enabled=False),
}


class PeriodForms:
    def __init__(
        self,
        edits: PeriodEdits,
        views: PeriodFormViews,
        browser: PeriodController,
        locks: ActorLocks,
    ) -> None:
        self.edits, self.views, self.browser = edits, views, browser
        self.publisher, self.copy = browser.publisher, views.copy

        async def accept(
            context: InputContext, value: RichText | None, update: int, now: datetime
        ) -> Captured[PeriodForm]:
            return await edits.capture(
                context, value.text if value is not None else None, update, now=now
            )

        self.input = TextFormInput[PeriodForm](
            TextFormRuntime(self.publisher, self.copy, edits.inputs, locks, browser.administrator),
            accept,
            self.show,
            InputCopy("catalog.period.invalid", "catalog.period.use_review", "catalog.unavailable"),
            (CatalogUnavailable, PeriodEditUnavailable),
        )

    async def begin(self, action: ResolvedAction) -> None:
        self.browser.catalog.require(action.view)
        if action.view.state.route == PERIODS and action.name == "new":
            key = PeriodListParams.model_validate(action.view.state.params).key
            revision = NewPeriodParams.model_validate(action.params).revision
            selected = None
        elif action.view.state.route == PERIOD and action.name == "edit":
            params = PeriodParams.model_validate(action.view.state.params)
            key, revision, selected = params.key, params.revision, params.period_key
        else:
            raise NavigationUnavailable()
        form = await self.edits.begin(
            action.view,
            key,
            revision,
            update_id(action),
            period_key=selected,
            now=datetime.now(UTC),
        )
        await self.show(form)

    async def show(self, form: PeriodForm) -> None:
        origin, message_id = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.browser.administrator
        )
        frame = await self.views.build(
            form, InputFormParams(form_id=form.id, revision=form.revision)
        )
        await self.browser.catalog.show(
            form.actor_id, frame, parent=origin.token, message_id=message_id
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.browser.catalog.require(action.view)
        params = InputFormParams.model_validate(action.view.state.params)
        try:
            if action.name in {"back", "close"}:
                await self._cancel(action, data, message_id, params)
            else:
                await self._change(action, message_id, params)
        except CatalogConflict:
            return await self.copy.text("catalog.period.conflict")
        except PriceBelowMinimum:
            return await self.copy.text("catalog.period.minimum")
        except LastAvailablePeriod:
            return await self.copy.text("catalog.period.last_available")
        except CatalogUnavailable, PeriodEditUnavailable, InputUnavailable:
            return await self.copy.text("catalog.unavailable")
        return None

    async def _cancel(
        self, action: ResolvedAction, data: str, message_id: int, params: InputFormParams
    ) -> None:
        async def cancel() -> None:
            await self.edits.cancel(
                params.form_id,
                action.view.actor_id,
                params.revision,
                update_id(action),
                now=datetime.now(UTC),
            )

        await leave_form(
            self.publisher,
            action,
            data,
            message_id,
            cancel,
            self.browser.restore,
            (PeriodEditUnavailable, InputUnavailable),
        )

    async def _change(
        self, action: ResolvedAction, message_id: int, params: InputFormParams
    ) -> None:
        actor, now = action.view.actor_id, datetime.now(UTC)
        form = await self.edits.get(params.form_id, actor, now=now)
        if action.name == "save" or form.phase == "saved":
            key = await self.edits.save(form.id, actor, params.revision, update_id(action), now=now)
            await self.browser.saved(form, key, message_id)
            return
        if action.name in FIELDS:
            form = await self.edits.select(
                form.id,
                actor,
                params.revision,
                update_id(action),
                PeriodField(action.name),
                now=now,
            )
        else:
            transform = TRANSFORMS.get(action.name)
            if transform is None:
                raise NavigationUnavailable()
            form = await self.edits.stage(
                form.id, actor, params.revision, update_id(action), transform, now=now
            )
        await self.show(form)

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        await self.input.capture(message, input_context, event_update)
