"""evcc: the address of a local evcc and which evcc vehicle is which car (see evcc.py)."""
from __future__ import annotations

import json

from fastapi import APIRouter
from pydantic import BaseModel

from .. import evcc, messages
from ..deps import ContextDep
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


@router.put("/api/evcc")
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


@router.post("/api/evcc/sync")
async def sync_evcc(ctx: ContextDep):
    if not evcc.load_config(ctx.conn)["enabled"]:
        raise messages.UserError(400, messages.EVCC_NOT_ENABLED)
    await ctx.evcc.sync_now()
    return _payload(ctx)
