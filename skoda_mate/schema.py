"""SQLite schema. Imports nothing from the rest of the app (web and poller both use it).

`migrate()` is additive and idempotent: new tables via CREATE IF NOT EXISTS, new columns via
`EXTRA_COLUMNS`, so a database from an older version upgrades in place and nothing is ever dropped.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- Named geofences: the saved home position, plus places the user adds on the map.
CREATE TABLE IF NOT EXISTS geofences (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'place',
    lat REAL NOT NULL, lon REAL NOT NULL, radius_m INTEGER NOT NULL DEFAULT 150, color TEXT,
    price_kwh REAL, price_minute REAL, session_fee REAL, free INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+00:00','now')),
    updated_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+00:00','now'))
);
-- One home place at most: a home is matched by kind, so the database enforces the single row.
CREATE UNIQUE INDEX IF NOT EXISTS idx_geofences_one_home ON geofences(kind) WHERE kind='home';
-- What a price was, and from when. Costs stay computed on read; this table only answers "which price applied then".
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY,
    vehicle_id INTEGER,          -- NULL = the global electricity tariff; a vehicle = its fuel price
    kind TEXT NOT NULL,          -- home_kwh | public_ac_kwh | public_dc_kwh | fuel
    price REAL,                  -- NULL only for fuel: 'no price from here on'
    valid_from TEXT NOT NULL,    -- UTC ISO, seconds, +00:00
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+00:00','now'))
);
-- A place's own rate over time (pricing.py). One point is the whole rate, valid from its date until the next point;
-- the geofences columns hold the rate in effect now. NULL prices mean "not set"; free=1 is a free place.
CREATE TABLE IF NOT EXISTS place_price_history (
    id INTEGER PRIMARY KEY,
    geofence_id INTEGER NOT NULL REFERENCES geofences(id),
    price_kwh REAL, price_minute REAL, session_fee REAL, free INTEGER NOT NULL DEFAULT 0,
    valid_from TEXT NOT NULL,    -- UTC ISO, seconds, +00:00
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+00:00','now'))
);
CREATE INDEX IF NOT EXISTS idx_place_price_history ON place_price_history(geofence_id, valid_from);
-- A cheaper home price at set times of the week (offpeak.py), over time. One point is the whole configuration, valid
-- from its date until the next point; NULL config means "no cheaper times from here on". Before the first point there
-- are none, so an upgrade changes no figure.
CREATE TABLE IF NOT EXISTS offpeak_history (
    id INTEGER PRIMARY KEY,
    config TEXT,                 -- JSON {tz, windows: [{days, from, to, price}]}, or NULL
    valid_from TEXT NOT NULL,    -- UTC ISO, seconds, +00:00
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+00:00','now'))
);
CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER PRIMARY KEY, vin TEXT UNIQUE NOT NULL, name TEXT, model TEXT,
    battery_kwh REAL, created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
    recorded_at TEXT NOT NULL, soc REAL, range_km REAL,
    charging INTEGER DEFAULT 0, charge_power_kw REAL, charge_type TEXT, charge_state TEXT,
    target_soc REAL, remaining_min INTEGER,
    locked INTEGER, doors_open INTEGER, windows_open INTEGER, trunk_open INTEGER,
    climate_state TEXT, lat REAL, lon REAL
);
CREATE INDEX IF NOT EXISTS idx_snap_v_t ON snapshots(vehicle_id, recorded_at);
CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
    cloud_id TEXT NOT NULL, started_at TEXT, ended_at TEXT, distance_km REAL, duration_min INTEGER,
    avg_speed_kmh REAL, avg_kwh_100km REAL, energy_kwh REAL,
    start_soc REAL, end_soc REAL, start_place TEXT, end_place TEXT, note TEXT,
    UNIQUE(vehicle_id, cloud_id)
);
CREATE INDEX IF NOT EXISTS idx_trips_v_t ON trips(vehicle_id, started_at);
CREATE TABLE IF NOT EXISTS charges (
    id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
    started_at TEXT NOT NULL, ended_at TEXT, start_soc REAL, end_soc REAL,
    energy_kwh REAL DEFAULT 0, max_power_kw REAL DEFAULT 0, charge_type TEXT,
    lat REAL, lon REAL, note TEXT
);
CREATE INDEX IF NOT EXISTS idx_charges_v_t ON charges(vehicle_id, started_at);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
    at TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_v_t ON events(vehicle_id, at);
-- A data-quality check the owner marked as reviewed: it counts only findings newer than reviewed_at.
CREATE TABLE IF NOT EXISTS quality_reviews (
    vehicle_id INTEGER NOT NULL, check_id TEXT NOT NULL, reviewed_at TEXT NOT NULL, detail TEXT,
    PRIMARY KEY (vehicle_id, check_id)
);
CREATE TABLE IF NOT EXISTS commands (
    id INTEGER PRIMARY KEY, vehicle_id INTEGER, at TEXT DEFAULT (datetime('now')),
    name TEXT NOT NULL, ok INTEGER NOT NULL, error TEXT
);
-- Webhooks and what was (or is still to be) sent to them; the secret is encrypted like the API key.
CREATE TABLE IF NOT EXISTS webhooks (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL, secret_enc TEXT NOT NULL,
    events TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+00:00','now')),
    updated_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+00:00','now'))
);
CREATE TABLE IF NOT EXISTS webhook_deliveries (
    id INTEGER PRIMARY KEY, webhook_id INTEGER NOT NULL REFERENCES webhooks(id), event TEXT NOT NULL,
    payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
    next_at REAL NOT NULL, last_code INTEGER, last_error TEXT, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_deliveries_due ON webhook_deliveries(status, next_at);
CREATE INDEX IF NOT EXISTS idx_deliveries_hook ON webhook_deliveries(webhook_id, id);
-- Latest normalised copy of each slow-changing cloud section (info, ac, maintenance, health, ...).
CREATE TABLE IF NOT EXISTS vehicle_state (
    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), key TEXT NOT NULL,
    json TEXT NOT NULL, fetched_at TEXT NOT NULL, PRIMARY KEY (vehicle_id, key)
);
-- Every cloud request, so the 20-per-hour budget survives restarts and can be shown.
CREATE TABLE IF NOT EXISTS api_calls (
    id INTEGER PRIMARY KEY, vehicle_id INTEGER, at REAL NOT NULL, endpoint TEXT NOT NULL,
    ok INTEGER NOT NULL DEFAULT 1, error TEXT
);
CREATE INDEX IF NOT EXISTS idx_api_calls_at ON api_calls(at);
-- Remote operations Mate sent through the official API. No writer exists yet: the API answers an operation with a
-- bodiless 202, so there is no operation event to store (nothing ever reads or writes this table today).
CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY, vehicle_id INTEGER, request_id TEXT UNIQUE, name TEXT NOT NULL,
    status TEXT NOT NULL, error_code TEXT, at TEXT NOT NULL, updated_at TEXT NOT NULL
);
"""

# table -> {column: sql type}. Added when missing (older databases).
EXTRA_COLUMNS: dict[str, dict[str, str]] = {
    "vehicles": {
        "drivetrain": "TEXT",  # bev | phev | hev | ice | unknown, cached by profile.py
        "fuel_type": "TEXT",  # petrol | diesel | cng | lpg
        "tank_capacity": "REAL", "fuel_unit": "TEXT", "fuel_price": "REAL",
        "profile_confidence": "TEXT", "profile_seen_at": "TEXT",
    },
    "snapshots": {
        "charging_rate_kmh": "REAL", "bonnet_open": "INTEGER", "sunroof_open": "INTEGER", "lights_on": "INTEGER",
        "climate_target": "REAL", "outside_temp": "REAL", "plug_connected": "INTEGER", "plug_locked": "INTEGER",
        "mileage_km": "REAL", "fuel_pct": "REAL", "fuel_range_km": "REAL", "total_range_km": "REAL", "address": "TEXT",
        "in_motion": "INTEGER", "ignition_on": "INTEGER", "reachable": "INTEGER", "battery_protection": "INTEGER",
        "doors_json": "TEXT", "captured_at": "TEXT",
        "charge_error_reason": "TEXT",  # API 1.2.0: why the state is CHARGING_ERROR
        "aux_state": "TEXT", "vent_state": "TEXT", "fully_charged_at": "TEXT", "park_captured_at": "TEXT",
        # Part of the base table; repeated here so the place index can be built on a database that predates it.
        "lat": "REAL", "lon": "REAL",
    },
    "trips": {
        # Trips are derived by Mate (the official API has no trip data): odometer + PARKED/IN_MOTION snapshots.
        "route_json": "TEXT", "cost": "REAL", "fuel_l_100km": "REAL", "recup_kwh_100km": "REAL",
        "aux_kwh_100km": "REAL", "short_trip": "INTEGER", "start_lat": "REAL", "start_lon": "REAL",
        "end_lat": "REAL", "end_lon": "REAL", "odo_start": "REAL", "odo_end": "REAL",
        "approx": "INTEGER DEFAULT 0",  # 1 = found from an odometer jump between two parked snapshots
        "energy_basis": "TEXT",  # how energy_kwh was obtained (soc_delta | fuel | mixed | none)
        "start_fuel_pct": "REAL", "end_fuel_pct": "REAL", "fuel_l": "REAL",
        # Provenance and the extra figures of the app's CSV export (see importer.py)
        "source": "TEXT", "driving_min": "INTEGER", "public_stops": "INTEGER", "public_soc_gained": "REAL",
        "merged_json": "TEXT",  # the trips this one was merged from (kept so a merge can be undone and a re-import does not re-add them)
        "start_geofence_id": "INTEGER", "end_geofence_id": "INTEGER",  # the named place a trip started/ended in
        "electric_price_manual": "REAL", "fuel_price_manual": "REAL",  # a price typed for this trip only (pricing.py)
    },
    "commands": {"params": "TEXT", "http_status": "INTEGER", "kind": "TEXT", "source": "TEXT"},
    "charges": {
        "source": "TEXT DEFAULT 'detected'", "cost": "REAL", "cost_manual": "REAL", "place_kind": "TEXT",
        "duration_min": "INTEGER", "address": "TEXT", "target_soc": "REAL",
        "energy_battery_kwh": "REAL",  # soc delta x battery capacity: what reached the pack
        "end_estimated": "INTEGER DEFAULT 0",  # 1 = no reading when it ended: ended_at is worked out from the last one
        "geofence_id": "INTEGER",  # the named place the charge happened in
        # From evcc (evcc.py): metered wallbox energy, its real price (solar priced at the feed-in tariff) and solar share
        "evcc_kwh": "REAL", "evcc_cost": "REAL", "evcc_solar_pct": "REAL", "evcc_sessions": "INTEGER",
        "price_kwh_manual": "REAL",  # a price per kWh typed for this charge only (pricing.py)
    },
}

# Indexes on columns that arrive through EXTRA_COLUMNS: the column has to exist before its index, so these run
# after the ALTER loop instead of in SCHEMA (which is executed first).
COLUMN_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_snapshots_place ON snapshots(vehicle_id, lat, lon) WHERE lat IS NOT NULL AND lon IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_trips_start_geofence ON trips(start_geofence_id);
CREATE INDEX IF NOT EXISTS idx_trips_end_geofence ON trips(end_geofence_id);
CREATE INDEX IF NOT EXISTS idx_charges_geofence ON charges(geofence_id);
CREATE INDEX IF NOT EXISTS idx_price_history_kind ON price_history(kind, vehicle_id, valid_from);
"""


class _Result:
    """A fully fetched result, so nothing touches the shared connection after the lock is released."""

    def __init__(self, rows, lastrowid, description, rowcount):
        self._rows, self.lastrowid, self.description, self.rowcount = rows, lastrowid, description, rowcount
        self._i = 0

    def fetchall(self):
        rows, self._rows = self._rows[self._i:], []
        self._i = 0
        return rows

    def fetchone(self):
        if self._i < len(self._rows):
            self._i += 1
            return self._rows[self._i - 1]
        return None

    def __iter__(self):
        return iter(self.fetchall())


class SafeConnection:
    """One SQLite connection shared by the poller (event-loop thread) and FastAPI's worker threads.

    The sqlite3 module raises "bad parameter or other API misuse" when two threads use one connection at once, so every
    call takes a lock and results are fetched before it is released. Statements are tiny and local; this costs nothing
    noticeable and removes a class of rare, hard-to-reproduce failures.
    """

    def __init__(self, path: str):
        self._c = sqlite3.connect(path, check_same_thread=False)
        self._c.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._depth = 0  # open transaction() blocks; only changed and read while holding the lock

    def execute(self, sql, params=()):
        with self._lock:
            cur = self._c.execute(sql, params)
            return _Result(cur.fetchall() if cur.description else [], cur.lastrowid, cur.description, cur.rowcount)

    @contextmanager
    def transaction(self):
        """Several statements as one unit: the lock is held throughout (it is reentrant, so each statement still takes
        it), so no other thread runs in between. A commit() from code called inside waits for the end, where all of it
        is committed at once; if anything raises, all of it is rolled back. Blocks may nest."""
        with self._lock:
            self._depth += 1
            try:
                yield
            except BaseException:
                self._depth -= 1
                if not self._depth:
                    self._c.rollback()
                raise
            self._depth -= 1
            if not self._depth:
                self._c.commit()

    def executescript(self, sql):
        with self._lock:
            self._c.executescript(sql)

    def commit(self):
        with self._lock:
            if not self._depth:  # inside transaction(): its end commits
                self._c.commit()

    def rollback(self):
        with self._lock:
            self._c.rollback()

    def backup(self, dst):
        with self._lock:
            self._c.backup(dst)

    def close(self):
        with self._lock:
            self._c.close()


def connect(path: str) -> SafeConnection:
    on_disk = path != ":memory:" and not path.startswith("file:")
    if on_disk:
        Path(path).parent.mkdir(mode=0o700, parents=True, exist_ok=True)  # only a directory Mate creates gets 0700
    conn = SafeConnection(path)
    conn.execute("PRAGMA journal_mode=WAL")
    migrate(conn)
    if on_disk:
        make_private(path)
    return conn


def make_private(path: str) -> None:
    """chmod the database (and its WAL/SHM files) to 0600 when group or others can read it. Best effort: a volume
    owned by someone else, or Windows, may refuse; the app works either way."""
    for p in (path, f"{path}-wal", f"{path}-shm"):
        try:
            if os.stat(p).st_mode & 0o077:
                os.chmod(p, 0o600)
        except OSError:
            pass


def migrate(conn) -> None:
    conn.executescript(SCHEMA)
    for table, cols in EXTRA_COLUMNS.items():
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col, typ in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    conn.executescript(COLUMN_INDEXES)
    dedupe_trips(conn)
    _seed_home_geofence(conn)
    # A local import avoids a cycle: profile reads the schema's tables, schema fills the new column.
    from . import profile as profile_mod
    profile_mod.backfill(conn)
    conn.commit()


def dedupe_trips(conn) -> int:
    """Remove trips that are the same drive stored twice. Returns how many rows were removed.

    The old private API gave the same drive a new id on a later fetch and the old importer de-duplicated by id only, so
    some databases hold two rows with identical vehicle, start and end (to the millisecond). That double-counts the
    drive in every total. The oldest row is kept; a note on a removed copy is carried over if the kept row has none."""
    dupes = conn.execute(
        "SELECT vehicle_id, started_at, ended_at, MIN(id) keep FROM trips WHERE started_at IS NOT NULL AND ended_at IS NOT NULL "
        "GROUP BY vehicle_id, started_at, ended_at HAVING COUNT(*) > 1").fetchall()
    removed = 0
    for d in dupes:
        note = conn.execute("SELECT note FROM trips WHERE vehicle_id=? AND started_at=? AND ended_at=? AND note IS NOT NULL AND note!='' LIMIT 1",
                            (d["vehicle_id"], d["started_at"], d["ended_at"])).fetchone()
        if note:
            conn.execute("UPDATE trips SET note=COALESCE(NULLIF(note,''), ?) WHERE id=?", (note["note"], d["keep"]))
        cur = conn.execute("DELETE FROM trips WHERE vehicle_id=? AND started_at=? AND ended_at=? AND id!=?",
                           (d["vehicle_id"], d["started_at"], d["ended_at"], d["keep"]))
        removed += cur.rowcount
    return removed


def _seed_home_geofence(conn) -> None:
    """Give the home position saved in `settings.tariff` its place, exactly once.

    Existing databases already know where home is, so the first migrate after this version turns that into the
    single home geofence instead of asking the user to set it again. A missing, unreadable or half-written tariff
    leaves the geofences table alone, and an existing home row is never touched or duplicated."""
    if conn.execute("SELECT 1 FROM geofences WHERE kind='home' LIMIT 1").fetchone():
        return
    try:
        row = conn.execute("SELECT value FROM settings WHERE key='tariff'").fetchone()
        tariff = json.loads(row["value"]) if row else {}
        lat, lon = float(tariff["home_lat"]), float(tariff["home_lon"])
    except (ValueError, TypeError, KeyError):
        return
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return
    try:
        radius = int(tariff.get("home_radius_m") or 150)
    except (ValueError, TypeError):
        radius = 150
    conn.execute("INSERT INTO geofences(name,kind,lat,lon,radius_m) VALUES('Home','home',?,?,?)",
                 (lat, lon, max(20, min(5000, radius))))
