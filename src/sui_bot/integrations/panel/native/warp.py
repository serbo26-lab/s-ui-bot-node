"""Only public profile identities and explicit client assignments cross this boundary."""

from pydantic import Field, ValidationError

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.models import ClientID, NativeValue


class Profile(NativeValue):
    id: ClientID
    tag: str = Field(min_length=1)


class Inventory(NativeValue):
    profiles: list[Profile]


def parse(value: object) -> dict[int, str]:
    try:
        rows = Inventory.model_validate(value).profiles
    except ValidationError:
        raise PanelError("protocol_error") from None
    tags = {row.id: row.tag for row in rows}
    if len(tags) != len(rows) or any(not tag.strip() for tag in tags.values()):
        raise PanelError("protocol_error")
    return tags


class Assignment(NativeValue):
    """Durable before/after sets, including the subset added by this bot."""

    before: list[ClientID]
    after: list[ClientID]
    prior_owned: list[ClientID]
    owned: list[ClientID]

    def inverse(self) -> Assignment:
        return Assignment(
            before=self.after, after=self.before, prior_owned=self.owned, owned=self.prior_owned
        )

    def matches(self, values: list[int] | None) -> bool:
        return values is not None and sorted(values) == self.after

    def check_source(self, values: list[int] | None) -> None:
        if values is None or sorted(values) != self.before:
            raise PanelError("client_identity_conflict")

    def fields(self) -> dict[str, object]:
        return {"warp_profiles": self.after}
