"""One current stable stage, with no catch-up or implicit interval reordering."""

from dataclasses import replace
from datetime import timedelta

import pytest

from sui_bot.reminders.models import Kind, Observation, Policy, QueueItem, Stage, Target
from tests.trial_fixtures import NOW


def target(**changes):
    return replace(
        Target("example", 10, 100, Kind.PAID, "Full example name", "Example", 1), **changes
    )


@pytest.mark.parametrize(
    "remaining,expected",
    [
        (259201, None),
        (259200, Stage.FIRST),
        (172801, Stage.FIRST),
        (172800, Stage.SECOND),
        (86401, Stage.SECOND),
        (86400, Stage.THIRD),
        (43201, Stage.THIRD),
        (43200, Stage.FOURTH),
        (1, Stage.FOURTH),
        (0, Stage.EXPIRED),
        (-1, Stage.EXPIRED),
    ],
)
def test_default_schedule_selects_only_current_stage(remaining, expected):
    assert Policy().stage(int(NOW.timestamp()) + remaining, now=NOW) == expected


def test_no_expiry_never_receives_any_stage_and_naive_time_is_rejected():
    for expiry in (0, -1):
        assert Policy().stage(expiry, now=NOW) is None
    with pytest.raises(ValueError, match="timezone"):
        Policy().stage(1, now=NOW.replace(tzinfo=None))


def test_fractional_time_and_timezone_do_not_round_into_an_earlier_stage():
    expiry = int(NOW.timestamp()) + 86400
    assert Policy().stage(expiry, now=NOW - timedelta(microseconds=1)) == Stage.SECOND
    assert Policy().stage(expiry, now=NOW + timedelta(microseconds=1)) == Stage.THIRD
    assert Policy().stage(expiry, now=NOW.astimezone()) == Stage.THIRD


@pytest.mark.parametrize(
    "values",
    [
        {"paid": 1},
        {"trial": "yes"},
        {"intervals": (3, 2, 1)},
        {"intervals": [4, 3, 2, 1]},
        {"intervals": (3, 3, 2, 1)},
        {"intervals": (3, 4, 2, 1)},
        {"intervals": (4, 3, 2, 0)},
        {"intervals": (4, 3, 2, True)},
        {"intervals": (2**63, 3, 2, 1)},
        {"intervals": (4, 3, 2, 1.0)},
        {"enabled": (True, True)},
        {"enabled": (True, True, True, 0)},
    ],
)
def test_bad_schedule_is_rejected_without_sorting_or_coercion(values):
    with pytest.raises(ValueError):
        Policy(**values)


def test_disabled_stages_and_custom_intervals_keep_their_stable_identity():
    expiry = int(NOW.timestamp()) + 50
    policy = Policy(intervals=(120, 90, 60, 30), enabled=(True, False, False, True))
    assert policy.stage(expiry, now=NOW) == Stage.FIRST
    assert replace(policy, enabled=(False,) * 4).stage(expiry, now=NOW) is None
    assert replace(policy, enabled=(False,) * 4).stage(1, now=NOW) == Stage.EXPIRED


def test_changed_expiry_or_owner_opens_new_cycle_but_display_and_schedule_do_not():
    item = QueueItem(target(), Stage.SECOND)
    assert len(item.reference) == 64
    assert (
        QueueItem(replace(item.target, name="Renamed", tariff="Renamed"), item.stage).reference
        == item.reference
    )
    assert QueueItem(replace(item.target, kind=Kind.TRIAL), item.stage).reference == item.reference
    for change in (
        {"expiry": 2},
        {"telegram_id": 101},
        {"client_id": 11},
        {"panel_key": "another"},
    ):
        assert QueueItem(replace(item.target, **change), item.stage).reference != item.reference
    assert replace(item, stage=Stage.THIRD).reference != item.reference
    assert replace(item, informational=True).reference == item.reference


def test_type_switches_and_paid_trial_suppression_are_independent():
    expiry = int(NOW.timestamp()) + 10
    paid = target(expiry=expiry)
    trial = target(client_id=11, kind=Kind.TRIAL, expiry=expiry)
    observation = Observation(NOW, (trial, paid), frozenset({100}))
    assert [row.target.kind for row in observation.candidates(Policy())] == [Kind.PAID]
    assert observation.candidates(Policy(paid=False)) == ()
    expiry_observation = replace(observation, observed_at=NOW + timedelta(seconds=10))
    rows = expiry_observation.candidates(Policy(paid=False))
    assert len(rows) == 1
    assert rows[0].informational
    assert rows[0].stage == Stage.EXPIRED
    assert expiry_observation.candidates(Policy(paid=False, trial=False)) == ()


def test_queue_sorts_by_expiry_then_full_name_without_truncating():
    expiry = int(NOW.timestamp()) + 10
    long_name = "Example " * 100
    observation = Observation(
        NOW,
        (
            target(client_id=12, expiry=expiry + 1),
            target(client_id=11, expiry=expiry, name=long_name),
            target(expiry=expiry, name="A"),
        ),
        frozenset(),
    )
    rows = observation.candidates(Policy())
    assert [row.target.client_id for row in rows] == [10, 11, 12]
    assert rows[1].target.name == long_name
    assert long_name not in repr(rows)
