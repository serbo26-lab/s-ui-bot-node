"""Scheduled source batches are bounded, sequential and use persisted last-check times."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.external_sources.fetch import FetchProblem, SourceFetchError
from sui_bot.external_sources.models import Delivery
from sui_bot.external_sources.refresh import refresh_due
from tests.test_external_source_catalog import NOW, input_value
from tests.test_external_source_catalog import catalog as catalog
from tests.test_external_source_checks import url_input
from tests.test_external_source_input import PROXY, VLESS


async def add(catalog, value=None):
    return await catalog.add(
        value or url_input(), revision=(await catalog.read()).revision, now=NOW
    )


async def test_only_enabled_expanded_urls_are_checked_four_at_a_time_without_parallel_network(
    catalog,
):
    await add(catalog, input_value())
    await add(catalog, url_input(Delivery.SUB))
    identifiers = [await add(catalog) for _ in range(6)]
    disabled = await add(catalog)
    source = await catalog.get(disabled)
    await catalog.edit(
        disabled,
        source.value.model_copy(update={"enabled": False}),
        revision=(await catalog.read()).revision,
        now=NOW,
    )
    calls, in_flight = [], False

    async def download(url):
        nonlocal in_flight
        assert not in_flight
        in_flight = True
        calls.append(url)
        await asyncio.sleep(0)
        in_flight = False
        return PROXY.encode()

    first = await refresh_due(catalog, clock=lambda: NOW, download=download)
    assert first.attempted == tuple(identifiers[:4])
    assert not first.failed
    second = await refresh_due(catalog, clock=lambda: NOW, download=download)
    assert second.attempted == tuple(identifiers[4:])
    third = await refresh_due(catalog, clock=lambda: NOW, download=download)
    assert third.attempted == ()
    assert len(calls) == 6
    assert (await catalog.get(disabled)).checked_at is None


@pytest.mark.parametrize("seconds,due", [(899, False), (900, True)])
async def test_persisted_check_time_controls_exact_fifteen_minute_boundary(catalog, seconds, due):
    identifier = await add(catalog)

    async def download(url):
        return VLESS.encode()

    await refresh_due(catalog, clock=lambda: NOW, download=download)
    result = await refresh_due(
        catalog, clock=lambda: NOW + timedelta(seconds=seconds), download=download
    )
    assert bool(result.attempted) == due
    assert result.attempted in ((), (identifier,))


async def test_failed_feed_preserves_last_good_and_is_not_retried_on_every_tick(catalog):
    identifier = await add(catalog)
    calls = []

    async def failed(url):
        calls.append(url)
        raise SourceFetchError(FetchProblem.NETWORK)

    first = await refresh_due(catalog, clock=lambda: NOW, download=failed)
    assert first.attempted == first.failed == (identifier,)
    assert (await catalog.get(identifier)).value.links[0].uri == VLESS
    assert not (await catalog.get(identifier)).check_ok
    await refresh_due(catalog, clock=lambda: NOW + timedelta(seconds=30), download=failed)
    assert len(calls) == 1


async def test_changed_selection_is_skipped_before_fetch_and_does_not_restore_disabled_source(
    catalog,
):
    identifiers = [await add(catalog) for _ in range(4)]
    calls = []

    async def download(url):
        calls.append(url)
        if len(calls) == 1:
            second = await catalog.get(identifiers[1])
            await catalog.edit(
                second.id,
                second.value.model_copy(update={"enabled": False}),
                revision=(await catalog.read()).revision,
                now=NOW,
            )
        return PROXY.encode()

    result = await refresh_due(catalog, clock=lambda: NOW, download=download)
    assert result.skipped == (identifiers[1],)
    assert len(calls) == 3
    assert not (await catalog.get(identifiers[1])).value.enabled
    assert (await catalog.get(identifiers[1])).checked_at is None


async def test_cancellation_is_not_persisted_as_source_failure(catalog):
    identifier = await add(catalog)

    async def cancelled(url):
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await refresh_due(catalog, clock=lambda: NOW, download=cancelled)
    assert (await catalog.get(identifier)).checked_at is None
