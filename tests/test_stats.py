from skoda_mate import costs, places, recorder, schema, stats


def test_odometer_distance_per_month_counts_drives_that_were_never_a_trip():
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999999", "Enyaq", None, 77.0)
    def rd(ts, odo):
        recorder.ingest(conn, vid, {"ts": ts, "soc": 50, "charging": False, "mileage_km": odo})
    rd("2027-01-10T08:00:00+00:00", 1000)
    rd("2027-01-31T20:00:00+00:00", 1100)
    rd("2027-02-02T08:00:00+00:00", 1180)  # the 80 km between 31 Jan and 2 Feb belong to February
    rd("2027-02-20T08:00:00+00:00", 1300)
    rd("2027-04-01T08:00:00+00:00", 1350)  # March has no reading: April carries the difference from February's last one
    months = {m["month"]: m for m in stats.monthly(conn, vid, costs.DEFAULT_TARIFF)}
    assert months["2027-01"]["odo_km"] == 100  # first month: highest minus lowest
    assert months["2027-02"]["odo_km"] == 200  # 1300 - 1100
    assert months["2027-04"]["odo_km"] == 50
    # the odometer is the authority: derived trips can only ever add up to (at most) what it measured
    assert all(m["km"] <= m["odo_km"] + 1e-6 for m in months.values() if m["odo_km"] is not None)
    t = stats.totals(conn, vid, costs.DEFAULT_TARIFF)
    assert t["odometer_km"] == 1350 and t["odometer_tracked_km"] == 350 and t["odometer_tracked_since"].startswith("2027-01-10")


def test_monthly_cost_uses_the_price_of_a_priced_place():
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999999", "Enyaq")
    places.create(conn, {"name": "Work", "kind": "work", "lat": 52.5, "lon": 13.4, "price_kwh": 0.50})
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,duration_min,charge_type,lat,lon) "
                 "VALUES(?,?,?,?,?,?,?,?)",
                 (vid, "2027-02-10T18:00:00+00:00", "2027-02-10T19:00:00+00:00", 10.0, 60, "AC", 52.5, 13.4))
    places.assign_all(conn)
    (m,) = stats.monthly(conn, vid, costs.DEFAULT_TARIFF)
    # 10 kWh at Work's 0.50 sit in the month's cost bucket, not the 0.55 public AC tariff
    assert m["cost"] == 5.0 and m["public_kwh"] == 10.0 and m["cost_known"] is True




def test_phev_month_has_both_consumptions_and_costs():
    from skoda_mate import profile
    conn = schema.connect(':memory:')
    vid = recorder.upsert_vehicle(conn, 'TMBPHEV0000000001', 'Superb iV', None, 13.0)
    profile.refresh(conn, vid, {'fuel': {'car_type': 'HYBRID'}},
                    {'charging': 'present', 'fuelStatus': 'present'}, {}, '2027-02-01T00:00:00+00:00')
    conn.execute('UPDATE vehicles SET tank_capacity=45, fuel_price=1.8 WHERE id=?', (vid,))
    conn.execute('INSERT INTO trips(vehicle_id,cloud_id,started_at,ended_at,distance_km,energy_kwh,fuel_l,energy_basis) '
                 'VALUES(?,?,?,?,?,?,?,?)',
                 (vid, 't1', '2027-02-10T08:00:00+00:00', '2027-02-10T09:00:00+00:00', 110, 2.0, 5.4, 'mixed'))
    conn.execute('INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,duration_min,charge_type) '
                 'VALUES(?,?,?,?,?,?)',
                 (vid, '2027-02-11T18:00:00+00:00', '2027-02-11T19:00:00+00:00', 10.0, 60, 'AC'))
    m = stats.monthly(conn, vid, costs.DEFAULT_TARIFF)[0]
    assert m['fuel_l'] == 5.4 and m['fuel_km'] == 110 and m['fuel_l_100km'] == 4.91
    assert m['electric_cost'] == 3.0 and m['fuel_cost'] == 9.72 and m['cost'] == 12.72
    assert m['kwh_100km'] == 1.8


def test_fuel_cost_without_a_fuel_price_is_unknown_not_zero():
    from skoda_mate import profile
    conn = schema.connect(':memory:')
    vid = recorder.upsert_vehicle(conn, 'TMBDIESEL00000001', 'Octavia')
    profile.refresh(conn, vid, {'fuel': {'car_type': 'DIESEL'}},
                    {'charging': 'unsupported', 'fuelStatus': 'present'}, {}, '2027-02-01T00:00:00+00:00')
    conn.execute('INSERT INTO trips(vehicle_id,cloud_id,started_at,ended_at,distance_km,fuel_l,energy_basis) '
                 'VALUES(?,?,?,?,?,?,?)', (vid, 't1', '2027-02-10T08:00:00+00:00', '2027-02-10T09:00:00+00:00', 100, 6.0, 'fuel'))
    (m,) = stats.monthly(conn, vid, costs.DEFAULT_TARIFF)
    assert m['fuel_cost'] is None and m['cost'] is None and m['cost_partial'] is True
    t = stats.totals(conn, vid, costs.DEFAULT_TARIFF)
    assert t['fuel_cost'] is None and t['cost'] is None and t['cost_per_100km'] is None and t['cost_partial'] is True
    assert t['fuel_l'] == 6.0  # the amount is still known


def test_totals_without_any_reading_do_not_crash():
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999999", "Enyaq")
    t = stats.totals(conn, vid, costs.DEFAULT_TARIFF)
    assert t["odometer_km"] is None and t["odometer_tracked_km"] is None and t["km"] == 0


def test_battery_page_counts_only_measured_charges():
    """Regression: inferred charges (and those read off a trip export) get their wall energy from the default 90 %
    efficiency, so counting them showed "Charging efficiency 90.0 %" as if measured, and filled the capacity estimate
    with exactly 77 / 0.9 = 85.6 kWh per 100 %."""
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999999", "Enyaq", None, 77.0)
    for day, source in (("2027-01-05", "inferred"), ("2027-01-12", "import-trip")):
        conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,start_soc,end_soc,energy_kwh,energy_battery_kwh,"
                     "charge_type,source) VALUES(?,?,?,?,?,?,?,?,?)",
                     (vid, f"{day}T18:00:00+00:00", f"{day}T23:00:00+00:00", 20, 80, round(46.2 / 0.9, 2), 46.2, "AC", source))
    b = stats.battery(conn, vid)
    assert (b["charging_efficiency"], b["estimate_kwh_at_wall"], b["samples"]) == (None, None, 0)
    assert recorder.measured_efficiency(conn, vid) is None
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,start_soc,end_soc,energy_kwh,energy_battery_kwh,"
                 "charge_type) VALUES(?,?,?,?,?,?,?,?)",
                 (vid, "2027-01-20T18:00:00+00:00", "2027-01-20T23:00:00+00:00", 20, 80, 50.0, 46.2, "AC"))
    b = stats.battery(conn, vid)
    assert (b["charging_efficiency"], b["estimate_kwh_at_wall"], b["samples"]) == (0.924, 83.3, 1)


def _trip(conn, vid, start, km, kwh=None, fuel=None, **cols):
    row = {"vehicle_id": vid, "cloud_id": start, "started_at": start, "ended_at": start.replace("T08", "T09"),
           "distance_km": km, "energy_kwh": kwh, "fuel_l": fuel, **cols}
    conn.execute(f"INSERT INTO trips({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))


def test_cost_per_100km_comes_from_the_trips_not_from_the_charges():
    """Regression (#125): months of imported trips against two days of charging showed 0.04 per 100 km."""
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999999", "Enyaq", None, 77.0)
    for month in ("2026-10", "2026-11", "2026-12"):
        _trip(conn, vid, f"{month}-05T08:00:00+00:00", 1000, 106.0)
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,cost_manual,charge_type) VALUES(?,?,?,?,?,?)",
                 (vid, "2027-01-01T18:00:00+00:00", "2027-01-01T19:00:00+00:00", 8.0, 3.88, "AC"))
    ms = stats.monthly(conn, vid, costs.DEFAULT_TARIFF)
    t = stats.totals(conn, vid, costs.DEFAULT_TARIFF, ms)
    assert t["cost_per_100km"] == 3.53  # 10.6 kWh/100 km at the home price 0.30 with 10 % charging losses
    assert t["cost"] == 3.88  # what was charged stays the charging total
    # a shorter period is summed from the months in the dashboard: each carries both sides of the division
    assert [(m["trip_cost"], m["trip_cost_km"], m["trip_cost_trips"]) for m in ms] == [(35.33, 1000, 1)] * 3 + [(0, 0, 0)]


def test_cost_per_100km_leaves_out_the_distance_of_trips_without_a_cost():
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999999", "Enyaq", None, 77.0)
    _trip(conn, vid, "2027-01-01T08:00:00+00:00", 100, 20.0, cost=6.0)
    _trip(conn, vid, "2027-01-02T08:00:00+00:00", 300)  # no energy: its cost is unknown
    _trip(conn, vid, "2027-01-03T08:00:00+00:00", 50, 10.0, fuel=3.0)  # fuel without a price: only part of its cost is known
    t = stats.totals(conn, vid, costs.DEFAULT_TARIFF)
    assert (t["cost_per_100km"], t["trip_cost_trips"], t["trips"]) == (6.0, 1, 3)


def test_cost_per_100km_without_a_priced_trip_is_unknown_and_free_energy_is_zero():
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999999", "Enyaq", None, 77.0)
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,charge_type) VALUES(?,?,?,?,?)",
                 (vid, "2027-01-01T18:00:00+00:00", "2027-01-01T19:00:00+00:00", 8.0, "AC"))
    _trip(conn, vid, "2027-01-02T08:00:00+00:00", 300)
    assert stats.totals(conn, vid, costs.DEFAULT_TARIFF)["cost_per_100km"] is None
    _trip(conn, vid, "2027-01-03T08:00:00+00:00", 100, 20.0, electric_price_manual=0.0)
    assert stats.totals(conn, vid, costs.DEFAULT_TARIFF)["cost_per_100km"] == 0


def test_cost_per_100km_of_a_hybrid_has_both_energies():
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBPHEV0000000001", "Superb iV", None, 13.0)
    _trip(conn, vid, "2027-01-02T08:00:00+00:00", 100, 5.0, fuel=3.0, electric_price_manual=0.4, fuel_price_manual=2.0)
    assert stats.totals(conn, vid, costs.DEFAULT_TARIFF)["cost_per_100km"] == 8.0  # 2.00 electricity + 6.00 fuel
