"""Which price applied when. Costs are still computed on read; this module only answers the price part."""
from __future__ import annotations

import json
from datetime import UTC, datetime

from .store import get_setting, set_setting

ELECTRIC_KINDS = ("home_kwh", "public_ac_kwh", "public_dc_kwh")
KINDS = (*ELECTRIC_KINDS, "fuel")
EPOCH = "1970-01-01T00:00:00+00:00"


def canonical(value: str) -> str:
    """One spelling for every instant: UTC, whole seconds, +00:00. A naive value means UTC."""
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).replace(microsecond=0).isoformat()


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def record(conn, kind: str, price: float | None, at: str | None = None, vehicle_id: int | None = None) -> int:
    """Write one point. The same instant twice (in any spelling) updates the point instead of duplicating it."""
    at = canonical(at or _now())
    row = conn.execute("SELECT id FROM price_history WHERE kind=? AND vehicle_id IS ? AND valid_from=?",
                       (kind, vehicle_id, at)).fetchone()
    if row is not None:
        conn.execute("UPDATE price_history SET price=? WHERE id=?", (price, row["id"]))
        conn.commit()
        return row["id"]
    cur = conn.execute("INSERT INTO price_history(vehicle_id, kind, price, valid_from) VALUES(?,?,?,?)",
                       (vehicle_id, kind, price, at))
    conn.commit()
    return cur.lastrowid


def history(conn, kind: str | None = None, vehicle_id: int | None = None) -> list[dict]:
    """Every point, oldest first. Both filters are optional; `vehicle_id` filters one car's series."""
    sql: str = "SELECT * FROM price_history WHERE 1=1"
    args: list[object] = []
    if kind is not None:
        sql += " AND kind=?"
        args.append(kind)
    if vehicle_id is not None:
        sql += " AND vehicle_id=?"
        args.append(vehicle_id)
    return [dict(r) for r in conn.execute(sql + " ORDER BY valid_from", args)]


def effective(conn, kind: str, at: str | None = None, vehicle_id: int | None = None,
              current: float | None = None) -> tuple[float | None, str]:
    """The price in effect at `at` (default now) and where it came from: history | current | none.

    Before the first point the first point applies, so a database migrated at EPOCH keeps its old figures. With no
    points at all the current flat value is the answer, and without one the price is unknown, never 0."""
    rows = conn.execute("SELECT valid_from, price FROM price_history WHERE kind=? AND vehicle_id IS ? ORDER BY valid_from",
                        (kind, vehicle_id)).fetchall()
    if not rows:
        return (current, "current") if current is not None else (None, "none")
    return _pick(rows, at)["price"], "history"


def _pick(rows, at: str | None):
    """The point in effect at `at` (default now) among points sorted by valid_from; before the first, the first."""
    stamp = canonical(at or _now())
    chosen = rows[0]
    for row in rows:
        if row["valid_from"] <= stamp:
            chosen = row
        else:
            break
    return chosen


def ensure(conn, tariff: dict) -> None:
    """Seed one point at EPOCH per series that has none, so an upgrade never changes a figure."""
    for kind in ELECTRIC_KINDS:
        price = tariff.get(kind)
        if price is None:
            continue
        if conn.execute("SELECT 1 FROM price_history WHERE kind=? AND vehicle_id IS NULL", (kind,)).fetchone():
            continue
        record(conn, kind, float(price), at=EPOCH)
    for row in conn.execute("SELECT id, fuel_price FROM vehicles WHERE fuel_price IS NOT NULL"):
        if conn.execute("SELECT 1 FROM price_history WHERE kind='fuel' AND vehicle_id=?", (row["id"],)).fetchone():
            continue
        record(conn, "fuel", row["fuel_price"], at=EPOCH, vehicle_id=row["id"])
    ensure_places(conn)


class Book:
    """The prices for one request. Each event is priced at its own timestamp; series are read once and cached."""

    def __init__(self, conn, tariff: dict):
        self.conn = conn
        self.tariff = dict(tariff)
        self._rows: dict[tuple[str, int | None], list[dict]] = {}
        self._places: dict[int, list[dict]] = {}
        self._offpeak: list[dict] | None = None
        self._blend: dict[int, tuple[list[dict], float]] = {}

    def _series(self, kind: str, vehicle_id: int | None) -> list[dict]:
        key = (kind, vehicle_id)
        if key not in self._rows:
            self._rows[key] = [dict(r) for r in self.conn.execute(
                "SELECT valid_from, price FROM price_history WHERE kind=? AND vehicle_id IS ? ORDER BY valid_from",
                (kind, vehicle_id))]
        return self._rows[key]

    def _current(self, kind: str, vehicle_id: int | None) -> float | None:
        if kind == "fuel":
            if vehicle_id is None:
                return None
            row = self.conn.execute("SELECT fuel_price FROM vehicles WHERE id=?", (vehicle_id,)).fetchone()
            return row["fuel_price"] if row is not None else None
        return self.tariff.get(kind)

    def effective(self, kind: str, at: str | None = None, vehicle_id: int | None = None) -> tuple[float | None, str]:
        rows = self._series(kind, vehicle_id)
        if not rows:
            current = self._current(kind, vehicle_id)
            return (current, "current") if current is not None else (None, "none")
        return _pick(rows, at)["price"], "history"

    def point(self, kind: str, at: str | None = None, vehicle_id: int | None = None) -> dict | None:
        rows = self._series(kind, vehicle_id)
        return dict(_pick(rows, at)) if rows else None

    def place_at(self, place: dict | None, at: str | None) -> dict | None:
        """The place with the rate in effect at `at`; a place without points keeps its stored rate."""
        if place is None:
            return None
        if place["id"] not in self._places:
            self._places[place["id"]] = place_history(self.conn, place["id"])
        rows = self._places[place["id"]]
        return {**place, **place_rate(_pick(rows, at))} if rows else place

    def tariff_at(self, at: str | None) -> dict:
        out = dict(self.tariff)
        for kind in ELECTRIC_KINDS:
            value, _ = self.effective(kind, at)
            if value is not None:
                out[kind] = value
        if self._offpeak is None:
            self._offpeak = offpeak_history(self.conn)
        window = offpeak_pick(self._offpeak, at)
        if window is not None:  # only then: without cheaper times the tariff is exactly what it always was
            out["home_offpeak"] = window
        return out

    def fuel_at(self, vid: int, at: str | None) -> float | None:
        return self.effective("fuel", at, vehicle_id=vid)[0]

    def battery(self, vid: int, at: str | None) -> tuple[float | None, dict]:
        """What one kWh in the car's battery cost at `at` (blend.py) and where that came from:
        {"electric": "charges", "charge_at": …} after a priced charge, else the home price of `at` plus charging losses
        ({"electric": "home"}), else {"electric": "none"}."""
        from . import blend  # costs imports this module, and blend needs costs

        if vid not in self._blend:
            self._blend[vid] = (blend.steps(self.conn, vid, self), blend.efficiency(self.conn, vid))
        series, eff = self._blend[vid]
        step = blend.price_at(series, at)
        if step is not None:
            return step["price"], {"electric": "charges", "charge_at": step["charge_at"]}
        home = self.effective("home_kwh", at)[0]
        if home is None:
            return None, {"electric": "none"}
        return home / eff, {"electric": "home"}

    def trip(self, vid: int, trip: dict) -> tuple[dict, float | None, dict]:
        """The tariff and fuel price for one trip, plus where each part came from. `tariff["home_kwh"]` carries the
        trip's electric price: the price of the energy in the battery at the trip's start (`battery`), or the price
        typed on the trip."""
        at = trip.get("started_at") or trip.get("ended_at")
        tariff = self.tariff_at(at)
        if trip.get("electric_price_manual") is not None:
            tariff["home_kwh"], electric = trip["electric_price_manual"], {"electric": "manual"}
        else:
            tariff["home_kwh"], electric = self.battery(vid, at)
        fuel, fuel_from = self.effective("fuel", at, vehicle_id=vid)
        if trip.get("fuel_price_manual") is not None:
            fuel, fuel_from = trip["fuel_price_manual"], "manual"
        basis = {**electric, "fuel": fuel_from}
        if trip.get("cost") is not None:
            basis["total"] = "manual"
        return tariff, fuel, basis



def sync_current(conn, kind: str, vehicle_id: int | None = None) -> float | None:
    """Write the flat current price from the newest point at or before now; returns it."""
    value, _ = effective(conn, kind, None, vehicle_id)
    if kind == "fuel":
        # no guard on None: a NULL point means "no fuel price from here on", and the column must say the same
        conn.execute("UPDATE vehicles SET fuel_price=? WHERE id=?", (value, vehicle_id))
    elif value is None:
        return None  # never write NULL into the tariff: load_tariff would fall back to a default and change figures
    else:
        raw = json.loads(get_setting(conn, "tariff", "{}") or "{}")
        raw[kind] = value
        set_setting(conn, "tariff", json.dumps(raw))
    conn.commit()
    return value


def catch_up(conn) -> None:
    """Move the flat current prices to a dated point whose day has come. Writes only what differs."""
    raw = json.loads(get_setting(conn, "tariff", "{}") or "{}")
    for kind in ELECTRIC_KINDS:
        value, source = effective(conn, kind)
        if source == "history" and value is not None and raw.get(kind) != value:
            sync_current(conn, kind)
    for row in conn.execute("SELECT DISTINCT p.vehicle_id, v.fuel_price FROM price_history p "
                            "JOIN vehicles v ON v.id = p.vehicle_id WHERE p.kind='fuel'").fetchall():
        if effective(conn, "fuel", vehicle_id=row["vehicle_id"])[0] != row["fuel_price"]:
            sync_current(conn, "fuel", row["vehicle_id"])
    catch_up_places(conn)


def add_point(conn, kind: str, price: float | None, valid_from: str, vehicle_id: int | None = None) -> dict:
    point_id = record(conn, kind, price, at=valid_from, vehicle_id=vehicle_id)
    sync_current(conn, kind, vehicle_id)
    return point(conn, point_id)


def point(conn, point_id: int) -> dict:
    return dict(conn.execute("SELECT * FROM price_history WHERE id=?", (point_id,)).fetchone())


def edit_point(conn, point_id: int, price: float | None, valid_from: str) -> dict:
    row = conn.execute("SELECT id, kind, vehicle_id FROM price_history WHERE id=?", (point_id,)).fetchone()
    if row is None:
        raise ValueError("no such point")
    conn.execute("UPDATE price_history SET price=?, valid_from=? WHERE id=?",
                 (price, canonical(valid_from), point_id))
    conn.commit()
    sync_current(conn, row["kind"], row["vehicle_id"])
    return point(conn, point_id)


def delete_point(conn, point_id: int) -> None:
    row = conn.execute("SELECT kind, vehicle_id FROM price_history WHERE id=?", (point_id,)).fetchone()
    if row is None:
        return
    count = conn.execute("SELECT COUNT(*) FROM price_history WHERE kind=? AND vehicle_id IS ?",
                         (row["kind"], row["vehicle_id"])).fetchone()[0]
    if count <= 1:
        raise ValueError("last point")
    conn.execute("DELETE FROM price_history WHERE id=?", (point_id,))
    conn.commit()
    sync_current(conn, row["kind"], row["vehicle_id"])


def record_tariff_changes(conn, old: dict, new: dict, at: str | None = None) -> list[str]:
    """Append a point for each electricity price that really changed; return the kinds that did."""
    changed = []
    for kind in ELECTRIC_KINDS:
        value = new.get(kind)
        if value is None or old.get(kind) == value:
            continue
        seeded = conn.execute("SELECT 1 FROM price_history WHERE kind=? AND vehicle_id IS NULL", (kind,)).fetchone()
        if not seeded and old.get(kind) is not None:
            record(conn, kind, old[kind], at=EPOCH)
        record(conn, kind, value, at=at)
        changed.append(kind)
    return changed


def set_fuel_price(conn, vid: int, price: float | None, at: str | None = None) -> None:
    """Record a fuel price change. A save "now" that keeps the price in effect records nothing: the Prices page sends
    the field with every save, and a silent point would cut a later fix to an older point short."""
    if at is None and effective(conn, "fuel", vehicle_id=vid)[0] == price:
        return
    record(conn, "fuel", price, at=at, vehicle_id=vid)
    sync_current(conn, "fuel", vid)



# ---- a place's own rate (Places: price per kWh, per minute, session fee, free) -------------------------------------
# One point holds the whole rate, so a fee and its kWh price always change together. Same rules as the tariff: before
# the first point the first point applies, and the geofences columns hold the rate in effect now.

PLACE_RATE_FIELDS = ("price_kwh", "price_minute", "session_fee", "free")


def place_rate(row) -> dict:
    """The rate fields of a place or a point, `free` as 0/1."""
    return {"price_kwh": row["price_kwh"], "price_minute": row["price_minute"], "session_fee": row["session_fee"],
            "free": int(bool(row["free"]))}


def place_history(conn, place_id: int) -> list[dict]:
    """Every point of one place, oldest first."""
    return [dict(r) for r in conn.execute(
        "SELECT * FROM place_price_history WHERE geofence_id=? ORDER BY valid_from", (place_id,))]


def place_rate_at(conn, place_id: int, at: str | None = None) -> dict | None:
    """The place's rate in effect at `at` (default now), or None while it has no points."""
    rows = place_history(conn, place_id)
    return place_rate(_pick(rows, at)) if rows else None


def record_place(conn, place_id: int, rate: dict, at: str | None = None) -> int:
    """Write one point. The same instant twice (in any spelling) updates the point instead of duplicating it."""
    at = canonical(at or _now())
    values = place_rate(rate)
    row = conn.execute("SELECT id FROM place_price_history WHERE geofence_id=? AND valid_from=?",
                       (place_id, at)).fetchone()
    if row is not None:
        conn.execute("UPDATE place_price_history SET price_kwh=?, price_minute=?, session_fee=?, free=? WHERE id=?",
                     (*values.values(), row["id"]))
        conn.commit()
        return row["id"]
    cur = conn.execute("INSERT INTO place_price_history(geofence_id, price_kwh, price_minute, session_fee, free, "
                       "valid_from) VALUES(?,?,?,?,?,?)", (place_id, *values.values(), at))
    conn.commit()
    return cur.lastrowid


def ensure_places(conn) -> None:
    """Seed one point at EPOCH, from the current rate, for every place that has none: an upgrade changes no figure."""
    for row in conn.execute("SELECT * FROM geofences g WHERE NOT EXISTS "
                            "(SELECT 1 FROM place_price_history p WHERE p.geofence_id = g.id)").fetchall():
        record_place(conn, row["id"], row, at=EPOCH)


def sync_place(conn, place_id: int) -> dict | None:
    """Write the place's rate in effect now into its geofences columns; returns it."""
    rate = place_rate_at(conn, place_id)
    if rate is not None:
        conn.execute("UPDATE geofences SET price_kwh=?, price_minute=?, session_fee=?, free=? WHERE id=?",
                     (*rate.values(), place_id))
        conn.commit()
    return rate


def set_place_rate(conn, place_id: int, rate: dict, at: str | None = None) -> int:
    """Record that the place charges `rate` from `at` (default now); returns the point's id. A place without points
    first gets its stored rate at EPOCH, so the change never reaches back before `at`."""
    if not conn.execute("SELECT 1 FROM place_price_history WHERE geofence_id=?", (place_id,)).fetchone():
        row = conn.execute("SELECT * FROM geofences WHERE id=?", (place_id,)).fetchone()
        if row is not None:
            record_place(conn, place_id, row, at=EPOCH)
    point_id = record_place(conn, place_id, rate, at=at)
    sync_place(conn, place_id)
    return point_id


def place_point(conn, point_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM place_price_history WHERE id=?", (point_id,)).fetchone()
    return dict(row) if row else None


def edit_place_point(conn, point_id: int, rate: dict, valid_from: str) -> dict:
    row = place_point(conn, point_id)
    if row is None:
        raise ValueError("no such point")
    conn.execute("UPDATE place_price_history SET price_kwh=?, price_minute=?, session_fee=?, free=?, valid_from=? "
                 "WHERE id=?", (*place_rate(rate).values(), canonical(valid_from), point_id))
    conn.commit()
    sync_place(conn, row["geofence_id"])
    return place_point(conn, point_id) or {}


def delete_place_point(conn, point_id: int) -> None:
    row = place_point(conn, point_id)
    if row is None:
        return
    count = conn.execute("SELECT COUNT(*) FROM place_price_history WHERE geofence_id=?",
                         (row["geofence_id"],)).fetchone()[0]
    if count <= 1:
        raise ValueError("last point")
    conn.execute("DELETE FROM place_price_history WHERE id=?", (point_id,))
    conn.commit()
    sync_place(conn, row["geofence_id"])


def catch_up_places(conn) -> None:
    """Move a place's stored rate to a dated point whose day has come. Writes only what differs."""
    for row in conn.execute("SELECT g.* FROM geofences g WHERE EXISTS "
                            "(SELECT 1 FROM place_price_history p WHERE p.geofence_id = g.id)").fetchall():
        if place_rate_at(conn, row["id"]) != place_rate(row):
            sync_place(conn, row["id"])


# ---- cheaper home price at set times (offpeak.py) -------------------------------------------------------------------
# One point holds the whole configuration (or NULL: none from here on). Unlike a price, nothing applies before the first
# point: there were no cheaper times then, so setting them up never reprices a charge from before its date.

def offpeak_history(conn) -> list[dict]:
    """Every point, oldest first, with `config` decoded (None: no cheaper times)."""
    return [{**dict(r), "config": json.loads(r["config"]) if r["config"] else None}
            for r in conn.execute("SELECT * FROM offpeak_history ORDER BY valid_from")]


def offpeak_pick(rows: list[dict], at: str | None) -> dict | None:
    """The configuration in effect at `at` (default now) among points sorted by valid_from; None before the first."""
    stamp = canonical(at or _now())
    chosen = None
    for row in rows:
        if row["valid_from"] > stamp:
            break
        chosen = row["config"]
    return chosen


def offpeak_at(conn, at: str | None = None) -> dict | None:
    return offpeak_pick(offpeak_history(conn), at)


def set_offpeak(conn, config: dict | None, at: str | None = None, replace: int | None = None) -> int:
    """Record that `config` (None: no cheaper times) applies from `at` (default now); the same instant twice updates
    the point, and `replace` (a point's id) moves that point to `at` with the new config. Returns its id."""
    at = canonical(at or _now())
    value = json.dumps(config, sort_keys=True) if config else None
    if replace is not None:
        conn.execute("UPDATE offpeak_history SET config=?, valid_from=? WHERE id=?", (value, at, replace))
        conn.commit()
        return replace
    row = conn.execute("SELECT id FROM offpeak_history WHERE valid_from=?", (at,)).fetchone()
    if row is not None:
        conn.execute("UPDATE offpeak_history SET config=? WHERE id=?", (value, row["id"]))
        conn.commit()
        return row["id"]
    cur = conn.execute("INSERT INTO offpeak_history(config, valid_from) VALUES(?,?)", (value, at))
    conn.commit()
    return cur.lastrowid


def delete_offpeak(conn, point_id: int) -> bool:
    cur = conn.execute("DELETE FROM offpeak_history WHERE id=?", (point_id,))
    conn.commit()
    return cur.rowcount > 0
