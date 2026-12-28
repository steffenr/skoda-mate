"""Trips: list, detail, merge/unmerge, note and the MyŠkoda CSV import."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from .. import balance, costs, importer, merge, messages, pricing
from ..deps import ContextDep
from ..presenters import charge_out, local_bound, rows, trip_out, vehicle

router = APIRouter()
MAX_IMPORT_CHARS, MAX_IMPORT_FILES = 8_000_000, 12


class ImportBody(BaseModel):
    files: list[dict]  # [{name, text}] read in the browser
    tz: str = "UTC"  # the export has local times without a zone
    dry_run: bool = True


class NoteBody(BaseModel):
    note: str = ""


class TripPriceBody(BaseModel):
    electric_price: float | None = None  # a price for this one drive; omitted keeps what it had
    fuel_price: float | None = None
    clear: bool = False  # go back to the price of the trip's date


@router.get("/api/vehicles/{vid}/trips")
def trips(vid: int, ctx: ContextDep, frm: str | None = Query(None, alias="from"), to: str | None = None,
          q: str | None = None, min_km: float | None = None, limit: int = Query(50, le=500), offset: int = 0,
          tz_offset: int = 0):
    vehicle(ctx.conn, vid)
    where: list[str] = ["vehicle_id=?", "ended_at IS NOT NULL"]
    args: list = [vid]
    if frm:
        where.append("COALESCE(started_at, ended_at) >= ?")
        args.append(local_bound(frm, tz_offset))
    if to:
        where.append("COALESCE(started_at, ended_at) < ?")
        args.append(local_bound(to, tz_offset, end=True))
    if min_km is not None:
        where.append("distance_km >= ?")
        args.append(min_km)
    if q:
        where.append("(start_place LIKE ? OR end_place LIKE ? OR note LIKE ?)")
        args += [f"%{q}%"] * 3
    w = " AND ".join(where)
    total = ctx.conn.execute(f"SELECT COUNT(*) FROM trips WHERE {w}", args).fetchone()[0]
    items = rows(ctx.conn.execute(f"SELECT * FROM trips WHERE {w} ORDER BY COALESCE(started_at, ended_at) DESC LIMIT ? OFFSET ?",
                                  [*args, limit, offset]))
    tariff = ctx.tariff()
    book = pricing.Book(ctx.conn, tariff)
    # What the charges of the same days cost, so the Trips page can say how its total relates to the Charges page.
    # Same day bounds and charges as the Charges page (by start, running ones included).
    cw: list[str] = ["vehicle_id=?"]
    cargs: list = [vid]
    if frm:
        cw.append("started_at >= ?")
        cargs.append(local_bound(frm, tz_offset))
    if to:
        cw.append("started_at < ?")
        cargs.append(local_bound(to, tz_offset, end=True))
    charged = [charge_out(c, tariff, ctx.conn, book=book)["cost"]
               for c in rows(ctx.conn.execute(f"SELECT * FROM charges WHERE {' AND '.join(cw)}", cargs))]
    charged_cost = round(sum(c for c in charged if c is not None), 2) if charged else None
    return {"total": total, "items": [trip_out(t, tariff, book=book) for t in items], "charged_cost": charged_cost,
            "balance": balance.balance(ctx.conn, vid, book, tariff, local_bound(frm, tz_offset),
                                       local_bound(to, tz_offset, end=True), ctx.now_iso(), charged_cost)}


@router.get("/api/vehicles/{vid}/trips/{tid}")
def trip(vid: int, tid: int, ctx: ContextDep):
    t = ctx.conn.execute("SELECT * FROM trips WHERE id=? AND vehicle_id=?", (tid, vid)).fetchone()
    if not t:
        raise HTTPException(404, "no such trip")
    tariff = ctx.tariff()
    t = trip_out(dict(t), tariff, detail=True, book=pricing.Book(ctx.conn, tariff))
    t["charge_during"] = rows(ctx.conn.execute(
        "SELECT id, started_at, energy_kwh FROM charges WHERE vehicle_id=? AND started_at BETWEEN ? AND ?",
        (vid, t["started_at"] or "", t["ended_at"] or "")))
    return t


@router.post("/api/vehicles/{vid}/trips/merge")
def merge_trips(vid: int, body: dict, ctx: ContextDep):
    """Merge trips that a short stop split apart (consecutive, at most a few hours apart). Can be undone."""
    vehicle(ctx.conn, vid)
    try:
        tid = merge.merge(ctx.conn, vid, list(body.get("ids") or []))
    except (merge.MergeError, TypeError, ValueError) as e:
        raise messages.UserError(400, e) from e
    return {"ok": True, "id": tid}


@router.post("/api/vehicles/{vid}/trips/{tid}/unmerge")
def unmerge_trip(vid: int, tid: int, ctx: ContextDep):
    vehicle(ctx.conn, vid)
    try:
        return {"ok": True, "ids": merge.unmerge(ctx.conn, vid, tid)}
    except merge.MergeError as e:
        raise messages.UserError(400, e) from e


@router.post("/api/vehicles/{vid}/import/trips")
def import_trips(vid: int, body: ImportBody, ctx: ContextDep):
    """Import the MyŠkoda app's trip export (CSV). `dry_run` (the default) reports what would happen and writes nothing."""
    v = vehicle(ctx.conn, vid)
    if len(body.files) > MAX_IMPORT_FILES:
        raise messages.UserError(400, messages.IMPORT_TOO_MANY_FILES(n=MAX_IMPORT_FILES))
    if sum(len(str(f.get("text") or "")) for f in body.files) > MAX_IMPORT_CHARS:
        raise messages.UserError(413, messages.IMPORT_TOO_LARGE)
    try:
        return importer.run(ctx.conn, vid, v["vin"], body.files, body.tz, body.dry_run)
    except importer.ImportError_ as e:
        raise messages.UserError(400, e) from e


@router.put("/api/trips/{tid}/price")
def trip_price(tid: int, body: TripPriceBody, ctx: ContextDep):
    if not ctx.conn.execute("SELECT 1 FROM trips WHERE id=?", (tid,)).fetchone():
        raise HTTPException(404, "no such trip")
    if body.clear:
        ctx.conn.execute("UPDATE trips SET electric_price_manual=NULL, fuel_price_manual=NULL WHERE id=?", (tid,))
        ctx.conn.commit()
        return {"ok": True}
    sets: list[str] = []
    args: list = []
    for field, column, hi in (("electric_price", "electric_price_manual", 1000), ("fuel_price", "fuel_price_manual", costs.MAX_FUEL_PRICE)):
        if field not in body.model_fields_set:
            continue
        value = getattr(body, field)
        if value is not None and not 0 <= value <= hi:
            raise messages.UserError(400, messages.PRICE_RANGE(lo=0, hi=hi))
        sets.append(f"{column}=?")
        args.append(value)
    if sets:
        ctx.conn.execute(f"UPDATE trips SET {','.join(sets)} WHERE id=?", [*args, tid])
        ctx.conn.commit()
    return {"ok": True}


@router.put("/api/trips/{tid}/note")
def trip_note(tid: int, body: NoteBody, ctx: ContextDep):
    ctx.conn.execute("UPDATE trips SET note=? WHERE id=?", (body.note[:500], tid))
    ctx.conn.commit()
    return {"ok": True}
