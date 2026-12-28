"""Existing-client writes use native editbulk, keeping configuration and links in S-UI."""

import hashlib

from pydantic import Field

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.models import (
    ClientID,
    Counter,
    Int64,
    NativeClient,
    NativeValue,
)
from sui_bot.integrations.panel.native.trial_conversion import EditableTrial
from sui_bot.integrations.panel.native.warp import Assignment


def fingerprint(card: NativeClient) -> str:
    stable = NativeClient.model_validate(card).model_dump_json(
        exclude={"inbounds", "up", "down", "total_up", "total_down", "online_at"}
    )
    return hashlib.sha256(stable.encode()).hexdigest()


def can_preserve(card: NativeClient) -> bool:
    return bool(card.up or card.down or card.guarded_write)


class ResumeDecision(NativeValue):
    # Local audit of an administrator's new decision, never sent to the panel.
    administrator: ClientID
    revision: str = Field(pattern=r"^[a-f0-9]{64}$", repr=False)


class ExistingEdit(NativeValue):
    warp: Assignment | None = Field(default=None, exclude_if=lambda v: v is None)
    client_id: ClientID
    name: str = Field(repr=False, min_length=1)
    created_at: Counter
    previous_ids: list[ClientID] | None = Field(default=None, exclude_if=lambda v: v is None)
    local_ids: list[ClientID] | None = Field(default=None, exclude_if=lambda v: v is None)
    remark: str | None = Field(default=None, repr=False, exclude_if=lambda v: v is None)
    previous_remark: str | None = Field(default=None, repr=False, exclude_if=lambda v: v is None)
    before: str = Field(pattern=r"^[a-f0-9]{64}$")
    group: str = Field(min_length=1)
    desc: str = Field(repr=False)
    enable: bool
    delay_start: bool
    expiry: Int64
    volume: Counter
    auto_reset: bool
    reset_days: Counter
    next_reset: Int64
    reset: bool
    up: Counter
    down: Counter
    total_up: Counter
    total_down: Counter
    require_quota: bool = False
    scheduled_reset: Counter | None = None

    pause_version: str | None = None
    resume: ResumeDecision | None = None

    def fields(self) -> dict[str, object]:
        return {
            "name": self.name,
            "group": self.group,
            "desc": self.desc,
            "enable": self.enable,
            "delayStart": self.delay_start,
            "expiry": self.expiry,
            "volume": self.volume,
            "autoReset": self.auto_reset,
            "resetDays": self.reset_days,
            "nextReset": self.next_reset,
        }

    def validate_source(self, card: EditableTrial) -> None:
        if (
            card.id != self.client_id
            or (self.pause_version is not None and card.pause_version != self.pause_version)
            or (self.resume is not None and card.save_revision != self.resume.revision)
            or (self.remark is not None and self.previous_remark != card.remark)
            or fingerprint(card) != self.before
            or card.up < self.up
            or card.down < self.down
            or card.total_up != self.total_up
            or card.total_down != self.total_down
        ):
            raise PanelError("client_identity_conflict")

    def validate_traffic_and_listeners(self, card: EditableTrial) -> None:
        if self.local_ids is not None and card.inbounds != self.previous_ids:
            raise PanelError("client_identity_conflict")
        # A zero pair means reset. Never invent a positive counter to select preserve.
        if not self.reset and not can_preserve(card):
            raise PanelError("native_preservation_unavailable")
        if (
            self.require_quota
            and not self.reset
            and self.volume
            and card.up + card.down >= self.volume
        ):
            raise PanelError("client_identity_conflict")

    def wire(self, card: EditableTrial) -> dict[str, object]:
        self.validate_source(card)
        if self.warp is not None:
            self.warp.check_source(card.warp_profiles)
        self.validate_traffic_and_listeners(card)
        fields = self.fields()
        if self.scheduled_reset is not None:
            if card.next_reset != self.scheduled_reset or card.usage_cycle_open:
                raise PanelError("client_identity_conflict")
            fields["scheduledReset"] = self.scheduled_reset
        if self.enable == card.enable:
            # An echoed flag would override an intervening administrative edit
            # or cancel a quota suspension on the ordinary bulk endpoint.
            del fields["enable"]
        return {
            **fields,
            **(self.warp.fields() if self.warp is not None else {}),
            "preserveTraffic": not self.reset,
            "id": card.id,
            "inbounds": card.inbounds if self.local_ids is None else self.local_ids,
            **({"ensureLocalCredentials": True} if self.local_ids is not None else {}),
            "remark": card.remark if self.remark is None else self.remark,
            "up": 0 if self.reset else card.up,
            "down": 0 if self.reset else card.down,
        }

    def applied(self, card: NativeClient) -> bool:
        if card.id != self.client_id or card.created_at != self.created_at:
            return False
        if self.local_ids is not None and sorted(card.inbounds) != self.local_ids:
            return False
        if self.warp is not None and not self.warp.matches(card.warp_profiles):
            return False
        observed = card.model_dump(by_alias=True)
        if any(observed[key] != value for key, value in self.fields().items()):
            return False
        if self.reset:
            return (
                card.total_up >= self.total_up + self.up
                and card.total_down >= self.total_down + self.down
            )
        return (
            card.total_up == self.total_up
            and card.total_down == self.total_down
            and card.up >= self.up
            and card.down >= self.down
        )
