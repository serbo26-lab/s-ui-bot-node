"""Safe projections of panel-owned access, distinct from commercial state."""

from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

from sui_bot.integrations.panel.errors import PanelError

Reference = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
Counter = Annotated[int, Field(strict=True, ge=0)]
ReadOperation = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.]{0,63}$")]


class Projection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Capabilities(Projection):
    contract_version: Literal["1"]
    panel_id: Reference
    commands: tuple[ReadOperation, ...] = Field(max_length=100)
    link_formats: tuple[Literal["ordinary", "clash", "happ"], ...]
    max_page_size: int = Field(strict=True, ge=1, le=100)
    supported_reads: tuple[ReadOperation, ...] = Field(max_length=100)

    @model_validator(mode="after")
    def unique_reads(self) -> Capabilities:
        if len(set(self.supported_reads)) != len(self.supported_reads):
            raise ValueError("Read capabilities must be unique")
        if len(set(self.commands)) != len(self.commands):
            raise ValueError("Command capabilities must be unique")
        return self

    def require_read(self, operation: str) -> None:
        if operation not in self.supported_reads:
            raise PanelError("read_not_supported")

    def require_command(self, command: str) -> None:
        if command not in self.commands:
            raise PanelError("command_not_supported")


class AssignedLocations(Projection):
    count: Counter | None
    availability: Literal["available", "unavailable"]

    @model_validator(mode="after")
    def explicit_availability(self) -> AssignedLocations:
        if (self.count is not None) != (self.availability == "available"):
            raise ValueError("An assigned-location count requires explicit availability")
        return self


class IPLimit(Projection):
    mode: Literal["limited", "unlimited", "unavailable"]
    limit: Annotated[int, Field(strict=True, gt=0, le=4_294_967_295)] | None

    @model_validator(mode="after")
    def explicit_limit(self) -> IPLimit:
        if (self.limit is not None) != (self.mode == "limited"):
            raise ValueError("Only a finite IP limit has a positive value")
        return self


class AccessProfile(Projection):
    """An authoritative panel-group projection; name preserves exact group spelling."""

    id: Reference
    name: str = Field(min_length=1, max_length=256)
    revision: int = Field(strict=True, gt=0)
    enabled: bool = Field(strict=True)
    locations: AssignedLocations
    ip_limit: IPLimit


class Page[T](Projection):
    items: tuple[T, ...] = Field(max_length=100)
    next_cursor: str | None = Field(default=None, min_length=1, max_length=2048, repr=False)


class SubscriptionSummary(Projection):
    id: Reference
    customer_ref: Reference
    display_name: str = Field(min_length=1, max_length=256)
    access_profile_id: Reference
    revision: int = Field(strict=True, gt=0)
    kind: Literal["paid", "trial"]
    enabled: bool = Field(strict=True)
    expires_at: AwareDatetime | None
    access_state: Literal["active", "expired", "disabled", "restricted", "pending"]


class Usage(Projection):
    up_bytes: Counter | None
    down_bytes: Counter | None
    quota_bytes: Counter | None
    measured_at: AwareDatetime | None
    availability: Literal["available", "stale", "unavailable"]

    @model_validator(mode="after")
    def complete_available_usage(self) -> Usage:
        if self.availability == "available" and (
            self.up_bytes is None or self.down_bytes is None or self.measured_at is None
        ):
            raise ValueError("Available usage requires both counters and a timestamp")
        return self


class ResetState(Projection):
    interval_days: Counter | None
    next_at: AwareDatetime | None


class SubscriptionLinks(Projection):
    ordinary: SecretStr | None
    clash: SecretStr | None
    happ: SecretStr | None


class Subscription(SubscriptionSummary):
    usage: Usage
    reset: ResetState
    links: SubscriptionLinks = Field(repr=False)


class ErrorDetail(Projection):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    retryable: bool = Field(strict=True)


class ErrorResponse(Projection):
    error: ErrorDetail
