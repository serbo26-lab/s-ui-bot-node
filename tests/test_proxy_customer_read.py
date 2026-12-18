"""Public-only reads need no native service and failed facts reveal no private destination."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.telegram_proxies.models import (
    Audience,
    Catalog,
    Entry,
    Mode,
    ProxyConflict,
    ProxyUnavailable,
    Rights,
    Settings,
    Value,
)
from sui_bot.telegram_proxies.reading import CustomerProxies

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def components(*, enabled=True, private=True):
    public = Entry(
        1, Value(title="Public", url="tg://proxy?server=example.test&port=443", mode=Mode.PUBLIC)
    )
    hidden = Entry(2, Value(title="Private", url="tg://proxy?server=private.example.test&port=443"))
    catalog = Catalog(
        1,
        Settings(enabled=enabled, audience=Audience.PAID),
        (public, hidden) if private else (public,),
    )
    repository = SimpleNamespace(read=AsyncMock(return_value=catalog))
    rights = SimpleNamespace(read=AsyncMock(return_value=Rights(paid=True)))
    return CustomerProxies(repository, rights), repository, rights, catalog


async def test_public_only_catalog_does_not_depend_on_a_panel_observation():
    source, _, rights, _ = components(private=False)
    result = await source.read(42, now=NOW)
    assert tuple(row.id for row in result.entries) == (1,)
    rights.read.assert_not_awaited()


async def test_unavailable_private_rights_preserve_only_public_links_and_honest_status():
    source, _, rights, _ = components()
    rights.read.side_effect = PanelError("unavailable")
    result = await source.read(42, now=NOW)
    assert tuple(row.id for row in result.entries) == (1,)
    assert not result.rights_available


async def test_global_disable_prevents_rights_io_and_every_url():
    source, _, rights, _ = components(enabled=False)
    with pytest.raises(ProxyUnavailable):
        await source.read(42, now=NOW)
    rights.read.assert_not_awaited()


async def test_catalog_mutation_during_native_read_is_not_published_from_old_settings():
    source, repository, _, catalog = components()
    repository.read.side_effect = [catalog, Catalog(2, Settings(enabled=False), catalog.entries)]
    with pytest.raises(ProxyConflict):
        await source.read(42, now=NOW)


async def test_verified_paid_terms_include_inherited_private_entry():
    source, _, rights, _ = components()
    result = await source.read(42, now=NOW)
    assert tuple(row.id for row in result.entries) == (1, 2)
    rights.read.assert_awaited_once_with(42, now=NOW)
