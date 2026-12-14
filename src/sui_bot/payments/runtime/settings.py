"""Supplying payment settings opts in; omitted settings open no keys or listeners."""

from ipaddress import IPv4Address, IPv6Address
from typing import Any

from pydantic import Field, IPvAnyAddress, field_validator, model_validator

from sui_bot.integrations.platega.models import Value
from sui_bot.integrations.platega.settings import PlategaSettings


class CallbackHTTPSettings(Value):
    bind_host: IPvAnyAddress = Field(default="127.0.0.1", validate_default=True)
    port: int = Field(default=18766, strict=True, ge=1, le=65535)
    path: str = Field(
        default="/payments/platega", strict=True, pattern=r"^/[A-Za-z0-9][A-Za-z0-9/_-]{0,190}$"
    )
    request_timeout_seconds: float = Field(
        default=20, strict=True, gt=0, le=25, allow_inf_nan=False
    )
    max_inflight: int = Field(default=16, strict=True, ge=1, le=64)
    busy_timeout_ms: int = Field(default=3000, strict=True, ge=1, le=5000)

    @field_validator("bind_host", mode="before")
    @classmethod
    def explicit_address(cls, value: Any) -> str | IPv4Address | IPv6Address:
        if not isinstance(value, (str, IPv4Address, IPv6Address)):
            raise ValueError("An explicit bind IP address is required")
        return value

    @model_validator(mode="after")
    def write_budget(self) -> CallbackHTTPSettings:
        if self.busy_timeout_ms >= self.request_timeout_seconds * 1000:
            raise ValueError("Callback database wait must fit inside the request timeout")
        return self


class ReconciliationWorkerSettings(Value):
    interval_seconds: float = Field(default=5, strict=True, ge=1, le=60, allow_inf_nan=False)
    batch_size: int = Field(default=8, strict=True, ge=2, le=32)
    wake_limit: int = Field(default=256, strict=True, ge=1, le=4096)


class PaymentRuntimeSettings(Value):
    provider: PlategaSettings
    http: CallbackHTTPSettings | None = None
    worker: ReconciliationWorkerSettings = Field(default_factory=ReconciliationWorkerSettings)
