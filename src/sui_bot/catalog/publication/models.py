"""A publication proposal binds the reviewed offer, local mapping and fresh group facts."""

from typing import Literal

from pydantic import model_validator

from sui_bot.catalog.binding.models import GroupBinding
from sui_bot.catalog.models import CatalogKey, Positive, SaleState, Value
from sui_bot.integrations.panel.native.groups import NativeGroupFacts


class PublicationUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The offer is not eligible for this visibility change")


class VisibilityProposal(Value):
    offer_key: CatalogKey
    base_revision: Positive
    previous: SaleState
    target: Literal[SaleState.HIDDEN, SaleState.PUBLISHED]
    binding: GroupBinding | None
    group: NativeGroupFacts | None

    @model_validator(mode="after")
    def publication_facts(self) -> VisibilityProposal:
        if self.target == SaleState.PUBLISHED:
            if self.binding is None or self.group is None:
                raise ValueError("Publishing requires reviewed panel group facts")
            if self.binding.group_name != self.group.name:
                raise ValueError("The reviewed group must match the current commercial mapping")
        elif self.group is not None:
            raise ValueError("Hiding an offer does not require panel access facts")
        return self
