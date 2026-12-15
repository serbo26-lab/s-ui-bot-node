"""Public failures never retain provider payloads, URLs or token headers."""


class PanelError(RuntimeError):
    def __init__(self, code: str, *, status: int | None = None, retryable: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.retryable = retryable


class PanelCommandOutcomeUnknown(PanelError):
    """The caller must recover its saved attempt, never invent another order."""

    def __init__(self, *, status: int | None = None) -> None:
        super().__init__("command_outcome_unknown", status=status)
