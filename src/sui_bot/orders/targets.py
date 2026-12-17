"""Bot-owned native target observations do not invent panel IDs or revisions."""

from typing import Annotated

from pydantic import Field, StringConstraints, model_validator

from sui_bot.catalog.models import Positive, Value
from sui_bot.integrations.panel.models import Reference
from sui_bot.integrations.panel.native.models import Counter, Int64

Digest = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]
NativeName = Annotated[str, StringConstraints(strict=True, min_length=1)]


class TrialWindow(Value):
    """The exact native trial and the retention policy used to price a separate purchase."""

    client_fingerprint: Digest = Field(repr=False)
    expiry: Int64
    retention_days: Counter


class NativeTarget(Value):
    # panel_key is a local configuration name, not a server-issued identity.
    panel_key: Reference
    group_name: NativeName
    group_fingerprint: Digest
    client_id: Positive | None = Field(default=None, repr=False)
    client_name: NativeName | None = Field(default=None, repr=False)
    client_fingerprint: Digest | None = Field(default=None, repr=False)

    # Omit an absent window to keep canonical v2 snapshots and replay hashes byte-identical.
    expired_trial: TrialWindow | None = Field(
        default=None, repr=False, exclude_if=lambda x: x is None
    )

    @model_validator(mode="after")
    def complete_client_observation(self) -> NativeTarget:
        present = (
            self.client_id is not None,
            self.client_name is not None,
            self.client_fingerprint is not None,
        )
        if self.expired_trial and any(present):
            raise ValueError("A separate purchase cannot edit an existing target")
        if any(present) and not all(present):
            raise ValueError(
                "An existing native target requires its exact identity and observation"
            )
        return self
