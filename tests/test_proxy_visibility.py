"""Global disable wins; public links remain independent of private access observations."""

import pytest
from pydantic import ValidationError

from sui_bot.telegram_proxies.models import (
    Audience,
    Catalog,
    Entry,
    Mode,
    ProxyUnavailable,
    Rights,
    Settings,
    Value,
    visible,
)


def catalog(*, enabled=True, audience=Audience.PAID):
    return Catalog(
        1,
        Settings(enabled=enabled, audience=audience),
        tuple(
            Entry(
                index,
                Value(
                    title="Example",
                    url="tg://proxy?server=example.test&port=443&secret=example",
                    mode=mode,
                ),
            )
            for index, mode in enumerate(Mode, start=1)
        ),
    )


@pytest.mark.parametrize(
    "rights,expected",
    [
        (Rights(), (2,)),
        (Rights(paid=True), (1, 2, 3, 4)),
        (Rights(trial=True), (2, 4)),
        (Rights(paid=True, trial=True, available=False), (2,)),
    ],
)
def test_private_permissions_never_override_public_or_unavailable_data(rights, expected):
    result = visible(catalog(), rights)
    assert tuple(item.id for item in result.entries) == expected
    assert result.rights_available == rights.available


def test_explicit_mode_overrides_default_and_disabled_entry_never_leaks():
    original = catalog(audience=Audience.ACCESS)
    assert tuple(item.id for item in visible(original, Rights(trial=True)).entries) == (1, 2, 4)
    hidden = Catalog(
        2,
        original.settings,
        tuple(
            Entry(row.id, row.value.model_copy(update={"enabled": False}))
            for row in original.entries
        ),
    )
    assert not visible(hidden, Rights(paid=True)).entries


def test_disabled_section_blocks_every_link_even_public_or_paid():
    disabled = catalog(enabled=False)
    with pytest.raises(ProxyUnavailable):
        visible(disabled, Rights(paid=True, trial=True))


@pytest.mark.parametrize(
    "change",
    [
        {"url": "tg://"},
        {"url": "https://"},
        {"url": "file:///tmp/example"},
        {"url": "javascript:example"},
        {"title": "   "},
        {"title": "Example\nTitle"},
        {"title": "😀" * 33},
        {"enabled": 1},
        {"mode": "unknown"},
    ],
)
def test_invalid_metadata_is_rejected_without_fetching_any_destination(change):
    values = {"title": "Example", "url": "https://example.test", **change}
    with pytest.raises(ValidationError):
        Value(**values)
