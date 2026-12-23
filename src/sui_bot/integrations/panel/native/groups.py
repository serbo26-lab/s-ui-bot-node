"""Read projections of existing node membership and IP configuration, never enforcement."""

import hashlib
import json
from typing import Annotated, Literal

from pydantic import Field, model_validator

from sui_bot.integrations.panel.native.models import ClientID, NativeValue

GroupName = Annotated[str, Field(strict=True, min_length=1)]
IPLimit = Annotated[int, Field(strict=True, ge=0, le=2**32 - 1)]


class NodeMembership(NativeValue):
    id: ClientID
    groups: list[GroupName]
    enable: bool = False
    assignment_mode: str = ""
    agent_protocol: int = 0
    template_target_version: int = 0

    @property
    def assignable(self) -> bool:
        # nodes/client_assignments.go validates the full selection, not just one member.
        return (
            self.assignment_mode == "node"
            and self.agent_protocol == 2
            and self.template_target_version > 0
        )

    @model_validator(mode="after")
    def unique_membership(self) -> NodeMembership:
        if len(set(self.groups)) != len(self.groups):
            raise ValueError("Native node group membership is duplicated")
        return self


class GroupRule(NativeValue):
    group: GroupName
    limit: IPLimit


class IPConfiguration(NativeValue):
    enabled: bool
    default_limit: IPLimit
    groups: list[GroupRule]

    @model_validator(mode="after")
    def unique_rules(self) -> IPConfiguration:
        names = [rule.group for rule in self.groups]
        if len(set(names)) != len(names):
            raise ValueError("Native group IP policy is duplicated")
        return self


class GroupIP(NativeValue):
    mode: Literal["limited", "unlimited"]
    limit: IPLimit | None

    @model_validator(mode="after")
    def explicit_limit(self) -> GroupIP:
        if (self.mode == "limited") != (self.limit is not None and self.limit > 0):
            raise ValueError("A finite group IP projection requires its positive limit")
        if self.mode == "unlimited" and self.limit is not None:
            raise ValueError("Unlimited group IP projection has no finite limit")
        return self


class NativeGroupFacts(NativeValue):
    name: GroupName
    node_ids: tuple[ClientID, ...]
    ip_limit: GroupIP
    compatible: bool = True
    local_ids: list[ClientID] | None = Field(default=None, exclude_if=lambda v: v is None)

    @property
    def ready(self) -> bool:
        return bool(self.local_ids) or (bool(self.node_ids) and self.compatible)

    @model_validator(mode="after")
    def canonical_membership(self) -> NativeGroupFacts:
        if self.node_ids != tuple(sorted(set(self.node_ids))):
            raise ValueError("Group node references must be unique and ordered")
        return self

    @property
    def locations_count(self) -> int:
        return len(self.node_ids)

    def fingerprint(self) -> str:
        # This is an observed-content hash, not a native monotonic revision,
        # CAS token, tenant identity or per-order application proof.
        checked = NativeGroupFacts.model_validate(self)
        body = json.dumps(
            checked.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(body.encode()).hexdigest()


def project_group(
    name: str, nodes: list[NodeMembership], configuration: IPConfiguration
) -> NativeGroupFacts:
    # Existing native settings expose the group override and fallback. Preserve
    # explicit zero and global-disable semantics when presenting them. The bot
    # does not apply or replace the panel's IP enforcement or client overrides.
    configured = next(
        (rule.limit for rule in configuration.groups if rule.group == name),
        configuration.default_limit,
    )
    limit = configured if configuration.enabled else 0
    members = [node for node in nodes if name in node.groups]
    return NativeGroupFacts(
        name=name,
        compatible=all(node.assignable for node in members)
        and any(node.enable for node in members),
        node_ids=tuple(sorted(node.id for node in nodes if name in node.groups)),
        ip_limit=GroupIP(mode="limited", limit=limit)
        if limit
        else GroupIP(mode="unlimited", limit=None),
    )
