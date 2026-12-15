import pytest

from skoda_mate import costs, presenters, pricing, schema
from tests.helpers import make_app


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
    # no priced charge yet: the home price of the trip's date, plus the default charging losses (blend.py)
    assert (tariff["home_kwh"], fuel) == (pytest.approx(0.30 / 0.9), 1.80)
    assert basis == {"electric": "home", "fuel": "history"}
    assert costs.trip_cost(t, tariff, fuel) == {"electric_cost": 3.33, "fuel_cost": 3.6, "cost": 6.93, "cost_partial": False}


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



def test_saving_a_changed_tariff_appends_one_point_and_an_unchanged_save_none(conn):
    pricing.ensure(conn, costs.load_tariff(conn))
    costs.save_tariff(conn, {**costs.load_tariff(conn), "home_kwh": 0.34})
    assert [p["price"] for p in pricing.history(conn, "home_kwh")] == [0.30, 0.34]
    costs.save_tariff(conn, {**costs.load_tariff(conn), "home_kwh": 0.34})
    assert len(pricing.history(conn, "home_kwh")) == 2


def test_set_fuel_price_records_the_change_and_a_clearing_null(conn):
    vid = _vehicle(conn, "VIN")
    pricing.set_fuel_price(conn, vid, 1.95)
    assert pricing.effective(conn, "fuel", vehicle_id=vid) == (1.95, "history")
    assert conn.execute("SELECT fuel_price FROM vehicles WHERE id=?", (vid,)).fetchone()[0] == 1.95
    pricing.set_fuel_price(conn, vid, None)
    assert pricing.effective(conn, "fuel", vehicle_id=vid) == (None, "history")
    assert conn.execute("SELECT fuel_price FROM vehicles WHERE id=?", (vid,)).fetchone()[0] is None


def test_saving_an_unchanged_fuel_price_records_no_point(conn):
    """Regression: every save on the Prices page sent fuel_price and recorded a point dated now, even when only the
    electricity price changed. A later fix to an older point then stopped at that silent point, and an empty field
    on a car without any fuel price wrote a NULL point that left its whole history unpriced."""
    vid = _vehicle(conn, "VIN")
    pricing.set_fuel_price(conn, vid, None)  # empty field, no fuel price yet: nothing to record
    assert pricing.history(conn, "fuel", vehicle_id=vid) == []
    pricing.set_fuel_price(conn, vid, 1.70, at="2026-01-01T00:00:00+00:00")
    pricing.set_fuel_price(conn, vid, 1.70)  # a Prices save that changed something else
    assert [p["price"] for p in pricing.history(conn, "fuel", vehicle_id=vid)] == [1.70]
    pricing.set_fuel_price(conn, vid, 1.80)  # a real change still counts
    assert [p["price"] for p in pricing.history(conn, "fuel", vehicle_id=vid)] == [1.70, 1.80]


def test_sync_current_ignores_a_future_point(conn):
    pricing.record(conn, "home_kwh", 0.30, at="2026-01-01T00:00:00+00:00")
    future = pricing.add_point(conn, "home_kwh", 0.60, "2099-01-01T00:00:00+00:00")
    assert pricing.sync_current(conn, "home_kwh") == 0.30
    assert costs.load_tariff(conn)["home_kwh"] == 0.30
    pricing.delete_point(conn, future["id"])
    assert pricing.sync_current(conn, "home_kwh") == 0.30


def test_editing_the_newest_point_moves_the_current_price(conn):
    pricing.add_point(conn, "home_kwh", 0.30, "2026-01-01T00:00:00+00:00")
    second = pricing.add_point(conn, "home_kwh", 0.42, "2026-06-01T00:00:00+00:00")
    assert costs.load_tariff(conn)["home_kwh"] == 0.42
    pricing.edit_point(conn, second["id"], 0.50, "2026-06-01T00:00:00+00:00")
    assert costs.load_tariff(conn)["home_kwh"] == 0.50
    pricing.edit_point(conn, second["id"], 0.42, "2099-01-01T00:00:00+00:00")
    assert costs.load_tariff(conn)["home_kwh"] == 0.30


def test_the_last_point_of_a_kind_cannot_be_deleted(conn):
    point = pricing.add_point(conn, "home_kwh", 0.30, "2026-01-01T00:00:00+00:00")
    with pytest.raises(ValueError):
        pricing.delete_point(conn, point["id"])


def test_start_up_seeds_the_timeline(tmp_path):
    app, conn = make_app(db_path=str(tmp_path / "t.db"))
    assert len(pricing.history(conn, "home_kwh")) == 1
    assert pricing.history(conn, "home_kwh")[0]["price"] == 0.30



def test_trip_out_reports_the_price_it_used_and_its_basis(conn):
    vid = _vehicle(conn, "VIN")
    pricing.record(conn, "home_kwh", 0.30, at="2026-01-01T00:00:00+00:00")
    book = pricing.Book(conn, {**costs.DEFAULT_TARIFF, "home_kwh": 0.30})
    t = {"id": 1, "vehicle_id": vid, "started_at": "2026-02-01T10:00:00+00:00", "ended_at": "2026-02-01T11:00:00+00:00",
         "energy_kwh": 10.0, "cost": None, "route_json": None, "merged_json": None, "fuel_l": None, "distance_km": 50.0}
    out = presenters.trip_out(t, book.tariff, book=book)
    assert (out["electric_price"], out["cost"], out["price_basis"]) == (0.3333, 3.33, {"electric": "home", "fuel": "none"})
    assert out["electric_price_from"] == "2026-01-01T00:00:00+00:00"


def test_trip_out_still_works_without_a_book():
    t = {"id": 2, "energy_kwh": 10.0, "cost": None, "route_json": None, "merged_json": None, "ended_at": "2026-02-01T11:00:00Z"}
    out = presenters.trip_out(t, {**costs.DEFAULT_TARIFF, "home_kwh": 0.30}, 1.80)
    assert out["price_basis"] == {"electric": "current", "fuel": "current"}



def test_catch_up_moves_the_current_price_once_a_dated_change_has_begun(conn):
    vid = _vehicle(conn, "VIN")
    pricing.add_point(conn, "home_kwh", 0.30, "2026-01-01T00:00:00+00:00")
    pricing.set_fuel_price(conn, vid, 1.70, at="2026-01-01T00:00:00+00:00")
    # A change saved for a future day, whose day has now come: written without a sync, as it was when it was future.
    pricing.record(conn, "home_kwh", 0.55, at="2026-02-01T00:00:00+00:00")
    pricing.record(conn, "fuel", 1.95, at="2026-02-01T00:00:00+00:00", vehicle_id=vid)
    assert costs.load_tariff(conn)["home_kwh"] == 0.30
    pricing.catch_up(conn)
    assert costs.load_tariff(conn)["home_kwh"] == 0.55
    assert conn.execute("SELECT fuel_price FROM vehicles WHERE id=?", (vid,)).fetchone()[0] == 1.95


def test_catch_up_leaves_a_future_change_alone(conn):
    pricing.add_point(conn, "home_kwh", 0.30, "2026-01-01T00:00:00+00:00")
    pricing.record(conn, "home_kwh", 0.60, at="2099-01-01T00:00:00+00:00")
    pricing.catch_up(conn)
    assert costs.load_tariff(conn)["home_kwh"] == 0.30
