"""The setup guide: what Mate still needs from its owner after the login and the API key, and what it can connect to.

The official API reports neither the battery size nor any price, and nothing in the dashboard says that MQTT, evcc or
the trip import exist (issue #126). Each step reads its own "done" from the data it is about, so a value entered
anywhere else (Settings, Prices, Places) ticks the step too. Stored is only what the data cannot tell: a step the
owner does not want, a backup taken care of outside Mate, and that the card on Overview was hidden."""
from __future__ import annotations

import json
from contextlib import suppress

from . import costs, evcc, pricing, profile, recorder
from .store import get_setting, set_setting

KEY = "guide"
PRICES_KEY = "prices_confirmed"

# In the order they are worth doing. The values come before the import: they give the imported trips their costs.
STEPS = ("capacity", "fuel", "prices", "home", "import", "backup", "mqtt", "evcc", "webhooks")
# Without these Mate shows no energy, consumption or cost at all, so they can be left open but not waved away.
NEEDED = ("capacity", "fuel")
PER_CAR = ("import",)  # a mark of these counts for one car; the needed values are per car by themselves
MARKS = {"skipped": tuple(s for s in STEPS if s not in (*NEEDED, "backup")), "done": ("backup",)}


def _stored(conn) -> dict:
    raw: object = None
    with suppress(ValueError, TypeError):
        raw = json.loads(get_setting(conn, KEY, "{}"))
    data = raw if isinstance(raw, dict) else {}
    marks = data.get("marks")
    return {"hidden": data.get("hidden") is True, "marks": marks if isinstance(marks, dict) else {}}


def _mark_key(step: str, vid: int) -> str:
    return f"{step}:{vid}" if step in PER_CAR else step


def prices_set(conn) -> bool:
    """Did the owner set the electricity prices, or are they still Mate's examples? A save counts even when it keeps
    the examples. Installs from before that was stored show it by a price that differs or a dated change."""
    if get_setting(conn, PRICES_KEY) == "1":
        return True
    tariff = costs.load_tariff(conn)
    return (any(tariff[k] != costs.DEFAULT_TARIFF[k] for k in pricing.ELECTRIC_KINDS)
            or any(p["valid_from"] != pricing.EPOCH for p in pricing.history(conn) if p["kind"] in pricing.ELECTRIC_KINDS)
            or bool(pricing.offpeak_history(conn)))


def confirm_prices(conn) -> None:
    set_setting(conn, PRICES_KEY, "1")


def has_past(conn) -> bool:
    """Is anything recorded that a price could already have been shown for?"""
    return any(conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None for table in ("trips", "charges"))


def save_prices(conn, tariff: dict, past: bool = False) -> None:
    """Store the prices (already cleaned), from now on, as on the Prices page. Mate's examples are replaced from the
    start only while nothing is recorded, or when the owner asks for it (`past`): somebody may really have paid what the
    examples say, and nothing stored tells the two apart. Prices that are known to be the owner's are never rewritten."""
    if (past or not has_past(conn)) and not prices_set(conn):
        for point in pricing.history(conn):
            if point["kind"] in pricing.ELECTRIC_KINDS and point["valid_from"] == pricing.EPOCH and point["kind"] in tariff:
                pricing.edit_point(conn, point["id"], tariff[point["kind"]], pricing.EPOCH)
    costs.save_tariff(conn, {**costs.load_tariff(conn), **tariff})
    confirm_prices(conn)


def view(conn, vid: int, mqtt_on: bool) -> dict:
    """-> {hidden, has_past, steps: [{key, status: open | done | skipped}]}: the steps that apply to this car, in order."""
    car = profile.load(conn, vid)
    applies = {"capacity": car.can_charge, "fuel": car.has_fuel, "prices": car.can_charge, "home": car.can_charge,
               "evcc": car.can_charge}
    done = {
        "capacity": lambda: recorder.battery_kwh(conn, vid) is not None,
        "fuel": lambda: recorder.tank_capacity(conn, vid) is not None and recorder.fuel_price(conn, vid) is not None,
        "prices": lambda: prices_set(conn),
        "home": lambda: conn.execute("SELECT 1 FROM geofences WHERE kind='home'").fetchone() is not None,
        "import": lambda: conn.execute("SELECT 1 FROM trips WHERE vehicle_id=? AND source='import' LIMIT 1", (vid,)).fetchone() is not None,
        "mqtt": lambda: mqtt_on,
        "evcc": lambda: evcc.is_active(evcc.load_config(conn)),
        "webhooks": lambda: conn.execute("SELECT 1 FROM webhooks WHERE enabled=1 LIMIT 1").fetchone() is not None,
        "backup": lambda: False,  # a copy is made outside Mate: only the owner knows
    }
    stored = _stored(conn)
    steps = []
    for key in STEPS:
        if applies.get(key, True):
            mark = stored["marks"].get(_mark_key(key, vid))
            steps.append({"key": key, "status": "done" if done[key]() else mark if mark in MARKS and key in MARKS[mark] else "open"})
    return {"hidden": stored["hidden"], "has_past": has_past(conn), "steps": steps}


def set_mark(conn, vid: int, step: str, mark: str | None) -> None:
    """Mark a step as skipped or done, or take the mark back with None. Raises ValueError for a mark it cannot have."""
    if step not in STEPS or (mark is not None and step not in MARKS.get(mark, ())):
        raise ValueError("this step cannot be marked like that")
    stored = _stored(conn)
    stored["marks"].pop(_mark_key(step, vid), None)
    if mark is not None:
        stored["marks"][_mark_key(step, vid)] = mark
    set_setting(conn, KEY, json.dumps(stored))


def set_hidden(conn, hidden: bool) -> None:
    set_setting(conn, KEY, json.dumps({**_stored(conn), "hidden": hidden}))
