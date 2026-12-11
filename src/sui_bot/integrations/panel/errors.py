"""Public failures never retain provider payloads, URLs or token headers."""


class PanelError(RuntimeError):
    def __init__(self, code: str, *, status: int | None = None, retryable: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.retryable = retryable
