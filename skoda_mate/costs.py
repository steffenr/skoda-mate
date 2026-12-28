"""Prices. The official API reports no costs, so charge and trip costs are computed here from a tariff
the user sets (Settings) and, for a charge, the rate of its place at the charge's date, or taken from evcc for home charges (evcc.py).
Manual overrides always win, and every figure says where it came from."""
from __future__ import annotations

import json
import math
from contextlib import suppress
from datetime import datetime

from . import evcc, messages, offpeak, pricing
from .store import get_setting, set_setting

DEFAULT_TARIFF = {"currency": "EUR", "home_kwh": 0.30, "public_ac_kwh": 0.55, "public_dc_kwh": 0.79,
                  "home_lat": None, "home_lon": None, "home_radius_m": 150}

# A place may set its own rate; any price field being set (or free) takes precedence over the tariff.
PLACE_PRICE_FIELDS = ("price_kwh", "price_minute", "session_fee")

# The largest amounts the API accepts; static/lib/limits.js holds the same numbers for the inputs. They stop magnitude
# typos and sit above ordinary amounts in large-denomination currencies such as HUF (#113).
MAX_CHARGE_COST = 1_000_000  # a charge's manual total
MAX_FUEL_PRICE = 1000  # per litre or kilogram (petrol is about 600 Ft)

# Charges that were read off other data, not measured while charging.
INFERRED_SOURCES = ("inferred", "import-trip")


def load_tariff(conn) -> dict:
    """The user's tariff, plus `evcc`: the evcc module's pricing while evcc is set up, else None (never stored)."""
    t: dict = dict(DEFAULT_TARIFF)
    with suppress(ValueError, TypeError):
        t.update({k: v for k, v in json.loads(get_setting(conn, "tariff", "{}")).items() if k in DEFAULT_TARIFF})
    for k in ("home_lat", "home_lon"):  # older versions stored NaN/Infinity, which no JSON answer can carry
        if isinstance(t[k], float) and not math.isfinite(t[k]):
            t[k] = None
    t["evcc"] = evcc.pricing(conn)
    return t


def save_tariff(conn, tariff: dict) -> None:
    """Store the current prices and append a history point for every electricity price that changed."""
    old = load_tariff(conn)
    clean = {k: v for k, v in tariff.items() if k in DEFAULT_TARIFF}
    set_setting(conn, "tariff", json.dumps(clean))
    pricing.record_tariff_changes(conn, old, {**old, **clean})


def clean_tariff(raw: dict) -> dict:
    """Validate user input; raises ValueError with a message the dashboard can show."""
    out: dict = {}
    for k in ("home_kwh", "public_ac_kwh", "public_dc_kwh"):
        if k in raw and raw[k] not in (None, ""):
            v = float(raw[k])
            if not 0 <= v <= 1000:  # cap covers every supported currency (HUF DC ~300/kWh)
                raise ValueError(messages.TARIFF_PRICE_RANGE(key=k))
            out[k] = v
    if raw.get("currency"):
        cur = str(raw["currency"]).strip().upper()
        if not 1 <= len(cur) <= 4:
            raise ValueError(messages.TARIFF_CURRENCY)
        out["currency"] = cur
    for k, limit, why in (("home_lat", 90, messages.PLACE_LATITUDE), ("home_lon", 180, messages.PLACE_LONGITUDE)):
        if k in raw:
            pos = None if raw[k] in (None, "") else float(raw[k])
            if pos is not None and not (math.isfinite(pos) and -limit <= pos <= limit):
                raise ValueError(why)
            out[k] = pos
    if "home_radius_m" in raw and raw["home_radius_m"] not in (None, ""):
        r = int(raw["home_radius_m"])
        if not 20 <= r <= 5000:
            raise ValueError(messages.TARIFF_HOME_RADIUS)
        out["home_radius_m"] = r
    return out


def distance_m(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(a))


def place_kind(charge: dict, tariff: dict, place: dict | None = None) -> str:
    """'home' / 'public': a manual choice wins, then the linked place, else guessed: DC is public; AC next to home is home."""
    if charge.get("place_kind") in ("home", "public"):
        return charge["place_kind"]
    if place is not None:  # a linked place wins over evcc: a session matched there cannot make it home
        return "home" if place.get("kind") == "home" else "public"
    if tariff.get("evcc") is not None and charge.get("evcc_sessions"):  # metered by the home wallbox (evcc module)
        return "home"
    if charge.get("charge_type") == "DC":
        return "public"
    if None not in (tariff.get("home_lat"), tariff.get("home_lon"), charge.get("lat"), charge.get("lon")):
        near = distance_m(tariff["home_lat"], tariff["home_lon"], charge["lat"], charge["lon"]) <= tariff["home_radius_m"]
        return "home" if near else "public"
    return "unknown"


def _priced(place: dict) -> bool:
    """A place sets its own rate when it is free or has any price field set."""
    return bool(place.get("free")) or any(place.get(f) is not None for f in PLACE_PRICE_FIELDS)


def _place_amount(charge: dict, place: dict) -> float | None:
    """The place's rate for one charge: energy and minutes at their prices plus the session fee; a free place is zero.
    `place` carries the rate of the charge's date (`pricing.Book.place_at`), so a later change keeps old figures."""
    if place.get("free"):
        return 0.0
    price_kwh, price_minute = place.get("price_kwh") or 0, place.get("price_minute") or 0
    kwh, minutes = charge.get("energy_kwh"), charge.get("duration_min")
    if (price_kwh and not kwh) or (price_minute and not minutes):
        return None  # the rate needs a value this charge does not have: unknown, never zero
    return round((kwh or 0) * price_kwh + (minutes or 0) * price_minute + (place.get("session_fee") or 0), 2)


def charge_cost(charge: dict, tariff: dict, place: dict | None = None) -> dict:
    """-> {amount, kind, basis} where basis is manual | manual-price | evcc | place | tariff | tariff-guess | none.
    A manual total beats everything; a manual price per kWh beats a place's rate but keeps its minute price and fee;
    evcc's metered price beats a place's flat rate: it is what the home charge really cost."""
    kind = place_kind(charge, tariff, place)
    if charge.get("cost_manual") is not None:
        return {"amount": charge["cost_manual"], "kind": kind, "basis": "manual"}
    if charge.get("price_kwh_manual") is not None:
        kwh = charge.get("energy_kwh")
        if not kwh:
            return {"amount": None, "kind": kind, "basis": "manual-price"}  # unknown, never zero
        fee = 0.0 if place is None or place.get("free") else (
            (charge.get("duration_min") or 0) * (place.get("price_minute") or 0) + (place.get("session_fee") or 0))
        return {"amount": round(kwh * charge["price_kwh_manual"] + fee, 2), "kind": kind, "basis": "manual-price"}
    solar = evcc.charge_price(charge, tariff) if kind == "home" else None  # None unless evcc is set up
    if solar is not None:
        return {"amount": round(solar, 2), "kind": kind, "basis": "evcc"}
    if place is not None and _priced(place):
        return {"amount": _place_amount(charge, place), "kind": kind, "basis": "place"}
    return _tariff_cost(charge, tariff, kind)


def tariff_key(kind: str, charge: dict) -> str:
    """The tariff field a charge of this place kind is priced from; an unknown place assumes the home price."""
    if kind == "public":
        return "public_dc_kwh" if charge.get("charge_type") == "DC" else "public_ac_kwh"
    return "home_kwh"


def _tariff_cost(charge: dict, tariff: dict, kind: str) -> dict:
    """The tariff's price per kWh for the place kind; no energy is an unknown amount, never zero. A charge priced at
    the home price that ran (partly) in a cheaper time window (`home_offpeak`, from `pricing.Book.tariff_at`) is split
    by its time in each window and carries the `parts`."""
    kwh = charge.get("energy_kwh")
    if not kwh:
        return {"amount": None, "kind": kind, "basis": "none"}
    key = tariff_key(kind, charge)
    price = tariff[key]
    basis = "tariff" if kind != "unknown" else "tariff-guess"
    parts = _offpeak_parts(charge, tariff.get("home_offpeak"), kwh, price) if key == "home_kwh" else None
    if parts:
        return {"amount": round(sum(p["kwh"] * p["price"] for p in parts), 2), "kind": kind, "basis": basis,
                "parts": [{**p, "kwh": round(p["kwh"], 3)} for p in parts]}
    return {"amount": round(kwh * price, 2), "kind": kind, "basis": basis}


def _offpeak_parts(charge: dict, conf: dict | None, kwh: float, price: float) -> list[dict] | None:
    """The energy at each window price plus the rest at the home price, or None when no window was touched (the
    charge is then priced exactly as without cheaper times). Only a charge Mate watched start and end is split: one
    read off the battery level or a trip export only has the span between two readings, and an estimated end
    (`end_estimated`, e.g. the first reading after a quiet night) can lie hours after charging stopped. Spreading the
    energy over such a span would be a guess shown as a number, so those keep the home price."""
    if (not conf or not charge.get("started_at") or charge.get("source") in INFERRED_SOURCES
            or charge.get("end_estimated")):
        return None
    start = datetime.fromisoformat(pricing.canonical(charge["started_at"]))
    end = datetime.fromisoformat(pricing.canonical(charge["ended_at"])) if charge.get("ended_at") else None
    try:
        shares = offpeak.shares(start, end, conf)
    except ValueError:  # a stored zone this system does not know: keep the plain home price rather than guess
        return None
    if not shares:
        return None
    parts = [{"kwh": kwh * share, "price": p, "offpeak": True} for share, p in sorted(shares, key=lambda s: s[1])]
    rest = 1 - sum(share for share, _ in shares)
    if rest > 1e-9:
        parts.append({"kwh": kwh * rest, "price": price, "offpeak": False})
    return parts


def energy_cost(charge: dict, tariff: dict, place: dict | None = None) -> dict:
    """Energy alone, priced like `charge_cost` but never by the minute or with a session fee (parked loss: energy that
    left the battery, not a charging session). A free place costs 0, a place's price per kWh wins, else the tariff for
    the place kind. -> {amount, kind, basis}."""
    kind = place_kind(charge, tariff, place)
    if place is not None and place.get("free"):
        return {"amount": 0.0, "kind": kind, "basis": "place"}
    if place is not None and place.get("price_kwh") is not None and charge.get("energy_kwh"):
        return {"amount": round(charge["energy_kwh"] * place["price_kwh"], 2), "kind": kind, "basis": "place"}
    return _tariff_cost(charge, tariff, kind)


def _split_explicit(total: float, kwh, litres, electric: float | None, fuel: float | None):
    """Split an authoritative whole-trip total without changing it.

    One energy source takes the whole total. Two sources are split in proportion to their priced shares; if only
    one share can be priced, the other is the residual - but only when it is non-negative. When neither fits, the
    total is still returned and the split stays unknown, never invented. Returns (electric, fuel) or (None, None).
    """
    has_electric, has_fuel = kwh is not None and kwh > 0, litres is not None and litres > 0
    if has_electric and not has_fuel:
        return total, None
    if has_fuel and not has_electric:
        return None, total
    if not has_electric and not has_fuel:
        return None, None
    if electric is not None and fuel is not None and electric + fuel > 0:
        e = round(total * electric / (electric + fuel), 2)
        return e, round(total - e, 2)
    if electric is not None and 0 <= electric <= total:
        return round(electric, 2), round(total - electric, 2)
    if fuel is not None and 0 <= fuel <= total:
        return round(total - fuel, 2), round(fuel, 2)
    return None, None


def trip_cost(trip: dict, tariff: dict, fuel_price: float | None = None) -> dict:
    """Split a trip's cost into electric and fuel parts. Missing input stays unknown, never 0.0.

    Without an explicit total, `cost` is the sum of the known parts and `cost_partial` says an applicable part could
    not be priced. A trip with no fuel or electric energy is not \"free\", it is unknown. An explicit import/manual
    total stays authoritative and is split from the energy quantities when that is possible; the split never changes it.
    """
    kwh, litres = trip.get("energy_kwh"), trip.get("fuel_l")
    electric = round(kwh * tariff["home_kwh"], 2) if kwh is not None else None
    fuel = round(litres * fuel_price, 2) if litres is not None and fuel_price is not None else None
    explicit = trip.get("cost")
    if explicit is not None:
        total = round(float(explicit), 2)
        e, f = _split_explicit(total, kwh, litres, electric, fuel)
        return {"electric_cost": e, "fuel_cost": f, "cost": total, "cost_partial": False}
    partial = litres is not None and fuel_price is None
    known = [v for v in (electric, fuel) if v is not None]
    return {"electric_cost": electric, "fuel_cost": fuel, "cost": round(sum(known), 2) if known else None,
            "cost_partial": partial}
