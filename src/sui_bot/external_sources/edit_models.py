"""Owner-bound source drafts contain exact reviewed values, never callback payload keys."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import model_validator

from sui_bot.external_sources.models import Definition, Delivery, SourceInput, Value
from sui_bot.identifiers import Positive

Action = Literal["add", "name", "input", "enabled", "assignment", "remove"]
INPUT_PHASES = frozenset({"name", "payload"})
EDITABLE_PHASES = INPUT_PHASES | {"delivery", "assignment", "preview"}


class EditUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("External source input or confirmation is unavailable")


class Request(Value):
    action: Action
    revision: Positive
    target: Positive | None = None

    @model_validator(mode="after")
    def applicable_fields(self) -> Request:
        if (self.action != "add") != (self.target is not None):
            raise ValueError("The source command target must match its action")
        return self


class Draft(Value):
    delivery: Delivery | None = None
    name: str | None = None
    value: Definition | None = None
    checked_at: datetime | None = None

    def definition(self) -> Definition:
        if self.value is None:
            raise EditUnavailable()
        return Definition.model_validate(self.value)

    def input_value(self) -> SourceInput:
        return SourceInput.model_validate(
            self.definition().model_dump(exclude={"enabled", "assignment"})
        )


@dataclass(frozen=True)
class Form:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    request: Request
    revision: int
    phase: str
    draft: Draft = field(repr=False)
    expires_at: datetime
    saved_from_revision: int | None
    result_key: str | None


@dataclass(frozen=True)
class Capture:
    form: Form | None
    invalid: bool = False


def input_phase(request: Request) -> str:
    return {"add": "delivery", "name": "name", "input": "delivery", "assignment": "assignment"}.get(
        request.action, "preview"
    )
