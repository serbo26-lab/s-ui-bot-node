"""Callbacks retain only an owner-scoped target and text-page position."""

from pydantic import Field

from sui_bot.identifiers import Positive
from sui_bot.telegram.form_params import Params

SUBSCRIPTIONS = "customer.subscriptions"


class SubscriptionParams(Params):
    client_id: Positive | None = Field(default=None, repr=False)
    text_page: int = Field(default=0, strict=True, ge=0)
    instructions_page: int = Field(default=0, strict=True, ge=0)
    connection: bool = Field(default=False, strict=True, exclude=True)
    # Accept durable views published before the connection screen was introduced.
    show_happ: bool = Field(default=False, strict=True, exclude=True)
    show_clash: bool = Field(default=False, strict=True, exclude=True)
