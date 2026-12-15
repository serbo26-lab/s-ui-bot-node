"""Bounded read adapter for the proposed API, with explicit owner isolation."""

import asyncio
from types import TracebackType

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from sui_bot.integrations.http import ResponseTooLarge, response_bytes
from sui_bot.integrations.panel.command_receipts import verify_command_result
from sui_bot.integrations.panel.command_requests import CommandRequest, validated_request
from sui_bot.integrations.panel.command_results import CommandResult, EntitlementContext
from sui_bot.integrations.panel.errors import PanelCommandOutcomeUnknown, PanelError
from sui_bot.integrations.panel.models import (
    AccessProfile,
    Capabilities,
    ErrorResponse,
    Page,
    Reference,
    Subscription,
    SubscriptionSummary,
)
from sui_bot.integrations.panel.settings import PanelSettings

MAX_RESPONSE_BYTES = 512 * 1024
REFERENCE = TypeAdapter(Reference)

COMMAND_REJECTIONS = {
    (400, "invalid_request"),
    (401, "integration_unauthorized"),
    (403, "command_not_allowed"),
    (404, "resource_unavailable"),
    (409, "operation_conflict"),
    (409, "attempt_conflict"),
    (409, "operation_finished"),
}


class PanelClient:
    def __init__(
        self, settings: PanelSettings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self._capabilities: Capabilities | None = None
        self._http = httpx.AsyncClient(
            base_url=settings.api_url,
            headers={"Token": settings.token().get_secret_value(), "Accept": "application/json"},
            timeout=httpx.Timeout(
                settings.timeout_seconds, connect=min(5, settings.timeout_seconds)
            ),
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    async def __aenter__(self) -> PanelClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def capabilities(self) -> Capabilities:
        self._capabilities = None
        value = await self._get("capabilities", {}, Capabilities)
        if value.panel_id != self.settings.expected_panel_id:
            raise PanelError("panel_identity_mismatch")
        self._capabilities = value
        return value

    async def access_profiles(
        self, *, limit: int = 20, cursor: str | None = None
    ) -> Page[AccessProfile]:
        params = await self._page_params(limit, cursor, "access_profiles.list")
        return await self._get("access-profiles", params, Page[AccessProfile])

    async def access_profile(self, profile_id: str) -> AccessProfile:
        identifier = REFERENCE.validate_python(profile_id)
        capabilities = self._capabilities or await self.capabilities()
        capabilities.require_read("access_profiles.get")
        value = await self._get(f"access-profiles/{identifier}", {}, AccessProfile)
        if value.id != identifier:
            raise PanelError("profile_mismatch")
        return value

    async def subscriptions(
        self, customer_ref: str, *, limit: int = 20, cursor: str | None = None
    ) -> Page[SubscriptionSummary]:
        customer = REFERENCE.validate_python(customer_ref)
        params = await self._page_params(limit, cursor, "subscriptions.list")
        value = await self._get(
            f"customers/{customer}/subscriptions", params, Page[SubscriptionSummary]
        )
        if any(item.customer_ref != customer for item in value.items):
            raise PanelError("owner_mismatch")
        return value

    async def subscription(self, customer_ref: str, subscription_id: str) -> Subscription:
        customer = REFERENCE.validate_python(customer_ref)
        identifier = REFERENCE.validate_python(subscription_id)
        capabilities = self._capabilities or await self.capabilities()
        capabilities.require_read("subscriptions.get")
        value = await self._get(
            f"subscriptions/{identifier}", {"customer_ref": customer}, Subscription
        )
        if value.customer_ref != customer or value.id != identifier:
            raise PanelError("owner_mismatch")
        return value

    async def execute_command(self, request: CommandRequest) -> CommandResult:
        """Send one persisted attempt; this method never retries a write."""
        request = validated_request(request)
        capabilities = await self.capabilities()
        capabilities.require_command(request.command.kind)
        if request.command.panel_id != capabilities.panel_id:
            raise PanelError("panel_identity_mismatch")
        try:
            result = await self._exchange(
                "POST", "commands", {}, CommandResult, content=request.canonical_bytes()
            )
            return verify_command_result(request, result)
        except PanelError as error:
            if (error.status, error.code) in COMMAND_REJECTIONS:
                raise
            raise PanelCommandOutcomeUnknown(status=error.status) from None

    async def command_status(self, request: CommandRequest) -> CommandResult:
        request = validated_request(request)
        capabilities = await self.capabilities()
        capabilities.require_command(request.command.kind)
        if request.command.panel_id != capabilities.panel_id:
            raise PanelError("panel_identity_mismatch")
        result = await self._get(
            f"commands/{request.command.operation_id}",
            {
                "customer_ref": request.command.customer_ref,
                "attempt_id": request.execution.attempt_id,
            },
            CommandResult,
        )
        return verify_command_result(request, result)

    async def entitlement_context(
        self, customer_ref: str, subscription_id: str
    ) -> EntitlementContext:
        customer = REFERENCE.validate_python(customer_ref)
        identifier = REFERENCE.validate_python(subscription_id)
        capabilities = await self.capabilities()
        capabilities.require_command("renew")
        result = await self._get(
            f"subscriptions/{identifier}/entitlement-context",
            {"customer_ref": customer},
            EntitlementContext,
        )
        if result.customer_ref != customer or result.subscription_id != identifier:
            raise PanelError("owner_mismatch")
        return result

    async def _page_params(
        self, limit: int, cursor: str | None, operation: str
    ) -> dict[str, str | int]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Page size must be an integer between 1 and 100")
        if cursor is not None and not 1 <= len(cursor) <= 2048:
            raise ValueError("Invalid page cursor")
        capabilities = self._capabilities or await self.capabilities()
        capabilities.require_read(operation)
        if limit > capabilities.max_page_size:
            raise ValueError("Page size exceeds the panel capability")
        result: dict[str, str | int] = {"limit": limit}
        if cursor is not None:
            result["cursor"] = cursor
        return result

    async def _get[Model: BaseModel](
        self, path: str, params: dict[str, str | int], model: type[Model]
    ) -> Model:
        return await self._exchange("GET", path, params, model)

    async def _exchange[Model: BaseModel](
        self,
        method: str,
        path: str,
        params: dict[str, str | int],
        model: type[Model],
        *,
        content: bytes | None = None,
    ) -> Model:
        try:
            async with (
                asyncio.timeout(self.settings.timeout_seconds),
                self._http.stream(
                    method,
                    path,
                    params=params,
                    content=content,
                    headers={"Content-Type": "application/json"} if content is not None else None,
                ) as response,
            ):
                response_content = await response_bytes(response, limit=MAX_RESPONSE_BYTES)
                if response.status_code != 200:
                    raise self._error(response.status_code, response_content)
                try:
                    return model.model_validate_json(response_content)
                except ValidationError:
                    raise PanelError("protocol_error", status=200) from None
        except ResponseTooLarge as error:
            raise PanelError("response_too_large", status=error.status) from None
        except TimeoutError, httpx.TransportError:
            raise PanelError("transport_error", retryable=True) from None

    @staticmethod
    def _error(status: int, content: bytearray) -> PanelError:
        retryable = status in {408, 425, 429} or status >= 500
        try:
            error = ErrorResponse.model_validate_json(content).error
            return PanelError(error.code, status=status, retryable=retryable and error.retryable)
        except ValidationError:
            return PanelError("unexpected_response", status=status, retryable=retryable)
