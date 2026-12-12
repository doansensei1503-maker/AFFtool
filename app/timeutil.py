"""Time utilities - ONE convention for the whole app.

Storage:  UTC ISO-8601 with explicit offset ("2026-12-12T05:00:00+00:00").
Display:  Asia/Ho_Chi_Minh (UTC+7).
Windows:  [start, end) half-open, converted from VN local boundaries to UTC
          BEFORE querying. Legacy naive timestamps are treated as UTC.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7))
UTC = timezone.utc


def now_dt() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    """UTC ISO string with offset - the only format we write."""
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def now_iso() -> str:
    return iso(now_dt())


def parse_ts(value) -> datetime | None:
    """Parse a stored timestamp. Naive values are assumed UTC (legacy)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value).strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            # tolerate "YYYY-MM-DD HH:MM:SS"
            try:
                dt = datetime.fromisoformat(s.replace(" ", "T"))
            except ValueError:
                return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def parse_date(value) -> date | None:
    """Parse 'YYYY-MM-DD' (used by calendar/custom ranges)."""
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def vn_day_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=VN_TZ)


def vn_week_start(d: date) -> datetime:
    return vn_day_start(d - timedelta(days=d.weekday()))


def vn_month_start(d: date) -> datetime:
    return vn_day_start(d.replace(day=1))


def period_window(period: str, now: datetime | None = None) -> tuple[str, str]:
    """(start_utc_iso, end_utc_iso) for an open-ended named period.

    day/week/month start at the VN boundary and run to 'infinity'
    (represented by a far-future UTC timestamp) so `ts < end` always works.
    All returned values are UTC stamps comparable with stored data.
    """
    now = (now or now_dt()).astimezone(VN_TZ)
    today = now.date()
    if period == "day":
        start = vn_day_start(today)
    elif period == "week":
        start = vn_week_start(today)
    elif period == "month":
        start = vn_month_start(today)
    else:
        start = datetime(1970, 1, 1, tzinfo=UTC)
    return iso(start), "9999-12-31T23:59:59+00:00"


def resolve_period(period: str | None, now: datetime | None = None) -> tuple[str, str]:
    """Resolve 'day|week|month|all' or 'YYYY-MM-DD..YYYY-MM-DD' into UTC bounds.

    Raises ValueError for an invalid custom range (callers return HTTP 400)
    instead of silently falling back to all-time.
    """
    period = (period or "all").strip()
    if ".." in period:
        a, b = period.split("..", 1)
        d1, d2 = parse_date(a), parse_date(b)
        if not d1 or not d2:
            raise ValueError("khoảng ngày không hợp lệ (định dạng YYYY-MM-DD..YYYY-MM-DD)")
        if d2 < d1:
            raise ValueError("ngày kết thúc phải sau ngày bắt đầu")
        return iso(vn_day_start(d1)), iso(vn_day_start(d2) + timedelta(days=1))
    if period in ("day", "week", "month"):
        return period_window(period, now)
    if period in ("", "all"):
        return iso(datetime(1970, 1, 1, tzinfo=UTC)), "9999-12-31T23:59:59+00:00"
    # Unknown filter names must FAIL LOUDLY: silently showing all-time data
    # while the user thinks they filtered is a reporting lie.
    raise ValueError("period không hợp lệ (day|week|month|all|YYYY-MM-DD..YYYY-MM-DD)")


def previous_window(period: str, now: datetime | None = None) -> tuple[str, str] | None:
    """The fully-elapsed window BEFORE the current named period.

    'day' -> yesterday (VN), 'week' -> last Mon-Sun, 'month' -> last month.
    Returns None for custom ranges / all-time (no meaningful comparison).
    """
    now = (now or now_dt()).astimezone(VN_TZ)
    today = now.date()
    if period == "day":
        start = vn_day_start(today - timedelta(days=1))
        return iso(start), iso(start + timedelta(days=1))
    if period == "week":
        monday = vn_week_start(today) - timedelta(days=7)
        return iso(monday), iso(monday + timedelta(days=7))
    if period == "month":
        first_this = vn_month_start(today)
        prev_last = first_this - timedelta(days=1)
        return iso(vn_month_start(prev_last)), iso(first_this)
    return None


def overlap_minutes(start_a, end_a, start_b, end_b) -> float:
    """Minutes of [start_a,end_a) overlapping [start_b,end_b). 0 when disjoint."""
    a1, a2 = parse_ts(start_a), parse_ts(end_a)
    b1, b2 = parse_ts(start_b), parse_ts(end_b)
    if not all((a1, a2, b1, b2)):
        return 0.0
    lo, hi = max(a1, b1), min(a2, b2)
    return max((hi - lo).total_seconds() / 60.0, 0.0)
