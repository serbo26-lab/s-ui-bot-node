"""Stable failures contain no provider payload, credential or customer identity."""


class PlategaError(RuntimeError):
    def __init__(self, code: str, *, status: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


class PaymentConflict(RuntimeError):
    def __init__(self, reason: str) -> None:
        super().__init__(f"Payment verification conflict: {reason}")
        self.reason = reason
