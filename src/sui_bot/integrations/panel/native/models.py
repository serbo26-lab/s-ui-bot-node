"""Native client fields, with unknown/full-only facts kept out of reduced lists."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, OnErrorOmit, field_validator

Int64 = Annotated[int, Field(strict=True, ge=-(2**63), le=2**63 - 1)]
Counter = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
ClientID = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]


class NativeValue(BaseModel):
    # Native Client has credential/config fields and may gain technical fields.
    # Project only named facts. Never retain or expose the unused raw card.
    model_config = ConfigDict(
        extra="ignore",
        frozen=True,
        strict=True,
        hide_input_in_errors=True,
        revalidate_instances="always",
        populate_by_name=True,
    )


class NativeClientSummary(NativeValue):
    id: ClientID
    enable: bool
    name: str = Field(min_length=1, repr=False)
    desc: str = Field(repr=False)
    group: str = Field(repr=False)
    expiry: Int64
    volume: Counter
    up: Counter
    down: Counter
    created_at: Counter = Field(alias="createdAt")
    online_at: Counter = Field(alias="onlineAt")


class NativeClient(NativeClientSummary):
    warp_profiles: list[ClientID] | None = Field(default=None, exclude=True, repr=False)
    inbounds: list[ClientID] = Field(default_factory=list, repr=False)
    remark: str = Field(default="", exclude=True, repr=False)
    delay_start: bool = Field(alias="delayStart")
    auto_reset: bool = Field(alias="autoReset")
    reset_days: Counter = Field(alias="resetDays")
    next_reset: Int64 = Field(alias="nextReset")
    total_up: Counter = Field(alias="totalUp")
    total_down: Counter = Field(alias="totalDown")
    # Observation only, like counters. It must not change earlier order fingerprints.
    usage_cycle_open: bool = Field(default=False, alias="usageCycleOpen", exclude=True)
    subscription_fetches: dict[str, OnErrorOmit[Counter]] | None = Field(default=None, exclude=True)
    guarded_write: bool = Field(default=False, exclude=True)
    # Conditional read metadata. Keep it out of existing order fingerprints.
    pause_version: str | None = Field(default=None, exclude=True)
    quota_paused: bool = Field(default=False, exclude=True)
    save_revision: str | None = Field(default=None, exclude=True, repr=False)

    @field_validator("subscription_fetches", mode="before")
    @classmethod
    def optional_fetches(cls, value: object) -> object:
        """Ignore malformed telemetry without relaxing validation of access or ownership."""
        return value if isinstance(value, dict) else None
