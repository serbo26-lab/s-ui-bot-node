"""A normal native new-client request; protocol credentials remain panel-owned."""

from pydantic import ConfigDict, Field, model_validator

from sui_bot.integrations.panel.native.models import (
    ClientID,
    Counter,
    Int64,
    NativeClient,
    NativeValue,
)
from sui_bot.integrations.panel.native.warp import Assignment


class NewClient(NativeValue):
    warp: Assignment | None = Field(default=None, exclude_if=lambda v: v is None)
    model_config = ConfigDict(extra="forbid")
    # This request creates a client; it must never be used for a partial edit.
    name: str = Field(pattern=r"^sub_[0-9a-f]{32}$", repr=False)
    local_ids: list[ClientID] | None = Field(default=None, exclude_if=lambda v: v is None)
    remark: str | None = Field(default=None, repr=False, exclude_if=lambda v: v is None)
    desc: str = Field(min_length=1, repr=False)
    group: str = Field(min_length=1, repr=False)
    expiry: Int64 = Field(gt=0)
    volume: Counter
    auto_reset: bool = Field(alias="autoReset")
    reset_days: Counter = Field(alias="resetDays")
    next_reset: Int64 = Field(alias="nextReset", ge=0)

    @model_validator(mode="after")
    def reset_policy(self) -> NewClient:
        if self.auto_reset:
            if not self.volume or not self.reset_days or not self.next_reset:
                raise ValueError("Native automatic reset needs finite quota and a schedule")
        elif self.reset_days or self.next_reset:
            raise ValueError("Disabled automatic reset has no schedule")
        return self

    def local_fields(self, previous: list[int]) -> dict[str, object]:
        if self.local_ids is None:
            return {"inbounds": previous}
        return {"inbounds": self.local_ids, "ensureLocalCredentials": True}

    def native_fields(self) -> dict[str, object]:
        fields = self.model_dump(by_alias=True, exclude={"local_ids", "warp"})
        if self.warp is not None:
            fields.update(self.warp.fields())
        return fields

    def wire(self) -> dict[str, object]:
        return {
            **self.native_fields(),
            "enable": True,
            "delayStart": False,
            **self.local_fields([]),
            "config": {},
            "links": [],
            "up": 0,
            "down": 0,
            "totalUp": 0,
            "totalDown": 0,
        }


def matches_created(value: NativeClient, target: NewClient) -> bool:
    # Current counters may legitimately advance before readback. They are not
    # an operation receipt and are never reset by reconciliation.
    return (
        value.name == target.name
        and (target.warp is None or target.warp.matches(value.warp_profiles))
        and (target.local_ids is None or sorted(value.inbounds) == target.local_ids)
        and value.desc == target.desc
        and value.group == target.group
        and value.expiry == target.expiry
        and value.volume == target.volume
        and value.enable
        and not value.delay_start
        and value.auto_reset == target.auto_reset
        and value.reset_days == target.reset_days
        and value.next_reset == target.next_reset
    )
