from skoda_mate import profile, schema

TS = '2026-11-29T10:00:00Z'


def test_phev_needs_both_parts():
    p = profile.derive(
        {'fuel': {'car_type': 'HYBRID', 'primary': {'engine_type': 'ELECTRIC'},
                  'secondary': {'engine_type': 'GASOLINE'}}},
        {'charging': 'present', 'fuelStatus': 'present'}, {'soc': 60, 'fuel_pct': 40}, at=TS)
    assert (p.drivetrain, p.can_charge, p.has_fuel, p.fuel_type, p.fuel_unit) == (
        'phev', True, True, 'petrol', 'l')


def test_bev_without_fuel_is_bev():
    p = profile.derive({'charging': {'range_km': 400}}, {'charging': 'present', 'fuelStatus': 'unsupported'}, {}, at=TS)
    assert (p.drivetrain, p.has_battery, p.can_charge, p.has_fuel) == ('bev', True, True, False)


def test_diesel_from_fuel_only():
    p = profile.derive({'fuel': {'car_type': 'DIESEL'}}, {'charging': 'unsupported', 'fuelStatus': 'present'}, {}, at=TS)
    assert (p.drivetrain, p.has_battery, p.can_charge, p.has_fuel, p.fuel_unit) == ('ice', False, False, True, 'l')


def test_hybrid_without_charging_is_hev():
    p = profile.derive({'fuel': {'car_type': 'HYBRID', 'primary': {'engine_type': 'GASOLINE'}}},
                       {'charging': 'unsupported', 'fuelStatus': 'present'}, {'soc': 30}, at=TS)
    assert (p.drivetrain, p.can_charge, p.has_battery) == ('hev', False, True)


def test_missing_fuel_keeps_phev():
    old = profile.VehicleProfile('phev', 'petrol', 'l', True, True, True, 'known', 'api', TS)
    p = profile.derive({'charging': {}}, {'charging': 'present', 'fuelStatus': 'disabled'}, {}, old, at=TS)
    assert (p.drivetrain, p.has_fuel, p.can_charge, p.source, p.confidence) == ('phev', True, True, 'api', 'partial')
    assert (p.fuel_type, p.fuel_unit) == ('petrol', 'l')


def test_both_unsupported_keeps_previous():
    old = profile.VehicleProfile('ice', 'diesel', 'l', False, False, True, 'known', 'api', TS)
    p = profile.derive({}, {'charging': 'unsupported', 'fuelStatus': 'unsupported'}, {}, old, at=TS)
    assert (p.drivetrain, p.confidence) == ('ice', 'partial')


def test_cng_defaults_to_kg():
    p = profile.derive({'fuel': {'car_type': 'CNG'}}, {'charging': 'unsupported', 'fuelStatus': 'present'}, {}, at=TS)
    assert (p.drivetrain, p.fuel_type, p.fuel_unit) == ('ice', 'cng', 'kg')


def test_backfill_reads_sections():
    conn = schema.connect(':memory:')
    vid = conn.execute("INSERT INTO vehicles(vin,name) VALUES('VIN','Car')").lastrowid
    conn.execute("INSERT INTO vehicle_state(vehicle_id,key,json,fetched_at) VALUES(?,?,?,?)",
                 (vid, 'fuel', '{"carType": "DIESEL"}', TS))
    assert profile.backfill(conn) == 1
    assert profile.load(conn, vid).drivetrain == 'ice'


def test_migration_adds_all_columns():
    conn = schema.connect(':memory:')
    veh = {r['name'] for r in conn.execute('PRAGMA table_info(vehicles)')}
    snap = {r['name'] for r in conn.execute('PRAGMA table_info(snapshots)')}
    trips = {r['name'] for r in conn.execute('PRAGMA table_info(trips)')}
    assert {'drivetrain', 'fuel_type', 'tank_capacity', 'fuel_unit', 'fuel_price', 'profile_confidence',
            'profile_seen_at'} <= veh
    assert 'total_range_km' in snap and 'fuel_l' in trips
