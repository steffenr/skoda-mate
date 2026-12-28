"""Energy of a trip the car was charged on (issue #115)."""
from __future__ import annotations

import json

from skoda_mate import merge, recorder, schema, web
from skoda_mate.config import Config

from .fixtures import VIN
from .helpers import client_for, make_app, sign_up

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


def leg(conn, vid, start, end, km, s0, s1, kwh=None, source=None):
    per100 = None if kwh is None else round(kwh / km * 100, 1)
    return conn.execute(
        "INSERT INTO trips(vehicle_id,cloud_id,started_at,ended_at,distance_km,start_soc,end_soc,energy_kwh,avg_kwh_100km,"
        "energy_basis,source) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (vid, f"drv-{start}", at(start), at(end), km, s0, s1, kwh, per100, "none" if kwh is None else "soc_delta", source)).lastrowid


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


def test_a_merged_trip_with_a_part_of_unknown_energy_has_none():
    conn, vid = setup()
    ids = [leg(conn, vid, "08:00", "09:00", 40, 36, 27, 6.93), leg(conn, vid, "09:30", "11:00", 150, 27, 55),
           leg(conn, vid, "11:30", "12:00", 31, 55, 49, 4.62)]
    merge.merge(conn, vid, ids)
    assert energy(conn) == [(None, None)]


def test_a_charge_at_the_end_of_a_part_is_counted_over_the_whole_merged_trip():
    """The first reading at the charger came mid-charge, so the part before it seems to have gained charge."""
    conn, vid = setup()
    ids = [leg(conn, vid, "08:00", "09:00", 40, 36, 60), leg(conn, vid, "09:45", "12:00", 181, 80, 49, 23.87)]
    charge(conn, vid, "09:01", "09:40", 27, 80)
    merge.merge(conn, vid, ids)
    assert energy(conn) == [(30.8, 13.9)]


def test_a_part_that_did_not_use_the_battery_counts_as_zero():
    conn, vid = setup()
    ids = [leg(conn, vid, "08:00", "09:00", 40, 50, 40, 7.7), leg(conn, vid, "09:30", "10:00", 20, 40, 41)]
    merge.merge(conn, vid, ids)
    assert energy(conn) == [(7.7, 12.8)]


def test_stored_trips_are_recalculated_once_at_startup():
    conn, vid = setup()
    # recorded before the fix: a lone trip, and a merged one that summed only the parts it had
    leg(conn, vid, "06:00", "07:00", 100, 50, 40, 7.7)
    charge(conn, vid, "06:20", "06:40", 30, 60)
    ids = [leg(conn, vid, "08:00", "09:00", 40, 36, 27, 6.93), leg(conn, vid, "09:30", "11:00", 150, 27, 55),
           leg(conn, vid, "11:30", "12:00", 31, 55, 49, 4.62)]
    charge(conn, vid, "09:35", "10:10", 27, 80)
    kept = merge.merge(conn, vid, ids)
    conn.execute("UPDATE trips SET energy_kwh=11.55, avg_kwh_100km=5.2 WHERE id=?", (kept,))
    imported = leg(conn, vid, "13:00", "14:00", 50, 49, 45, 9.0, source="import")
    charge(conn, vid, "13:10", "13:20", 40, 60)
    conn.commit()

    web.create_app(Config(db_path=":memory:"), conn=conn)

    assert energy(conn) == [(30.8, 30.8), (30.8, 13.9), (9.0, 18.0)]
    parts = json.loads(conn.execute("SELECT merged_json FROM trips WHERE id=?", (kept,)).fetchone()[0])
    assert [p["energy_kwh"] for p in parts] == [6.93, 19.25, 4.62]  # an undone merge gives the corrected parts back
    assert conn.execute("SELECT energy_kwh FROM trips WHERE id=?", (imported,)).fetchone()[0] == 9.0
    assert merge.repair_trip_energy(conn) == 0


def test_the_repair_fixes_a_partial_sum_but_not_a_total_the_app_export_replaced():
    conn, vid = setup()
    partial = merge.merge(conn, vid, [leg(conn, vid, "06:00", "07:00", 40, 80, 70, 7.7, source="import"),
                                      leg(conn, vid, "07:30", "08:00", 100, 70, 75)])
    conn.execute("UPDATE trips SET energy_kwh=7.7, avg_kwh_100km=5.5 WHERE id=?", (partial,))
    replaced = merge.merge(conn, vid, [leg(conn, vid, "10:00", "11:00", 40, 80, 70, 7.7),
                                       leg(conn, vid, "11:30", "12:00", 100, 70, 75)])
    conn.execute("UPDATE trips SET energy_kwh=25.0, avg_kwh_100km=17.9, source='import' WHERE id=?", (replaced,))
    conn.commit()
    merge.repair_trip_energy(conn)
    assert energy(conn) == [(None, None), (25.0, 17.9)]


def test_a_charge_first_seen_midway_starts_at_the_lower_level_read_while_driving():
    conn, vid = setup()
    read(conn, vid, "08:00", 29, 1000, moving=True)
    read(conn, vid, "08:20", 35, 1010, charging=True)  # arrived with 29 % or less, first seen after some charging
    assert conn.execute("SELECT start_soc FROM charges").fetchone()[0] == 29


def test_saving_the_capacity_recalculates_the_trips_mate_recorded():
    app, conn = make_app()
    vid = recorder.upsert_vehicle(conn, VIN, "Enyaq", None, 77.0)
    lone = leg(conn, vid, "06:00", "07:00", 100, 50, 40, 7.7)
    merged = merge.merge(conn, vid, [leg(conn, vid, "08:00", "09:00", 40, 80, 70, 7.7),
                                     leg(conn, vid, "10:00", "11:00", 100, 56, 54, 1.54)])
    charge(conn, vid, "09:05", "10:30", 27, 80)  # still running when the second part began
    imported = leg(conn, vid, "13:00", "14:00", 50, 49, 45, 9.0, source="import")
    other = leg(conn, vid, "15:00", "16:00", 50, 45, 41, 9.9)
    conn.execute("UPDATE trips SET cloud_id='12345' WHERE id=?", (other,))  # the old private API's: the car's own figure
    conn.commit()

    with client_for(app) as c:
        sign_up(c)
        assert c.put(f"/api/vehicles/{vid}", json={"battery_kwh": 73}).status_code == 200

    got = {r["id"]: (r["energy_kwh"], r["avg_kwh_100km"]) for r in conn.execute("SELECT * FROM trips")}
    assert got == {lone: (7.3, 7.3), merged: (26.28, 18.8), imported: (9.0, 18.0), other: (9.9, 19.8)}


def test_saving_the_default_capacity_recalculates_cars_without_their_own():
    app, conn = make_app()
    vid = recorder.upsert_vehicle(conn, VIN)
    leg(conn, vid, "06:00", "07:00", 100, 50, 40, 7.7)
    conn.commit()
    with client_for(app) as c:
        sign_up(c)
        assert c.put("/api/settings", json={"battery_kwh_default": 73}).status_code == 200
    assert energy(conn) == [(7.3, 7.3)]
