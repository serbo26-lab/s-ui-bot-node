"""Safe projection of the panel's local listeners and issuance capabilities."""

from pydantic import Field, ValidationError

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.models import ClientID, NativeValue


class Listener(NativeValue):
    id: ClientID
    tag: str = Field(min_length=1)
    type: str = Field(min_length=1)
    enable: bool


class Inventory(NativeValue):
    inbounds: list[Listener] | None
    types: list[str] = Field(alias="localCredentialTypes", default_factory=list)

    def supported(self) -> dict[int, Listener]:
        rows = self.inbounds or []
        if len({x.id for x in rows}) != len(rows):
            raise PanelError("protocol_error")
        return {x.id: x for x in rows if x.type in self.types}

    def available(self) -> dict[int, Listener]:
        return {key: item for key, item in self.supported().items() if item.enable}


def parse(data: object) -> Inventory:
    try:
        return Inventory.model_validate(data)
    except ValidationError:
        raise PanelError("protocol_error") from None
