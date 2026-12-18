"""Restriction confirmations use SQL copy and retain the original profile context."""

from pydantic import Field, JsonValue

from sui_bot.navigation.models import ViewState
from sui_bot.restrictions.form_store import Form
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import InputFormParams, Params
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.screens import Screen, ScreenButton

FORM = "admin.customer.restriction"


class TargetParams(Params):
    blocked: bool = Field(strict=True)
    revision: int = Field(strict=True, ge=0)


async def form_screen(copy: SqlCopy, form: Form) -> Screen:
    actions: dict[str, dict[str, JsonValue]] = {}
    rows: list[tuple[ScreenButton, ...]] = []
    if form.phase == "input":
        body = await copy.fill("restriction.prompt", tgid=user_reference(form.telegram_id))
    else:
        body = await copy.fill(
            "restriction.confirm",
            tgid=user_reference(form.telegram_id),
            state=await copy.text("restriction.blocked" if form.blocked else "restriction.open"),
            reason=form.reason or await copy.text("restriction.no_reason"),
        )
        actions["save"] = {}
        rows.append((await controls.button(copy, "restriction.save", "save"),))
        if form.blocked:
            actions["edit"] = {}
            rows.append((await controls.button(copy, "restriction.edit", "edit"),))
    await controls.tail(copy, rows, back=True, back_key="restriction.cancel")
    return Screen(
        await copy.content.get("restriction.title"),
        body,
        ViewState(
            route=FORM,
            params=InputFormParams(form_id=form.id, revision=form.revision).model_dump(),
            actions=actions,
        ),
        tuple(rows),
    )
