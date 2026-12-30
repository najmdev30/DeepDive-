"""Competition periods: today / week / month / year, all in UTC."""
from __future__ import annotations

from datetime import datetime, timedelta

PERIODS = ("today", "week", "month", "year", "all")


def day_key(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def week_key(dt: datetime) -> str:
    iso = dt.isocalendar()
    return "%04d-W%02d" % (iso[0], iso[1])


def month_key(dt: datetime) -> str:
    return dt.strftime("%Y-%m")


def year_key(dt: datetime) -> str:
    return dt.strftime("%Y")


def keys_for(dt: datetime) -> dict[str, str]:
    return {
        "today": day_key(dt),
        "week": week_key(dt),
        "month": month_key(dt),
        "year": year_key(dt),
        "all": "all",
    }


def current_key(period: str, now: datetime) -> str:
    return keys_for(now)[period if period in PERIODS else "all"]


def period_bounds(period: str, now: datetime) -> tuple[datetime, datetime]:
    """Start/end (naive UTC) of the period that contains `now`."""
    if period == "today":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)
    if period == "week":
        start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=7)
    if period == "month":
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        nxt = (start + timedelta(days=32)).replace(day=1)
        return start, nxt
    if period == "year":
        start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        return start, start.replace(year=start.year + 1)
    return datetime(2000, 1, 1), now + timedelta(days=3650)


def previous_key(period: str, now: datetime) -> str:
    """The key of the period just before the current one."""
    if period == "today":
        return day_key(now - timedelta(days=1))
    if period == "week":
        return week_key(now - timedelta(days=7))
    if period == "month":
        return month_key((now.replace(day=1) - timedelta(days=1)))
    if period == "year":
        return year_key(now.replace(year=now.year - 1, month=6))
    return "all"
