"""Ticket/TGID disambiguation and literal subject search, never message search."""

Parameter = str | int


def fold(value: str | None) -> str:
    return value.casefold() if value is not None else ""


def predicate(query: str | None) -> tuple[str, tuple[Parameter, ...]]:
    if query is None:
        return "1", ()
    value = query.strip()
    if not value or len(value) > 128 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("Support search requires a nonempty query of at most 128 characters")
    numbered = value.startswith(("#", "№"))
    number = value[1:].strip() if numbered else value
    if number.isascii() and number.isdecimal():
        identifier = int(number)
        if not 1 <= identifier <= 9_223_372_036_854_775_807:
            return "0", ()
        if numbered:
            return "id=?", (identifier,)
        return "(id=? OR user_id=?)", (identifier, identifier)
    username = value.removeprefix("@")
    if not username:
        raise ValueError("Support username search requires a username")
    if value.startswith("@"):
        return "support_fold(current_username)=?", (username.casefold(),)
    return "(support_fold(current_username)=? OR instr(support_fold(subject),?)>0)", (
        username.casefold(),
        value.casefold(),
    )
