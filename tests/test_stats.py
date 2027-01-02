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
                 "charge_type,max_power_kw) VALUES(?,?,?,?,?,?,?,?,?)",
                 (vid, "2027-01-20T18:00:00+00:00", "2027-01-20T23:00:00+00:00", 20, 80, 50.0, 46.2, "AC", 11.0))
    b = stats.battery(conn, vid)
    assert (b["charging_efficiency"], b["estimate_kwh_at_wall"], b["samples"]) == (0.924, 83.3, 1)


def test_capacity_estimate_leaves_out_charges_without_power_readings():
    """Regression (#123): their wall energy comes from the battery level and the capacity in Settings, so the estimate
    gave back that capacity (77.0), or 77 / 0.9 = 85.6 with a hole in the readings, as if it were measured."""
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999999", "Enyaq", None, 77.0)

    def charge(day, hours, power):
        """20 to 50 %, read at these hours and seen over at the last one."""
        for h, soc in zip(hours[:-1], (20, 30, 40), strict=False):
            recorder.ingest(conn, vid, {"ts": f"2027-01-{day}T{h}:00:00+00:00", "soc": soc, "charging": True,
                                        "charge_state": "CHARGING", "charge_type": "AC", "charge_power_kw": power})
        recorder.ingest(conn, vid, {"ts": f"2027-01-{day}T{hours[-1]}:00:00+00:00", "soc": 50, "charging": False,
                                    "charge_state": "READY_FOR_CHARGING"})

    charge("05", (10, 11, 12, 13), None)
    charge("06", (10, 14), None)
    assert conn.execute("SELECT COUNT(*) FROM charges WHERE energy_kwh>0 AND end_soc-start_soc>=30").fetchone()[0] == 2
    b = stats.battery(conn, vid)
    assert (b["estimate_kwh_at_wall"], b["samples"], b["charging_efficiency"]) == (None, 0, None)
    charge("07", (10, 11, 12, 13), 11.0)
    b = stats.battery(conn, vid)
    assert (b["estimate_kwh_at_wall"], b["samples"], b["charging_efficiency"]) == (91.7, 1, 0.84)  # 27.5 kWh for 30 %
