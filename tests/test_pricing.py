import pytest

from skoda_mate import costs, pricing, schema


@pytest.fixture
def conn():
    c = schema.connect(":memory:")
    yield c
    c.close()


def _vehicle(conn, vin):
    return conn.execute("INSERT INTO vehicles(vin,name) VALUES(?,?)", (vin, vin)).lastrowid


def test_canonical_accepts_z_offsets_and_microseconds():
    assert pricing.canonical("2026-06-03T10:00:00Z") == "2026-06-03T10:00:00+00:00"
    assert pricing.canonical("2026-06-03T12:00:00+02:00") == "2026-06-03T10:00:00+00:00"
    assert pricing.canonical("2026-06-03T10:00:00.123456+00:00") == "2026-06-03T10:00:00+00:00"
    assert pricing.canonical("2026-06-03T10:00:00") == "2026-06-03T10:00:00+00:00"  # naive means UTC


def test_effective_uses_the_latest_point_at_or_before(conn):
    pricing.record(conn, "home_kwh", 0.30, at="2026-01-01T00:00:00+00:00")
    pricing.record(conn, "home_kwh", 0.42, at="2026-06-01T00:00:00+00:00")
    assert pricing.effective(conn, "home_kwh", "2026-05-31T23:59:59+00:00") == (0.30, "history")
    assert pricing.effective(conn, "home_kwh", "2026-06-01T00:00:00+00:00") == (0.42, "history")
    assert pricing.effective(conn, "home_kwh", "2020-01-01T00:00:00+00:00") == (0.30, "history")


def test_at_none_means_now(conn):
    pricing.record(conn, "home_kwh", 0.35)  # no date: now
    assert pricing.effective(conn, "home_kwh")[0] == 0.35


def test_no_points_fall_back_to_the_current_value(conn):
    assert pricing.effective(conn, "home_kwh", None, current=0.33) == (0.33, "current")
    assert pricing.effective(conn, "home_kwh", None) == (None, "none")


def test_fuel_points_are_per_vehicle(conn):
    vid1, vid2 = _vehicle(conn, "VIN1"), _vehicle(conn, "VIN2")
    pricing.record(conn, "fuel", 1.80, vehicle_id=vid1)
    assert pricing.effective(conn, "fuel", vehicle_id=vid1) == (1.80, "history")
    assert pricing.effective(conn, "fuel", vehicle_id=vid2, current=1.95) == (1.95, "current")


def test_recording_the_same_instant_twice_updates_the_point(conn):
    pricing.record(conn, "home_kwh", 0.30, at="2026-01-01T00:00:00+00:00")
    pricing.record(conn, "home_kwh", 0.31, at="2026-01-01T00:00:00Z")  # same instant, another spelling
    assert [p["price"] for p in pricing.history(conn, "home_kwh")] == [0.31]


def test_ensure_seeds_the_current_price_at_epoch_once(conn):
    pricing.ensure(conn, {"home_kwh": 0.30, "public_ac_kwh": 0.55, "public_dc_kwh": 0.79})
    pricing.ensure(conn, {"home_kwh": 0.99, "public_ac_kwh": 0.55, "public_dc_kwh": 0.79})
    rows = pricing.history(conn, "home_kwh")
    assert len(rows) == 1 and rows[0]["price"] == 0.30 and rows[0]["valid_from"] == pricing.EPOCH


def test_schema_adds_the_table_and_the_manual_price_columns(conn):
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(price_history)")}
    assert {"id", "vehicle_id", "kind", "price", "valid_from", "created_at"} <= cols
    trip_cols = {r["name"] for r in conn.execute("PRAGMA table_info(trips)")}
    assert {"electric_price_manual", "fuel_price_manual"} <= trip_cols
    assert "price_kwh_manual" in {r["name"] for r in conn.execute("PRAGMA table_info(charges)")}


def test_book_prices_a_trip_at_its_start(conn):
    vid = _vehicle(conn, "VIN")
    pricing.record(conn, "home_kwh", 0.30, at="2026-01-01T00:00:00+00:00")
    pricing.record(conn, "home_kwh", 0.42, at="2026-06-01T00:00:00+00:00")
    pricing.record(conn, "fuel", 1.80, at="2026-01-01T00:00:00+00:00", vehicle_id=vid)
    book = pricing.Book(conn, {**costs.DEFAULT_TARIFF, "home_kwh": 0.42})
    t = {"vehicle_id": vid, "started_at": "2026-05-31T22:00:00Z", "energy_kwh": 10.0, "fuel_l": 2.0}
    tariff, fuel, basis = book.trip(vid, t)
    assert (tariff["home_kwh"], fuel) == (0.30, 1.80)
    assert basis == {"electric": "history", "fuel": "history"}
    assert costs.trip_cost(t, tariff, fuel) == {"electric_cost": 3.0, "fuel_cost": 3.6, "cost": 6.6, "cost_partial": False}


def test_book_prefers_a_manual_trip_price_for_its_own_kind(conn):
    vid = _vehicle(conn, "VIN")
    book = pricing.Book(conn, {**costs.DEFAULT_TARIFF, "home_kwh": 0.30})
    t = {"vehicle_id": vid, "started_at": "2026-06-03T10:00:00+00:00", "energy_kwh": 10.0, "fuel_l": 2.0,
         "electric_price_manual": 0.20, "fuel_price_manual": 1.60}
    tariff, fuel, basis = book.trip(vid, t)
    assert (tariff["home_kwh"], fuel, basis) == (0.20, 1.60, {"electric": "manual", "fuel": "manual"})


def test_book_uses_the_tariff_of_the_date(conn):
    pricing.record(conn, "public_dc_kwh", 0.69, at="2026-01-01T00:00:00+00:00")
    pricing.record(conn, "public_dc_kwh", 0.89, at="2026-06-01T00:00:00+00:00")
    book = pricing.Book(conn, {**costs.DEFAULT_TARIFF, "public_dc_kwh": 0.89})
    assert book.tariff_at("2026-03-01T00:00:00+00:00")["public_dc_kwh"] == 0.69
    assert book.tariff_at("2026-07-01T00:00:00+00:00")["public_dc_kwh"] == 0.89


def test_point_is_the_row_behind_the_value(conn):
    pricing.record(conn, "home_kwh", 0.30, at="2026-01-01T00:00:00+00:00")
    book = pricing.Book(conn, {**costs.DEFAULT_TARIFF, "home_kwh": 0.30})
    assert book.point("home_kwh", "2026-02-01T00:00:00+00:00")["valid_from"] == "2026-01-01T00:00:00+00:00"
    assert book.point("fuel", "2026-02-01T00:00:00+00:00", vehicle_id=99) is None

