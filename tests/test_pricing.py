import pytest

from skoda_mate import pricing, schema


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
