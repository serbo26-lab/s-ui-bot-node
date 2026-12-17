"""Immutable entitlement decisions are distinct from current VPN propagation."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from tests.support.rejected_panel.command_requests import (
    CommandKind,
    CommandValue,
    NonnegativeInt64,
    PositiveInt64,
    Timestamp,
)
from tests.support.rejected_panel.models import Reference

Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
RejectionCode = Literal[
    "",
    "profile_conflict",
    "revision_conflict",
    "subscription_kind",
    "profile_revision_conflict",
    "traffic_counters_unavailable",
    "native_access_invalid",
    "duration_overflow",
    "quota_overflow",
    "reset_interval_overflow",
    "traffic_counter_overflow",
    "control_period_invalid",
]


class DesiredAccess(CommandValue):
    revision: PositiveInt64
    enabled: bool = Field(strict=True)
    expiry: Timestamp
    volume: NonnegativeInt64
    auto_reset: bool = Field(strict=True)
    reset_days: NonnegativeInt64
    next_reset: Timestamp
    control_known: bool = Field(strict=True)
    restricted: bool = Field(strict=True)
    activation_due: bool = Field(strict=True)

    @model_validator(mode="after")
    def restricted_access(self) -> DesiredAccess:
        if self.restricted and (not self.control_known or self.enabled):
            raise ValueError("An active reviewed restriction cannot report enabled access")
        return self


class EntitlementEffect(CommandValue):
    before: DesiredAccess
    after: DesiredAccess
    committed_at: AwareDatetime
    traffic_action: Literal["unlimited", "add_quota", "restart_cycle", "preserve"]

    @model_validator(mode="after")
    def ordered_effect(self) -> EntitlementEffect:
        if self.after.revision < self.before.revision:
            raise ValueError("A committed native revision cannot rewind")
        return self


class AttemptDecision(CommandValue):
    attempt_id: Reference
    request_hash: Digest
    sequence: PositiveInt64
    state: Literal["committed", "rejected"]
    code: RejectionCode
    before_revision: PositiveInt64
    after_revision: PositiveInt64 | None
    created_at: AwareDatetime

    @model_validator(mode="after")
    def explicit_decision(self) -> AttemptDecision:
        if self.state == "committed":
            if (
                self.code
                or self.after_revision is None
                or self.after_revision < self.before_revision
            ):
                raise ValueError("A committed attempt requires its resulting native revision")
        elif not self.code or self.after_revision is not None:
            raise ValueError("A rejected attempt has a reason and no committed native revision")
        return self


class Propagation(CommandValue):
    local_state: Literal["not_requested", "pending", "applied", "unavailable"]
    remote_state: Literal["not_requested", "not_required", "pending", "applied", "unavailable"]
    current_revision: PositiveInt64
    last_code: Literal["", "local_access_delivery_failed", "subscription_retired"]


class CommandResult(CommandValue):
    contract_version: Literal["1"]
    panel_id: Reference
    operation_id: Reference
    order_ref: Reference | None
    customer_ref: Reference
    subscription_id: Reference
    kind: CommandKind
    command_hash: Digest
    operation_state: Literal["committed", "rejected"]
    attempt: AttemptDecision
    effect: EntitlementEffect | None
    propagation: Propagation

    @model_validator(mode="after")
    def consistent_aggregate(self) -> CommandResult:
        if (self.operation_state == "committed") != (self.effect is not None):
            raise ValueError("Only a committed operation has an immutable entitlement effect")
        if (self.kind == "renew") != (self.order_ref is not None):
            raise ValueError("The operation must retain its business order policy")
        if self.attempt.state == "committed":
            self._matching_committed_attempt()
        if (
            self.effect is not None
            and self.propagation.current_revision < self.effect.after.revision
        ):
            raise ValueError("Current native history cannot precede its committed effect")
        if self.effect is None and (
            self.propagation.local_state != "not_requested"
            or self.propagation.remote_state != "not_requested"
        ):
            raise ValueError("A rejected operation cannot claim physical delivery")
        return self

    def _matching_committed_attempt(self) -> None:
        if self.effect is None or (
            self.effect.before.revision != self.attempt.before_revision
            or self.effect.after.revision != self.attempt.after_revision
            or self.effect.committed_at != self.attempt.created_at
        ):
            raise ValueError("The committed attempt must match its immutable effect")


class EntitlementContext(CommandValue):
    customer_ref: Reference
    subscription_id: Reference
    access_profile_id: Reference
    profile_revision: PositiveInt64
    kind: Literal["paid", "trial"]
    access: DesiredAccess
