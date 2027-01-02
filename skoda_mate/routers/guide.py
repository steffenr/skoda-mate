"""The setup guide: mark a step, hide the card on Overview, save the first prices. Its state is part of the overview."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import costs, guide, messages
from ..deps import ContextDep
from ..presenters import vehicle

router = APIRouter()


class GuideBody(BaseModel):
    step: str | None = None
    mark: str | None = None  # "skipped" | "done" | None: take the mark back
    hidden: bool | None = None


@router.put("/api/vehicles/{vid}/guide")
def put_guide(vid: int, body: GuideBody, ctx: ContextDep):
    vehicle(ctx.conn, vid)
    if body.step is not None:
        try:
            guide.set_mark(ctx.conn, vid, body.step, body.mark)
        except ValueError as e:
            raise HTTPException(400, "this step cannot be marked like that") from e
    if body.hidden is not None:
        guide.set_hidden(ctx.conn, body.hidden)
    return guide.view(ctx.conn, vid, ctx.cloud.mqtt_on())


@router.put("/api/guide/prices")
def put_prices(body: dict, ctx: ContextDep):
    """The electricity prices as a tariff object ({currency, home_kwh, public_ac_kwh, public_dc_kwh}); any part of it.
    `past: true` also replaces the example prices of what is already recorded."""
    try:
        new = costs.clean_tariff({k: body[k] for k in ("currency", "home_kwh", "public_ac_kwh", "public_dc_kwh") if k in body})
    except (ValueError, TypeError) as e:
        raise messages.UserError(400, e) from e
    guide.save_prices(ctx.conn, new, past=body.get("past") is True)
    return ctx.tariff()
