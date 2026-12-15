from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from backend.app.services.timeutil import parse_window, ramp_cap, within_window

CONFIG = {
    "sending": {"timezone": "Asia/Kolkata", "window": "10:00-17:30", "days": ["mon", "tue", "wed", "thu", "fri"]},
    "accounts": {
        "A": {"ramp": {"days_1_3": 10, "days_4_7": 20, "week_2": 30, "week_3_plus": 40}},
        "B": {"ramp": {"days_1_3": 8, "days_4_7": 12, "week_2": 18, "week_3_plus": 25, "week_4_plus": 30}},
    },
}

TZ = ZoneInfo("Asia/Kolkata")


def test_parse_window():
    assert parse_window("10:00-17:30") == (datetime(2000, 1, 1, 10, 0).time(), datetime(2000, 1, 1, 17, 30).time())


def test_within_window_inside_and_outside():
    monday_noon = datetime(2026, 12, 14, 12, 0, tzinfo=TZ)  # Monday
    monday_early = datetime(2026, 12, 14, 8, 0, tzinfo=TZ)
    saturday_noon = datetime(2026, 12, 19, 12, 0, tzinfo=TZ)

    assert within_window(CONFIG, monday_noon) is True
    assert within_window(CONFIG, monday_early) is False
    assert within_window(CONFIG, saturday_noon) is False


def test_ramp_cap_tiers():
    now = datetime(2026, 12, 20, 12, 0, tzinfo=TZ)

    def acct(days_ago):
        return SimpleNamespace(label="A", started_on=now - timedelta(days=days_ago), daily_cap_override=None)

    assert ramp_cap(acct(0), CONFIG, now) == 10
    assert ramp_cap(acct(2), CONFIG, now) == 10
    assert ramp_cap(acct(4), CONFIG, now) == 20
    assert ramp_cap(acct(9), CONFIG, now) == 30
    assert ramp_cap(acct(20), CONFIG, now) == 40


def test_ramp_cap_override_and_unstarted():
    now = datetime(2026, 12, 20, 12, 0, tzinfo=TZ)
    override = SimpleNamespace(label="A", started_on=None, daily_cap_override=7)
    assert ramp_cap(override, CONFIG, now) == 7

    unstarted = SimpleNamespace(label="A", started_on=None, daily_cap_override=None)
    assert ramp_cap(unstarted, CONFIG, now) == 10
