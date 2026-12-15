"""How the Trips total relates to the Charges total (#99, #100).

With the price of the energy in the battery (blend.py) the money adds up:

    charged = used on trips + lost while parked + change in the value of what is in the battery + the rest

The value of the battery is its level × capacity × the price of its energy at that moment. The rest is what no charge
Mate knows the price of paid for: a rise Mate did not see, a charge without a cost, a plug-in hybrid's own energy, and
rounding of the battery level (1 % is about 0.6–0.8 kWh).
"""
from __future__ import annotations

from datetime import datetime

from . import activity, blend, costs, recorder


def _value(vid: int, book, pts: list[tuple[str, float]], at: str, capacity: float) -> float | None:
    level = blend.level_before(pts, at)
    if level is None:
        level = pts[0][1]  # before the first reading: the first level we know
    price = book.battery(vid, at)[0]
    return None if price is None else level / 100 * capacity * price


def balance(conn, vid: int, book, tariff: dict, frm: str | None, to: str | None, now_iso: str,
            charged: float | None) -> dict | None:
    """The sums behind one period of the Trips page, or None when they cannot be worked out (no capacity, no level, no
    price)."""
    capacity = recorder.battery_kwh(conn, vid)
    pts = sorted(blend.soc_points(conn, vid) + [(r["started_at"], r["start_soc"]) for r in conn.execute(
        "SELECT started_at, start_soc FROM charges WHERE vehicle_id=? AND start_soc IS NOT NULL", (vid,))])
    if charged is None or not capacity or not pts:
        return None
    where = ["vehicle_id=?", "ended_at IS NOT NULL"]
    args: list = [vid]
    if frm:
        where.append("COALESCE(started_at, ended_at) >= ?")
        args.append(frm)
    if to:
        where.append("COALESCE(started_at, ended_at) < ?")
        args.append(to)
    used = 0.0
    for row in conn.execute(f"SELECT * FROM trips WHERE {' AND '.join(where)}", args):
        t = dict(row)
        trip_tariff, fuel, _ = book.trip(vid, t)
        used += costs.trip_cost(t, trip_tariff, fuel)["electric_cost"] or 0.0
    lo, hi = frm or pts[0][0], to or now_iso
    parked = 0.0
    if datetime.fromisoformat(hi) > datetime.fromisoformat(lo):
        parked = activity.parked_loss(conn, vid, lo, hi, 6.0, capacity, tariff)["aggregates"]["cost"] or 0.0
    start, end = _value(vid, book, pts, lo, capacity), _value(vid, book, pts, hi, capacity)
    if start is None or end is None:
        return None
    change = end - start
    return {"charged": round(charged, 2), "trips": round(used, 2), "parked": round(parked, 2),
            "battery": round(change, 2), "rest": round(charged - used - parked - change, 2)}
