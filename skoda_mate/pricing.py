"""Which price applied when. Costs are still computed on read; this module only answers the price part."""
from __future__ import annotations

from datetime import UTC, datetime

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
    at = canonical(at or _now())
    chosen = rows[0]
    for row in rows:
        if row["valid_from"] <= at:
            chosen = row
        else:
            break
    return chosen["price"], "history"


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


class Book:
    """The prices for one request. Each event is priced at its own timestamp; series are read once and cached."""

    def __init__(self, conn, tariff: dict):
        self.conn = conn
        self.tariff = dict(tariff)
        self._rows: dict[tuple[str, int | None], list[dict]] = {}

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

    def _pick(self, rows: list[dict], at: str | None) -> dict:
        stamp = canonical(at or _now())
        chosen = rows[0]
        for row in rows:
            if row["valid_from"] <= stamp:
                chosen = row
            else:
                break
        return chosen

    def effective(self, kind: str, at: str | None = None, vehicle_id: int | None = None) -> tuple[float | None, str]:
        rows = self._series(kind, vehicle_id)
        if not rows:
            current = self._current(kind, vehicle_id)
            return (current, "current") if current is not None else (None, "none")
        return self._pick(rows, at)["price"], "history"

    def point(self, kind: str, at: str | None = None, vehicle_id: int | None = None) -> dict | None:
        rows = self._series(kind, vehicle_id)
        return dict(self._pick(rows, at)) if rows else None

    def tariff_at(self, at: str | None) -> dict:
        out = dict(self.tariff)
        for kind in ELECTRIC_KINDS:
            value, _ = self.effective(kind, at)
            if value is not None:
                out[kind] = value
        return out

    def fuel_at(self, vid: int, at: str | None) -> float | None:
        return self.effective("fuel", at, vehicle_id=vid)[0]

    def trip(self, vid: int, trip: dict) -> tuple[dict, float | None, dict]:
        """The tariff and fuel price for one trip, plus where each part came from."""
        at = trip.get("started_at") or trip.get("ended_at")
        tariff = self.tariff_at(at)
        electric, electric_from = self.effective("home_kwh", at)
        if trip.get("electric_price_manual") is not None:
            tariff["home_kwh"], electric_from = trip["electric_price_manual"], "manual"
        elif electric is not None:
            tariff["home_kwh"] = electric
        fuel, fuel_from = self.effective("fuel", at, vehicle_id=vid)
        if trip.get("fuel_price_manual") is not None:
            fuel, fuel_from = trip["fuel_price_manual"], "manual"
        basis = {"electric": electric_from, "fuel": fuel_from}
        if trip.get("cost") is not None:
            basis["total"] = "manual"
        return tariff, fuel, basis

