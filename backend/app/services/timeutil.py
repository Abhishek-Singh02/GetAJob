"""Time-window and daily-cap helpers for the sender."""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

DAY_ABBR = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _tz(config: dict) -> ZoneInfo:
    name = (config.get("sending") or {}).get("timezone", "Asia/Kolkata")
    return ZoneInfo(name)


def now_local(config: dict) -> datetime:
    return datetime.now(_tz(config))


def parse_window(window: str) -> tuple[time, time]:
    start_s, end_s = window.split("-")
    sh, sm = [int(x) for x in start_s.split(":")]
    eh, em = [int(x) for x in end_s.split(":")]
    return time(sh, sm), time(eh, em)


def within_window(config: dict, now: datetime | None = None) -> bool:
    sending = config.get("sending") or {}
    now = now or now_local(config)
    days = [d.lower() for d in sending.get("days", [])]
    if days and DAY_ABBR[now.weekday()] not in days:
        return False
    start, end = parse_window(sending.get("window", "00:00-23:59"))
    return start <= now.time() <= end


def ramp_cap(account, config: dict, today: datetime | None = None) -> int:
    """
    Compute today's send cap for an account from its ramp schedule.
    Falls back to daily_cap_override when set.
    """
    if getattr(account, "daily_cap_override", None):
        return int(account.daily_cap_override)

    cfg = (config.get("accounts") or {}).get(account.label, {})
    ramp = cfg.get("ramp", {})

    if not account.started_on:
        # Not started yet: use the first ramp tier.
        first_key = next(iter(ramp), None)
        return int(ramp.get(first_key, 0)) if first_key else 0

    started = account.started_on
    if started.tzinfo is None:
        started = started.replace(tzinfo=_tz(config))
    today = today or now_local(config)
    days = (today.date() - started.date()).days + 1

    if days <= 3:
        key = "days_1_3"
    elif days <= 7:
        key = "days_4_7"
    elif days <= 14:
        key = "week_2"
    elif days <= 21:
        key = "week_3_plus"
    else:
        key = "week_4_plus" if "week_4_plus" in ramp else "week_3_plus"

    return int(ramp.get(key, ramp.get("week_3_plus", 0)))
