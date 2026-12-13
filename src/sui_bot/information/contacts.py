"""Public feedback contacts are explicit configuration, never administrator identities."""

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PublicContacts(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    telegram_username: str | None = Field(default=None, strict=True, repr=False)
    email: str | None = Field(default=None, strict=True, repr=False, max_length=254)

    @field_validator("telegram_username")
    @classmethod
    def username(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z]\w{4,31}", value, flags=re.ASCII):
            raise ValueError("A public Telegram username must omit the @ prefix")
        return value

    @field_validator("email")
    @classmethod
    def email_address(cls, value: str | None) -> str | None:
        if value is not None:
            local, separator, domain = value.partition("@")
            if (
                not separator
                or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}", local)
                or len(domain) > 253
                or "." not in domain
                or any(
                    not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part)
                    for part in domain.split(".")
                )
            ):
                raise ValueError("A public feedback email must be a plain mailbox address")
        return value
