"""A cheaper home price at set times of the week (off-peak, issue #94), for home charges that evcc does not meter.

One configuration is a time zone and up to seven windows, each with its weekdays, a start, an end and a price per kWh;
outside every window the home price applies. A window belongs to the day it starts on: one that ends at or before its
start runs past midnight, and one whose start equals its end lasts a whole day. Windows may not overlap, so every moment
has one price. A charge is split by the share of its time inside each window (constant power assumed); the energy is not
measured per window. Which configuration applied when is `pricing`'s business (`offpeak_history`), like every price.
"""
from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import messages

MAX_WINDOWS = 7
DAY_MIN = 24 * 60
WEEK_MIN = 7 * DAY_MIN
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _minutes(value) -> int:
    m = _HHMM.match(str(value or ""))
    if m is None:
        raise ValueError(messages.OFFPEAK_WINDOW)
    return int(m.group(1)) * 60 + int(m.group(2))


def _length(start: int, end: int) -> int:
    """Minutes from start to end; an end at or before the start is on the next day, an equal end a whole day later."""
    return (end - start) % DAY_MIN or DAY_MIN


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        raise ValueError(messages.OFFPEAK_TIME_ZONE(name=name)) from None


def clean(raw) -> dict | None:
    """Validate the dashboard's input -> the stored configuration, or None for "no cheaper times" (no windows).
    Raises ValueError with a message the dashboard can show."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("windows"), list):
        raise ValueError(messages.OFFPEAK_WINDOW)
    if not raw["windows"]:
        return None
    if len(raw["windows"]) > MAX_WINDOWS:
        raise ValueError(messages.OFFPEAK_WINDOW)
    tz = str(raw.get("tz") or "").strip()
    zone(tz)
    windows = []
    for w in raw["windows"]:
        if not isinstance(w, dict) or not isinstance(w.get("days"), list):
            raise ValueError(messages.OFFPEAK_WINDOW)
        days = sorted({int(d) for d in w["days"] if isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6})
        if not days or len(days) != len(w["days"]):
            raise ValueError(messages.OFFPEAK_WINDOW)
        start, end = _minutes(w.get("from")), _minutes(w.get("to"))
        raw_price = w.get("price")
        if isinstance(raw_price, bool) or not isinstance(raw_price, (int, float, str)):
            raise ValueError(messages.OFFPEAK_WINDOW)
        try:
            price = float(raw_price)
        except ValueError:
            raise ValueError(messages.OFFPEAK_WINDOW) from None
        if not 0 <= price <= 1000:  # NaN fails this too
            raise ValueError(messages.OFFPEAK_WINDOW)
        windows.append({"days": days, "from": f"{start // 60:02d}:{start % 60:02d}",
                        "to": f"{end // 60:02d}:{end % 60:02d}", "price": price})
    _no_overlap(windows)
    return {"tz": tz, "windows": windows}


def _no_overlap(windows: list[dict]) -> None:
    """Every moment of the week has one price: two windows sharing a minute are refused."""
    spans = []
    for w in windows:
        start, end = _minutes(w["from"]), _minutes(w["to"])
        for d in w["days"]:
            a = d * DAY_MIN + start
            b = a + _length(start, end)
            spans += [(a, min(b, WEEK_MIN))] + ([(0, b - WEEK_MIN)] if b > WEEK_MIN else [])  # Sunday into Monday
    spans.sort()
    for (_, b1), (a2, _) in zip(spans, spans[1:], strict=False):
        if a2 < b1:
            raise ValueError(messages.OFFPEAK_OVERLAP)


def _windows_on(day: date, conf: dict, tz: ZoneInfo):
    """The windows starting on a local `day`, as (start, end, price) in UTC."""
    for w in conf["windows"]:
        if day.weekday() not in w["days"]:
            continue
        start, end = _minutes(w["from"]), _minutes(w["to"])
        a = datetime.combine(day, time(start // 60, start % 60), tzinfo=tz)
        last = day + timedelta(days=1 if end <= start else 0)
        b = datetime.combine(last, time(end // 60, end % 60), tzinfo=tz)
        yield a.astimezone(UTC), b.astimezone(UTC), w["price"]


def shares(start: datetime, end: datetime | None, conf: dict) -> list[tuple[float, float]]:
    """[(share of the charge, window price)] for each window price the charge touched; the rest is the home price.
    Without a usable end (still open, or no duration) the charge counts at its start. Empty: no window touched."""
    tz = zone(conf["tz"])
    point = end is None or end <= start
    stop = start + timedelta(seconds=1) if point else end
    assert stop is not None
    total = (stop - start).total_seconds()
    seconds: dict[float, float] = {}
    day = start.astimezone(tz).date() - timedelta(days=1)  # yesterday's window may run into today
    while day <= stop.astimezone(tz).date():
        for a, b, price in _windows_on(day, conf, tz):
            inside = (min(b, stop) - max(a, start)).total_seconds()
            if inside > 0:
                seconds[price] = seconds.get(price, 0.0) + inside
        day += timedelta(days=1)
    return [(min(s / total, 1.0), price) for price, s in seconds.items()]
