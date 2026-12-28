"""The price timeline: which electricity and fuel price applied when, and how to add, edit and remove a point."""
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import costs, messages, offpeak, pricing, recorder
from ..deps import ContextDep

router = APIRouter()

FIRST_DAY = datetime(2000, 1, 1, tzinfo=UTC)
LOOKAHEAD = timedelta(days=731)  # two years, leap day included


class PointBody(BaseModel):
    kind: str
    price: float | None = None
    valid_from: str | None = None  # a bare date means midnight UTC
    vehicle_id: int | None = None  # fuel only: an electricity price is shared by all cars


class EditBody(BaseModel):
    price: float | None = None
    valid_from: str | None = None


def _validated(kind: str, price: float | None, valid_from: str | None, vehicle_id: int | None,
               keep: str | None = None) -> tuple[float | None, str]:
    """`keep` is an edited point's stored date: keeping it skips the range check, so the EPOCH seed stays editable."""
    if kind not in pricing.KINDS:
        raise messages.UserError(400, messages.PRICE_KIND)
    if kind == "fuel" and vehicle_id is None:
        raise messages.UserError(400, messages.PRICE_FUEL_VEHICLE)
    if kind != "fuel" and vehicle_id is not None:
        raise messages.UserError(400, messages.PRICE_ELECTRIC_NO_VEHICLE)
    lo, hi = (0.0, float(costs.MAX_FUEL_PRICE)) if kind == "fuel" else (0.0, 1000.0)
    if price is None:
        if kind != "fuel":  # only "no fuel price from here on" may be empty
            raise messages.UserError(400, messages.PRICE_RANGE(lo=lo, hi=hi))
    elif not lo <= price <= hi:
        raise messages.UserError(400, messages.PRICE_RANGE(lo=lo, hi=hi))
    return price, checked_date(valid_from, keep)


def checked_date(valid_from: str | None, keep: str | None = None) -> str:
    """A point's date as a canonical instant (default now), from 2000 up to two years ahead. `keep` is an edited
    point's stored date: keeping it skips the range check, so the EPOCH seed stays editable."""
    raw = valid_from or datetime.now(UTC).replace(microsecond=0).isoformat()
    try:
        at = pricing.canonical(raw)
        stamp = datetime.fromisoformat(at)
    except ValueError:
        raise messages.UserError(400, messages.PRICE_DATE) from None
    if at != keep and not FIRST_DAY <= stamp <= datetime.now(UTC) + LOOKAHEAD:
        raise messages.UserError(400, messages.PRICE_DATE)
    return at


def _vehicle(ctx, vid: int | None):
    if vid is None:
        return None
    if not ctx.conn.execute("SELECT 1 FROM vehicles WHERE id=?", (vid,)).fetchone():
        raise HTTPException(404, "no such vehicle")
    return vid


@router.get("/api/prices")
def prices(ctx: ContextDep, vid: int | None = None):
    tariff = ctx.tariff()
    pricing.ensure(ctx.conn, tariff)
    _vehicle(ctx, vid)
    # Electricity is global; fuel is one series per car, so another car's fuel history stays out of this list.
    rows = [p for p in pricing.history(ctx.conn) if p["vehicle_id"] is None or p["vehicle_id"] == vid]
    return {"currency": tariff["currency"],
            "current": {**{k: tariff[k] for k in pricing.ELECTRIC_KINDS},
                        "fuel": recorder.fuel_price(ctx.conn, vid) if vid is not None else None},
            "history": list(reversed(rows)),  # newest first for the table
            "offpeak": _offpeak(ctx)}


def _offpeak(ctx) -> dict:
    """The cheaper home times in effect now and every change of them, newest first."""
    return {"current": pricing.offpeak_at(ctx.conn), "history": list(reversed(pricing.offpeak_history(ctx.conn)))}


class OffpeakBody(BaseModel):
    config: dict | None = None  # {tz, windows: [{days, from, to, price}]}; None or no windows: none from valid_from on
    # default now; a plain day (YYYY-MM-DD) means its midnight in the windows' zone (when turning them off, in the zone
    # of the times in effect), not in the browser's
    valid_from: str | None = None


def _offpeak_from(day_or_instant: str | None, config: dict | None, conn) -> str:
    raw = day_or_instant
    if raw and len(raw) == 10:
        try:
            tz = offpeak.zone(((config or pricing.offpeak_at(conn)) or {}).get("tz") or "UTC")
            raw = datetime.combine(date.fromisoformat(raw), time(), tz).isoformat()
        except ValueError:
            raise messages.UserError(400, messages.PRICE_DATE) from None
    return checked_date(raw)


@router.put("/api/prices/offpeak")
def set_offpeak(body: OffpeakBody, ctx: ContextDep):
    try:
        config = offpeak.clean(body.config)
    except (ValueError, TypeError) as e:
        raise messages.UserError(400, e) from e
    at = _offpeak_from(body.valid_from, config, ctx.conn)
    points = pricing.offpeak_history(ctx.conn)
    newest = points[-1] if points else None
    # The newest change's own day edits that change, even when its midnight moves with a corrected time zone: going
    # east it would lie before the change and be refused, going west it would leave the old zone in effect for hours.
    if newest and body.valid_from and len(body.valid_from) == 10 and _day_of(newest, points) == body.valid_from:
        pricing.set_offpeak(ctx.conn, config, at, replace=newest["id"])
        return _offpeak(ctx)
    # The form edits the times from now on: a point before a newer one would be hidden by it at once, so the save
    # would look as if it did nothing. Backdating stays possible up to the newest change (or by deleting it first).
    if newest and at < newest["valid_from"]:
        raise messages.UserError(400, messages.OFFPEAK_BEFORE_LATEST)
    pricing.set_offpeak(ctx.conn, config, at)
    return _offpeak(ctx)


def _day_of(point: dict, points: list[dict]) -> str | None:
    """The day a point was saved for: its instant in the zone of its windows (an "off" point: of the times it ended)."""
    tz = next((p["config"].get("tz") for p in reversed(points[:points.index(point) + 1]) if p["config"]), None) or "UTC"
    try:
        return datetime.fromisoformat(point["valid_from"]).astimezone(offpeak.zone(tz)).date().isoformat()
    except ValueError:
        return None


@router.delete("/api/prices/offpeak/{point_id}")
def remove_offpeak(point_id: int, ctx: ContextDep):
    if not pricing.delete_offpeak(ctx.conn, point_id):
        raise messages.UserError(404, messages.OFFPEAK_NO_POINT)
    return _offpeak(ctx)


@router.post("/api/prices/history")
def add(body: PointBody, ctx: ContextDep):
    vid = _vehicle(ctx, body.vehicle_id)
    price, at = _validated(body.kind, body.price, body.valid_from, vid)
    return pricing.add_point(ctx.conn, body.kind, price, at, vid)


@router.put("/api/prices/history/{point_id}")
def edit(point_id: int, body: EditBody, ctx: ContextDep):
    row = ctx.conn.execute("SELECT * FROM price_history WHERE id=?", (point_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "no such point")
    price = body.price if "price" in body.model_fields_set else row["price"]
    price, at = _validated(row["kind"], price, body.valid_from or row["valid_from"], row["vehicle_id"],
                           keep=row["valid_from"])
    return pricing.edit_point(ctx.conn, point_id, price, at)


@router.delete("/api/prices/history/{point_id}")
def remove(point_id: int, ctx: ContextDep):
    try:
        pricing.delete_point(ctx.conn, point_id)
    except ValueError:
        raise messages.UserError(400, messages.PRICE_LAST_POINT) from None
    return {"ok": True}
