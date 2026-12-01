"""evcc: the address of a local evcc, which evcc vehicle is which car, and evcc's charge mode (see evcc.py)."""
from __future__ import annotations

import json

import httpx
from fastapi import APIRouter, Query
from pydantic import BaseModel

from .. import evcc, messages
from ..deps import OFFLINE_IN_DEMO, ContextDep
from ..presenters import rows
from ..store import set_setting

router = APIRouter()


class EvccBody(BaseModel):
    enabled: bool | None = None
    url: str | None = None
    vehicles: dict[str, str] | None = None  # Mate vehicle id -> evcc vehicle title ("" = not linked)
    feedin_kwh: float | str | None = None  # "" clears it


def _payload(ctx) -> dict:
    """The settings, the sync status (with the vehicles evcc knows), Mate's cars and which evcc vehicle each one is."""
    cars = rows(ctx.conn.execute("SELECT id, name, vin FROM vehicles ORDER BY id"))
    return {"config": evcc.load_config(ctx.conn), "status": ctx.evcc.status(), "cars": cars,
            "map": {str(k): v for k, v in evcc.vehicle_map(ctx.conn).items()}}


@router.get("/api/evcc")
def get_evcc(ctx: ContextDep):
    return _payload(ctx)


@router.put("/api/evcc", dependencies=OFFLINE_IN_DEMO)
async def put_evcc(body: EvccBody, ctx: ContextDep):
    try:
        new = evcc.clean_config(body.model_dump(exclude_unset=True))
    except (ValueError, TypeError) as e:
        raise messages.UserError(400, e) from e
    if "vehicles" in new:
        known = {str(r["id"]) for r in ctx.conn.execute("SELECT id FROM vehicles").fetchall()}
        if set(new["vehicles"]) - known:
            raise messages.UserError(400, messages.EVCC_UNKNOWN_CAR)
    conf = {**evcc.load_config(ctx.conn), **new}
    if conf["enabled"] and not conf["url"]:
        raise messages.UserError(400, messages.EVCC_ENTER_ADDRESS)
    set_setting(ctx.conn, "evcc", json.dumps(conf))
    if not conf["enabled"]:  # switched off: the charges fall back to the tariff
        evcc.clear(ctx.conn)
    ctx.conn.commit()
    if conf["enabled"]:
        await ctx.evcc.sync_now()
    return _payload(ctx)


@router.post("/api/evcc/sync", dependencies=OFFLINE_IN_DEMO)
async def sync_evcc(ctx: ContextDep):
    if not evcc.load_config(ctx.conn)["enabled"]:
        raise messages.UserError(400, messages.EVCC_NOT_ENABLED)
    await ctx.evcc.sync_now()
    return _payload(ctx)


class ModeBody(BaseModel):
    mode: str
    vehicle_id: int | None = None  # the car whose loadpoint is switched, and whose event log records it


@router.get("/api/evcc/loadpoint")
async def get_loadpoint(ctx: ContextDep, vehicle_id: int | None = Query(None)):
    """evcc's charge mode (Off / Smart / Fast) at the loadpoint this car is at, for Overview and Control.
    {available: false} without evcc, for a car not linked to an evcc vehicle while others are, or with no car linked
    and several wallboxes in evcc."""
    return await evcc.loadpoint(ctx.conn, vehicle_id, ctx.evcc.transport)


@router.post("/api/evcc/loadpoint/mode", dependencies=OFFLINE_IN_DEMO)
async def post_mode(body: ModeBody, ctx: ContextDep):
    name = f"evcc_mode_{body.mode}" if body.mode in evcc.MODES else "evcc_mode"  # the log only ever holds a known mode
    return await _send(ctx, body.vehicle_id, name,
                       evcc.set_mode(ctx.conn, body.mode, body.vehicle_id, ctx.evcc.transport))


class SocBody(BaseModel):
    kind: str  # "limit" (Ziel-SoC) or "min" (Min-SoC)
    soc: float
    vehicle_id: int | None = None


@router.post("/api/evcc/loadpoint/soc", dependencies=OFFLINE_IN_DEMO)
async def post_soc(body: SocBody, ctx: ContextDep):
    """Ziel-SoC or Min-SoC at the car's loadpoint, sent straight to evcc (no Škoda request)."""
    name = f"evcc_{body.kind}_soc:{body.soc:g}" if body.kind in evcc.SOC_RANGE else f"evcc_{body.kind}_soc"
    return await _send(ctx, body.vehicle_id, name, evcc.set_soc(ctx.conn, body.kind, body.soc, body.vehicle_id, ctx.evcc.transport))


async def _send(ctx, vehicle_id: int | None, name: str, call) -> dict:
    """Run one evcc write and log it on the car's events, in the shape of the Škoda commands ("<name> sent")."""
    try:
        lp = await call
        ok, why, code = True, None, 200
    except ValueError as e:  # bad value, evcc off or unreadable, car not at an evcc wallbox
        lp, ok, why, code = None, False, messages.of(e), 400
    except httpx.HTTPError as e:  # evcc refused it or did not answer
        lp, ok, why, code = None, False, messages.EVCC_UNREACHABLE(error=f"{type(e).__name__}: {e}"[:250]), 502
    if vehicle_id is not None and ctx.conn.execute("SELECT 1 FROM vehicles WHERE id=?", (vehicle_id,)).fetchone():
        # the stored log stays English, like the Škoda commands
        ctx.conn.execute("INSERT INTO events(vehicle_id,at,kind,detail) VALUES(?,?,?,?)",
                         (vehicle_id, ctx.now_iso(), "command", f"{name} {'sent' if ok else f'failed: {why}'}"))
        ctx.conn.commit()
    if not ok:
        raise messages.UserError(code, why)
    return lp
