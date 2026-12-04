"""Read-only views over the recorded data: statistics, battery, history, events, map, command log, diagnostics,
CSV export and the database backup."""
from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
import tempfile
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from starlette.background import BackgroundTask

from .. import (
    __version__,
    activity,
    analytics,
    commands,
    exporter,
    importer,
    messages,
    places,
    profile,
    recorder,
    stats,
    store,
)
from ..deps import ContextDep
from ..presenters import csv_cell, local_bound, local_day, redact, rows, vehicle

router = APIRouter()


class CommandBody(BaseModel):
    name: str
    params: dict = {}


@router.get("/api/vehicles/{vid}/stats")
def statistics(vid: int, ctx: ContextDep):
    vehicle(ctx.conn, vid)
    t = ctx.tariff()
    ms = stats.monthly(ctx.conn, vid, t)  # a full pass over trips and charges: once per request
    return {"totals": stats.totals(ctx.conn, vid, t, ms), "monthly": ms, "currency": t["currency"]}


@router.get("/api/vehicles/{vid}/battery")
def battery(vid: int, ctx: ContextDep, hours: int = Query(168, ge=1, le=24 * 365),
            tz_offset: int = Query(0, ge=-840, le=840)):
    vehicle(ctx.conn, vid)
    p = profile.load(ctx.conn, vid)
    if not p.has_battery:
        return {"available": False, "reason": "no_battery", "drivetrain": p.drivetrain}
    sec = store.load_sections(ctx.conn, vid)
    b = stats.battery(ctx.conn, vid)
    b["available"] = True
    b["projected_range"] = analytics.projected_range(ctx.conn, vid, tz_offset)
    b["history"] = stats.soc_history(ctx.conn, vid, hours, ctx.now_iso())
    b["charging"] = sec.get("charging")
    b["profiles"] = sec.get("profiles")
    return b


@router.get("/api/vehicles/{vid}/fuel")
def fuel(vid: int, ctx: ContextDep, hours: int = Query(168, ge=1, le=24 * 365)):
    vehicle(ctx.conn, vid)
    p = profile.load(ctx.conn, vid)
    if not p.has_fuel:
        return {"available": False, "reason": "no_fuel", "drivetrain": p.drivetrain}
    snap = recorder.last_snapshot(ctx.conn, vid)
    cutoff = (datetime.fromisoformat(ctx.now_iso()) - timedelta(hours=hours)).isoformat()
    history = rows(ctx.conn.execute(
        "SELECT recorded_at t, fuel_pct, fuel_range_km FROM snapshots WHERE vehicle_id=? AND recorded_at>=? "
        "AND fuel_pct IS NOT NULL ORDER BY recorded_at", (vid, cutoff)))
    tariff = ctx.tariff()
    ms = stats.monthly(ctx.conn, vid, tariff)
    tot = stats.totals(ctx.conn, vid, tariff, ms)
    fuel_months = [{k: m[k] for k in ("month", "km", "fuel_l", "fuel_km", "fuel_l_100km", "fuel_cost")}
                   for m in ms if m["fuel_km"]]
    return {"available": True, "drivetrain": p.drivetrain, "fuel_type": p.fuel_type, "fuel_unit": p.fuel_unit,
            "fuel_pct": snap["fuel_pct"] if snap else None,
            "fuel_range_km": snap["fuel_range_km"] if snap else None,
            "total_range_km": snap["total_range_km"] if snap else None,
            "adblue_range_km": (store.load_sections(ctx.conn, vid).get("fuel") or {}).get("adblue_range_km"),
            "tank_capacity": recorder.tank_capacity(ctx.conn, vid), "fuel_price": recorder.fuel_price(ctx.conn, vid),
            "history": history, "monthly": fuel_months, "currency": tariff["currency"],
            "totals": {k: tot[k] for k in ("fuel_l", "fuel_l_100km", "fuel_cost")}}


@router.get("/api/vehicles/{vid}/history")
def history(vid: int, ctx: ContextDep, hours: int = Query(48, ge=1, le=24 * 365)):
    vehicle(ctx.conn, vid)
    return stats.soc_history(ctx.conn, vid, hours, ctx.now_iso())


@router.get("/api/vehicles/{vid}/events")
def events(vid: int, ctx: ContextDep, kind: str | None = None, q: str | None = None,
           frm: str | None = Query(None, alias="from"), to: str | None = None, limit: int = Query(100, le=1000),
           offset: int = 0, tz_offset: int = 0):
    vehicle(ctx.conn, vid)
    where: list[str] = ["vehicle_id=?"]
    args: list = [vid]
    if kind:
        where.append("kind=?")
        args.append(kind)
    if q:
        where.append("(kind LIKE ? OR detail LIKE ?)")
        args += [f"%{q}%"] * 2
    if frm:
        where.append("at >= ?")
        args.append(local_bound(frm, tz_offset))
    if to:
        where.append("at < ?")
        args.append(local_bound(to, tz_offset, end=True))
    w = " AND ".join(where)
    return {"total": ctx.conn.execute(f"SELECT COUNT(*) FROM events WHERE {w}", args).fetchone()[0],
            "kinds": [x[0] for x in ctx.conn.execute("SELECT DISTINCT kind FROM events WHERE vehicle_id=? ORDER BY kind", (vid,))],
            "items": rows(ctx.conn.execute(f"SELECT * FROM events WHERE {w} ORDER BY at DESC, id DESC LIMIT ? OFFSET ?",
                                            [*args, limit, offset]))}


@router.get("/api/vehicles/{vid}/timeline")
def timeline_view(vid: int, ctx: ContextDep, from_: str | None = Query(None, alias="from"),
                  to: str | None = None, tz_offset: int = Query(0, ge=-840, le=840)):
    vehicle(ctx.conn, vid)
    now = datetime.fromisoformat(ctx.now_iso())
    try:
        to_day = to or (now - timedelta(minutes=tz_offset)).date().isoformat()
        to_date = local_day(to_day)  # app's 400, not FastAPI's raw isoformat message, before the default arithmetic
        from_day = from_ or (to_date - timedelta(days=6)).isoformat()
        return activity.timeline(ctx.conn, vid, from_day, to_day, tz_offset, now, ctx.tariff())
    except ValueError as e:
        raise messages.UserError(400, e) from e


@router.get("/api/vehicles/{vid}/parked-loss")
def parked_loss_view(vid: int, ctx: ContextDep, from_: str | None = Query(None, alias="from"),
                     to: str | None = None, min_hours: float = 6, tz_offset: int = Query(0, ge=-840, le=840),
                     limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    vehicle(ctx.conn, vid)
    if not 1 <= min_hours <= 168:
        raise messages.UserError(400, messages.MIN_HOURS_RANGE)
    now = datetime.fromisoformat(ctx.now_iso())
    to_day = to or (now - timedelta(minutes=tz_offset)).date().isoformat()
    try:
        from_day = from_ or (local_day(to_day) - timedelta(days=29)).isoformat()
    except ValueError as e:  # the app's message for a malformed `to`, as the timeline route gives
        raise messages.UserError(400, e) from e
    from_iso, to_iso = local_bound(from_day, tz_offset), local_bound(to_day, tz_offset, end=True)
    assert from_iso is not None and to_iso is not None
    try:
        result = activity.parked_loss(ctx.conn, vid, from_iso, to_iso, min_hours,
                                      recorder.battery_kwh(ctx.conn, vid), ctx.tariff())
        return activity.parked_page(result, limit, offset)
    except activity.RangeError as e:  # a reversed range; no length cap, the computation is linear in the readings
        raise messages.UserError(400, e) from e


def _range_bounds(from_: str | None, to: str | None, tz_offset: int) -> tuple[str | None, str | None]:
    """The optional local days of an insight period as UTC bounds; `to` counts through the end of its day."""
    lo, hi = local_bound(from_, tz_offset), local_bound(to, tz_offset, end=True)
    if lo and hi and lo >= hi:
        raise messages.UserError(400, messages.RANGE_ENDS_EARLY)
    return lo, hi


@router.get("/api/vehicles/{vid}/insights/charging")
def charging_insight(vid: int, ctx: ContextDep, from_: str | None = Query(None, alias="from"),
                     to: str | None = None, tz_offset: int = Query(0, ge=-840, le=840)):
    vehicle(ctx.conn, vid)
    tariff = ctx.tariff()
    out = analytics.charging(ctx.conn, vid, tariff, *_range_bounds(from_, to, tz_offset), tz_offset=tz_offset)
    return {**out, "currency": tariff["currency"]}


@router.get("/api/vehicles/{vid}/insights/driving")
def driving_insight(vid: int, ctx: ContextDep, from_: str | None = Query(None, alias="from"),
                    to: str | None = None, tz_offset: int = Query(0, ge=-840, le=840)):
    vehicle(ctx.conn, vid)
    return analytics.driving(ctx.conn, vid, *_range_bounds(from_, to, tz_offset), tz_offset=tz_offset)


@router.get("/api/vehicles/{vid}/map")
def map_(vid: int, ctx: ContextDep, limit: int = Query(1000, ge=1, le=2000),
         tz_offset: int = Query(0, ge=-840, le=840)):
    vehicle(ctx.conn, vid)
    sec = store.load_sections(ctx.conn, vid)
    return {**stats.map_points(ctx.conn, vid, limit), "places": places.summaries(ctx.conn, tz_offset), "limit": limit,
            "current": sec.get("position"), "tariff": ctx.tariff()}


@router.get("/api/vehicles/{vid}/commands")
def command_list(vid: int, ctx: ContextDep, limit: int = Query(30, le=200)):
    v = vehicle(ctx.conn, vid)
    sec = store.load_sections(ctx.conn, vid)
    ops = (sec.get("operations") or {}).get("list")
    log = rows(ctx.conn.execute("SELECT * FROM commands WHERE vehicle_id=? ORDER BY id DESC LIMIT ?", (vid, limit)))
    for c in log:
        c["params"] = json.loads(c["params"]) if c.get("params") else None
    p = ctx.poller
    return {"catalogue": commands.catalogue(ops, (sec.get("operations") or {}).get("spin")), "log": log, "spin_set": ctx.spin_set(),
            "budget": p.status(v["vin"]).get("budget") if p else None}


@router.post("/api/vehicles/{vid}/command")
async def command(vid: int, body: CommandBody, ctx: ContextDep):
    v = vehicle(ctx.conn, vid)
    p = ctx.poller
    if p is None:
        raise messages.UserError(503, messages.NOT_CONNECTED)
    try:
        return await p.run_command(v["vin"], body.name, body.params)
    except commands.CommandError as e:
        raise messages.UserError(400, e) from e


@router.get("/api/vehicles/{vid}/raw")
def raw(vid: int, ctx: ContextDep):
    """The last answer exactly as Škoda sent it (your own data: contains VIN and position)."""
    vehicle(ctx.conn, vid)
    return (store.load_sections(ctx.conn, vid).get("raw") or {})


@router.get("/api/vehicles/{vid}/diagnostics")
def diagnostics(vid: int, ctx: ContextDep):
    v = vehicle(ctx.conn, vid)
    p = ctx.poller
    sec = store.load_sections(ctx.conn, vid)
    calls = rows(ctx.conn.execute("SELECT at, endpoint, ok, error FROM api_calls WHERE vehicle_id=? ORDER BY at DESC LIMIT 60", (vid,)))
    cmds = rows(ctx.conn.execute("SELECT at, name, ok, kind, http_status FROM commands WHERE vehicle_id=? ORDER BY id DESC LIMIT 30", (vid,)))
    bundle = {"app": "skoda-mate", "version": __version__, "generated": ctx.now_iso(),
              "poller": p.status(v["vin"]) if p else None, "parts": sec.get("part_state"),
              "operations": (sec.get("operations") or {}).get("list"), "api_errors": (sec.get("api_errors") or {}).get("list"),
              "api_calls": calls, "commands": cmds, "response_redacted": redact(sec.get("raw") or {})}
    return Response(json.dumps(bundle, indent=1), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="skoda-mate-diagnostics.json"'})


@router.get("/api/vehicles/{vid}/calls")
def calls(vid: int, ctx: ContextDep, limit: int = Query(25, ge=1, le=500), offset: int = Query(0, ge=0),
          failed: bool = False):
    vehicle(ctx.conn, vid)
    where = "vehicle_id=?" + (" AND ok=0" if failed else "")
    total = ctx.conn.execute(f"SELECT COUNT(*) FROM api_calls WHERE {where}", (vid,)).fetchone()[0]
    items = rows(ctx.conn.execute(f"SELECT at, endpoint, ok, error FROM api_calls WHERE {where} "
                                  "ORDER BY at DESC, rowid DESC LIMIT ? OFFSET ?", (vid, limit, offset)))
    for c in items:  # stored as epoch seconds for the budget arithmetic; every other timestamp in the API is ISO
        c["at"] = datetime.fromtimestamp(c["at"], UTC).isoformat()
    return {"total": total, "items": items}


@router.get("/api/vehicles/{vid}/export/{what}.csv")
def export(vid: int, what: str, ctx: ContextDep, tz: str = Query("UTC")):
    """Trips are exported in the MyŠkoda app's layout, so the file can be imported again (importer.py). The other
    tables stay a plain dump of their columns: nothing imports them."""
    v = vehicle(ctx.conn, vid)
    if what == "trips":
        try:
            text = exporter.trip_csv(ctx.conn, vid, tz)
        except importer.ImportError_ as e:
            raise messages.UserError(400, e) from e
        return Response(text, media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{exporter.trip_file_name(v["vin"])}"'})
    table = {"charges": "charges", "events": "events", "snapshots": "snapshots"}.get(what)
    if table is None:
        raise HTTPException(404, "unknown export")
    cur = ctx.conn.execute(f"SELECT * FROM {table} WHERE vehicle_id=? ORDER BY 1", (vid,))
    cols = [d[0] for d in cur.description]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for row in cur:
        w.writerow([csv_cell(row[c]) for c in cols])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="skoda-mate-{what}.csv"'})


@router.get("/api/backup")
def backup(ctx: ContextDep):
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    dst = sqlite3.connect(path)
    ctx.conn.backup(dst)  # a consistent copy even while the poller writes
    dst.close()
    name = f"skoda-mate-{datetime.now(UTC):%Y%m%d-%H%M}.db"
    return FileResponse(path, media_type="application/octet-stream", filename=name,
                        background=BackgroundTask(os.unlink, path))
