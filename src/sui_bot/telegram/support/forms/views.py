"""SQL-backed one-message prompts keep the existing ticket card visible."""

from pydantic import BaseModel, ConfigDict, Field

from sui_bot.navigation.models import ViewState
from sui_bot.support.forms.models import Form, FormPhase
from sui_bot.telegram.content import document_text
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.support.copy import SupportCopy

FORM = "support.input"
ADMIN_FORM = "admin.support.input"


class FormParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    form_id: str = Field(pattern=r"^[0-9a-f]{32}$", repr=False)
    inline: bool = Field(default=False, strict=True)


def prompt_key(form: Form) -> str:
    if form.phase == FormPhase.TOPIC:
        return "topic"
    if form.requires_admin and form.kind.value == "reply":
        return "staff"
    return form.kind.value


class FormViews:
    def __init__(self, copy: SupportCopy) -> None:
        self.copy = copy

    async def build(self, form: Form, *, invalid: bool = False, inline: bool = False) -> Screen:
        key = "support.input." + prompt_key(form)
        body = await self.copy.content.get(key)
        if invalid:
            body = document_text(await self.copy.content.get("support.input.invalid"), body)
        buttons = [(ScreenButton(await self.copy.text("support.input.cancel"), "close"),)]
        if inline:
            label = prompt_key(form)
            if invalid:
                label = "invalid" if label == "reply" else "invalid_" + label
            buttons.insert(
                0, (ScreenButton(await self.copy.text("support.input.inline." + label), "help"),)
            )
        return Screen(
            await self.copy.content.get("support.input.title"),
            body,
            ViewState(
                route=ADMIN_FORM if form.requires_admin else FORM,
                params=FormParams(form_id=form.id, inline=inline).model_dump(mode="json"),
                actions={"help": {}} if inline else {},
            ),
            tuple(buttons),
        )
