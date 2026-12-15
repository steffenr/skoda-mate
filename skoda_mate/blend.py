"""The price of the energy in the battery (#100): what one kWh that is in the battery cost, per car and over time.

Every priced charge blends its own rate into the price of what is already in the battery, weighted by the battery level:

    p' = (start_soc · p + (end_soc − start_soc) · rate) / end_soc,   rate = what the charge cost ÷ kWh that reached the battery

So a DC stop raises the price of the trips after it, a solar charge lowers it, cheaper home times count by when the
energy was bought, and charging losses sit inside the price (paid per wall kWh, used per battery kWh). Driving never
moves the price. A charge with no known cost leaves it as it is; a charge that cost 0 € moves it (zero is a price).
On a car with a fuel tank, a trip that ends with more charge than it started with adds that rise at 0 €: the engine or
recuperation made it, and the fuel already paid for it. Before the first priced charge the battery holds energy at the
home price of the moment, plus charging losses, so imported trip history keeps a cost.

Like every cost in Mate this is computed on read from the charges as they are now, nothing is stored: a corrected charge
price changes the trips after it. The steps are built once per car and request inside `pricing.Book`.
"""
from __future__ import annotations

from bisect import bisect_right

from . import costs, places, profile, recorder


def efficiency(conn, vid: int) -> float:
    """Battery kWh per wall kWh: measured over the car's real charges, else the default."""
    return recorder.measured_efficiency(conn, vid) or recorder.DEFAULT_EFFICIENCY


def _soc_points(conn, vid: int) -> list[tuple[str, float]]:
    """Every known battery level with its time, oldest first: trip starts and ends, charge ends."""
    pts: list[tuple[str, float]] = []
    for r in conn.execute("SELECT started_at, ended_at, start_soc, end_soc FROM trips WHERE vehicle_id=?", (vid,)):
        if r["started_at"] and r["start_soc"] is not None:
            pts.append((r["started_at"], r["start_soc"]))
        if r["ended_at"] and r["end_soc"] is not None:
            pts.append((r["ended_at"], r["end_soc"]))
    for r in conn.execute("SELECT ended_at, end_soc FROM charges WHERE vehicle_id=? AND ended_at IS NOT NULL "
                          "AND end_soc IS NOT NULL", (vid,)):
        pts.append((r["ended_at"], r["end_soc"]))
    pts.sort()
    return pts


def _level_before(pts: list[tuple[str, float]], at: str) -> float | None:
    i = bisect_right(pts, (at, float("inf")))
    return pts[i - 1][1] if i else None


def steps(conn, vid: int, book) -> list[dict]:
    """The price after each event that moved it, oldest first: {at, price, charge_id, charge_at}."""
    capacity = recorder.battery_kwh(conn, vid)
    eff = efficiency(conn, vid)
    has_fuel = profile.load(conn, vid).has_fuel
    by_id = {p["id"]: p for p in places.list_places(conn)}
    pts = _soc_points(conn, vid)
    events: list[tuple[str, int, dict]] = []
    for r in conn.execute("SELECT * FROM charges WHERE vehicle_id=? AND ended_at IS NOT NULL", (vid,)):
        events.append((r["ended_at"], 0, dict(r)))
    if has_fuel:  # a rise during a drive was made by the engine or by recuperation, not bought
        for r in conn.execute("SELECT started_at, ended_at, start_soc, end_soc FROM trips WHERE vehicle_id=? "
                              "AND ended_at IS NOT NULL AND end_soc > start_soc AND COALESCE(public_soc_gained, 0) = 0",
                              (vid,)):
            events.append((r["ended_at"], 1, dict(r)))
    events.sort(key=lambda e: (e[0], e[1]))
    price: float | None = None
    last = {"charge_id": None, "charge_at": None}
    out: list[dict] = []
    for at, kind, row in events:
        if kind == 1:
            if price is None:
                continue
            start, end = row["start_soc"], row["end_soc"]
            price = start * price / end  # the rise enters at 0 €
            out.append({"at": at, "price": price, **last})
            continue
        start_at = row["started_at"]
        place = book.place_at(by_id.get(row.get("geofence_id")), start_at)
        cost = costs.charge_cost(row, book.tariff_at(start_at), place)["amount"]
        start = row["start_soc"] if row["start_soc"] is not None else _level_before(pts, start_at)
        gained = _gained(conn, row, capacity, eff)
        battery = row["energy_battery_kwh"] or (gained * capacity / 100 if gained and capacity else None) \
            or ((row["energy_kwh"] or 0) * eff) or None
        if cost is None or not battery or battery <= 0 or not gained or gained <= 0:
            continue  # nothing known to blend in: the price stays as it is
        rate = cost / battery
        if price is None:
            home = book.tariff_at(start_at).get("home_kwh")
            price = home / eff if home is not None else rate  # what was in the battery before the first priced charge
        if start is None or start < 0:
            price = rate  # the level before is unknown: the charge sets the price
        else:
            end = start + gained
            price = (start * price + gained * rate) / end if end > 0 else rate
        last = {"charge_id": row["id"], "charge_at": start_at}
        out.append({"at": at, "price": price, **last})
    return out


def _gained(conn, row: dict, capacity: float | None, eff: float) -> float | None:
    """Battery-level points one charge added: end − start, else what a trip export says, else its energy."""
    if row["start_soc"] is not None and row["end_soc"] is not None:
        return row["end_soc"] - row["start_soc"]
    if row.get("source") == "import-trip":
        g = conn.execute("SELECT public_soc_gained FROM trips WHERE vehicle_id=? AND started_at=?",
                         (row["vehicle_id"], row["started_at"])).fetchone()
        if g and g["public_soc_gained"]:
            return g["public_soc_gained"]
    battery = row["energy_battery_kwh"] or ((row["energy_kwh"] or 0) * eff)
    return battery / capacity * 100 if battery and capacity else None


def price_at(series: list[dict], at: str | None) -> dict | None:
    """The step in effect at `at`: the last one at or before it, None before the first."""
    if not series or at is None:
        return None
    i = bisect_right(series, at, key=lambda s: s["at"])
    return series[i - 1] if i else None
