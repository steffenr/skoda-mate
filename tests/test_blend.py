"""#100: trips (and parked loss) cost what the energy in the battery cost: the blended price of blend.py."""
import csv
import io

import pytest

from skoda_mate import blend, costs, exporter, ha_values, pricing, profile, schema
from skoda_mate.presenters import trip_out

HOME = 0.30  # costs.DEFAULT_TARIFF
EFF = 0.9  # recorder.DEFAULT_EFFICIENCY: no charge in these tests is a measured one of 20 points or more


@pytest.fixture()
def conn():
    c = schema.connect(":memory:")
    c.execute("INSERT INTO vehicles(vin, battery_kwh) VALUES('VIN', 50)")
    c.commit()
    return c


def _vid(conn, vin="VIN"):
    return conn.execute("SELECT id FROM vehicles WHERE vin=?", (vin,)).fetchone()[0]


def charge(conn, vid, start, end, soc0, soc1, cost=None, *, battery=None, source="inferred", **cols):
    """A finished charge from soc0 to soc1. `cost` is a manual total; `battery` defaults to the level rise × 50 kWh.
    Inferred by default, so no charge counts towards the measured efficiency."""
    battery = (soc1 - soc0) / 100 * 50 if battery is None and soc0 is not None else battery
    row = {"vehicle_id": vid, "started_at": start, "ended_at": end, "start_soc": soc0, "end_soc": soc1,
           "energy_kwh": round(battery / EFF, 2) if battery else 0, "energy_battery_kwh": battery,
           "cost_manual": cost, "source": source, **cols}
    cur = conn.execute(f"INSERT INTO charges({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
    conn.commit()
    return cur.lastrowid


def trip(conn, vid, start, end, soc0, soc1, **cols):
    row = {"vehicle_id": vid, "cloud_id": f"t-{vid}-{start}", "started_at": start, "ended_at": end, "start_soc": soc0,
           "end_soc": soc1, "energy_kwh": round((soc0 - soc1) / 100 * 50, 2) if soc0 > soc1 else None, "distance_km": 50.0, **cols}
    cur = conn.execute(f"INSERT INTO trips({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
    conn.commit()
    return cur.lastrowid


def priced(conn, tid):
    t = dict(conn.execute("SELECT * FROM trips WHERE id=?", (tid,)).fetchone())
    tariff = costs.load_tariff(conn)
    return trip_out(t, tariff, book=pricing.Book(conn, tariff))


def test_a_trip_before_any_priced_charge_costs_the_home_price_plus_losses(conn):
    vid = _vid(conn)
    t = priced(conn, trip(conn, vid, "2027-01-01T08:00:00+00:00", "2027-01-01T09:00:00+00:00", 80, 60))
    assert t["price_basis"]["electric"] == "home"
    assert (t["electric_price"], t["cost"]) == (round(HOME / EFF, 4), round(10 * HOME / EFF, 2))


def test_a_dc_charge_raises_the_price_of_the_trips_after_it_and_a_solar_charge_lowers_it(conn):
    vid = _vid(conn)
    # 20 % -> 80 %: 30 kWh in the battery for 23.70 (0.79 per battery kWh), on top of 20 % at the home price
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T10:40:00+00:00", 20, 80, 23.70)
    after_dc = (20 * HOME / EFF + 60 * 0.79) / 80
    t1 = priced(conn, trip(conn, vid, "2027-01-01T11:00:00+00:00", "2027-01-01T12:00:00+00:00", 80, 40))
    assert (t1["price_basis"]["electric"], t1["electric_price"]) == ("charges", round(after_dc, 4))
    assert t1["electric_price_from"] == "2027-01-01T10:00:00+00:00"  # the charge that last moved the price
    # 40 % -> 100 % of own solar, priced at 0 €: zero is a price and pulls the blend down
    charge(conn, vid, "2027-01-02T10:00:00+00:00", "2027-01-02T15:00:00+00:00", 40, 100, 0.0)
    t2 = priced(conn, trip(conn, vid, "2027-01-03T08:00:00+00:00", "2027-01-03T09:00:00+00:00", 100, 80))
    assert t2["electric_price"] == round(40 * after_dc / 100, 4)
    assert t1["cost"] == round(20 * after_dc, 2)  # an earlier trip keeps the price it had


def test_charging_losses_are_inside_the_price(conn):
    vid = _vid(conn)
    # 0 % -> 100 %: 50 kWh reached the battery, 55.56 kWh were paid at 0.30
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T20:00:00+00:00", 0, 100, round(50 / EFF * HOME, 2))
    t = priced(conn, trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 100, 0))
    assert t["electric_price"] == round(16.67 / 50, 4)  # 0.3334: the home price ÷ 0.90
    assert t["cost"] == pytest.approx(16.67, abs=0.01)  # the trip used all of it, so it costs what was paid


def test_a_charge_without_a_known_cost_or_still_running_leaves_the_price_alone(conn):
    vid = _vid(conn)
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 20, 80, 6.0)  # 0.20 per kWh
    after = (20 * HOME / EFF + 60 * 0.20) / 80
    charge(conn, vid, "2027-01-02T10:00:00+00:00", "2027-01-02T11:00:00+00:00", 30, 90, None, battery=0)  # no energy
    charge(conn, vid, "2027-01-03T10:00:00+00:00", None, 40, 90, 50.0)  # running: not part of any price yet
    t = priced(conn, trip(conn, vid, "2027-01-04T08:00:00+00:00", "2027-01-04T09:00:00+00:00", 90, 70))
    assert t["electric_price"] == round(after, 4)


def test_a_corrected_charge_price_changes_the_trips_after_it(conn):
    vid = _vid(conn)
    cid = charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 0, 100, 10.0)
    tid = trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 100, 80)
    assert priced(conn, tid)["cost"] == 2.0  # 10 kWh at 0.20
    conn.execute("UPDATE charges SET cost_manual=20.0 WHERE id=?", (cid,))
    conn.commit()
    assert priced(conn, tid)["cost"] == 4.0


def test_a_manual_trip_price_and_an_imported_total_still_win(conn):
    vid = _vid(conn)
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 0, 100, 10.0)
    manual = priced(conn, trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 100, 80,
                               electric_price_manual=0.50))
    assert (manual["price_basis"]["electric"], manual["cost"]) == ("manual", 5.0)
    imported = priced(conn, trip(conn, vid, "2027-01-03T08:00:00+00:00", "2027-01-03T09:00:00+00:00", 80, 60, cost=7.5))
    assert (imported["cost"], imported["price_basis"]["total"]) == (7.5, "manual")


def test_an_imported_public_charge_without_levels_blends_from_the_level_before(conn):
    vid = _vid(conn)
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 0, 100, 10.0)  # 0.20
    trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 100, 40)
    # the trip export only knows that 40 points were gained at a public charger, for 15.80 (0.79 per kWh)
    trip(conn, vid, "2027-01-03T08:00:00+00:00", "2027-01-03T12:00:00+00:00", 40, 50, public_soc_gained=40)
    charge(conn, vid, "2027-01-03T08:00:00+00:00", "2027-01-03T12:00:00+00:00", None, None, 15.80, battery=20.0,
           source="import-trip")
    t = priced(conn, trip(conn, vid, "2027-01-04T08:00:00+00:00", "2027-01-04T09:00:00+00:00", 50, 30))
    assert t["electric_price"] == round((40 * 0.20 + 40 * 0.79) / 80, 4)  # the level before: the earlier trip's 40 %


def test_on_a_hybrid_a_rise_during_a_drive_enters_at_zero(conn):
    vid = _vid(conn)
    profile.refresh(conn, vid, {"fuel": {"car_type": "HYBRID"}, "charging": {"range_km": 55}},
                    {"charging": "present", "fuelStatus": "present"}, {"soc": 50, "fuel_pct": 48}, "2027-01-01T00:00:00Z")
    conn.commit()
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 0, 50, 5.0)  # 25 kWh, 0.20
    trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 50, 75)  # the engine charged 25 points
    t = priced(conn, trip(conn, vid, "2027-01-03T08:00:00+00:00", "2027-01-03T09:00:00+00:00", 75, 55))
    assert t["electric_price"] == round(50 * 0.20 / 75, 4)


def test_a_battery_car_never_counts_a_rise_during_a_drive(conn):
    vid = _vid(conn)
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 0, 50, 5.0)
    trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 50, 52)  # downhill, rounding
    t = priced(conn, trip(conn, vid, "2027-01-03T08:00:00+00:00", "2027-01-03T09:00:00+00:00", 52, 40))
    assert t["electric_price"] == 0.2


def test_each_car_has_its_own_price(conn):
    vid = _vid(conn)
    conn.execute("INSERT INTO vehicles(vin, battery_kwh) VALUES('VIN2', 50)")
    other = _vid(conn, "VIN2")
    charge(conn, other, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 0, 100, 40.0)  # 0.80
    mine = priced(conn, trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 80, 60))
    theirs = priced(conn, trip(conn, other, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 80, 60))
    assert (mine["price_basis"]["electric"], theirs["electric_price"]) == ("home", 0.8)


def test_the_trips_page_the_csv_export_and_home_assistant_agree(conn):
    vid = _vid(conn)
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 20, 80, 23.70)
    tid = trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 80, 33)
    page = priced(conn, tid)
    row = next(csv.DictReader(io.StringIO(exporter.trip_csv(conn, vid, "Europe/Berlin"))))
    ha = ha_values.Values(conn)._last_trip(vid, True, False, pricing.Book(conn, costs.load_tariff(conn)))
    assert float(row["Total cost"]) == page["cost"] == ha["last_trip_cost"]


def test_the_trips_list_reports_what_the_charges_of_the_same_days_cost():
    from .test_web import add_charge, add_trip, connected

    c, conn, api, vid = connected()
    add_charge(conn, vid, started_at="2027-03-01T18:00:00+00:00", ended_at="2027-03-01T20:00:00+00:00",
               energy_kwh=10.0, cost_manual=4.0)
    add_charge(conn, vid, started_at="2027-03-10T18:00:00+00:00", ended_at="2027-03-10T20:00:00+00:00",
               energy_kwh=10.0, cost_manual=6.0)
    add_trip(conn, vid, started_at="2027-03-02T08:00:00+00:00", ended_at="2027-03-02T09:00:00+00:00", energy_kwh=5.0)
    conn.commit()
    assert c.get(f"/api/vehicles/{vid}/trips").json()["charged_cost"] == 10.0
    assert c.get(f"/api/vehicles/{vid}/trips?from=2027-03-01&to=2027-03-05").json()["charged_cost"] == 4.0
    assert c.get(f"/api/vehicles/{vid}/trips?from=2027-04-01").json()["charged_cost"] is None


def test_steps_are_empty_without_charges(conn):
    vid = _vid(conn)
    assert blend.steps(conn, vid, pricing.Book(conn, costs.load_tariff(conn))) == []
    assert blend.price_at([], "2027-01-01T00:00:00+00:00") is None


def _balance(conn, vid, frm=None, to=None):
    from skoda_mate import balance

    tariff = costs.load_tariff(conn)
    book = pricing.Book(conn, tariff)
    return balance.balance(conn, vid, book, tariff, frm, to, "2027-02-01T00:00:00+00:00", 10.0)


def test_the_money_adds_up_charged_equals_trips_plus_what_is_left_in_the_battery(conn):
    vid = _vid(conn)
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 0, 100, 10.0)  # 50 kWh at 0.20
    trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 100, 60)  # 20 kWh = 4.00
    assert _balance(conn, vid) == {"charged": 10.0, "trips": 4.0, "parked": 0.0, "battery": 6.0, "rest": 0.0}


def test_a_rise_no_charge_explains_ends_up_in_the_rest(conn):
    vid = _vid(conn)
    charge(conn, vid, "2027-01-01T10:00:00+00:00", "2027-01-01T11:00:00+00:00", 0, 100, 10.0)
    trip(conn, vid, "2027-01-02T08:00:00+00:00", "2027-01-02T09:00:00+00:00", 100, 60)
    trip(conn, vid, "2027-01-03T08:00:00+00:00", "2027-01-03T09:00:00+00:00", 90, 50)  # 30 points nobody charged
    b = _balance(conn, vid)
    assert (b["trips"], b["battery"], b["rest"]) == (8.0, 5.0, -3.0)  # used 8.00, 30 points = 3.00 were never paid for


def test_the_balance_is_empty_without_a_known_battery_level_or_cost(conn):
    vid = _vid(conn)
    assert _balance(conn, vid) is None
