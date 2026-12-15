"""Manual access with the agreed markers is identical; old trials are not imported."""

import pytest

from sui_bot.subscriptions.markers import paid_markers

PLANS = {"sample_demo": "sample", "sample": "sample", "hidden_old": "hidden"}


@pytest.mark.parametrize("prefix", ["", "MANUAL=1 MANUAL_ID=10 ", "Created by an administrator "])
def test_recognized_manual_or_bought_access_needs_no_creation_or_payment_evidence(prefix):
    value = paid_markers(
        prefix + "TGID=100 @example PLAN=sample_demo PERIOD=month PERIOD_DAYS=30", PLANS
    )
    assert value.telegram_id == 100
    assert value.offer_key == "sample"
    assert value.period_key == "month"
    assert value.period_days == 30
    assert "100" not in repr(value)


def test_older_paid_access_does_not_need_optional_period_markers():
    value = paid_markers("TGID=100 PLAN=sample_demo", PLANS)
    assert value.offer_key == "sample"
    assert value.period_key is value.period_days is None


def test_configured_hidden_historical_offer_is_still_recognized():
    assert paid_markers("TGID=100 PLAN=hidden_old", PLANS).offer_key == "hidden"


@pytest.mark.parametrize(
    "desc",
    [
        "",
        "Notes only",
        "TGID=100",
        "PLAN=sample_demo",
        "TGID=0 PLAN=sample_demo",
        "TGID=-100 PLAN=sample_demo",
        "TGID=1.0 PLAN=sample_demo",
        "TGID=１００ PLAN=sample_demo",
        "TGID=100, PLAN=sample_demo",
        "XTGID=100 PLAN=sample_demo",
        "TGID=100 PLAN=unknown",
        "TGID=100 PLAN=sample_demo TGID=200",
        "TGID=100 TGID=100 PLAN=sample_demo",
        "TGID=100 PLAN=sample_demo PLAN=sample",
        "TGID=100 PLAN=sample_demo PERIOD=",
        "TGID=100 PLAN=sample_demo PERIOD=month PERIOD=month",
        "TGID=100 PLAN=sample_demo PERIOD_DAYS=1.5",
        "TGID=100 PLAN=sample_demo PERIOD_DAYS=-1",
        "TGID=100 PLAN=sample_demo PERIOD_DAYS=1 PERIOD_DAYS=2",
        "TGID=100 PLAN=sample_demo PERIOD=bad/value",
        "TGID=100 PLAN=sample_demo TEST",
        "TGID=100 PLAN=test_demo TEST",
        "TGID=100 PLAN=test_demo",
        "TGID=100 PLAN=sample_demo PERIOD_DAYS=" + "9" * 20,
        "TGID=" + "9" * 20 + " PLAN=sample_demo",
    ],
)
def test_unrecognized_invalid_ambiguous_or_old_trial_description_is_not_paid_access(desc):
    assert paid_markers(desc, PLANS) is None


def test_username_and_arbitrary_notes_do_not_change_marker_ownership():
    first = paid_markers("TGID=100 @old_name PLAN=sample", PLANS)
    second = paid_markers("TGID=100 PLAN=sample @new_name TESTING note", PLANS)
    assert first == second


def test_zero_day_period_is_preserved_instead_of_inventing_a_duration():
    value = paid_markers("TGID=100 PLAN=sample PERIOD_DAYS=0", PLANS)
    assert value.period_days == 0


def test_plan_alias_is_exact_and_never_guessed_by_splitting_underscores():
    assert paid_markers("TGID=100 PLAN=sample_extra_demo", PLANS) is None
    assert (
        paid_markers(
            "TGID=100 PLAN=sample_extra_demo", {"sample_extra_demo": "sample_extra"}
        ).offer_key
        == "sample_extra"
    )
