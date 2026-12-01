from skoda_mate import costs, places, presenters, schema

TARIFF = {"currency": "EUR", "home_kwh": 0.30, "public_ac_kwh": 0.55, "public_dc_kwh": 0.79,
          "home_lat": 50.0, "home_lon": 8.0, "home_radius_m": 150}


def test_place_price_includes_energy_minutes_and_session_fee():
    place = {"kind": "work", "price_kwh": 0.50, "price_minute": 0.02, "session_fee": 1.0, "free": 0}
    charge = {"energy_kwh": 20.0, "duration_min": 60, "charge_type": "AC"}
    assert costs.charge_cost(charge, TARIFF, place) == {"amount": 12.2, "kind": "public", "basis": "place"}


def test_manual_cost_wins_over_place_price():
    place = {"kind": "home", "price_kwh": 0.50, "free": 0}
    charge = {"energy_kwh": 20.0, "cost_manual": 7.0, "charge_type": "AC"}
    assert costs.charge_cost(charge, TARIFF, place) == {"amount": 7.0, "kind": "home", "basis": "manual"}


def test_manual_place_kind_overrides_the_place_kind():
    place = {"kind": "work", "price_kwh": 0.50, "free": 0}
    charge = {"energy_kwh": 10.0, "place_kind": "home", "charge_type": "AC"}
    assert costs.charge_cost(charge, TARIFF, place) == {"amount": 5.0, "kind": "home", "basis": "place"}


def test_free_place_costs_zero_without_energy():
    place = {"kind": "work", "price_kwh": 0.50, "price_minute": 0.02, "session_fee": 3.0, "free": 1}
    assert costs.charge_cost({"charge_type": "AC"}, TARIFF, place) == {"amount": 0.0, "kind": "public", "basis": "place"}


def test_manual_cost_wins_on_a_free_place():
    place = {"kind": "work", "free": 1}
    assert costs.charge_cost({"cost_manual": 3.0}, TARIFF, place) == {"amount": 3.0, "kind": "public", "basis": "manual"}


def test_minute_price_without_duration_is_unknown():
    place = {"kind": "work", "price_minute": 0.02, "free": 0}
    assert costs.charge_cost({"charge_type": "AC"}, TARIFF, place)["amount"] is None


def test_place_without_price_falls_back_to_tariff_and_unknown_energy_is_unknown():
    no_price = {"kind": "work", "free": 0}
    assert costs.charge_cost({"energy_kwh": 10.0, "charge_type": "AC"}, TARIFF, no_price) == {
        "amount": 5.5, "kind": "public", "basis": "tariff"}
    priced = {"kind": "work", "price_kwh": 0.50, "free": 0}
    assert costs.charge_cost({"charge_type": "AC"}, TARIFF, priced) == {"amount": None, "kind": "public", "basis": "place"}


def test_charge_out_names_the_place_and_prices_with_it():
    conn = schema.connect(":memory:")
    work = places.create(conn, {"name": "Work", "kind": "work", "lat": 50.0, "lon": 8.0, "price_kwh": 0.50})
    conn.execute("INSERT INTO vehicles(vin) VALUES(?)", ("VIN",))
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,duration_min,charge_type,lat,lon) "
                 "VALUES(1,?,?,?,?,?,?,?)",
                 ("2027-02-10T18:00:00+00:00", "2027-02-10T19:00:00+00:00", 10.0, 60, "AC", 50.0, 8.0))
    places.assign_all(conn)
    row = dict(conn.execute("SELECT * FROM charges").fetchone())
    out = presenters.charge_out(row, costs.DEFAULT_TARIFF, conn)
    assert out["place"] == {"id": work["id"], "name": "Work", "kind": "work"}
    assert out["cost"] == 5.0 and out["cost_basis"] == "place" and out["place_kind_resolved"] == "public"


def test_explicit_imported_cost_keeps_its_total_and_splits_by_the_energy_share():
    c = costs.trip_cost({'energy_kwh': 6.84, 'fuel_l': 1.92, 'cost': 5.53}, TARIFF, 1.80)
    assert c == {'electric_cost': 2.06, 'fuel_cost': 3.47, 'cost': 5.53, 'cost_partial': False}
    assert round(c['electric_cost'] + c['fuel_cost'], 2) == c['cost']


def test_explicit_cost_on_a_single_energy_trip_goes_wholly_to_that_energy():
    assert costs.trip_cost({'energy_kwh': 8.0, 'cost': 2.40}, TARIFF, None) == {
        'electric_cost': 2.40, 'fuel_cost': None, 'cost': 2.40, 'cost_partial': False}
    assert costs.trip_cost({'fuel_l': 5.0, 'cost': 9.00}, TARIFF, 1.80) == {
        'electric_cost': None, 'fuel_cost': 9.00, 'cost': 9.00, 'cost_partial': False}


def test_explicit_cost_with_one_missing_price_uses_the_other_part_as_a_residual():
    # Electric is known from the home tariff; the total then tells us what the fuel part must have been.
    assert costs.trip_cost({'energy_kwh': 10.0, 'fuel_l': 2.0, 'cost': 4.00}, TARIFF, None) == {
        'electric_cost': 3.00, 'fuel_cost': 1.00, 'cost': 4.00, 'cost_partial': False}
    # If even the known electric part is larger than the authoritative total, a split would need a negative
    # fuel cost. The total still wins; the split stays honestly unknown.
    assert costs.trip_cost({'energy_kwh': 10.0, 'fuel_l': 2.0, 'cost': 2.00}, TARIFF, None) == {
        'electric_cost': None, 'fuel_cost': None, 'cost': 2.00, 'cost_partial': False}


def test_presenter_returns_the_split_for_an_explicit_total():
    out = presenters.trip_out({'energy_kwh': 10.0, 'fuel_l': 2.0, 'cost': 4.00, 'ended_at': '2026-11-29T10:00:00+00:00',
                               'route_json': None, 'merged_json': None}, TARIFF, 1.80)
    assert (out['cost'], out['electric_cost'], out['fuel_cost'], out['cost_partial']) == (4.00, 1.82, 2.18, False)


def test_mixed_trip_splits_cost():
    c = costs.trip_cost({'energy_kwh': 2.0, 'fuel_l': 5.4}, TARIFF, 1.80)
    assert c == {'electric_cost': 0.6, 'fuel_cost': 9.72, 'cost': 10.32, 'cost_partial': False}


def test_fuel_only_without_price_is_unknown_not_free():
    c = costs.trip_cost({'energy_kwh': None, 'fuel_l': 5.4}, TARIFF, None)
    assert c == {'electric_cost': None, 'fuel_cost': None, 'cost': None, 'cost_partial': True}


def test_missing_electric_energy_does_not_create_a_zero():
    c = costs.trip_cost({'energy_kwh': None, 'fuel_l': None}, TARIFF, 1.80)
    assert c['cost'] is None and c['cost_partial'] is False


def test_a_manual_charge_price_prices_the_energy_and_keeps_a_places_fee():
    place = {"free": 0, "session_fee": 1.0, "price_minute": 0.05, "price_kwh": 0.9}
    c = {"energy_kwh": 20.0, "duration_min": 30, "price_kwh_manual": 0.49, "charge_type": "DC"}
    cc = costs.charge_cost(c, TARIFF, place)
    assert (cc["basis"], cc["amount"]) == ("manual-price", round(0.49 * 20 + 1.0 + 30 * 0.05, 2))
    assert costs.charge_cost({**c, "energy_kwh": None}, TARIFF, place)["amount"] is None
    assert costs.charge_cost({**c, "cost_manual": 4.0}, TARIFF, place)["basis"] == "manual"

