"""Energy of a trip the car was charged on (issue #115)."""
from __future__ import annotations

from skoda_mate import recorder, schema

from .fixtures import VIN

DAY = "2026-07-01T"


def setup():
    conn = schema.connect(":memory:")
    return conn, recorder.upsert_vehicle(conn, VIN, "Enyaq", None, 77.0)


def at(hm):
    return f"{DAY}{hm}:00+00:00"


def read(conn, vid, hm, soc, km, moving=None, charging=False):
    recorder.ingest(conn, vid, {"ts": at(hm), "soc": soc, "mileage_km": km, "in_motion": moving, "charging": charging,
                                "charge_state": "CHARGING" if charging else "READY_FOR_CHARGING",
                                "charge_power_kw": 100.0 if charging else 0.0})


def charge(conn, vid, start, end, s0, s1, source="detected"):
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,start_soc,end_soc,source) VALUES(?,?,?,?,?,?)",
                 (vid, at(start), at(end), s0, s1, source))


def energy(conn):
    return [(r["energy_kwh"], r["avg_kwh_100km"]) for r in conn.execute("SELECT * FROM trips ORDER BY started_at")]


def test_a_charge_during_a_drive_counts_into_its_energy():
    conn, vid = setup()
    read(conn, vid, "08:00", 36, 1000, moving=False)
    read(conn, vid, "08:05", 35, 1003, moving=True)
    read(conn, vid, "08:30", 27, 1040, charging=True)  # position missing: the drive stays open
    read(conn, vid, "09:00", 80, 1040, charging=True)
    read(conn, vid, "09:05", 80, 1040)
    read(conn, vid, "11:00", 49, 1221, moving=False)
    # 36 - 49 + (80 - 27) = 40 points of 77 kWh
    assert energy(conn) == [(30.8, 13.9)]
    assert conn.execute("SELECT energy_basis FROM trips").fetchone()[0] == "soc_delta"


def test_only_the_part_of_a_charge_after_the_start_level_counts():
    conn, vid = setup()
    charge(conn, vid, "07:30", "08:10", 27, 60)
    recorder._finish(conn, vid, None, {"soc": 30, "mileage_km": 1100}, start_iso=at("08:00"), end_iso=at("09:00"), km=100,
                     odo_start=1000, start_soc=50, start_fuel=None, start=(None, None, None), approx=0)
    assert energy(conn) == [(23.1, 23.1)]  # 50 - 30 + (60 - 50)
