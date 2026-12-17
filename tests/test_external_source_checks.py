"""Downloads run outside SQL; only a complete result may replace the last-good set."""

import asyncio
from datetime import timedelta

import pytest
from pydantic import ValidationError

from sui_bot.external_sources import models
from sui_bot.external_sources.checks import check
from sui_bot.external_sources.fetch import FetchProblem, SourceFetchError
from sui_bot.external_sources.models import (
    Assignment,
    Definition,
    Delivery,
    Kind,
    Link,
    LinkKind,
    SourceConflict,
    SourceInput,
    SourceUnavailable,
)
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.integrations.panel.errors import PanelError
from tests.test_external_source_catalog import NOW, input_value
from tests.test_external_source_catalog import catalog as catalog
from tests.test_external_source_input import PROXY, VLESS

URL = "https://feeds.example.test/example.txt?key=example"


def url_input(delivery=Delivery.LINKS):
    return SourceInput(
        name="Example feed",
        kind=Kind.URL,
        delivery=delivery,
        source_url=URL,
        links=(Link(type=LinkKind.SUB, uri=URL),)
        if delivery == Delivery.SUB
        else (Link(type=LinkKind.EXTERNAL, uri=VLESS),),
    )


async def setup_source(catalog, delivery=Delivery.LINKS):
    return await catalog.add(url_input(delivery), revision=1, now=NOW)


async def test_successful_refresh_survives_reopen_and_never_fetches_inside_transaction(catalog):
    identifier = await setup_source(catalog)
    current = await catalog.read()
    value = Definition(
        **current.sources[0].value.model_dump(exclude={"assignment"}),
        assignment=Assignment(trial=True, offer_keys=("sample",)),
    )
    await catalog.edit(identifier, value, revision=current.revision, now=NOW)

    async def download(url):
        assert url == URL
        async with catalog.database.transaction() as connection:
            await connection.execute("SELECT 1")
        return (PROXY + "\n" + PROXY).encode()

    assert await check(catalog, identifier, clock=lambda: NOW, download=download) is None
    current = await SourceCatalog(catalog.database).get(identifier)
    assert current.value.links == (Link(type=LinkKind.EXTERNAL, uri=PROXY),)
    assert current.value.assignment == value.assignment
    assert current.value.name == value.name
    assert current.value.enabled
    assert current.check_ok
    assert current.checked_at == NOW
    assert (await catalog.read()).revision == 4


@pytest.mark.parametrize("failure", ["network", "empty", "one_bad_line", "oversized"])
async def test_failed_check_retains_last_good_content_and_identity_across_reopen(catalog, failure):
    identifier = await setup_source(catalog)
    before = await catalog.get(identifier)

    async def download(url):
        if failure == "network":
            raise SourceFetchError(FetchProblem.NETWORK)
        return {
            "empty": b"",
            "one_bad_line": (PROXY + "\ninvalid").encode(),
            "oversized": b"x" * (256 * 1024 + 1),
        }[failure]

    problem = await check(catalog, identifier, clock=lambda: NOW, download=download)
    assert problem == (FetchProblem.NETWORK if failure == "network" else FetchProblem.CONTENT)
    after = await SourceCatalog(catalog.database).get(identifier)
    assert after.value == before.value
    assert after.id == before.id
    assert after.updated_at == before.updated_at
    assert after.checked_at == NOW
    assert after.check_ok is False
    assert (await catalog.read()).revision == 2
    assert after.revision == before.revision + 1


async def test_unchanged_success_changes_check_revision_but_not_catalog_preview(catalog):
    identifier = await setup_source(catalog)

    async def download(url):
        return VLESS.encode()

    await check(catalog, identifier, clock=lambda: NOW, download=download)
    assert (await catalog.read()).revision == 2
    assert (await catalog.get(identifier)).check_ok
    assert (await catalog.get(identifier)).revision == 2


async def test_native_sub_check_validates_body_but_keeps_exact_single_url(catalog):
    identifier = await setup_source(catalog, Delivery.SUB)

    async def download(url):
        pytest.fail("A native subscription must be checked from the panel's host")

    async def native_validate(url):
        assert url == URL
        return 2

    assert (
        await check(
            catalog,
            identifier,
            clock=lambda: NOW,
            download=download,
            validate_subscription=native_validate,
        )
        is None
    )
    current = await catalog.get(identifier)
    assert current.value.links == (Link(type=LinkKind.SUB, uri=URL),)
    assert current.check_ok
    assert (await catalog.read()).revision == 2


async def test_native_sub_without_its_api_checker_never_claims_bot_loopback_validation(catalog):
    identifier = await setup_source(catalog, Delivery.SUB)
    with pytest.raises(SourceUnavailable):
        await check(catalog, identifier, clock=lambda: NOW)
    assert (await catalog.get(identifier)).checked_at is None


async def test_failed_native_conversion_keeps_last_single_url(catalog):
    identifier = await setup_source(catalog, Delivery.SUB)

    async def failed(url):
        raise PanelError("native_operation_failed", status=200)

    result = await check(catalog, identifier, clock=lambda: NOW, validate_subscription=failed)
    assert result == FetchProblem.NETWORK
    current = await catalog.get(identifier)
    assert current.value.links == (Link(type=LinkKind.SUB, uri=URL),)
    assert current.check_ok is False


@pytest.mark.parametrize("change", ["metadata", "input", "deleted"])
async def test_slow_check_cannot_replace_newer_admin_state_or_resurrect_deleted_source(
    catalog, change
):
    identifier = await setup_source(catalog)

    async def download(url):
        current = await catalog.read()
        value = current.sources[0].value
        if change == "deleted":
            await catalog.remove(identifier, revision=current.revision, now=NOW)
        else:
            changes = (
                {"name": "Renamed"}
                if change == "metadata"
                else {"links": (Link(type=LinkKind.EXTERNAL, uri=PROXY),)}
            )
            await catalog.edit(
                identifier, value.model_copy(update=changes), revision=current.revision, now=NOW
            )
        return (PROXY + "other").encode()

    with pytest.raises(SourceUnavailable if change == "deleted" else SourceConflict):
        await check(catalog, identifier, clock=lambda: NOW, download=download)
    current = await catalog.get(identifier)
    assert current.checked_at is None
    if change == "deleted":
        assert current.value is None
    else:
        assert current.value.links[0].uri != PROXY + "other"


async def test_two_parallel_checks_cannot_publish_out_of_order(catalog):
    identifier = await setup_source(catalog)
    entered, finish = asyncio.Event(), asyncio.Event()

    async def slow(url):
        entered.set()
        await finish.wait()
        return VLESS.encode()

    async def fast(url):
        return PROXY.encode()

    pending = asyncio.create_task(check(catalog, identifier, clock=lambda: NOW, download=slow))
    await entered.wait()
    try:
        await check(catalog, identifier, clock=lambda: NOW, download=fast)
    finally:
        finish.set()
    with pytest.raises(SourceConflict):
        await pending
    assert (await catalog.get(identifier)).value.links[0].uri == PROXY


async def test_rejected_assignment_growth_marks_failed_and_preserves_every_previous_link(
    catalog, monkeypatch
):
    monkeypatch.setattr(models, "MAX_ASSIGNED_LINKS", 2)
    identifier = await setup_source(catalog)
    second = await catalog.add(input_value(), revision=2, now=NOW)
    current = await catalog.read()
    for row in current.sources:
        value = row.value.model_copy(
            update={
                "links": (
                    Link(type=LinkKind.EXTERNAL, uri=VLESS if row.id == identifier else PROXY),
                ),
                "assignment": Assignment(trial=True),
            }
        )
        await catalog.edit(row.id, value, revision=(await catalog.read()).revision, now=NOW)
    before = await catalog.read()

    async def download(url):
        return (VLESS + "\n" + PROXY + "other").encode()

    assert (
        await check(catalog, identifier, clock=lambda: NOW, download=download)
        == FetchProblem.TOO_LARGE
    )
    after = await catalog.read()
    assert after.revision == before.revision
    assert [row.value for row in after.sources] == [row.value for row in before.sources]
    assert (await catalog.get(identifier)).check_ok is False
    assert (await catalog.get(second)).checked_at is None


async def test_cancelled_check_and_deleted_source_do_not_fabricate_failed_or_successful_check(
    catalog,
):
    identifier = await setup_source(catalog)

    async def download(url):
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await check(catalog, identifier, clock=lambda: NOW, download=download)
    assert (await catalog.get(identifier)).checked_at is None
    await catalog.remove(identifier, revision=2, now=NOW)
    with pytest.raises(SourceUnavailable):
        await check(catalog, identifier, clock=lambda: NOW, download=download)


async def test_text_source_check_does_not_download_individual_connection_keys(catalog):
    identifier = await catalog.add(input_value(), revision=1, now=NOW)

    async def forbidden(url):
        pytest.fail("Connection keys must never be treated as feed URLs")

    assert await check(catalog, identifier, clock=lambda: NOW, download=forbidden) is None
    assert (await catalog.get(identifier)).check_ok


async def test_invalid_cached_replacement_cannot_be_committed(catalog):
    identifier = await setup_source(catalog)
    later = NOW + timedelta(seconds=1)
    with pytest.raises(ValidationError):
        await catalog.checked(identifier, (), revision=1, now=later)
    assert (await catalog.get(identifier)).checked_at is None
