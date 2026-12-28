"""Use native client/group reads and existing native saves."""

import asyncio
import json
from types import TracebackType

import httpx
from pydantic import Field, TypeAdapter, ValidationError

from sui_bot.integrations.panel.errors import PanelCommandOutcomeUnknown, PanelError
from sui_bot.integrations.panel.native import listeners, warp
from sui_bot.integrations.panel.native.changes import ExistingEdit
from sui_bot.integrations.panel.native.client_ip import MAX_QUERY_ID, ClientIP, ClientIPStatuses
from sui_bot.integrations.panel.native.codec import envelope
from sui_bot.integrations.panel.native.creation import NewClient
from sui_bot.integrations.panel.native.groups import (
    GroupName,
    IPConfiguration,
    NativeGroupFacts,
    NodeMembership,
    project_group,
)
from sui_bot.integrations.panel.native.models import (
    ClientID,
    NativeClient,
    NativeClientSummary,
    NativeValue,
)
from sui_bot.integrations.panel.native.settings import NativePanelSettings
from sui_bot.integrations.panel.native.subscriptions import ShadowrocketLinks, SubscriptionContext
from sui_bot.integrations.panel.native.trial_conversion import (
    EditableTrial,
    TrialConversion,
    edit_wire,
)
from sui_bot.integrations.panel.transport import PanelTransport


class LinkedClient(NativeClient):
    links: list[dict[str, str]] = Field(repr=False)


class GuardedEditableClient(EditableTrial):
    links: list[dict[str, str]] = Field(default_factory=list, repr=False)


class ClientForSave(NativeValue):
    client: GuardedEditableClient = Field(repr=False)
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    pause_version: str | None = Field(default=None, alias="pauseVersion", min_length=1)
    quota_paused: bool = Field(default=False, alias="quotaPaused")


LINKED = TypeAdapter(list[LinkedClient])
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
IDENTIFIER = TypeAdapter(ClientID)
SUMMARIES = TypeAdapter(list[NativeClientSummary])
CLIENTS = TypeAdapter(list[NativeClient])
EDITABLE_TRIALS = TypeAdapter(list[EditableTrial])
GROUPS = TypeAdapter(list[str])
GROUP_NAME = TypeAdapter(GroupName)
NODES = TypeAdapter(list[NodeMembership])


def client_rows(value: object) -> object:
    if not isinstance(value, dict) or "clients" not in value:
        raise PanelError("protocol_error", status=200)
    return value["clients"]


class NativePanelClient:
    def __init__(
        self,
        settings: NativePanelSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        settings = NativePanelSettings.model_validate(settings)
        self.settings = settings
        self._connection = PanelTransport(settings, limit=MAX_RESPONSE_BYTES, transport=transport)

    async def __aenter__(self) -> NativePanelClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._connection.aclose()

    async def _get(self, path: str, params: dict[str, str | int]) -> object:
        reply = await self._connection.exchange("GET", path, params)
        if reply.status != 200:
            raise PanelError(
                "unexpected_response",
                status=reply.status,
                retryable=reply.status in {408, 425, 429} or reply.status >= 500,
            )
        return envelope(reply.content)

    async def clients(self) -> tuple[NativeClientSummary, ...]:
        try:
            values = SUMMARIES.validate_python(client_rows(await self._get("clients", {})))
        except ValidationError:
            raise PanelError("protocol_error", status=200) from None
        if len({value.id for value in values}) != len(values):
            raise PanelError("client_identity_conflict", status=200)
        return tuple(values)

    async def create_client(self, value: NewClient) -> None:
        checked = NewClient.model_validate(value)
        await self._save_client("new", checked.wire())

    async def _before_edit(self, client_id: int) -> ClientForSave:
        # Only the preflight GET can be repeated here. The guarded POST and
        # validation of the refreshed identity must remain outside this retry.
        try:
            return await self.client_for_save(client_id)
        except PanelError as error:
            if not error.retryable or error.status == 429:
                raise
            await asyncio.sleep(1)
            return await self.client_for_save(client_id)

    async def edit_access(self, target: ExistingEdit) -> None:
        edit = ExistingEdit.model_validate(target)
        if self.settings.conditional_client_writes:
            guarded = await self._before_edit(edit.client_id)
            await self.save_current(guarded, "editbulk", [edit.wire(guarded.client)])
            return
        if edit.warp is not None:
            raise PanelError("client_identity_conflict")
        current = await self._client(edit.client_id, EDITABLE_TRIALS)
        await self._save_client("editbulk", [edit.wire(current)])

    async def convert_trial(self, before: TrialConversion, value: NewClient) -> None:
        expected = TrialConversion.model_validate(before)
        target = NewClient.model_validate(value)
        if self.settings.conditional_client_writes:
            guarded = await self._before_edit(expected.client_id)
            if not expected.can_convert(guarded.client, target):
                raise PanelError("client_identity_conflict")
            await self.save_current(guarded, "editbulk", [edit_wire(guarded.client, target)])
            return
        if target.warp is not None:
            raise PanelError("client_identity_conflict")
        card = await self._client(expected.client_id, EDITABLE_TRIALS)
        if not expected.can_convert(card, target):
            raise PanelError("client_identity_conflict")
        await self._save_client("editbulk", [edit_wire(card, target)])

    async def _save_client(self, action: str, data: object) -> None:
        result = await self._write(
            "save",
            {
                "object": "clients",
                "action": action,
                "data": json.dumps(data, separators=(",", ":")),
            },
        )

        # A partial reload and a reloadRequired response both acknowledge
        # the save. The application still reads the exact native target.
        if not isinstance(result, dict):
            raise PanelCommandOutcomeUnknown(status=200)

    async def _write(self, path: str, form: dict[str, str]) -> object:
        # Only a failure during the mutating request can hide a committed edit.
        # A failed preflight read or local identity check never reaches here.
        try:
            reply = await self._connection.exchange("POST", path, {}, form=form)
            if reply.status == 412:
                raise PanelError("client_identity_conflict", status=412)
            if reply.status != 200:
                raise PanelError("unexpected_response", status=reply.status)
            return envelope(reply.content)
        except PanelError as error:
            status = error.status
            refused = status is not None and 400 <= status < 500 and status != 408
            # Legacy save can return success=false after its transaction commits
            # if the subsequent response refresh fails. Diagnostic text is not
            # a stable transaction receipt. The conditional route has no refresh.
            rejected = path == "saveClientIfCurrent" and error.code == "native_operation_failed"
            if error.code == "connection_unavailable" or refused or rejected:
                raise
            raise PanelCommandOutcomeUnknown(status=error.status) from None

    async def check_external_subscription(self, url: str) -> int:
        """Use existing conversion without retaining outbound keys or saving a client."""
        reply = await self._connection.exchange("POST", "subConvert", {}, form={"link": url})
        if reply.status != 200:
            raise PanelError("unexpected_response", status=reply.status)
        value = envelope(reply.content)
        if not isinstance(value, list) or not 1 <= len(value) <= 1000:
            raise PanelError("protocol_error", status=200)
        if any(
            not isinstance(row, dict) or not isinstance(row.get("type"), str) or not row["type"]
            for row in value
        ):
            raise PanelError("protocol_error", status=200)
        return len(value)

    async def subscription_context(self) -> SubscriptionContext:
        # Native load already computes GetFinalSubURI. Its other fields are
        # discarded; no settings, credentials or subscription body are copied.
        return SubscriptionContext.from_load(await self._get("load", {}))

    async def shadowrocket_links(self, client_id: int, name: str) -> ShadowrocketLinks | None:
        identifier = IDENTIFIER.validate_python(client_id)
        return ShadowrocketLinks.from_response(
            await self._get("shadowrocket/links", {"id": identifier}), name
        )

    async def linked_client(self, client_id: int) -> LinkedClient:
        """Read link rows only for a controlled inventory. Do not retain native config."""
        return await self._client(client_id, LINKED)

    async def client(self, client_id: int) -> NativeClient:
        if self.settings.conditional_client_writes:
            return (await self.client_for_save(client_id)).client
        return await self._client(client_id, CLIENTS)

    async def client_for_save(self, client_id: int) -> ClientForSave:
        identifier = IDENTIFIER.validate_python(client_id)
        try:
            loaded = ClientForSave.model_validate(
                await self._get("clientForSave", {"id": identifier})
            )
        except ValidationError:
            raise PanelError("protocol_error", status=200) from None
        if loaded.client.id != identifier:
            raise PanelError("client_identity_conflict", status=200)
        return loaded.model_copy(
            update={
                "client": loaded.client.model_copy(
                    update={
                        "guarded_write": True,
                        "pause_version": loaded.pause_version,
                        "quota_paused": loaded.quota_paused,
                        "save_revision": loaded.revision,
                    }
                )
            }
        )

    async def save_current(self, current: ClientForSave, action: str, data: object) -> None:
        if not self.settings.conditional_client_writes:
            raise PanelError("native_preservation_unavailable")
        result = await self._write(
            "saveClientIfCurrent",
            {
                "id": str(current.client.id),
                "revision": current.revision,
                "action": action,
                "data": json.dumps(data, separators=(",", ":")),
            },
        )
        if result is not True:
            raise PanelCommandOutcomeUnknown(status=200)

    async def _client[T: NativeClient](self, client_id: int, adapter: TypeAdapter[list[T]]) -> T:
        identifier = IDENTIFIER.validate_python(client_id)
        try:
            values = adapter.validate_python(
                client_rows(await self._get("clients", {"id": identifier}))
            )
        except ValidationError:
            raise PanelError("protocol_error", status=200) from None
        if not values:
            raise PanelError("client_unavailable", status=200)
        if len(values) != 1 or values[0].id != identifier:
            raise PanelError("client_identity_conflict", status=200)
        return values[0].model_copy(update={"guarded_write": False})

    async def client_ip(self, client_id: int) -> ClientIP | None:
        identifier = IDENTIFIER.validate_python(client_id)
        if identifier > MAX_QUERY_ID:
            return None
        try:
            value = ClientIPStatuses.model_validate(
                await self._get("antiabuse/clients", {"ids": identifier})
            )
        except ValidationError:
            raise PanelError("protocol_error", status=200) from None
        if not value.clients:
            return None
        if len(value.clients) != 1 or value.clients[0].client_id != identifier:
            raise PanelError("client_identity_conflict", status=200)
        return value.effective(value.clients[0])

    async def warp_profiles(self) -> dict[int, str]:
        return warp.parse(await self._get("warp/profiles", {}))

    async def listeners(self) -> listeners.Inventory:
        return listeners.parse(await self._get("inbounds", {}))

    async def group_names(self) -> tuple[str, ...]:
        try:
            values = GROUPS.validate_python(await self._get("antiabuse/groups", {}), strict=True)
        except ValidationError:
            raise PanelError("protocol_error", status=200) from None
        if any(not value for value in values) or len(set(values)) != len(values):
            raise PanelError("protocol_error", status=200)
        return tuple(values)

    async def group_facts(self, name: str) -> NativeGroupFacts:
        name = GROUP_NAME.validate_python(name)
        if name not in await self.group_names():
            raise PanelError("group_unavailable", status=200)
        observations = await asyncio.gather(
            self._get("nodes", {}),
            self._get("antiabuse/settings", {}),
            return_exceptions=True,
        )
        for observation in observations:
            if isinstance(observation, BaseException):
                raise observation
        node_data, ip_data = observations
        if not isinstance(node_data, dict) or "nodes" not in node_data:
            raise PanelError("protocol_error", status=200)
        try:
            nodes = NODES.validate_python(node_data["nodes"])
            policy = IPConfiguration.model_validate(ip_data)
        except ValidationError:
            raise PanelError("protocol_error", status=200) from None
        if len({node.id for node in nodes}) != len(nodes):
            raise PanelError("node_identity_conflict", status=200)
        return project_group(name, nodes, policy)
