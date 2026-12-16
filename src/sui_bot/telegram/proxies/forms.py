"""URL input and confirmed actions share the existing durable form controllers."""

from datetime import UTC, datetime

from sui_bot.content.models import RichText
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.confirmed_forms import ConfirmedFormActions
from sui_bot.telegram.form_input import Captured, InputCopy, TextFormInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, update_id
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.proxies.admin import ProxyAdmin
from sui_bot.telegram.proxies.params import DETAIL, DIRECTORY, DetailParams
from sui_bot.telegram_proxies.edit_models import EditUnavailable, Form, Request
from sui_bot.telegram_proxies.editing import ProxyEdits
from sui_bot.telegram_proxies.models import ProxyConflict, ProxyUnavailable


class ProxyForms:
    def __init__(self, edits: ProxyEdits, browser: ProxyAdmin, locks: ActorLocks) -> None:
        self.edits, self.browser, self.copy = edits, browser, browser.views.copy

        async def accept(
            context: InputContext, value: RichText | None, update: int, now: datetime
        ) -> Captured[Form]:
            return await edits.capture(context, value, update, now=now)

        self.input = TextFormInput[Form](
            TextFormRuntime(
                browser.publisher, self.copy, edits.inputs, locks, browser.administrator
            ),
            accept,
            self.show,
            InputCopy("proxy.invalid", "proxy.use_preview", "proxy.unavailable"),
            (EditUnavailable,),
        )
        self.actions = ConfirmedFormActions[Form](
            browser.publisher,
            edits,
            browser.administrator,
            browser.restore,
            self.show,
            (EditUnavailable, InputUnavailable),
            saved=browser.saved,
        )

    async def begin(self, action: ResolvedAction) -> None:
        self.browser.require(action.view)
        value = dict(action.params)
        if action.view.state.route == DETAIL:
            detail = DetailParams.model_validate(action.view.state.params)
            value.update(target=detail.identifier, revision=detail.revision)
        elif action.view.state.route != DIRECTORY:
            raise NavigationUnavailable()
        name = action.name
        if name.startswith("mode_"):
            name = "mode"
        elif name.startswith("audience_"):
            name = "global_audience"
        value["action"] = name
        form = await self.edits.begin(
            action.view, Request.model_validate(value), update_id(action), now=datetime.now(UTC)
        )
        await self.show(form)

    async def show(self, form: Form) -> None:
        origin, message_id = await administrative_origin(
            self.browser.publisher, form.actor_id, form.origin_token, self.browser.administrator
        )
        await self.browser.show(
            form.actor_id,
            await self.browser.views.form(form),
            parent=origin.token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.browser.require(action.view)
        try:
            await self.actions.act(action, data, message_id)
        except ProxyConflict:
            return await self.copy.text("proxy.conflict")
        except EditUnavailable, ProxyUnavailable, InputUnavailable:
            return await self.copy.text("proxy.unavailable")
        return None
