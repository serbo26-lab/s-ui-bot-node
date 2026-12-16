"""Declared template variables validate edits without inventing runtime values."""

from dataclasses import dataclass
from types import MappingProxyType

from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.rendering import VARIABLE, render
from sui_bot.reminders.templates import TEMPLATES as REMINDER_TEMPLATES
from sui_bot.reminders.templates import VARIABLES as REMINDER_VARIABLES


@dataclass(frozen=True)
class TextTemplate:
    key: str
    variables: frozenset[str]
    copy_namespace: str = ""
    directory_visible: bool = True
    prompt_copy: str | None = None
    allow_empty: bool = True

    @property
    def input_prompt(self) -> str:
        return self.prompt_copy or "texts.prompt." + self.key

    def copy_key(self, key: str) -> str:
        return key + "." + self.copy_namespace if self.copy_namespace else key

    def validate(self, value: RichText) -> RichText:
        if not self.allow_empty and not value.text.strip():
            raise ValueError("A reminder notice requires nonempty text")
        if utf16_length(value.text) > 32768:
            raise ValueError("An editable template exceeds its supported size")
        used = {match[1] for match in VARIABLE.finditer(value.text)}
        if not used.issubset(self.variables):
            raise ValueError("The template contains an unsupported variable")
        # A nonempty validation value checks entity boundaries, not runtime facts.
        render(value, dict.fromkeys(self.variables, "value"))
        return value


TEMPLATES = MappingProxyType(
    {
        item.key: item
        for item in (
            TextTemplate("welcome", frozenset({"bot_name"})),
            TextTemplate("information.body", frozenset({"bot_name"}), "information"),
            TextTemplate("information.feedback.body", frozenset({"bot_name"}), "information"),
            TextTemplate("trial.description", frozenset(), "trial"),
            *(
                TextTemplate(
                    key,
                    REMINDER_VARIABLES,
                    "reminders",
                    directory_visible=False,
                    prompt_copy="texts.prompt.reminders",
                    allow_empty=False,
                )
                for key in REMINDER_TEMPLATES
            ),
            TextTemplate("proxy.body", frozenset({"bot_name"})),
        )
    }
)
