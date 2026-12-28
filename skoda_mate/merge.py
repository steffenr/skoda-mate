"""Merging trips that a short stop split apart, and undoing it.

A merge keeps the first trip's row (so its id, note and links stay) and stores the original rows in `merged_json`.
The importer consults `merged_json`, so importing the same CSV again does not bring the parts back."""
from __future__ import annotations

import json
from datetime import datetime

from . import messages, places, profile, recorder, store

MAX_GAP_H = 6.0
MAX_PARTS = 12
PART_COLS = ("cloud_id", "started_at", "ended_at", "distance_km", "duration_min", "avg_speed_kmh", "avg_kwh_100km", "energy_kwh", "start_soc",
             "end_soc", "start_place", "end_place", "start_lat", "start_lon", "end_lat", "end_lon", "odo_start", "odo_end", "note", "approx",
             "energy_basis", "source", "driving_min", "short_trip", "public_stops", "public_soc_gained", "route_json",
             "fuel_l", "fuel_l_100km", "start_fuel_pct", "end_fuel_pct", "cost", "recup_kwh_100km", "aux_kwh_100km",
             "electric_price_manual", "fuel_price_manual")


class MergeError(ValueError):
    pass


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _sum(parts, k):
    vals = [p[k] for p in parts if p.get(k) is not None]
    return round(sum(vals), 2) if vals else None


def _total(parts, k):
    """A sum that only stands for the whole trip when every part has it (an imported cost for half a drive does not)."""
    return _sum(parts, k) if all(p.get(k) is not None for p in parts) else None


def _per_100km(parts, k):
    """A per-100-km figure of the whole trip: the parts' figures weighted by their distance."""
    if not all(p.get(k) is not None and p.get("distance_km") for p in parts):
        return None
    return round(sum(p[k] * p["distance_km"] for p in parts) / sum(p["distance_km"] for p in parts), 1)


def _idle(p) -> bool:
    """A part that took nothing out of the battery: the level held, or rose by no more than rounding noise."""
    s0, s1 = p.get("start_soc"), p.get("end_soc")
    return s0 is not None and s1 is not None and 0 <= s1 - s0 < recorder.INFER_MIN_RISE


def _energy(conn, vid: int, parts: list[dict]) -> float | None:
    """The merged trip's energy: never a sum of only some parts, which would be spread over all the kilometres (#115).

    With a part unknown, the levels at both ends and the charges in between still give it, provided a charge was
    recorded next to every such part."""
    unknown = [i for i, p in enumerate(parts) if p.get("energy_kwh") is None and not _idle(p)]
    if not unknown:
        return _sum(parts, "energy_kwh")
    first, last = parts[0], parts[-1]
    cap = recorder.battery_kwh(conn, vid)
    if first.get("start_soc") is None or last.get("end_soc") is None:
        return None
    for i in unknown:  # from the end of the part before to the start of the part after
        since = parts[i - 1]["ended_at"] if i else parts[i]["started_at"]
        until = parts[i + 1]["started_at"] if i + 1 < len(parts) else parts[i]["ended_at"]
        if not recorder.charged_soc(conn, vid, since, until, 0):
            return None
    charged = recorder.charged_soc(conn, vid, first["started_at"], last["ended_at"], first["start_soc"])
    return recorder.trip_energy(profile.load(conn, vid), cap, first["start_soc"], last["end_soc"], charged)


def _consumption(kwh, km) -> float | None:
    return round(kwh / km * 100, 1) if kwh and km and km >= 2 else None


def merge(conn, vid: int, ids: list[int]) -> int:
    """Merge the given trips into the earliest one. Returns its id."""
    ids = list(dict.fromkeys(int(i) for i in ids))
    if not 2 <= len(ids) <= MAX_PARTS:
        raise MergeError(messages.MERGE_COUNT(n=MAX_PARTS))
    rows = [dict(r) for r in conn.execute(f"SELECT * FROM trips WHERE vehicle_id=? AND id IN ({','.join('?' * len(ids))})", (vid, *ids))]
    if len(rows) != len(ids):
        raise MergeError(messages.MERGE_MISSING)
    if any(r["ended_at"] is None or not r["started_at"] for r in rows):
        raise MergeError(messages.MERGE_RUNNING)
    rows.sort(key=lambda r: r["started_at"])
    for a, b in zip(rows, rows[1:], strict=False):
        gap = (_dt(b["started_at"]) - _dt(a["ended_at"])).total_seconds() / 3600
        if gap < -0.05:
            raise MergeError(messages.MERGE_OVERLAP)
        if gap > MAX_GAP_H:
            raise MergeError(messages.MERGE_GAP(hours=f"{MAX_GAP_H:.0f}"))
    first, last = rows[0], rows[-1]
    parts: list[dict] = []
    for r in rows:
        merged_before = json.loads(r["merged_json"]) if r.get("merged_json") else None
        parts += merged_before if merged_before else [{k: r.get(k) for k in PART_COLS}]
    km = _sum(rows, "distance_km")
    kwh = _energy(conn, vid, parts)
    litres = _total(rows, "fuel_l")
    minutes = max(1, round((_dt(last["ended_at"]) - _dt(first["started_at"])).total_seconds() / 60))
    notes = " · ".join(dict.fromkeys(r["note"].strip() for r in rows if r.get("note") and r["note"].strip())) or None
    route: list = []
    for r in rows:
        if r.get("route_json"):
            route += json.loads(r["route_json"])
    new = {
        "ended_at": last["ended_at"], "distance_km": km, "duration_min": minutes,
        "avg_speed_kmh": round(km / minutes * 60, 1) if km else None, "energy_kwh": kwh,
        "avg_kwh_100km": _consumption(kwh, km),
        "end_soc": last["end_soc"], "end_place": last["end_place"], "end_lat": last["end_lat"], "end_lon": last["end_lon"],
        "odo_end": last["odo_end"], "driving_min": _sum(rows, "driving_min"), "note": notes,
        "public_stops": int(_sum(rows, "public_stops") or 0), "public_soc_gained": _sum(rows, "public_soc_gained") or 0,
        "short_trip": 0, "route_json": json.dumps(route[:1] + route[-1:]) if route else None,
        "approx": 1 if any(r.get("approx") for r in rows) else 0, "merged_json": json.dumps(parts),
        "fuel_l": litres, "fuel_l_100km": round(litres / km * 100, 1) if litres and km and km >= 2 else None,
        "end_fuel_pct": last["end_fuel_pct"], "cost": _total(rows, "cost"),
        "recup_kwh_100km": _per_100km(rows, "recup_kwh_100km"), "aux_kwh_100km": _per_100km(rows, "aux_kwh_100km"),
    }
    cols = ", ".join(f"{k}=?" for k in new)
    with store.transaction(conn):
        conn.execute(f"UPDATE trips SET {cols} WHERE id=?", (*new.values(), first["id"]))
        conn.execute(f"DELETE FROM trips WHERE id IN ({','.join('?' * (len(rows) - 1))})", [r["id"] for r in rows[1:]])
    places.assign_all(conn)  # the merged row now ends where the last part ended
    return first["id"]


def unmerge(conn, vid: int, trip_id: int) -> list[int]:
    """Restore the original trips. The merged row becomes the first part again; notes typed on the merged trip stay on it."""
    t = conn.execute("SELECT * FROM trips WHERE id=? AND vehicle_id=?", (trip_id, vid)).fetchone()
    if not t or not t["merged_json"]:
        raise MergeError(messages.MERGE_NOT_MERGED)
    parts = json.loads(t["merged_json"])
    ids = [t["id"]]
    with store.transaction(conn):
        for i, p in enumerate(parts):
            if i == 0:
                # only what the part kept: a merge from an older version has no fuel or cost here, so the row's stay
                sets = {k: p.get(k) for k in PART_COLS if k != "note" and k in p}
                sets["merged_json"] = None
                conn.execute(f"UPDATE trips SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?", (*sets.values(), t["id"]))
            else:
                cols = ["vehicle_id", *[k for k in PART_COLS if p.get(k) is not None]]
                cur = conn.execute(f"INSERT INTO trips({','.join(cols)}) VALUES({','.join('?' * len(cols))})", (vid, *[p[k] for k in cols[1:]]))
                ids.append(cur.lastrowid)
    places.assign_all(conn)  # the restored parts carry their own coordinates again
    return ids


REPAIRED_ENERGY_KEY = "repaired_trip_energy"


def _recalculated(conn, vid: int, t: dict, cap: float | None, every: bool) -> dict | None:
    """The energy columns of a trip (or part) Mate recorded, worked out again, if they differ from what is stored.
    Without `every`, only a trip with a charge on the way is looked at. The car's own figures (the app's export, the
    old private API) are never replaced."""
    recorded = t.get("source") != "import" and str(t.get("cloud_id") or "").startswith(("drv-", "odo-"))
    if not recorded or not cap or t.get("start_soc") is None or not t.get("ended_at"):
        return None
    charged = recorder.charged_soc(conn, vid, t["started_at"], t["ended_at"], t["start_soc"])
    if not (every or charged):
        return None
    energy = recorder.trip_energy(profile.load(conn, vid), cap, t["start_soc"], t.get("end_soc"), charged)
    if energy == t.get("energy_kwh"):
        return None
    return {"energy_kwh": energy, "avg_kwh_100km": _consumption(energy, t.get("distance_km")),
            "energy_basis": recorder.energy_basis(energy, t.get("fuel_l"))}


def _recalculate(conn, t: dict, every: bool) -> bool:
    """Work out a stored trip's energy again, a merged one from its parts. True when the row changed."""
    vid = t["vehicle_id"]
    cap = recorder.battery_kwh(conn, vid)
    if not t["merged_json"]:
        new = _recalculated(conn, vid, t, cap, every)
    else:
        parts = json.loads(t["merged_json"])
        # a total the app's export replaced is the car's own: only one that is still the parts' sum is Mate's
        if t["source"] == "import" and t["energy_kwh"] != _sum(parts, "energy_kwh"):
            return False
        for p in parts:
            p.update(_recalculated(conn, vid, p, cap, every) or {})
        kwh = _energy(conn, vid, parts)
        new = None if kwh == t["energy_kwh"] else {
            "merged_json": json.dumps(parts), "energy_kwh": kwh, "avg_kwh_100km": _consumption(kwh, t["distance_km"]),
            "energy_basis": recorder.energy_basis(kwh, t["fuel_l"])}
    if new:
        conn.execute(f"UPDATE trips SET {', '.join(f'{k}=?' for k in new)} WHERE id=?", (*new.values(), t["id"]))
    return bool(new)


def rerate_trips(conn, vid: int) -> int:
    """The energy of the car's recorded trips with the capacity as it is set now, as recorder.rerate_energy does for
    charges. Returns how many trips changed."""
    with store.transaction(conn):
        rows = conn.execute("SELECT * FROM trips WHERE vehicle_id=? AND ended_at IS NOT NULL", (vid,)).fetchall()
        return sum(_recalculate(conn, dict(r), every=True) for r in rows)


def repair_trip_energy(conn) -> int:
    """Once per database: trips stored before a charge on the way was counted, and merged trips that summed only some of
    their parts (issue #115). Returns how many trips changed."""
    if conn.execute("SELECT 1 FROM settings WHERE key=?", (REPAIRED_ENERGY_KEY,)).fetchone():
        return 0
    with store.transaction(conn):
        rows = conn.execute("SELECT * FROM trips WHERE ended_at IS NOT NULL").fetchall()
        n = sum(_recalculate(conn, dict(r), every=False) for r in rows)
        store.set_setting(conn, REPAIRED_ENERGY_KEY, "1")
    return n


def merged_part_matches(conn, vid: int, start_iso: str, km: float, start_tol_min: float = 3, km_tol: float = 2.0):
    """For the importer: is this CSV row one of the parts of a merged trip? Returns the merged trip's id or None."""
    s = _dt(start_iso)
    for t in conn.execute("SELECT id, merged_json FROM trips WHERE vehicle_id=? AND merged_json IS NOT NULL", (vid,)):
        for p in json.loads(t["merged_json"]):
            if p.get("started_at") and abs((_dt(p["started_at"]) - s).total_seconds()) / 60 <= start_tol_min \
                    and p.get("distance_km") is not None and abs(p["distance_km"] - km) <= km_tol:
                return t["id"]
    return None
