"""Import of the trip history that the MyŠkoda app can export as CSV (tripStatistics_<VIN>.csv and the
tripStatistics_from_DDMMYYYY_to_DDMMYYYY_<VIN>.csv range exports).

The official API has no history, so this file is the only source of trips from before Mate started recording, and
the car's own numbers (odometer, energy, consumption, charge levels) are better than anything Mate can derive.

Mate's own trip CSV export (exporter.py) uses the app's layout, so it imports back through the same parser; files
from older Mate versions (database column names, ISO-8601 timestamps) are still recognised. A Mate file is told apart
by Mate's own columns (MATE_MARKERS). It is a copy of a database, not the car's word: its exact UTC times are used
instead of the local ones, what Mate knew (estimated trips, energy basis, the note) is restored for new trips, and a
trip that is already stored only gets the figures it lacks (rule 2 does not apply).

Duplicates are the main risk (overlapping exports, the same file twice, trips Mate already recorded itself or fetched
with the old importer), so the rules are explicit and tested:
  1. inside one upload, a trip is identified by (start minute, end minute, distance); repeats are dropped;
  2. against the database, a row is "the same trip" if it starts within 3 minutes AND (ends within 5 minutes OR has the
     same distance within 2 km), or if the odometer ranges of both overlap by at least half; such a trip is updated
     with the car's figures instead of being inserted again; one stored trip is matched at most once;
  3. a trip the user annotated keeps its note, and nothing is ever deleted. A row's note is only taken over when the
     trip is new, so an export never overwrites a note edited since.

Two trips of the app's export can start in the same local minute (the repeated hour when daylight saving time ends):
the second one is still inserted, with a distinct id, rather than failing the whole import.
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import merge, messages, places, recorder, store


def _cell(row: list[str], idx: dict[str, int | None], key: str) -> str:
    """One cell of a CSV row by column key; empty when the column is absent or the row is short."""
    i = idx[key]
    return row[i].strip() if i is not None and i < len(row) else ""


def _text(text: str, mate: bool) -> str:
    """A text cell (an address or a note). In Mate's own export presenters.csv_cell prefixes text that a spreadsheet
    would run as a formula with an apostrophe; that apostrophe is not part of the place or the note. The app does not
    escape, so its text is taken as it is."""
    s = (text or "").strip()
    return s[1:] if mate and len(s) > 1 and s[0] == "'" and s[1] in "=+-@\t\r" else s


def _truthy(text: str) -> int:
    """The app writes true/false, Mate's older export 0/1 (see exporter.py)."""
    return 1 if (text or "").strip().lower() in ("true", "1", "yes") else 0


def _num(text) -> float | None:
    """'23' / '10.0' / '10,0' / '1.234,5' / '' -> float | None. The export's number format follows the app's language."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = re.search(r"-?\d[\d.,   ]*", str(text))
    if not m:
        return None
    s = m.group(0).strip().replace(" ", "").replace(" ", "").replace(" ", "")
    if "," in s and "." in s:  # the later separator is the decimal one
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None

# canonical key -> accepted header spellings (lower-cased). Three export layouts are known: the app's English one
# (start time, distance, addresses, SoC), the app's PHEV one (end time + travel time, mileage, consumption, fuel, cost),
# and Mate's own export from before exporter.py wrote the app's layout (database column names, ISO timestamps, separate
# coordinate columns). Unknown headers give a clear error.
COLUMNS = {
    "start": ("start of trip", "started_at"), "end": ("end of trip", "ended_at"), "klass": ("classification",),
    "start_addr": ("start address", "start_place"), "end_addr": ("end address", "end_place"),
    "start_xy": ("start coordinates",), "end_xy": ("end coordinates",),
    "start_lat": ("start_lat",), "start_lon": ("start_lon",), "end_lat": ("end_lat",), "end_lon": ("end_lon",),
    "km": ("distance in km", "mileage in km", "distance_km"),
    "odo_start": ("start odometer in km", "start mileage in km", "odo_start"),
    "odo_end": ("end odometer in km", "end mileage in km", "odo_end"),
    "driving": ("driving time in minutes", "driving_min"), "travel": ("travel time in minutes", "duration_min"),
    "speed": ("average speed in km/h", "avg_speed_kmh"),
    "kwh": ("electricity consumption in kwh", "energy_kwh"),
    "kwh100": ("average electricity consumption in kwh/100km", "average electric consumption in kwh/100km", "avg_kwh_100km"),
    "soc_start": ("start soc in %", "start_soc"), "soc_end": ("end soc in %", "end_soc"),
    "stops": ("public charging stops", "public_stops"),
    "gained": ("public charge soc gained in %", "public_soc_gained"), "short": ("short trip", "short_trip"),
    "cost": ("total cost", "cost"), "fuel_l": ("fuel used", "fuel amount in l", "fuel amount", "fuel_l"),
    "fuel100": ("average fuel consumption in l/100km", "fuel_l_100km"),
    "aux100": ("average auxiliary consumption in kwh/100km", "aux_kwh_100km"),
    "recup100": ("average recuperation in kwh/100km", "recup_kwh_100km"),
    "note": ("note",),
    # Mate's own columns (exporter.MATE_EXTRA, and the older export's database names)
    "start_utc": ("start of trip (utc)",), "end_utc": ("end of trip (utc)",),
    "approx": ("estimated", "approx"), "basis": ("energy basis", "energy_basis"),
}
# Headers only Mate writes: a file with one of them is Mate's export, not the app's.
MATE_MARKERS = ("start of trip (utc)", "end of trip (utc)", "estimated", "energy basis", "note", "started_at", "ended_at")
ENERGY_BASIS = re.compile(r"[a-z_]{1,20}")  # trips.energy_basis: car | soc_delta | fuel | none
REQUIRED = ("start", "end", "km")
DATE_FORMATS = ("%d.%m.%Y %H:%M", "%d.%m.%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M")
VIN_IN_NAME = re.compile(r"[A-HJ-NPR-Z0-9]{17}")

START_TOL_MIN, END_TOL_MIN, KM_TOL = 3, 5, 2.0
GRAIN_COLS = ("distance_km", "energy_kwh", "start_soc", "end_soc", "odo_start", "odo_end", "start_place", "end_place", "duration_min",
              "avg_speed_kmh", "avg_kwh_100km", "driving_min", "public_stops", "public_soc_gained", "short_trip")


class ImportError_(ValueError):
    """The whole upload is unusable (bad timezone, no file). Per-file and per-row problems are reported, not raised."""


@dataclass
class FileReport:
    name: str
    rows: int = 0
    parsed: int = 0
    skipped_no_distance: int = 0
    errors: list = field(default_factory=list)
    errors_i18n: list = field(default_factory=list)  # the template behind each of errors, for the dashboard
    vin: str | None = None
    first: str | None = None
    last: str | None = None

    def add_error(self, found: object) -> None:
        self.errors.append(str(messages.of(found)))
        self.errors_i18n.append(messages.i18n(found))


def get_tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        raise ImportError_(messages.IMPORT_TIME_ZONE(name=name)) from None


def parse_local(text: str, tz: ZoneInfo) -> datetime | None:
    """A time from the export -> UTC. The app's export carries no zone (the car's/phone's local time, the zone comes
    from the import page); an ISO timestamp from Mate's own older export carries its own offset and is absolute."""
    s = (text or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=tz).astimezone(UTC)
        except ValueError:
            continue
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=tz).astimezone(UTC)


def _xy(text: str) -> tuple[float | None, float | None]:
    """'53.087025,8.588595' (or '53,087025;8,588595', or the 4-part German comma form) -> (lat, lon)."""
    s = (text or "").strip()
    if not s:
        return None, None
    if ";" in s:
        parts = s.split(";")
    elif s.count(",") == 1:
        parts = s.split(",")
    elif s.count(",") == 3:
        p = s.split(",")
        parts = [f"{p[0]}.{p[1]}", f"{p[2]}.{p[3]}"]
    else:
        return None, None
    lat, lon = _num(parts[0]), _num(parts[1]) if len(parts) > 1 else None
    if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180:
        return None, None
    return lat, lon


def _absolute(text: str) -> datetime | None:
    """An ISO-8601 timestamp with its offset (Mate's exact UTC columns) -> UTC; None when empty or without an offset."""
    try:
        d = datetime.fromisoformat((text or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.astimezone(UTC) if d.tzinfo else None


def _pair(lat_text: str, lon_text: str) -> tuple[float | None, float | None]:
    """Coordinates from two columns (Mate's older export) -> (lat, lon), with the same range check as _xy."""
    lat, lon = _num(lat_text), _num(lon_text)
    if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180:
        return None, None
    return lat, lon


def _int(text) -> int | None:
    v = _num(text)
    return None if v is None else int(round(v))


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).isoformat()


def sniff_delimiter(first_line: str) -> str:
    return max((",", ";", "\t"), key=lambda d: first_line.count(d))


def parse_file(name: str, text: str, tz: ZoneInfo) -> tuple[list[dict], FileReport]:
    rep = FileReport(name=name)
    m = VIN_IN_NAME.search(name.upper())
    rep.vin = m.group(0) if m else None
    text = text.lstrip("﻿")
    lines = text.splitlines()
    if not lines or not lines[0].strip():
        rep.add_error(messages.IMPORT_EMPTY)
        return [], rep
    reader = csv.reader(io.StringIO(text), delimiter=sniff_delimiter(lines[0]))
    header = [h.strip().lower() for h in next(reader)]
    idx = {key: next((header.index(a) for a in aliases if a in header), None) for key, aliases in COLUMNS.items()}
    missing = [k for k in REQUIRED if idx[k] is None]
    if "start" in missing and idx["travel"] is not None:
        missing.remove("start")  # the PHEV export has no start time: it is the end of trip minus the travel time
    if missing:
        rep.add_error(messages.IMPORT_NOT_AN_EXPORT(columns=", ".join(COLUMNS[k][0] for k in missing), found=", ".join(header[:8])))
        return [], rep
    mate = any(h in MATE_MARKERS for h in header)
    out: list[dict] = []
    for n, row in enumerate(reader, start=2):
        if not any(c.strip() for c in row):
            continue
        rep.rows += 1
        get = partial(_cell, row, idx)
        # Mate's exact UTC columns win over the local ones: no zone guess, no repeated DST hour, seconds kept.
        end = _absolute(get("end_utc")) or parse_local(get("end"), tz)
        start = _absolute(get("start_utc")) or parse_local(get("start"), tz)
        travel_min = _int(get("travel"))
        if start is None and end is not None and idx["start"] is None and travel_min is not None:
            start = end - timedelta(minutes=travel_min)  # the PHEV layout: start = end of trip minus travel time
        if start is None or end is None:
            rep.add_error(messages.IMPORT_BAD_DATE(line=n, start=get("start"), end=get("end")))
            continue
        if end < start:
            rep.add_error(messages.IMPORT_ENDS_EARLY(line=n))
            continue
        km = _num(get("km"))
        if not km or km <= 0:
            rep.skipped_no_distance += 1  # engine-on / climate time without driving: not a trip
            continue
        slat, slon = _xy(get("start_xy"))
        elat, elon = _xy(get("end_xy"))
        if slat is None and slon is None:
            slat, slon = _pair(get("start_lat"), get("start_lon"))  # Mate's older export: one column per coordinate
        if elat is None and elon is None:
            elat, elon = _pair(get("end_lat"), get("end_lon"))
        kwh, kwh100 = _num(get("kwh")), _num(get("kwh100"))
        if kwh is None and kwh100 is not None and km > 0:
            kwh = round(kwh100 * km / 100, 2)  # the PHEV export knows consumption, not the trip's kWh
        if kwh100 is None and kwh is not None and km >= 2:
            kwh100 = round(kwh / km * 100, 1)
        fuel100, litres = _num(get("fuel100")), _num(get("fuel_l"))
        if litres is None and fuel100 is not None and km > 0:
            litres = round(fuel100 * km / 100, 2)  # a PHEV export carries consumption, not the trip's litres
        if mate:
            basis = get("basis").lower()
        elif kwh is not None and litres is not None and litres > 0:
            basis = "mixed"
        elif litres is not None and kwh is None:
            basis = "fuel"
        elif kwh is not None:
            basis = "car"
        else:
            basis = ""
        out.append({
            "line": n, "start": start, "end": end, "distance_km": km, "duration_min": travel_min,
            "driving_min": _int(get("driving")), "avg_speed_kmh": _num(get("speed")), "energy_kwh": kwh, "avg_kwh_100km": kwh100,
            "cost": _num(get("cost")), "fuel_l": litres, "fuel_l_100km": fuel100,
            "aux_kwh_100km": _num(get("aux100")), "recup_kwh_100km": _num(get("recup100")),
            "start_soc": _num(get("soc_start")), "end_soc": _num(get("soc_end")),
            "start_place": _text(get("start_addr"), mate) or None, "end_place": _text(get("end_addr"), mate) or None,
            "start_lat": slat, "start_lon": slon, "end_lat": elat, "end_lon": elon,
            "odo_start": _num(get("odo_start")), "odo_end": _num(get("odo_end")),
            "short_trip": _truthy(get("short")),
            "public_stops": _int(get("stops")) or 0, "public_soc_gained": _num(get("gained")) or 0.0,
            "note": _text(get("note"), mate)[:500] or None,  # same cap as the note endpoint
            "mate": mate, "approx": _truthy(get("approx")) if mate else 0,
            "energy_basis": basis if ENERGY_BASIS.fullmatch(basis) else None,
        })
    rep.parsed = len(out)
    if out:
        rep.first, rep.last = _iso(min(r["start"] for r in out)), _iso(max(r["start"] for r in out))
    return out, rep


def dedupe_upload(rows: list[dict]) -> tuple[list[dict], int]:
    """Rule 1: the same trip in several files (overlapping range exports, the full file plus a range) counts once."""
    seen, unique = set(), []
    for r in rows:
        key = (r["start"].replace(second=0, microsecond=0), r["end"].replace(second=0, microsecond=0), round(r["distance_km"]))
        if key in seen:
            continue
        seen.add(key)
        unique.append(r)
    return unique, len(rows) - len(unique)


def _minutes(a: str, b: datetime) -> float:
    return abs((datetime.fromisoformat(a.replace("Z", "+00:00")) - b).total_seconds()) / 60


def find_match(conn, vid: int, r: dict, taken: set[int]) -> dict | None:
    """Rule 2: is there a stored trip that is this very trip? Returns the row or None."""
    lo, hi = _iso(r["start"] - timedelta(hours=12)), _iso(r["start"] + timedelta(hours=12))
    best, best_d = None, None
    for t in conn.execute("SELECT * FROM trips WHERE vehicle_id=? AND ended_at IS NOT NULL AND started_at BETWEEN ? AND ?", (vid, lo, hi)):
        if t["id"] in taken or not t["started_at"]:
            continue
        d0 = _minutes(t["started_at"], r["start"])
        by_time = d0 <= START_TOL_MIN and (_minutes(t["ended_at"], r["end"]) <= END_TOL_MIN
                                           or (t["distance_km"] is not None and abs(t["distance_km"] - r["distance_km"]) <= KM_TOL))
        by_odo = False
        a0, a1, b0, b1 = t["odo_start"], t["odo_end"], r["odo_start"], r["odo_end"]
        if a0 is not None and a1 is not None and b0 is not None and b1 is not None:
            shortest = min(a1 - a0, b1 - b0)
            by_odo = shortest > 0 and (min(a1, b1) - max(a0, b0)) / shortest >= 0.5
        if (by_time or by_odo) and (best_d is None or d0 < best_d):
            best, best_d = dict(t), d0
    return best


def _want(r: dict) -> dict:
    """The trip columns a row knows."""
    return {"distance_km": r["distance_km"], "energy_kwh": r["energy_kwh"], "start_soc": r["start_soc"], "end_soc": r["end_soc"],
            "odo_start": r["odo_start"], "odo_end": r["odo_end"], "start_place": r["start_place"], "end_place": r["end_place"],
            "duration_min": r["duration_min"], "avg_speed_kmh": r["avg_speed_kmh"], "avg_kwh_100km": r["avg_kwh_100km"],
            "driving_min": r["driving_min"], "public_stops": r["public_stops"], "public_soc_gained": r["public_soc_gained"],
            "short_trip": r["short_trip"], "start_lat": r["start_lat"], "start_lon": r["start_lon"],
            "end_lat": r["end_lat"], "end_lon": r["end_lon"], "cost": r["cost"], "fuel_l": r["fuel_l"], "fuel_l_100km": r["fuel_l_100km"],
            "aux_kwh_100km": r["aux_kwh_100km"], "recup_kwh_100km": r["recup_kwh_100km"]}


def _gaps(t: dict, r: dict) -> dict:
    """A row of Mate's own export against a stored trip: only the columns the stored trip lacks. The file is a copy of a
    database, maybe this one, so it is never better than what is stored: no figure, time or provenance is replaced."""
    # A recorded trip leaves these empty where the export writes false/0: that is not a figure the trip lacks.
    defaults = ("short_trip", "public_stops", "public_soc_gained")
    # A total cost that the exporter computed is not a stored figure: writing it back would change an untouched trip.
    return {k: v for k, v in _want(r).items()
            if k != "cost" and v is not None and t.get(k) is None and (v or k not in defaults)}


def _changes(t: dict, r: dict) -> dict:
    """The columns of a stored trip that the export would change (values compared with a tolerance for floats)."""
    out = {}
    for k, v in _want(r).items():
        if v is None:
            continue  # the export does not know: keep what we have
        cur = t.get(k)
        if cur is None or (abs(cur - v) > 1e-6 if isinstance(v, (int, float)) and isinstance(cur, (int, float)) else cur != v):
            out[k] = v
    if r["energy_basis"] and t.get("energy_basis") != r["energy_basis"]:
        out["energy_basis"] = r["energy_basis"]
    if t.get("source") != "import":
        out["source"] = "import"
    if t.get("approx"):
        out["approx"] = 0
    return out


def _route(r: dict) -> str:
    pts = [{"lat": r["start_lat"], "lon": r["start_lon"], "place": r["start_place"], "soc": r["start_soc"]},
           {"lat": r["end_lat"], "lon": r["end_lon"], "place": r["end_place"], "soc": r["end_soc"]}]
    return json.dumps([p for p in pts if p["lat"] is not None])


def plan(conn, vid: int, rows: list[dict]) -> list[dict]:
    """For every unique row: what would happen. Pure reading; nothing is written."""
    taken: set[int] = set()
    actions = []
    for r in sorted(rows, key=lambda x: x["start"]):
        t = find_match(conn, vid, r, taken)
        if t is None:
            if merge.merged_part_matches(conn, vid, _iso(r["start"]), r["distance_km"]) is not None:
                # this row is one of the parts of a trip the user merged: known, never re-added
                actions.append({"row": r, "status": "unchanged", "match": None, "changes": None})
                continue
            actions.append({"row": r, "status": "new", "match": None, "changes": None})
            continue
        taken.add(t["id"])
        if r["mate"]:
            ch = _gaps(t, r)
            actions.append({"row": r, "status": "updated" if ch else "unchanged", "match": t, "changes": ch})
            continue
        ch = _changes(t, r)
        derived = bool(t.get("approx")) or str(t.get("cloud_id", "")).startswith(("drv-", "odo-"))
        if derived:  # Mate's own times were estimates: the export's are exact
            ch["started_at"], ch["ended_at"] = _iso(r["start"]), _iso(r["end"])
        # provenance tags alone (source, energy_basis) do not make a trip "updated": it was already known
        real = {k for k in ch if k not in ("source", "energy_basis")}
        actions.append({"row": r, "status": "updated" if real else "unchanged", "match": t, "changes": ch})
    return actions


def _free_cloud_id(conn, vid: int, base: str) -> str:
    """trips.cloud_id is unique per car. Two rows can start in the same minute (the app's local times repeat an hour when
    daylight saving time ends), so the second one gets a suffix instead of failing the whole import."""
    cid, n = base, 1
    while conn.execute("SELECT 1 FROM trips WHERE vehicle_id=? AND cloud_id=?", (vid, cid)).fetchone():
        n += 1
        cid = f"{base}#{n}"
    return cid


def apply(conn, vid: int, actions: list[dict]) -> dict:
    """Write the plan in one transaction. Returns counters. Never deletes; never touches a note."""
    counts = {"new": 0, "updated": 0, "unchanged": 0, "public_charges": 0}
    kwh_cap = recorder.battery_kwh(conn, vid)
    with store.transaction(conn):  # no commit or rollback from the poller can split it
        for a in actions:
            r = a["row"]
            if a["status"] == "new":
                conn.execute(
                    "INSERT INTO trips(vehicle_id,cloud_id,started_at,ended_at,distance_km,duration_min,avg_speed_kmh,avg_kwh_100km,energy_kwh,"
                    "start_soc,end_soc,start_place,end_place,start_lat,start_lon,end_lat,end_lon,odo_start,odo_end,route_json,approx,"
                    "energy_basis,source,cost,fuel_l,fuel_l_100km,aux_kwh_100km,recup_kwh_100km,driving_min,public_stops,public_soc_gained,short_trip,"
                    "note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (vid, _free_cloud_id(conn, vid, f"csv-{_iso(r['start'])}"), _iso(r["start"]), _iso(r["end"]), r["distance_km"],
                     r["duration_min"], r["avg_speed_kmh"],
                     r["avg_kwh_100km"], r["energy_kwh"], r["start_soc"], r["end_soc"], r["start_place"], r["end_place"], r["start_lat"],
                     r["start_lon"], r["end_lat"], r["end_lon"], r["odo_start"], r["odo_end"], _route(r), r["approx"],
                     # Mate's own export says how Mate got the energy; the app's figures are the car's own
                     r["energy_basis"] or None,
                     "import", r["cost"], r["fuel_l"], r["fuel_l_100km"], r["aux_kwh_100km"],
                     r["recup_kwh_100km"], r["driving_min"], r["public_stops"], r["public_soc_gained"], r["short_trip"], r["note"]))
            elif a["changes"]:  # "updated", or "unchanged" apart from the provenance tags
                ch = a["changes"]
                cols = ", ".join(f"{k}=?" for k in ch)
                conn.execute(f"UPDATE trips SET {cols}, route_json=COALESCE(route_json, ?) WHERE id=?", (*ch.values(), _route(r), a["match"]["id"]))
            counts[a["status"]] += 1
            counts["public_charges"] += _public_charge(conn, vid, r, kwh_cap)
    return counts


def _public_charge(conn, vid: int, r: dict, kwh_cap: float | None) -> int:
    """A trip with public charging stops proves charging happened during it: record it once (key: vehicle + trip start)."""
    if not r["public_stops"] or not r["public_soc_gained"]:
        return 0
    started = _iso(r["start"])
    batt = round(r["public_soc_gained"] * kwh_cap / 100, 2) if kwh_cap else None
    wall = None if batt is None else round(batt / recorder.DEFAULT_EFFICIENCY, 2)
    where = f"Public charging on the way to {r['end_place']}" if r["end_place"] else "Public charging during a trip"
    existing = conn.execute("SELECT id FROM charges WHERE vehicle_id=? AND source='import-trip' AND started_at=?", (vid, started)).fetchone()
    if existing:
        conn.execute("UPDATE charges SET ended_at=?, energy_kwh=?, energy_battery_kwh=?, duration_min=? WHERE id=?",
                     (_iso(r["end"]), wall, batt, r["duration_min"], existing["id"]))
        return 0
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,energy_battery_kwh,duration_min,place_kind,address,source,note) "
                 "VALUES(?,?,?,?,?,?,'public',?,'import-trip',?)",
                 (vid, started, _iso(r["end"]), wall, batt, r["duration_min"], where,
                  f"{r['public_stops']} stop(s), +{r['public_soc_gained']:.0f} % in total, from the trip export"))
    return 1


def run(conn, vid: int, vin: str, files: list[dict], tz_name: str, dry_run: bool) -> dict:
    """files: [{name, text}]. Returns the report the dashboard shows. dry_run=True writes nothing."""
    if not files:
        raise ImportError_(messages.IMPORT_NO_FILE)
    tz = get_tz(tz_name)
    all_rows, reports = [], []
    for f in files:
        rows, rep = parse_file(str(f.get("name") or "file.csv")[:200], str(f.get("text") or ""), tz)
        if rep.vin and rep.vin != vin:  # another car's export: refuse it rather than mixing two cars' histories
            rep.add_error(messages.IMPORT_OTHER_CAR(vin=f"{rep.vin[:3]}…{rep.vin[-4:]}"))
            rows = []
        all_rows += rows
        reports.append(rep)
    unique, dup_upload = dedupe_upload(all_rows)
    actions = plan(conn, vid, unique)
    counts = {"new": 0, "updated": 0, "unchanged": 0, "public_charges": 0}
    inferred = 0
    if dry_run:
        for a in actions:
            counts[a["status"]] += 1
        counts["public_charges"] = sum(1 for a in actions if a["row"]["public_stops"] and a["row"]["public_soc_gained"])
    elif actions:
        counts = apply(conn, vid, actions)
        inferred = recorder.infer_charges(conn, vid, days=recorder.INFER_BACKFILL_DAYS)  # overnight charges can now be read off the whole history
        places.assign_all(conn)  # link every written trip to the places its coordinates fall in
    skipped = sum(r.skipped_no_distance for r in reports)
    preview = [{"start": _iso(a["row"]["start"]), "from": a["row"]["start_place"], "to": a["row"]["end_place"], "km": a["row"]["distance_km"],
                "kwh": a["row"]["energy_kwh"], "status": a["status"]} for a in actions[-12:][::-1]]
    return {"dry_run": dry_run, "timezone": tz_name, "files": [r.__dict__ for r in reports], "unique": len(unique),
            "duplicates_in_upload": dup_upload, "skipped_no_distance": skipped, **counts, "charges_inferred": inferred,
            "first": _iso(min(a["row"]["start"] for a in actions)) if actions else None,
            "last": _iso(max(a["row"]["start"] for a in actions)) if actions else None,
            "km": round(sum(a["row"]["distance_km"] for a in actions), 1), "preview": preview}
