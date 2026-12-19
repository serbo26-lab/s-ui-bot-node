"""Only exact catalog markers may be removed; manual and technical rows survive."""

from copy import deepcopy

import pytest

from sui_bot.external_sources.impact import Candidate
from sui_bot.external_sources.models import (
    Assignment,
    Catalog,
    Definition,
    Source,
    SourceUnavailable,
)
from sui_bot.external_sources.projection import assigned_links, effective_links, merge, owned
from sui_bot.external_sources.trust import SourceTrust
from tests.test_external_source_catalog import NOW, input_value
from tests.test_external_source_checks import URL, url_input
from tests.test_external_source_input import PROXY, VLESS


def row(identifier, *, enabled=True, trial=False, offer_keys=("sample",), native_sub=False):
    value = Definition(
        **(url_input("sub") if native_sub else input_value()).model_dump(),
        enabled=enabled,
        assignment=Assignment(trial=trial, offer_keys=offer_keys),
    )
    return Source(identifier, 1, value, None, None, NOW, NOW)


@pytest.mark.parametrize("trial", [False, True])
def test_assignment_order_deduplication_and_independent_native_types(trial):
    catalog = Catalog(
        1,
        (
            row(5, trial=trial),
            row(9, trial=trial),
            row(10, trial=trial, native_sub=True),
            row(11, enabled=False),
        ),
    )
    links = assigned_links(catalog, trial=trial, offer_key=None if trial else "sample")
    assert links == (
        {"type": "external", "uri": VLESS, "remark": "bot_external_source:5"},
        {"type": "sub", "uri": URL, "remark": "bot_external_source:10"},
    )
    assert not assigned_links(catalog, offer_key="unknown")
    assert not assigned_links(catalog)


def test_audience_must_not_combine_trial_and_paid_access():
    catalog = Catalog(1, (row(1),))
    with pytest.raises(ValueError):
        assigned_links(catalog, offer_key="sample", trial=True)


@pytest.mark.parametrize(
    "marker",
    [
        "",
        "manual",
        "bot_external_source:0",
        "bot_external_source:01",
        "bot_external_source:-1",
        "bot_external_source:1-extra",
        " bot_external_source:1",
        "bot_external_source:1\n",
    ],
)
def test_similar_manual_marker_is_preserved_exactly(marker):
    manual = {"type": "external", "uri": PROXY, "remark": marker, "unknown": "unchanged"}
    assert not owned(manual)
    assert merge((manual,), ()) == (manual,)


def test_merge_preserves_all_manual_unknown_and_local_rows_without_reparsing_or_mutation():
    current = (
        {"type": "local", "uri": "opaque-local-key", "remark": "bot_external_source:7"},
        {"type": "external", "uri": "opaque-manual-key", "remark": "manual"},
        {"type": "sub", "uri": URL},
        {"type": "future", "value": "not understood by this bot"},
        {"type": "external", "uri": VLESS, "remark": "bot_external_source:7"},
    )
    original = deepcopy(current)
    desired = ({"type": "external", "uri": PROXY, "remark": "bot_external_source:9"},)
    result = merge(current, desired)
    assert result == current[:-1] + desired
    assert current == original
    assert all(result[index] is not current[index] for index in range(len(current) - 1))
    assert result[-1] is not desired[0]
    assert merge(result, desired) == result
    assert merge(result, ()) == current[:-1]


def test_manual_duplicate_never_becomes_owned_and_type_is_part_of_identity():
    manual = {"type": "external", "uri": PROXY, "remark": "manual"}
    desired = (
        {"type": "external", "uri": PROXY, "remark": "bot_external_source:1"},
        {"type": "sub", "uri": PROXY, "remark": "bot_external_source:2"},
    )
    result = merge((manual, manual), desired)
    assert result == (manual, manual, desired[1])
    assert merge(result, ()) == (manual, manual)


@pytest.mark.parametrize(
    "row",
    [
        {"type": "external", "uri": VLESS},
        {"type": "local", "uri": VLESS, "remark": "bot_external_source:1"},
        {"type": "external", "uri": "", "remark": "bot_external_source:1"},
        {"type": "external", "uri": VLESS, "remark": 1},
    ],
)
def test_invalid_desired_or_non_string_native_data_is_not_silently_dropped(row):
    with pytest.raises(SourceUnavailable):
        merge((), (row,))


@pytest.mark.parametrize(
    ("enabled", "offset", "trusted", "expected"),
    [
        (True, 1, True, 1),
        (True, 1, False, 0),
        (False, 1, True, 0),
        (True, 0, True, 0),
        (True, -1, True, 0),
    ],
)
def test_effective_native_feed_matches_cleanup(enabled, offset, trusted, expected):
    catalog = Catalog(2, (row(1, native_sub=True),))
    candidate = Candidate(5, "sample")
    trust = SourceTrust(native_feeds=(URL,) if trusted else ())
    rows = effective_links(
        catalog, candidate, trust, enabled=enabled, expiry=int(NOW.timestamp()) + offset, now=NOW
    )
    assert len(rows) == expected
    manual = {"type": "sub", "uri": URL}
    existing = assigned_links(catalog, offer_key="sample")
    assert merge((manual, *existing), rows) == (manual,)
