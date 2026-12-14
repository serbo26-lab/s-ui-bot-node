"""Corrupted stored facts are distinct from transport and application failures."""


class StoredDataError(RuntimeError):
    pass
