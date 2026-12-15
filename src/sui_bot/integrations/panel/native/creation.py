"""A normal native new-client request; protocol credentials remain panel-owned."""

from pydantic import ConfigDict, Field, model_validator

from sui_bot.integrations.panel.native.models import Counter, Int64, NativeValue


class NewClient(NativeValue):
    model_config = ConfigDict(extra="forbid")
    # This request creates a client; it must never be used for a partial edit.
    name: str = Field(pattern=r"^sub_[0-9a-f]{32}$", repr=False)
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

    def wire(self) -> dict[str, object]:
        return {
            **self.model_dump(by_alias=True),
            "enable": True,
            "delayStart": False,
            "inbounds": [],
            "config": {},
            "links": [],
            "up": 0,
            "down": 0,
            "totalUp": 0,
            "totalDown": 0,
        }
