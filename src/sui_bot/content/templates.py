"""Declared template variables validate edits without inventing runtime values."""

from dataclasses import dataclass
from types import MappingProxyType

from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.rendering import VARIABLE, render
from sui_bot.content.urls import validate_displayed_url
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
    group: str | None = None
    limit: int = 32768

    @property
    def input_prompt(self) -> str:
        return self.prompt_copy or "texts.prompt." + self.key

    def copy_key(self, key: str) -> str:
        return key + "." + self.copy_namespace if self.copy_namespace else key

    def validate(self, value: RichText) -> RichText:
        if self.copy_namespace == "document" and value.text:
            if not value.text.lower().startswith(("https://", "http://")) or any(
                e.type != "url" for e in value.entities
            ):
                raise ValueError("Provide the original plain web address")
            validate_displayed_url(value.text)
        if not self.allow_empty and not value.text.strip():
            raise ValueError("An enabled slot requires nonempty text")
        if utf16_length(value.text) > self.limit:
            raise ValueError("An editable template exceeds its supported size")
        used = {match[1] for match in VARIABLE.finditer(value.text)}
        if self.group and (
            used != self.variables or len(VARIABLE.findall(value.text)) != len(used)
        ):
            raise ValueError("Section text must preserve every fact exactly once")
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
            TextTemplate("proxy.body", frozenset({"bot_name"}), "proxy"),
            *(
                TextTemplate(
                    "information." + name + ".url",
                    frozenset(),
                    "document",
                    directory_visible=False,
                    prompt_copy="texts.prompt.document",
                    limit=2048,
                )
                for name in ("privacy", "agreement")
            ),
            TextTemplate(
                "catalog.public.choose",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="purchase",
                limit=450,
            ),
            TextTemplate(
                "catalog.public.empty",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="purchase",
                limit=450,
            ),
            TextTemplate(
                "access.choose",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="purchase",
                limit=450,
            ),
            TextTemplate(
                "access.body",
                frozenset(
                    [
                        "name",
                        "offer",
                        "status",
                        "expiry",
                        "remaining",
                        "traffic",
                        "lifetime",
                        "ip_limit",
                        "active_ips",
                        "pending",
                    ]
                ),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="subscriptions",
                limit=900,
            ),
            TextTemplate(
                "access.none",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="subscriptions",
                limit=450,
            ),
            TextTemplate(
                "account.body",
                frozenset(["actor", "name", "date", "discount"]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="account",
                limit=900,
            ),
            TextTemplate(
                "refs.detail",
                frozenset(
                    [
                        "mode",
                        "invited",
                        "qualified",
                        "discount",
                        "first",
                        "step",
                        "cap",
                        "link",
                        "people",
                    ]
                ),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="account",
                limit=900,
            ),
            TextTemplate(
                "support.input.topic",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="support",
                limit=450,
            ),
            TextTemplate(
                "support.input.create",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="support",
                limit=450,
            ),
            TextTemplate(
                "checkout.status.applied",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="results",
                limit=450,
            ),
            TextTemplate(
                "checkout.status.paid",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="results",
                limit=450,
            ),
            TextTemplate(
                "checkout.status.closed",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="results",
                limit=450,
            ),
            TextTemplate(
                "checkout.status.free",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="results",
                limit=450,
            ),
            TextTemplate(
                "checkout.status.refunded_before_service",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="results",
                limit=450,
            ),
            TextTemplate(
                "checkout.status.refunded",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="results",
                limit=450,
            ),
            TextTemplate(
                "checkout.status.manual",
                frozenset([]),
                "section",
                directory_visible=False,
                allow_empty=False,
                group="results",
                limit=450,
            ),
            *(
                TextTemplate(
                    "checkout.status." + suffix,
                    frozenset(),
                    "section",
                    directory_visible=False,
                    allow_empty=False,
                    group="results",
                    limit=450,
                )
                for suffix in ("change_expired", "free_expired", "dismissed", "renewed", "changed")
            ),
        )
    }
)
