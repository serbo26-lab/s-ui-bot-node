"""Typed immutable panel intentions and separate, reviewed execution attempts."""

import hashlib
import json
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from tests.support.rejected_panel.models import Projection, Reference

PositiveInt64 = Annotated[int, Field(strict=True, gt=0, le=9_223_372_036_854_775_807)]
NonnegativeInt64 = Annotated[int, Field(strict=True, ge=0, le=9_223_372_036_854_775_807)]
Timestamp = Annotated[int, Field(strict=True, ge=0, le=253_402_300_799)]
CommandKind = Literal["renew", "access_control"]


class CommandValue(Projection):
    model_config = ConfigDict(
        extra="forbid", frozen=True, hide_input_in_errors=True, revalidate_instances="always"
    )


class RenewalTerms(CommandValue):
    days: PositiveInt64
    quota_bytes: PositiveInt64 | None
    auto_reset: bool = Field(strict=True)
    reset_days: PositiveInt64 | None
    traffic_action: Literal["unlimited", "add_quota", "restart_cycle"]

    @model_validator(mode="after")
    def explicit_traffic_behavior(self) -> RenewalTerms:
        if self.auto_reset != (self.reset_days is not None):
            raise ValueError("Periodic reset requires its explicit positive interval")
        if self.quota_bytes is None:
            valid = not self.auto_reset and self.traffic_action == "unlimited"
        elif self.auto_reset:
            valid = self.traffic_action == "restart_cycle"
        else:
            valid = self.traffic_action == "add_quota"
        if not valid:
            raise ValueError("Traffic action must match the purchased quota and reset policy")
        return self


class ControlTerms(CommandValue):
    blocked: bool = Field(strict=True)
    blocked_until: Timestamp | None
    reason: Literal["", "operator", "antiabuse", "account"]
    restore_enabled: bool = Field(strict=True)

    @model_validator(mode="after")
    def explicit_restriction(self) -> ControlTerms:
        if self.blocked:
            if not self.reason or self.restore_enabled or self.blocked_until == 0:
                raise ValueError("An explicit block requires a reason and cannot restore access")
        elif self.reason or self.blocked_until is not None:
            raise ValueError("Clearing a restriction requires an empty reason and no deadline")
        return self


class Command(CommandValue):
    contract_version: Literal["1"]
    panel_id: Reference
    operation_id: Reference
    order_ref: Reference | None = None
    customer_ref: Reference
    subscription_id: Reference
    access_profile_id: Reference
    kind: CommandKind
    renew: RenewalTerms | None = None
    access_control: ControlTerms | None = None

    @model_validator(mode="after")
    def one_intention(self) -> Command:
        if self.kind == "renew":
            valid = (
                self.renew is not None
                and self.access_control is None
                and self.order_ref is not None
            )
        else:
            valid = (
                self.access_control is not None and self.renew is None and self.order_ref is None
            )
        if not valid:
            raise ValueError("A business command has exactly its own arguments and order policy")
        return self

    def wire(self) -> dict[str, object]:
        value = Command.model_validate(self)
        return command_wire(value)

    def canonical_bytes(self) -> bytes:
        return canonical_wire(self.wire())

    def digest(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()


class ExecutionAttempt(CommandValue):
    attempt_id: Reference
    previous_attempt_id: Reference | None = None
    expected_revision: PositiveInt64
    profile_revision: PositiveInt64 | None

    @model_validator(mode="after")
    def next_identity(self) -> ExecutionAttempt:
        if self.attempt_id == self.previous_attempt_id:
            raise ValueError("A reviewed execution must have a new attempt identity")
        return self


class CommandRequest(CommandValue):
    command: Command
    execution: ExecutionAttempt

    @model_validator(mode="after")
    def required_profile_fence(self) -> CommandRequest:
        if (self.command.kind == "renew") != (self.execution.profile_revision is not None):
            raise ValueError("Only renewal requires the current native profile revision")
        return self

    def canonical_bytes(self) -> bytes:
        value = validated_request(self)
        execution = value.execution.model_dump(mode="json")
        if execution["previous_attempt_id"] is None:
            del execution["previous_attempt_id"]
        return canonical_wire({"command": command_wire(value.command), "execution": execution})

    def digest(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()


def validated_request(value: CommandRequest) -> CommandRequest:
    # Frozen objects can still be supplied through model_copy/model_construct.
    # Match the order boundary: verify nested values before persistence or I/O.
    return CommandRequest.model_validate(value)


def command_wire(value: Command) -> dict[str, object]:
    fields = value.model_dump(mode="json")
    for key in ("order_ref", "renew", "access_control"):
        if fields[key] is None:
            del fields[key]
    return fields


def canonical_wire(value: dict[str, object]) -> bytes:
    """The typed command wire contains only ASCII references and enumerations.

    Keep nullable quota/reset fields; omit only the Go contract's explicit
    optional intention and previous-attempt fields. Never reuse paid-snapshot
    codecs or change already persisted order bytes to build a panel request.
    """
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
