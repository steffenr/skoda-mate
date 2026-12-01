"""The price timeline: which electricity and fuel price applied when, and how to add, edit and remove a point."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import messages, pricing, recorder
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
    lo, hi = (0.0, 100.0) if kind == "fuel" else (0.0, 1000.0)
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
            "history": list(reversed(rows))}  # newest first for the table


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
