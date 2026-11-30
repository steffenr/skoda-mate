# PHEV and Diesel Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Škoda Mate correct and useful for plug-in hybrid and diesel cars through one capability profile, real fuel accounting and capability-filtered pages, without adding a Škoda API call.

**Architecture:** A new pure `skoda_mate/profile.py` derives `bev/phev/hev/ice/unknown` from the parts Mate already polls and caches it on `vehicles`. The recorder, costs, statistics, pages, export and Home Assistant read that profile instead of guessing from columns. `PAGES` gains one optional `requires` field; sidebar, router, Statistics tabs and direct-link guards all derive from it.

**Tech Stack:** Python 3.12+, FastAPI, SQLite, pytest, ruff, mypy; vanilla ES modules with no build step; Node 26 only for the DOM smoke checks.

**Spec:** `docs/superpowers/specs/2026-11-29-phev-diesel-support.md`

> **As implemented (PR #59).** Every task landed. Where the code differs from the task text below, the code wins:
> - The `/api/vehicles/{vid}/fuel` endpoint lives in `routers/reports.py` next to `/battery`, not in a new `routers/fuel.py`.
>   It also returns the fuel months, fuel totals, currency and AdBlue range.
> - The capability tests are in `scripts/dom-smoke/unit.mjs`, which CI runs, not in a separate `capabilities.test.mjs`.
>   `lib/capabilities.js` also makes a detail view (`#/charges/5`) inherit its section's requirement.
> - `DEMO_CARS=3` seeds the Enyaq, a Superb PHEV and an Octavia diesel (no `DEMO_CARS=4`). `browser_e2e.mjs` runs its
>   PHEV and diesel checks only against that demo.
> - The trip CSV gains a `Fuel used` column (Mate's own columns, before `Note`); fuel cost without a fuel price is
>   unknown (`null`), never `0`.

## Global Constraints

- **No new network calls.** Everything comes from data Mate already polls. Tests use fixtures, never the network.
- **No new runtime dependency.** Use the standard library and the existing stack.
- **Additive schema only.** New columns through `schema.EXTRA_COLUMNS`; never rebuild or delete user data.
- **One route table.** `PAGES` in `static/app.js` stays the only page list; no second menu list.
- **No `is_phev` or `is_diesel` flag.** Every rule asks `can_charge`, `has_battery` or `has_fuel`.
- **Keep BEV behaviour.** A BEV with a positive SoC drop must produce the same energy, cost and pages after the change.
- **Global battery default is BEV-only.** It is never used for a PHEV, HEV or ICE.
- **No invented totals.** `total_range_km` is never electric plus fuel range; missing is missing.
- **Translations.** Every visible string is `t()`/`tn()` with a `static/i18n/de.json` entry; backend user text is a template in `skoda_mate/messages.py`; variable text is `N_()`.
- **Tests first.** Write the failing test, run it red, implement the minimum, run it green, then commit.
- **Run the gates.** `uv run --extra dev pytest -q`, `uv run --extra dev ruff check`, `uv run --extra dev mypy`; docs/i18n checks where a task touches strings.

## Review Focus

These are the five input classes most likely to produce a plausible but wrong result. Each has a test in the task that owns the code.

1. **A PHEV trip that burns fuel but moves the SoC by zero.** The recorder must store `fuel_l` and `energy_basis='fuel'`, not `0.0 kWh`/`soc_delta`; test in Task 3.
2. **A PHEV whose `fuelStatus` is transiently disabled or missing.** The cached profile must stay `phev`, keep the Fuel page and keep `can_charge`; test in Task 1.
3. **A diesel or PHEV inheriting the global 77 kWh battery default.** Fuel cars and PHEVs must never use it; test in Tasks 1 and 3.
4. **A CNG car whose unit is kilograms but whose history is shown as litres after a unit change.** The profile default and the explicit override must be visible and not converted; test in Tasks 1 and 11.
5. **A direct `#/charges` or `#/fuel` link bypassing the filtered menu.** The route guard must show `Not available for this car`; test in Task 8.

---

## File Structure

**New**

- `skoda_mate/profile.py` — `VehicleProfile`, `derive`, `refresh`, `load`, `backfill`, `as_dict`. One responsibility: capability classification and cache.
- `skoda_mate/static/lib/capabilities.js` — `allowed(page, profile, pages)` and `visiblePages(pages, profile)`, pure and Node-testable (tests in `scripts/dom-smoke/unit.mjs`).
- `skoda_mate/static/pages/fuel.js` — the Fuel page (endpoint in `routers/reports.py`).
- `tests/test_profile.py` — classification, units, cache, backfill.

**Modified**

- `skoda_mate/schema.py`, `normalise.py`, `recorder.py`, `costs.py`, `stats.py`, `analytics.py`, `presenters.py`.
- `skoda_mate/routers/vehicles.py`, `trips.py`, `reports.py`, `settings.py`, `web.py`.
- `skoda_mate/exporter.py`, `importer.py`, `ha_mqtt.py`, `ha_values.py`, `demo.py`, `messages.py`.
- `skoda_mate/static/app.js`, `static/pages/overview.js`, `trip.js`, `trips.js`, `stats.js`, `settings.js`, `prices.js`, `control.js`, `static/lib/icons.js`, `static/i18n/de.json`.
- `tests/fixtures.py`, `test_normalise.py`, `test_recorder.py`, `test_costs.py`, `test_stats.py`, `test_analytics.py`, `test_web.py`, `test_demo.py`, `test_csv_roundtrip.py`, `test_ha_values.py`, `test_mqtt.py`.
- `scripts/dom-smoke/browser_e2e.mjs`, `docs/HOME-ASSISTANT.md`, `docs/FEATURE-PARITY.md`, `docs/DASHBOARD.md`.

---

## Task 1: Capability Profile, Schema and Backfill

**Files:**
- Create: `skoda_mate/profile.py`, `tests/test_profile.py`
- Modify: `skoda_mate/schema.py`

**Interfaces:**
- Produces: `VehicleProfile` with fields `drivetrain`, `fuel_type`, `fuel_unit`, `has_battery`, `can_charge`, `has_fuel`, `confidence`, `source`, `seen_at`.
- Produces: `derive(sections: dict, part_state: dict[str, str], snapshot: dict, previous: VehicleProfile | None = None, fuel_unit: str | None = None, at: str | None = None) -> VehicleProfile`.
- Produces: `refresh(conn, vid: int, sections: dict, part_state: dict[str, str], snapshot: dict, at: str) -> VehicleProfile`; writes without committing.
- Produces: `load(conn, vid: int) -> VehicleProfile`; `backfill(conn) -> int`; `as_dict(profile) -> dict`.
- Produces vehicle columns `drivetrain`, `fuel_type`, `tank_capacity`, `fuel_unit`, `fuel_price`, `profile_confidence`, `profile_seen_at`; snapshot column `total_range_km`; trip column `fuel_l`.

- [ ] **Step 1: Write the failing profile and schema tests**

```python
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
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_profile.py`
Expected: FAIL with `ModuleNotFoundError: skoda_mate.profile` and missing columns.

- [ ] **Step 3: Implement the profile and schema**

Add the columns through `schema.EXTRA_COLUMNS`. At the end of `schema.migrate`, call `profile.backfill(conn)` through a local import.

Implement `derive` with the spec's classification. The rules, in order:

1. Both parts `present` -> `phev`, `confidence='known'`.
2. `charging` present and `fuelStatus` explicitly `unsupported` -> `bev`.
3. `fuelStatus` present and `charging` explicitly `unsupported` -> `hev` when `carType == HYBRID` or an engine type is `ELECTRIC`; otherwise `ice`.
4. `fuelStatus` present and `charging` absent/disabled -> `phev` when `previous.can_charge`, otherwise the HEV/ICE rule.
5. `charging` present and `fuelStatus` absent/disabled -> `phev` when `previous.has_fuel`, otherwise `bev`.
6. No part present -> `previous` with `confidence='partial'`; if no previous, `unknown`.

Only `present` and `unsupported` change `confidence`; `missing`, `disabled` and `unavailable` never lower the drivetrain. `refresh` reads the existing `fuel_unit` override and passes it to `derive`, then writes `drivetrain`, `fuel_type`, `profile_confidence` and `profile_seen_at` without touching `tank_capacity`, `fuel_unit` or `fuel_price`, and without committing. `load` reads the cached row; if `drivetrain` is null it derives from `store.load_sections` and a direct `SELECT * FROM snapshots WHERE vehicle_id=? ORDER BY id DESC LIMIT 1` with `source='backfill'` and does not write. Do not import `recorder` from `profile`; that would create a cycle. `backfill` fills only null profiles and returns the count.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_profile.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/profile.py skoda_mate/schema.py tests/test_profile.py
git commit -m "feat: add vehicle capability profile and schema"
```

---

## Task 2: Normalise Range, Fuel and Fixtures

**Files:**
- Modify: `skoda_mate/normalise.py`, `tests/fixtures.py`, `tests/test_normalise.py`

**Interfaces:**
- Produces `snapshot['total_range_km']` and keeps `snapshot['range_km']` as electric range.
- Produces fixture constants `PHEV` and `DIESEL`, plus `phev(**over)` and `diesel(**over)` helpers if the existing `bev()` pattern is reused.

- [ ] **Step 1: Write the failing normalise tests**

```python
from skoda_mate import normalise
from tests import fixtures

def test_phev_keeps_electric_and_total_range_apart():
    p = normalise.parse(fixtures.PHEV, fixtures.TS)
    assert p.snapshot['range_km'] == 55.0
    assert p.snapshot['total_range_km'] == 600
    assert p.snapshot['fuel_pct'] == 40
    assert p.snapshot['fuel_range_km'] == 500

def test_diesel_has_total_range_but_no_electric_range():
    p = normalise.parse(fixtures.DIESEL, fixtures.TS)
    assert p.snapshot['range_km'] is None
    assert p.snapshot['total_range_km'] == 640
    assert p.snapshot['fuel_pct'] == 62

def test_bev_total_range_falls_back_to_electric_range():
    p = normalise.parse(fixtures.BEV, fixtures.TS)
    assert p.snapshot['range_km'] == p.snapshot['total_range_km'] == 251.0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_normalise.py -k 'range or fuel'`
Expected: FAIL because `total_range_km` is missing and the diesel copies the total into `range_km`.

- [ ] **Step 3: Implement the parse changes**

In `normalise.parse`, keep `range_km` from the charging battery only. Set `total_range_km` from `fuelStatus.totalRangeInKm` for a fuel car. For a BEV with no fuel part, copy `range_km` to `total_range_km`; leave it `None` when neither exists. Do not add electric and fuel ranges. Keep `fuel_pct` and `fuel_range_km` from the primary or secondary engine as today.

Add `PHEV` as a deep copy of `BEV` with `charging.status.battery` set to `stateOfChargeInPercent=80` and `remainingCruisingRangeInMeters=55000`, plus `fuelStatus` (`carType='HYBRID'`, `totalRangeInKm=600`, `secondaryEngineRange` with `engineType='GASOLINE'`, `currentFuelLevelInPercent=40`, `remainingRangeInKm=500`). Keep `CHARGING_UNSUPPORTED` out of its errors. Add `DIESEL` as a deep copy of `ICE`. Add `phev()` and `diesel()` override helpers beside `bev()`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_normalise.py`
Expected: PASS; the existing BEV and ICE exact assertions are updated only where the new semantics require it.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/normalise.py tests/fixtures.py tests/test_normalise.py
git commit -m "feat: keep electric and total range apart"
```

---

## Task 3: Recorder Fuel and Energy Basis

**Files:**
- Modify: `skoda_mate/recorder.py`, `tests/test_recorder.py`

**Interfaces:**
- Produces `recorder.tank_capacity(conn, vid) -> float | None` and `recorder.fuel_price(conn, vid) -> float | None`.
- Changes `recorder.battery_kwh(conn, vid)`: global fallback only for `profile.load(...).drivetrain == 'bev'`.
- Writes `trips.energy_kwh`, `trips.fuel_l`, `trips.fuel_l_100km`, `trips.energy_basis` from the spec formulas.

- [ ] **Step 1: Write the failing recorder tests**

```python
def test_phev_mixed_trip_has_both_energy_values(conn, vid):
    # start fuel 60, end 48; 110 km; 13 kWh; tank 45 L; soc 70 -> 55
    # seed the profile and tank first, then ingest the trip sequence
    trip = last_trip(conn, vid)
    assert trip['fuel_l'] == 5.4
    assert trip['fuel_l_100km'] == 4.91
    assert trip['energy_kwh'] == 1.95
    assert trip['energy_basis'] == 'mixed'

def test_fuel_only_trip_is_not_zero_kwh(conn, vid):
    trip = last_trip(conn, vid)
    assert trip['energy_kwh'] is None
    assert trip['fuel_l'] is not None
    assert trip['energy_basis'] == 'fuel'

def test_phev_never_uses_global_battery_default(conn, vid):
    # global battery_kwh 77, PHEV per-car battery_kwh NULL, soc 70 -> 50
    trip = last_trip(conn, vid)
    assert trip['energy_kwh'] is None
    assert trip['energy_basis'] != 'soc_delta'

def test_refuel_does_not_create_negative_fuel(conn, vid):
    trip = last_trip(conn, vid)
    assert trip['fuel_l'] is None
    assert trip['energy_basis'] == 'none'
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_recorder.py -k 'fuel or phev or refuel'`
Expected: FAIL because `fuel_l` is never written and `energy_kwh` is `0.0`.

- [ ] **Step 3: Implement the recorder changes**

In `_finish`, load the profile, per-car battery, tank and fuel price. Compute electric energy only when `profile.can_charge` and `start_soc > end_soc` and a per-car capacity exists. Compute fuel only when `profile.has_fuel`, tank is set, `drop > 0` and `km >= 2`. Use `fuel_l = drop / 100 * tank` and `fuel_l_100km = fuel_l / km * 100`. Set `energy_kwh=None` when there is no electric component. Set `energy_basis` to `mixed`, `soc_delta`, `fuel` or `none` using the spec table.

Persist `fuel_l` in `_close_trip`/`_trips` and select it in `last_trip`. Keep the existing fuel percentages on the trip. Do not change a BEV's positive-drop values. Add the profile-aware `battery_kwh` fallback and the tank/fuel-price getters.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_recorder.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/recorder.py tests/test_recorder.py
git commit -m "feat: record fuel energy and energy basis"
```

---

## Task 4: Trip Cost and Presenters

**Files:**
- Modify: `skoda_mate/costs.py`, `skoda_mate/presenters.py`, `skoda_mate/routers/trips.py`, `skoda_mate/routers/vehicles.py`, `skoda_mate/routers/reports.py`, `tests/test_costs.py`

**Interfaces:**
- Produces `costs.trip_cost(trip: dict, tariff: dict, fuel_price: float | None = None) -> dict` with keys `electric_cost`, `fuel_cost`, `cost`, `cost_partial`.
- Changes `presenters.trip_out(t: dict, tariff: dict, fuel_price: float | None = None, detail: bool = False) -> dict`.

- [ ] **Step 1: Write the failing cost tests**

```python
from skoda_mate import costs

TARIFF = {'home_kwh': 0.28, 'public_ac_kwh': 0.52, 'public_dc_kwh': 0.74, 'currency': 'EUR'}

def test_mixed_trip_splits_cost():
    c = costs.trip_cost({'energy_kwh': 2.0, 'fuel_l': 5.4}, TARIFF, 1.80)
    assert c == {'electric_cost': 0.56, 'fuel_cost': 9.72, 'cost': 10.28, 'cost_partial': False}

def test_fuel_only_without_price_is_unknown_not_free():
    c = costs.trip_cost({'energy_kwh': None, 'fuel_l': 5.4}, TARIFF, None)
    assert c == {'electric_cost': None, 'fuel_cost': None, 'cost': None, 'cost_partial': True}

def test_missing_electric_energy_does_not_create_a_zero():
    c = costs.trip_cost({'energy_kwh': None, 'fuel_l': None}, TARIFF, 1.80)
    assert c['cost'] is None and c['cost_partial'] is False
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_costs.py -k 'trip_cost'`
Expected: FAIL because `trip_cost` returns a float or `None`.

- [ ] **Step 3: Implement the cost and presenter changes**

Replace the truthiness test with explicit `is not None` checks. Sum known components; set `cost_partial` only when an applicable component exists but its price/value is missing. An explicit imported/manual total stays authoritative: split it by the energy shares when possible, otherwise return the total with no split; never replace it with the sum of estimates. Update every `trip_out` caller to load `recorder.fuel_price(conn, vid)` and pass it. Keep charge costs unchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_costs.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/costs.py skoda_mate/presenters.py skoda_mate/routers/trips.py skoda_mate/routers/vehicles.py skoda_mate/routers/reports.py tests/test_costs.py
git commit -m "feat: split trip cost into electric and fuel"
```

---

## Task 5: Statistics, Analytics and Fuel History

**Files:**
- Modify: `skoda_mate/stats.py`, `skoda_mate/analytics.py`, `tests/test_stats.py`, `tests/test_analytics.py`

**Interfaces:**
- Produces `stats.fuel_history(conn, vid, hours, now_iso, max_points=600) -> list[dict]`.
- `stats.monthly` and `stats.totals` add `electric_cost`, `fuel_cost`, `fuel_l`, `fuel_km`, `fuel_l_100km`, `cost_partial`; `kwh_100km` keeps its electric-distance denominator.
- `analytics.RANGE_PLAUSIBLE_KM` becomes a per-drivetrain mapping; `projected_range` returns the existing shape for BEV/PHEV and an empty/`reason='no_battery'` result for ICE.

- [ ] **Step 1: Write the failing statistics tests**

```python
def test_phev_monthly_has_both_consumptions(conn, vid):
    m = stats.monthly(conn, vid, tariff)[-1]
    assert m['fuel_l'] > 0
    assert m['fuel_l_100km'] is not None
    assert m['kwh_100km'] is not None
    assert m['electric_cost'] > 0
    assert m['fuel_cost'] > 0
    assert abs(m['cost'] - (m['electric_cost'] + m['fuel_cost'])) < 0.02

def test_diesel_has_no_electric_consumption(conn, vid):
    t = stats.totals(conn, vid, tariff)
    assert t['kwh_100km'] is None
    assert t['fuel_l_100km'] is not None
    assert t['electric_cost'] is None

def test_phev_projected_range_accepts_40_to_80_km(conn, vid):
    r = analytics.projected_range(conn, vid)
    assert r['latest'] is not None and 20 <= r['latest']['range_km'] <= 250

def test_diesel_projected_range_is_not_computed(conn, vid):
    assert analytics.projected_range(conn, vid)['latest'] is None
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_stats.py tests/test_analytics.py -k 'fuel or phev or diesel or range'`
Expected: FAIL because the new fields and PHEV range band do not exist.

- [ ] **Step 3: Implement the aggregates**

In `stats.monthly`, track `trip_kwh_km` and `trip_fuel_km` separately. Sum `energy_kwh` only when it is not `None`; sum `fuel_l` only when it is not `None`. Compute `kwh_100km` and `fuel_l_100km` from their own distances. Add fuel cost from `recorder.fuel_price`; keep charging cost as `electric_cost`; set `cost` to their sum and `cost_partial` when either is unknown. `totals` sums the same fields and uses all trip km for `cost_per_100km`.

Add `fuel_history` by selecting `recorded_at`, `fuel_pct` and `fuel_range_km` from snapshots, thinning evenly like `soc_history`, and adding trip start/end fuel levels with `src='trip'`. Change `_compute_range` to choose `RANGE_PLAUSIBLE_KM[profile.drivetrain]`; return early for `ice`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_stats.py tests/test_analytics.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/stats.py skoda_mate/analytics.py tests/test_stats.py tests/test_analytics.py
git commit -m "feat: aggregate fuel consumption and costs"
```

---

## Task 6: API Profile, Needs, Settings and Fuel Endpoint

**Files:**
- Create: `skoda_mate/routers/fuel.py`
- Modify: `skoda_mate/routers/vehicles.py`, `skoda_mate/routers/reports.py`, `skoda_mate/routers/settings.py`, `skoda_mate/web.py`, `tests/test_web.py`

**Interfaces:**
- `GET /api/vehicles` and `/overview` include `vehicle.profile`, `tank_capacity`, `fuel_unit`, `fuel_price`.
- `/overview` adds `needs_capacity`, `needs_tank`, `needs_fuel_price`.
- `PUT /api/vehicles/{vid}` accepts `battery_kwh`, `tank_capacity`, `fuel_unit`, `fuel_price`.
- `GET /api/vehicles/{vid}/fuel`; `GET /battery` returns `available=false` with a translated reason for ICE.

- [ ] **Step 1: Write the failing API tests**

```python
def test_overview_has_profile_and_needs(client, seeded_phev):
    o = client.get(f'/api/vehicles/{seeded_phev}/overview').json()
    assert o['vehicle']['profile']['drivetrain'] == 'phev'
    assert o['needs_capacity'] is True
    assert o['needs_tank'] is True
    assert o['needs_fuel_price'] is True

def test_diesel_has_no_capacity_need(client, seeded_diesel):
    o = client.get(f'/api/vehicles/{seeded_diesel}/overview').json()
    assert o['vehicle']['profile']['drivetrain'] == 'ice'
    assert o['needs_capacity'] is False
    assert o['needs_tank'] is True

def test_fuel_endpoint_refuses_bev(client, seeded_bev):
    r = client.get(f'/api/vehicles/{seeded_bev}/fuel')
    assert r.status_code == 200
    assert r.json()['available'] is False

def test_put_vehicle_accepts_tank_and_price(client, seeded_phev):
    r = client.put(f'/api/vehicles/{seeded_phev}', json={'tank_capacity': 45, 'fuel_unit': 'l', 'fuel_price': 1.8})
    assert r.status_code == 200
    o = client.get(f'/api/vehicles/{seeded_phev}/overview').json()
    assert o['vehicle']['tank_capacity'] == 45 and o['needs_tank'] is False
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_web.py -k 'profile or needs or fuel'`
Expected: FAIL with missing keys and 404 for `/fuel`.

- [ ] **Step 3: Implement the endpoints**

Use `profile.load` in `presenters.vehicle` or in the vehicle router; add `as_dict`. Compute the three needs exactly as in the spec. Extend the vehicle update model and validation; empty string or `null` clears. Add `/fuel` in a new router and include it in `web.py`; return `available=false` + `reason` for a non-fuel car, and 404 only for an unknown vehicle. Gate `/battery` with `profile.has_battery`; do not run `stats.battery` for a diesel. Include `profile` in `/api/settings` vehicles.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_web.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/routers/fuel.py skoda_mate/routers/vehicles.py skoda_mate/routers/reports.py skoda_mate/routers/settings.py skoda_mate/web.py tests/test_web.py
git commit -m "feat: expose vehicle profile and fuel data"
```

---

## Task 7: Demo PHEV and Diesel

**Files:**
- Modify: `skoda_mate/demo.py`, `skoda_mate/web.py`, `tests/test_demo.py`

**Interfaces:**
- `DEMO_CARS=3` seeds the Enyaq, a PHEV and a diesel; `1` and `2` keep their current meaning.
- `demo.seed_phev(...)` and `demo.seed_diesel(...)` write through `recorder.ingest`; `demo.vehicle_response` accepts `fuel_pct`, `car_type` and `engine_type`.

- [ ] **Step 1: Write the failing demo tests**

```python
def test_three_cars_include_phev(tmp_path):
    conn = schema.connect(str(tmp_path / 'demo.db'))
    demo.seed(conn)
    demo.seed_phev(conn)
    assert profile.load(conn, 2).drivetrain == 'phev'

def test_four_cars_include_diesel(tmp_path):
    conn = schema.connect(str(tmp_path / 'demo.db'))
    demo.seed_diesel(conn)
    p = profile.load(conn, 1)
    assert p.drivetrain == 'ice' and p.fuel_type == 'diesel' and p.can_charge is False
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_demo.py -k 'phev or diesel'`
Expected: FAIL because the seeders do not exist.

- [ ] **Step 3: Implement the demo cars**

Add a compact fuel-history seeder that writes 20-30 days of commute trips through `recorder.ingest`, with a mix of electric-only, fuel-only and mixed trips for the PHEV and fuel-only trips for the diesel. Set tank capacity and fuel price on the vehicle. `vehicle_response` must omit `charging` for the diesel and include `fuelStatus` for both. Extend `web.py` to seed the third car as both the PHEV and the diesel and include their VINs in `DemoApi`. Keep the existing BEV seed unchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_demo.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/demo.py skoda_mate/web.py tests/test_demo.py
git commit -m "test: add PHEV and diesel demo cars"
```

---

## Task 8: Capability Navigation, Route Guards and Statistics Tabs

**Files:**
- Create: `skoda_mate/static/lib/capabilities.js`, `skoda_mate/static/pages/fuel.js` (minimal placeholder until Task 10), `scripts/dom-smoke/capabilities.test.mjs`
- Modify: `skoda_mate/static/app.js`, `skoda_mate/static/pages/stats.js`, `skoda_mate/static/lib/icons.js`, `skoda_mate/static/i18n/de.json`

**Interfaces:**
- Produces `allowed(page, profile) -> bool`; true for no requirement, missing/unknown profile, or a true capability.
- `PAGES` entries gain `requires: 'can_charge' | 'has_battery' | 'has_fuel'`.
- `navPages(profile)` filters; `tabbar(profile)` uses the same list; `route` guards with the `Not available for this car` card.

- [ ] **Step 1: Write the failing capability tests**

```javascript
import test from 'node:test';
import assert from 'node:assert/strict';
import { allowed } from '../../skoda_mate/static/lib/capabilities.js';
const charges = { requires: 'can_charge' };
const fuel = { requires: 'has_fuel' };

test('unknown profile allows every page', () => {
  assert.equal(allowed(charges, { drivetrain: 'unknown', can_charge: false, has_battery: false, has_fuel: false }), true);
});
test('diesel cannot open charges', () => {
  assert.equal(allowed(charges, { drivetrain: 'ice', can_charge: false, has_battery: false, has_fuel: true }), false);
});
test('phev opens fuel and charging', () => {
  assert.equal(allowed(fuel, { drivetrain: 'phev', can_charge: true, has_battery: true, has_fuel: true }), true);
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `node --test scripts/dom-smoke/capabilities.test.mjs`
Expected: FAIL: cannot find `capabilities.js`.

- [ ] **Step 3: Implement the gate and use it everywhere**

Add `requires` to Charges, `charges/:id`, Battery and the new Fuel page. Keep Prices ungated. In `app.js`, derive `NAV` per current profile, build the tab bar from `navPages` instead of a fixed list, make `moreMenu` exclude exactly the tab paths, and guard direct routes with the friendly card. In `stats.js`, build tabs as `overview`, optional `charging`, `driving`, optional `parked`; reset a remembered unavailable tab to `overview`. Add a gas icon and the `Fuel` label.

- [ ] **Step 4: Run the checks to verify they pass**

Run: `node --test scripts/dom-smoke/capabilities.test.mjs`
Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: PASS; the BEV still has Charges and Battery, no Fuel; the PHEV demo has all three; direct `#/fuel` on a BEV shows the guard.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/static/lib/capabilities.js skoda_mate/static/pages/fuel.js skoda_mate/static/app.js skoda_mate/static/pages/stats.js skoda_mate/static/lib/icons.js skoda_mate/static/i18n/de.json scripts/dom-smoke/capabilities.test.mjs scripts/dom-smoke/browser_e2e.mjs
git commit -m "feat: gate navigation by vehicle capability"
```

---

## Task 9: Overview, Trip Detail and Trip List

**Files:**
- Modify: `skoda_mate/static/pages/overview.js`, `skoda_mate/static/pages/trip.js`, `skoda_mate/static/pages/trips.js`, `skoda_mate/static/lib/format.js`, `skoda_mate/static/i18n/de.json`

**Interfaces:**
- Consumes `overview.vehicle.profile`, `needs_*`, `total_range_km`, `fuel_pct`, `fuel_range_km`, `adblue_range_km`.
- Trip rows gain `electric_cost`, `fuel_cost`, `cost_partial`; use null checks, not truthiness.

- [ ] **Step 1: Add failing browser assertions**

```javascript
const pickCar = async (needle) => {
  const cars = await (await fetch(`${BASE}/api/vehicles`)).json();
  const car = cars.find((v) => (v.name || '').includes(needle));
  if (!car) throw new Error(`missing demo car: ${needle}`);
  await phone.evaluate((id) => localStorage.setItem('vid', String(id)), car.id);
  await phone.goto(`${BASE}/#/`, { waitUntil: 'networkidle0' });
  await sleep(1500);
  return car;
};
const mainText = () => phone.evaluate(() => document.getElementById('main').innerText);

const phev = await pickCar('PHEV');
const phevOverview = await mainText();
check('PHEV overview shows total range and fuel, without a battery-capacity prompt',
  phevOverview.includes('Total range') && phevOverview.includes('Fuel') && !phevOverview.includes('Set battery capacity'),
  phevOverview.slice(0, 120));
const phevTrips = (await (await fetch(`${BASE}/api/vehicles/${phev.id}/trips?limit=100`)).json()).items;
const mixed = phevTrips.find((t) => t.energy_basis === 'mixed') || phevTrips[0];
await phone.goto(`${BASE}/#/trips/${mixed.id}`, { waitUntil: 'networkidle0' });
await sleep(1200);
const mixedTrip = await mainText();
check('PHEV trip detail shows electric and fuel data together',
  mixedTrip.includes('Electric') && mixedTrip.includes('Fuel'), mixedTrip.slice(0, 120));

const diesel = await pickCar('Diesel');
const dieselTrips = (await (await fetch(`${BASE}/api/vehicles/${diesel.id}/trips?limit=100`)).json()).items;
await phone.goto(`${BASE}/#/trips/${dieselTrips[0].id}`, { waitUntil: 'networkidle0' });
await sleep(1200);
const dieselTrip = await mainText();
check('Diesel trip detail shows fuel and no electric-energy card',
  dieselTrip.includes('Fuel used') && !dieselTrip.includes('Energy used'), dieselTrip.slice(0, 120));
```

- [ ] **Step 2: Run the browser checks to verify they fail**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: FAIL on the new assertions.

- [ ] **Step 3: Implement the page changes**

Overview: render Total range from `total_range_km`, Electric range from `range_km`, fuel range/level for `has_fuel`, and the last charge only for `can_charge`. Show the capacity banner only when `needs_capacity`; show tank/fuel-price hints as small inline prompts. Trip detail: basis chip, electric card only when `energy_kwh` is not null, fuel card only when `fuel_l` is not null, split cost and `partly unknown`. Trips list: totals with explicit units and no electric headline for a fuel-only car.

- [ ] **Step 4: Run the checks to verify they pass**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: PASS for BEV, PHEV and diesel.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/static/pages/overview.js skoda_mate/static/pages/trip.js skoda_mate/static/pages/trips.js skoda_mate/static/lib/format.js skoda_mate/static/i18n/de.json scripts/dom-smoke/browser_e2e.mjs
git commit -m "feat: show electric and fuel data side by side"
```

---

## Task 10: Fuel Page

**Files:**
- Modify: `skoda_mate/static/pages/fuel.js` (replace the Task 8 placeholder)
- Modify: `skoda_mate/static/app.js`, `skoda_mate/static/i18n/de.json`, `scripts/dom-smoke/browser_e2e.mjs`

**Interfaces:**
- Consumes `/api/vehicles/{vid}/fuel`; renders current level, ranges, AdBlue, history, monthly consumption and cost.
- `PAGES` already has the `fuel` entry from Task 8; this task supplies the module.

- [ ] **Step 1: Add failing browser assertions**

```javascript
await pickCar('Diesel');
await phone.goto(`${BASE}/#/fuel`, { waitUntil: 'networkidle0' });
await sleep(1500);
const fuelText = await mainText();
check('Diesel Fuel page shows level, range, consumption and cost without charging',
  ['Fuel level', 'Fuel range', 'L/100 km', 'Fuel cost'].every((s) => fuelText.includes(s)) && !fuelText.includes('Charging'),
  fuelText.slice(0, 160));
```

- [ ] **Step 2: Run the browser checks to verify they fail**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: FAIL because the placeholder has no Fuel content.

- [ ] **Step 3: Implement the page**

Replace the placeholder with the page. Use the existing card, chart and `kv` helpers. Show a fuel-level history chart with gaps for missing readings, a latest card with `fuel_pct`, `fuel_range_km`, `total_range_km` and `adblue_range_km`, a consumption card with `fuel_l_100km` and its sample distance, and a monthly table with fuel use and fuel cost. Add prompts for `needs_tank` and `needs_fuel_price` with links to Settings and Prices. For a BEV the route guard from Task 8 already prevents the page; the page still handles `available=false` defensively.

- [ ] **Step 4: Run the checks to verify they pass**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: PASS; the diesel and PHEV have a populated Fuel page.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/static/pages/fuel.js skoda_mate/static/app.js skoda_mate/static/i18n/de.json scripts/dom-smoke/browser_e2e.mjs
git commit -m "feat: add the Fuel page"
```

---

## Task 11: Prices, Settings and Control

**Files:**
- Modify: `skoda_mate/static/pages/prices.js`, `skoda_mate/static/pages/settings.js`, `skoda_mate/static/pages/control.js`, `skoda_mate/static/i18n/de.json`
- Test: `scripts/dom-smoke/browser_e2e.mjs`

**Interfaces:**
- Prices shows electricity rows only for `can_charge`, a per-car fuel price row for `has_fuel`.
- Settings shows battery capacity only for `can_charge`, tank capacity/unit only for `has_fuel`.
- Control hides charging cards when `!can_charge`.

- [ ] **Step 1: Add failing browser assertions**

```javascript
await pickCar('Diesel');
await phone.goto(`${BASE}/#/settings`, { waitUntil: 'networkidle0' });
await sleep(1200);
const dieselSettings = await mainText();
check('Diesel Settings has tank capacity and no battery capacity card',
  dieselSettings.includes('Tank capacity') && !dieselSettings.includes('Battery capacity'),
  dieselSettings.slice(0, 120));
await phone.goto(`${BASE}/#/prices`, { waitUntil: 'networkidle0' });
await sleep(1200);
const dieselPrices = await mainText();
check('Diesel Prices has a diesel price and no public charging tariff',
  dieselPrices.includes('Diesel price') && !dieselPrices.includes('Public DC'),
  dieselPrices.slice(0, 120));
```

- [ ] **Step 2: Run the browser checks to verify they fail**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: FAIL on the new assertions.

- [ ] **Step 3: Implement the conditional cards**

Prices: keep the existing electricity form for `can_charge`; add a number field for `fuel_price` and a label from `fuel_type`/`fuel_unit`; save through `PUT /api/vehicles/{vid}`. Settings: split `capacityCard()` into `batteryCard()` and `tankCard()`, render by profile, keep the global battery default with the BEV-only note, and add a unit selector. Control: gate the charging card and charge-limit actions by `can_charge`; leave climate/ventilation/heater untouched.

- [ ] **Step 4: Run the checks to verify they pass**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/static/pages/prices.js skoda_mate/static/pages/settings.js skoda_mate/static/pages/control.js skoda_mate/static/i18n/de.json scripts/dom-smoke/browser_e2e.mjs
git commit -m "feat: show fuel settings and prices for fuel cars"
```

---

## Task 12: Export and Import

**Files:**
- Modify: `skoda_mate/exporter.py`, `skoda_mate/importer.py`, `tests/test_csv_roundtrip.py`, `tests/test_importer.py`

**Interfaces:**
- `exporter.is_hybrid(conn, vid)` returns `profile.load(conn, vid).has_fuel`.
- `exporter.trip_csv` writes total trip cost from `costs.trip_cost`.
- `importer` derives `fuel_l` from `fuel100` when no explicit fuel amount is present.

- [ ] **Step 1: Write the failing round-trip tests**

```python
import csv
import io
from skoda_mate import exporter, profile
from .test_importer import f, run, setup, trips

def test_diesel_csv_uses_the_fuel_layout():
    conn, vid = setup()
    profile.refresh(conn, vid, {'fuel': {'car_type': 'DIESEL'}},
                    {'charging': 'unsupported', 'fuelStatus': 'present'}, {'fuel_pct': 55}, '2026-11-29T10:00:00Z')
    add_trip(conn, vid, started_at='2026-11-29T09:00:00+00:00', ended_at='2026-11-29T10:00:00+00:00',
             distance_km=100.0, fuel_l_100km=5.0, start_fuel_pct=60.0, end_fuel_pct=55.0)
    text = exporter.trip_csv(conn, vid, 'Europe/Berlin')
    header = next(csv.reader(io.StringIO(text)))
    assert tuple(header[:len(exporter.PHEV_HEADER)]) == exporter.PHEV_HEADER

def test_phev_csv_round_trip_keeps_fuel_and_basis():
    conn, vid = setup()
    profile.refresh(conn, vid, {'fuel': {'car_type': 'HYBRID'},
                                'charging': {'range_km': 55}},
                    {'charging': 'present', 'fuelStatus': 'present'},
                    {'soc': 55, 'fuel_pct': 48}, '2026-11-29T10:00:00Z')
    add_trip(conn, vid, started_at='2026-11-29T09:00:00+00:00', ended_at='2026-11-29T10:50:00+00:00',
             distance_km=110.0, energy_kwh=1.95, start_soc=70.0, end_soc=55.0,
             fuel_l=5.4, fuel_l_100km=4.91, start_fuel_pct=60.0, end_fuel_pct=48.0, energy_basis='mixed')
    text = exporter.trip_csv(conn, vid, 'Europe/Berlin')
    empty, vid2 = setup()
    r = run(empty, vid2, [f(exporter.trip_file_name('TMBJB9NY5RF999999'), text)])
    assert not r['files'][0]['errors']
    imported = trips(empty)
    assert any(t['fuel_l'] == 5.4 for t in imported)
    assert any(t['energy_basis'] == 'mixed' for t in imported)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_csv_roundtrip.py tests/test_importer.py -k 'phev or diesel or fuel'`
Expected: FAIL because diesel exports the BEV header and `fuel_l` is not imported.

- [ ] **Step 3: Implement the export/import changes**

Use the profile for the layout choice, not a scan of fuel columns. In `trip_csv`, enrich each row with the split cost and write `cost`. In `importer`, when `fuel100` is not null and `fuel_l` is null, compute `fuel_l = fuel100 * distance_km / 100`; set `energy_basis` to `mixed`/`fuel`/`car`/`none` by the values present. Keep the grain and dedupe columns unchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_csv_roundtrip.py tests/test_importer.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/exporter.py skoda_mate/importer.py tests/test_csv_roundtrip.py tests/test_importer.py
git commit -m "feat: export and import fuel trips"
```

---

## Task 13: Home Assistant

**Files:**
- Modify: `skoda_mate/ha_mqtt.py`, `skoda_mate/ha_values.py`, `skoda_mate/poller.py`, `skoda_mate/cloud.py`, `skoda_mate/routers/setup.py`, `tests/test_mqtt.py`, `tests/test_ha_values.py`

**Interfaces:**
- `ha_mqtt.discovery(..., profile: dict | None = None)` filters sensors, binaries and commands.
- `Publisher.announce(vin, name, model=None, profile=None)` and `publish_state(vin, snap, sections=None, profile=None)` store and re-announce on a capability change.
- `ha_values.Values` adds `last_trip_fuel_l`, `last_trip_fuel_consumption`, `last_trip_cost`; skips battery-only computations for ICE.

- [ ] **Step 1: Write the failing HA tests**

```python
def test_diesel_discovery_has_fuel_and_no_charger():
    items = ha_mqtt.discovery('homeassistant', 'VIN', 'Car', profile={'drivetrain': 'ice', 'has_battery': False,
                                                                   'can_charge': False, 'has_fuel': True})
    keys = {t.split('/')[-2] for t, _ in items}
    assert 'fuel_pct' in keys and 'total_range_km' in keys
    assert 'charge_power_kw' not in keys and 'start_charging' not in {t.split('/')[-2] for t, _ in items}

def test_bev_discovery_keeps_charge_entities():
    items = ha_mqtt.discovery('homeassistant', 'VIN', 'Car', profile={'drivetrain': 'bev', 'has_battery': True,
                                                                   'can_charge': True, 'has_fuel': False})
    keys = {t.split('/')[-2] for t, _ in items}
    assert 'charge_power_kw' in keys and 'fuel_pct' not in keys
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_mqtt.py tests/test_ha_values.py -k 'discovery or fuel'`
Expected: FAIL because `discovery` has no profile and announces every sensor.

- [ ] **Step 3: Implement the filtering and values**

Filter `SENSORS`, `BINARY`, `EXTRAS` and command entities by capability. Add `total_range_km` and the fuel extras. Rename the `range_km` label to `Electric range`. Store the profile in `Publisher.vehicles` and re-announce when it changes; pass it from `poller.publish_state` and from the `announce` calls in `cloud.py` and `routers/setup.py`. In `Values`, load the profile once; skip `_capacity`, `_range` and parked-loss battery math for a car without a usable battery; compute fuel extras from the last trip and its fuel price.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_mqtt.py tests/test_ha_values.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/ha_mqtt.py skoda_mate/ha_values.py skoda_mate/poller.py skoda_mate/cloud.py skoda_mate/routers/setup.py tests/test_mqtt.py tests/test_ha_values.py
git commit -m "feat: announce only applicable Home Assistant entities"
```

---

## Task 14: Docs, Translations and Full Verification

**Files:**
- Modify: `docs/HOME-ASSISTANT.md`, `docs/FEATURE-PARITY.md`, `docs/DASHBOARD.md`, `README.md` only if a command or environment variable changed
- Modify: `skoda_mate/static/i18n/de.json`

**Interfaces:**
- Docs describe the capability matrix, the Fuel page, the new HA sensors and the BEV-only global default.

- [ ] **Step 1: Update the docs**

Add the PHEV/diesel status to `docs/FEATURE-PARITY.md`; document the profile, `needs_*`, `/fuel` and the new columns in `docs/DASHBOARD.md`; document `total_range_km`, `fuel_pct`, `fuel_range_km` and the fuel extras in `docs/HOME-ASSISTANT.md`. Do not change README unless a command, environment variable or setup step actually changed.

- [ ] **Step 2: Run the translation pipeline**

Run: `cd scripts/dom-smoke && node i18n_extract.mjs`
Run: `uv run python scripts/i18n_backend.py`
Run: `cd scripts/dom-smoke && node i18n_coverage.mjs`
Expected: no missing keys; review the generated German strings.

- [ ] **Step 3: Run the full gates**

Run: `uv run --extra dev pytest -q`
Run: `uv run --extra dev ruff check`
Run: `uv run --extra dev mypy`
Run: `cd scripts/dom-smoke && node --test capabilities.test.mjs`
Expected: all pass.

- [ ] **Step 4: Run the demo smoke**

Run: `DEMO=1 DEMO_CARS=3 DB_PATH=/tmp/skoda-mate-final.db uv run uvicorn --factory skoda_mate.web:app --port 8766`
Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: BEV, PHEV and diesel checks pass; stop the server.

- [ ] **Step 5: Commit**

```bash
git add docs/HOME-ASSISTANT.md docs/FEATURE-PARITY.md docs/DASHBOARD.md README.md skoda_mate/static/i18n/de.json
git commit -m "docs: document PHEV and diesel support"
```

---

## Self-Review

- Spec coverage: profile (Task 1), range (Task 2), fuel accounting (Task 3), cost (Task 4), statistics (Task 5), API (Task 6), demo (Task 7), navigation (Task 8), pages (Tasks 9-11), export/HA (Tasks 12-13), docs (Task 14).
- No task introduces an `is_phev` flag or a second route table.
- Every task names the exact test file, command and commit.
- The five Review Focus items map to Task 3, Task 1, Tasks 1/3, Tasks 1/11 and Task 8.
