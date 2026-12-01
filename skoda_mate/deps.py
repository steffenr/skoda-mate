"""The dependencies the routers declare: the running installation's AppContext, from app.state, and the demo's
"no network" rule for routes that reach another machine."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from . import messages
from .context import AppContext


def get_context(request: Request) -> AppContext:
    return request.app.state.ctx


ContextDep = Annotated[AppContext, Depends(get_context)]


def _no_network_in_demo(ctx: ContextDep) -> None:
    """Demo mode promises no network requests, and it has no login: anyone could point it at any address."""
    if ctx.demo:
        raise messages.UserError(400, messages.DEMO_OFFLINE)


# for a route that talks to evcc, an MQTT broker or a webhook receiver: `@router.post(..., dependencies=OFFLINE_IN_DEMO)`
OFFLINE_IN_DEMO = [Depends(_no_network_in_demo)]
