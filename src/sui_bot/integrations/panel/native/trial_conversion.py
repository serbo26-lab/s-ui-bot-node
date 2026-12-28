"""Convert a retained trial using the panel's normal bulk edit and traffic reset."""

import hashlib
import json

from pydantic import Field

from sui_bot.integrations.panel.native.creation import NewClient, matches_created
from sui_bot.integrations.panel.native.models import (
    ClientID,
    Counter,
    NativeClient,
    NativeClientSummary,
    NativeValue,
)


class EditableTrial(NativeClient):
    inbounds: list[ClientID] = Field(...)
    remark: str = Field(repr=False)


def trial_fingerprint(client: NativeClientSummary) -> str:
    identity = (client.id, client.created_at, client.name, client.desc)
    return hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()


class TrialConversion(NativeValue):
    client_id: ClientID = Field(repr=False)
    created_at: Counter
    previous_remark: str | None = Field(default=None, repr=False, exclude_if=lambda v: v is None)
    original_description: str = Field(repr=False)
    minimum_total_up: Counter
    minimum_total_down: Counter

    @classmethod
    def observe(cls, card: NativeClient) -> TrialConversion:
        return cls(
            client_id=card.id,
            created_at=card.created_at,
            original_description=card.desc,
            previous_remark=card.remark,
            minimum_total_up=card.total_up + card.up,
            minimum_total_down=card.total_down + card.down,
        )

    def can_convert(self, card: NativeClient, target: NewClient) -> bool:
        return self.is_source(card, target.name) and (
            target.remark is None or self.previous_remark == card.remark
        )

    def is_source(self, card: NativeClient, name: str) -> bool:
        return (
            self.same_identity(card, name)
            and card.desc == self.original_description
            and card.total_up + card.up >= self.minimum_total_up
            and card.total_down + card.down >= self.minimum_total_down
        )

    def same_identity(self, card: NativeClient, name: str) -> bool:
        return (
            card.id == self.client_id and card.created_at == self.created_at and card.name == name
        )

    def applied(self, card: NativeClient, target: NewClient) -> bool:
        return (
            self.same_identity(card, target.name)
            and matches_created(card, target)
            and card.total_up >= self.minimum_total_up
            and card.total_down >= self.minimum_total_down
        )


def edit_wire(card: EditableTrial, target: NewClient) -> dict[str, object]:
    # Native editbulk fills config and links from the stored client and retains
    # manual node assignments and the IP override when their fields are omitted.
    # Zero counters intentionally start a new paid period through the native reset.
    if target.warp is not None:
        target.warp.check_source(card.warp_profiles)
    return {
        **target.native_fields(),
        "id": card.id,
        **target.local_fields(card.inbounds),
        "remark": card.remark if target.remark is None else target.remark,
        "enable": True,
        "delayStart": False,
        "up": 0,
        "down": 0,
    }
