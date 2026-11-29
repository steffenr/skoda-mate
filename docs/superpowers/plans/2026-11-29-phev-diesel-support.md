# PHEV and Diesel Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Škoda Mate correct and useful for plug-in hybrid and diesel cars through one capability profile, real fuel accounting and capability-filtered pages, without adding a Škoda API call.

**Architecture:** A new pure `skoda_mate/profile.py` derives `bev/phev/hev/ice/unknown` from the existing parsed parts and caches it on `vehicles`. The recorder, costs, statistics and Home Assistant read that profile instead of guessing from columns. `PAGES` gains one optional `requires` field; sidebar, router, Statistics tabs and direct-link guards all derive from it.

**Tech Stack:** Python 3.12+, FastAPI, SQLite, pytest, ruff, mypy; vanilla ES modules with no build step; Node 26 only for the DOM smoke checks.

**Spec:** `docs/superpowers/specs/2026-11-29-phev-diesel-support-design.md`

## Global Constraints

- **No new network calls.** Everything comes from data Mate already polls. Tests use fixtures, never the network.
- **No new runtime dependency.** Use the standard library and the existing stack.
- **Additive schema only.** New columns through `schema.EXTRA_COLUMNS`; never rebuild or delete user data.
- **One route table.** `PAGES` in `static/app.js` stays the only page list; no second menu list.
- **Translations.** Every visible string is `t()`/`tn()` with a `static/i18n/de.json` entry; backend user text is a template in `skoda_mate/messages.py`; variable text is `N_()`.
- **Tests first.** Write the failing test, run it red, implement the minimum, run it green, then commit.
- **Keep BEV behaviour.** A BEV must produce the same values and pages after the change; only the internal path changes.
- **Run the gates.** `uv run --extra dev pytest -q`, `uv run --extra dev ruff check`, `uv run --extra dev mypy`; docs/i18n checks where a task touches strings.

## Review Focus

These are the five input classes most likely to produce a plausible but wrong result. Each has a test in the task that owns the code.

1. **A PHEV trip that burns fuel but moves the SoC by zero.** The recorder must store `fuel_l`, not `0.0 kWh`/`soc_delta`; test in Task 2.
2. **A PHEV whose `fuelStatus` is transiently disabled or missing.** The cached profile must stay `phev` and keep the Fuel page; test in Task 1.
3. **A diesel or PHEV inheriting the global 77 kWh battery default.** Fuel cars and PHEVs must never use it; test in Tasks 2 and 5.
4. **A CNG car whose unit is kilograms but whose history is shown as litres after a unit change.** The profile default and the explicit override must be visible and not converted; test in Tasks 1 and 10.
5. **A direct `#/charges` or `#/fuel` link bypassing the filtered menu.** The route guard must show `Not available for this car`; test in Task 7.

---

## File Structure

**New**

- `skoda_mate/profile.py` — `VehicleProfile`, `derive`, `refresh`, `load`, `backfill`, `as_dict`. One responsibility: capability classification and cache.
- `skoda_mate/static/lib/capabilities.js` — `allowed(page, profile)` and `visiblePages(pages, profile)`, pure and Node-testable.
- `skoda_mate/static/pages/fuel.js` — the Fuel page.
- `tests/test_profile.py` — classification, units, cache, backfill.
- `scripts/dom-smoke/capabilities.test.mjs` — pure capability tests.

**Modified**

- `skoda_mate/schema.py`, `normalise.py`, `recorder.py`, `costs.py`, `stats.py`, `analytics.py`, `presenters.py`.
- `skoda_mate/routers/vehicles.py`, `trips.py`, `reports.py`, `settings.py`.
- `skoda_mate/exporter.py`, `importer.py`, `ha_mqtt.py`, `ha_values.py`, `demo.py`, `messages.py`.
- `skoda_mate/static/app.js`, `static/pages/overview.js`, `trip.js`, `trips.js`, `stats.js`, `settings.js`, `prices.js`, `control.js`, `static/lib/icons.js`, `static/lib/format.js`.
- `tests/` for recorder, costs, stats, analytics, web, export, HA; `docs/HOME-ASSISTANT.md`, `docs/DASHBOARD.md`, `docs/FEATURE-PARITY.md`.

---

## Task 1: Profile, Schema and Range Semantics

**Files:**
- Create: `skoda_mate/profile.py`, `tests/test_profile.py`
- Modify: `skoda_mate/schema.py`, `skoda_mate/normalise.py`, `tests/test_normalise.py`, `tests/test_recorder.py:271`

**Interfaces:**
- Produces: `VehicleProfile` with fields `drivetrain`, `fuel_type`, `fuel_unit`, `has_battery`, `can_charge`, `has_fuel`, `confidence`, `source`, `seen_at`.
- Produces: `derive(sections: dict, part_state: dict[str, str], snapshot: dict, previous: VehicleProfile | None) -> VehicleProfile`.
- Produces: `refresh(conn, vid: int, sections: dict, part_state: dict[str, str], snapshot: dict, at: str) -> VehicleProfile`.
- Produces: `load(conn, vid: int) -> VehicleProfile`; `backfill(conn) -> None`; `as_dict(profile) -> dict`.
- Produces snapshot column `total_range_km`; vehicle columns `drivetrain`, `fuel_type`, `tank_capacity`, `fuel_unit`, `fuel_price`, `profile_seen_at`.

- [ ] **Step 1: Write the failing profile and normalise tests**

```python
from skoda_mate import normalise, profile, schema

def test_phev_needs_both_parts():
    p = profile.derive(
        {'fuel': {'car_type': 'HYBRID', 'primary': {'engine_type': 'ELECTRIC'},
                  'secondary': {'engine_type': 'GASOLINE'}}},
        {'charging': 'present', 'fuelStatus': 'present'}, {'soc': 60}, None)
    assert (p.drivetrain, p.can_charge, p.has_fuel, p.fuel_type, p.fuel_unit) == (
        'phev', True, True, 'petrol', 'l')

def test_bev_without_fuel_is_bev():
    p = profile.derive({'charging': {'range_km': 400}}, {'charging': 'present', 'fuelStatus': 'unsupported'}, {}, None)
    assert (p.drivetrain, p.has_battery, p.can_charge, p.has_fuel) == ('bev', True, True, False)

def test_missing_fuel_keeps_phev():
    old = profile.VehicleProfile('phev', 'petrol', 'l', True, True, True, 'known', 'api', '2026-11-29T10:00:00Z')
    p = profile.derive({'charging': {}}, {'charging': 'present', 'fuelStatus': 'disabled'}, {}, old)
    assert (p.drivetrain, p.has_fuel, p.source, p.confidence) == ('phev', True, 'cache', 'partial')

def test_cng_defaults_to_kg():
    p = profile.derive({'fuel': {'car_type': 'CNG'}}, {'charging': 'unsupported', 'fuelStatus': 'present'}, {}, None)
    assert (p.drivetrain, p.fuel_type, p.fuel_unit) == ('ice', 'cng', 'kg')

def test_normalise_keeps_ev_and_total_range_apart():
    p = normalise.parse({'vehicle': {'charging': {'status': {'battery': {
        'stateOfChargeInPercent': 60, 'remainingCruisingRangeInMeters': 55000}}},
        'fuelStatus': {'carType': 'HYBRID', 'totalRangeInKm': 600, 'secondaryEngineRange': {
        'engineType': 'GASOLINE', 'currentFuelLevelInPercent': 40, 'remainingRangeInKm': 500}}}}, '2026-11-29T10:00:00Z')
    assert p.snapshot['range_km'] == 55.0 and p.snapshot['total_range_km'] == 600
    assert p.snapshot['fuel_pct'] == 40 and p.snapshot['fuel_range_km'] == 500
```

Also assert the migration adds all six vehicle columns, `snapshots.total_range_km` and `trips.fuel_l`; assert a diesel snapshot has `range_km is None`.

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_profile.py tests/test_normalise.py`
Expected: FAIL with `ModuleNotFoundError: skoda_mate.profile` and missing-column assertions.

- [ ] **Step 3: Implement the profile and schema**

Implement `derive` with the spec's table. Only `present`/`unsupported` change the classification; a missing/disabled side keeps `previous` and sets `source='cache'`, `confidence='partial'`. When `previous is None` and one part is present while the other is absent, infer the absent side as unsupported (backfill only). `load` reads the cached row, applies a `vehicles.fuel_unit` override, and falls back to `derive` from `store.load_sections` plus the last snapshot. `backfill` derives once per vehicle from stored sections and the last snapshot; it never writes `tank_capacity`, `fuel_unit` or `fuel_price`.

In `schema.py`, add the columns to `EXTRA_COLUMNS`; at the end of `migrate`, call `profile.backfill(conn)` through a local import. In `normalise.py`, always set `snap['total_range_km']` from `fuelStatus.totalRangeInKm`; set `range_km` only from charging, or from an engine SoC range for an HEV; stop copying total range into `range_km` for an ICE. For a BEV with no fuel part, set `total_range_km = range_km`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_profile.py tests/test_normalise.py tests/test_recorder.py`
Expected: PASS. Existing tests that asserted ICE `range_km` are updated to `total_range_km`.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/profile.py skoda_mate/schema.py skoda_mate/normalise.py tests/test_profile.py tests/test_normalise.py tests/test_recorder.py
git commit -m "feat: add vehicle capability profile"
```

---

## Task 2: Recorder Fuel and Energy Basis

**Files:**
- Modify: `skoda_mate/recorder.py`, `skoda_mate/poller.py`, `skoda_mate/demo.py`
- Test: `tests/test_recorder.py`

**Interfaces:**
- Consumes: `profile.load`, `profile.refresh`.
- Produces: `tank_capacity(conn, vid) -> float | None`, `fuel_price(conn, vid) -> float | None`.
- Changes: `battery_kwh(conn, vid)` applies the global default only when `drivetrain == 'bev'`; PHEV returns the per-car value or `None`.

- [ ] **Step 1: Write the failing recorder tests**

```python
def test_phev_fuel_only_trip_stores_fuel_not_zero_kwh():
    conn, vid = make(kwh=None)
    conn.execute("UPDATE vehicles SET drivetrain='phev', fuel_type='petrol', tank_capacity=45 WHERE id=?", (vid,))
    recorder.ingest(conn, vid, snap(t(8), 50, in_motion=False, mileage_km=1000, fuel_pct=60))
    recorder.ingest(conn, vid, snap(t(8, 10), 50, in_motion=True, mileage_km=1005, fuel_pct=60))
    recorder.ingest(conn, vid, snap(t(8, 30), 50, in_motion=False, mileage_km=1030, fuel_pct=40))
    tr = conn.execute('SELECT * FROM trips').fetchone()
    assert tr['energy_kwh'] is None and tr['energy_basis'] == 'fuel'
    assert tr['fuel_l'] == 9.0 and tr['fuel_l_100km'] == 30.0

def test_phev_mixed_trip_sets_mixed_basis():
    conn, vid = make(kwh=13.0)
    conn.execute("UPDATE vehicles SET drivetrain='phev', fuel_type='petrol', tank_capacity=45 WHERE id=?", (vid,))
    recorder.ingest(conn, vid, snap(t(8), 80, in_motion=False, mileage_km=1000, fuel_pct=60))
    recorder.ingest(conn, vid, snap(t(8, 10), 80, in_motion=True, mileage_km=1005, fuel_pct=60))
    recorder.ingest(conn, vid, snap(t(8, 30), 60, in_motion=False, mileage_km=1030, fuel_pct=50))
    tr = conn.execute('SELECT * FROM trips').fetchone()
    assert tr['energy_kwh'] == 2.6 and tr['fuel_l'] == 4.5 and tr['energy_basis'] == 'mixed'
```

Add cases for a 1% drop on a 1 km trip (`fuel_l is None`), a fuel rise (`fuel_l is None`, no negative), a missing tank (`fuel_l is None`), an HEV SoC drop (`energy_kwh is None`), and a BEV unchanged.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_recorder.py -k 'phev or fuel or hev'`
Expected: FAIL: `fuel_l` is NULL and/or `energy_basis` is `soc_delta`.

- [ ] **Step 3: Implement the recorder changes**

At the start of `_finish`, load the profile and tank. Compute electric energy only for `can_charge`, a per-car capacity and `start_soc > end_soc`. Compute fuel only for `has_fuel`, a tank, `km >= 2` and `start_fuel - end_fuel > 0`. Set `energy_basis` to `mixed`, `fuel`, `soc_delta` or `none`. Write `fuel_l` and `fuel_l_100km` in both the UPDATE and INSERT branches. In `poller.py`, call `profile.refresh` before `recorder.ingest`; in `demo.py`, seed the profile before history.

Make `battery_kwh` profile-aware and add `tank_capacity` / `fuel_price` accessors. The global `battery_kwh` setting is used only for a BEV.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_recorder.py tests/test_profile.py`
Expected: PASS, including the old BEV tests.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/recorder.py skoda_mate/poller.py skoda_mate/demo.py tests/test_recorder.py
git commit -m "feat: derive fuel use and energy basis for PHEV and diesel trips"
```

---

## Task 3: Trip Costs and Presenters

**Files:**
- Modify: `skoda_mate/costs.py`, `skoda_mate/presenters.py`, `skoda_mate/routers/trips.py`, `skoda_mate/routers/vehicles.py`
- Test: `tests/test_costs.py`, `tests/test_presenters.py`

**Interfaces:**
- Produces: `trip_cost(trip, tariff: dict, fuel_price: float | None = None) -> dict` with keys `cost`, `electric_cost`, `fuel_cost`, `cost_partial`.
- Changes: `trip_out(t, tariff, detail=False, fuel_price=None)` writes those keys plus the existing `cost`.

- [ ] **Step 1: Write the failing cost tests**

```python
def test_phev_trip_cost_splits_electric_and_fuel():
    t = {'energy_kwh': 2.6, 'fuel_l': 4.5}
    c = costs.trip_cost(t, {'home_kwh': 0.30}, fuel_price=1.80)
    assert c == {'cost': 8.88, 'electric_cost': 0.78, 'fuel_cost': 8.10, 'cost_partial': False}

def test_fuel_trip_without_price_is_partial():
    c = costs.trip_cost({'fuel_l': 4.5}, {'home_kwh': 0.30}, fuel_price=None)
    assert c == {'cost': 0.0, 'electric_cost': 0.0, 'fuel_cost': None, 'cost_partial': True}
```

Also assert a BEV trip is unchanged and a fuel-only trip with a price is not partial.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_costs.py -k 'trip_cost'`
Expected: FAIL with `TypeError` for the new argument and missing keys.

- [ ] **Step 3: Implement the cost split and call sites**

Sum only known parts. `cost_partial` is true when a part is applicable but its price or amount is unknown. Update `trip_out` and both routers to pass `recorder.fuel_price(conn, vid)`. Keep `cost` as the total for existing consumers.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_costs.py tests/test_presenters.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/costs.py skoda_mate/presenters.py skoda_mate/routers/trips.py skoda_mate/routers/vehicles.py tests/test_costs.py tests/test_presenters.py
git commit -m "feat: split trip cost into electric and fuel"
```

---

## Task 4: Statistics, Analytics and Fuel Aggregates

**Files:**
- Modify: `skoda_mate/stats.py`, `skoda_mate/analytics.py`
- Test: `tests/test_stats.py`, `tests/test_analytics.py`

**Interfaces:**
- Produces monthly/totals fields `electric_km`, `fuel_km`, `trip_km`, `fuel_l`, `fuel_cost`, `electric_cost`, `total_cost`, `fuel_l_100km`, `total_cost_per_100km`.
- Changes: `analytics.projected_range` uses a profile band and returns `reason`.

- [ ] **Step 1: Write the failing statistics tests**

```python
def test_phev_months_separate_electric_and_fuel_denominators():
    # two 100 km trips: one 20 kWh electric, one 8 L fuel
    conn.execute("UPDATE vehicles SET fuel_price=1.80 WHERE id=?", (vid,))
    m = stats.monthly(conn, vid, {'home_kwh': 0.30, 'currency': 'EUR', 'public_ac_kwh': 0.55,
                                  'public_dc_kwh': 0.79, 'public_ac_fee': 0, 'public_dc_fee': 0})[0]
    assert m['kwh_100km'] == 20.0 and m['fuel_l_100km'] == 8.0
    assert m['total_cost'] == 6.0 + 14.4 and m['total_cost_per_100km'] == 10.2

def test_phev_projected_range_accepts_ev_range():
    # profile phev, 100 % -> 55 km
    assert analytics.projected_range(conn, vid)['range_km'] == 55.0
```

Also assert an ICE month has no charging fields but does have fuel fields, and an empty month does not divide by zero.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_stats.py -k 'phev or fuel' tests/test_analytics.py -k projected`
Expected: FAIL on missing keys and on the 200 km lower bound.

- [ ] **Step 3: Implement the aggregates and range bands**

Add the fields to `monthly` and `totals`; use `electric_km` for `kwh_100km` and `fuel_km` for `fuel_l_100km`; keep `cost_per_100km` charging-only and add `total_cost_per_100km`. In `analytics`, gate on `has_battery` and use `phev: (20, 250)`, `hev: (2, 100)`, `bev: (200, 1000)`; return `reason='no_battery'` or `'not_enough_readings'`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_stats.py tests/test_analytics.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/stats.py skoda_mate/analytics.py tests/test_stats.py tests/test_analytics.py
git commit -m "feat: add fuel statistics and PHEV range projection"
```

---

## Task 5: API Profile, Needs, Settings and Fuel Endpoint

**Files:**
- Modify: `skoda_mate/routers/vehicles.py`, `skoda_mate/routers/reports.py`, `skoda_mate/routers/settings.py`, `skoda_mate/messages.py`
- Test: `tests/test_web.py`, `tests/test_settings.py`

**Interfaces:**
- `GET /api/vehicles` rows gain `profile`.
- `GET /api/vehicles/{vid}/overview`: `vehicle.profile`, `capacity_kwh`, `tank_capacity`, `fuel_unit`, `fuel_price`; top-level `needs_capacity`, `needs_tank`, `needs_fuel_price`.
- `GET /api/vehicles/{vid}/fuel?hours=720` returns `available`, `reason`, `profile`, `latest`, `history`, `monthly`, `totals`, `currency`.
- `GET /api/vehicles/{vid}/battery` gains `available`, `reason`.
- `PUT /api/vehicles/{vid}` accepts `battery_kwh`, `tank_capacity`, `fuel_unit`, `fuel_price`.

- [ ] **Step 1: Write the failing API tests**

```python
def test_phev_overview_needs_tank_and_capacity(client, seeded_vehicle):
    vid = seeded_vehicle('phev')
    o = client.get(f'/api/vehicles/{vid}/overview').json()
    assert o['vehicle']['profile']['drivetrain'] == 'phev'
    assert o['needs_capacity'] is True and o['needs_tank'] is True and o['needs_fuel_price'] is True

def test_diesel_has_no_battery_need(client, seeded_vehicle):
    vid = seeded_vehicle('ice', fuel_type='diesel')
    o = client.get(f'/api/vehicles/{vid}/overview').json()
    assert o['needs_capacity'] is False and o['needs_tank'] is True
    assert client.get(f'/api/vehicles/{vid}/fuel').json()['available'] is True
```

Add a validation test for `fuel_unit='gallons'` (422), `tank_capacity=-1` (422), and a BEV `/fuel` response with `available=False`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_web.py -k 'phev or diesel or fuel'`
Expected: FAIL: missing `profile`, `needs_*` and `/fuel`.

- [ ] **Step 3: Implement the payloads and validation**

Use `profile.as_dict` in `/api/vehicles` and overview. `needs_capacity = has_battery and can_charge and recorder.battery_kwh(conn, vid) is None` (that helper already applies the global default only to a BEV); `needs_tank = has_fuel and tank_capacity is None`; `needs_fuel_price = has_fuel and fuel_price is None`. Add a small local `seeded_vehicle(client, drivetrain, ...)` helper in `tests/test_web.py`; the full fixtures land in Task 6. Add the `/fuel` query over snapshots and `stats.monthly/totals`, returning an empty shape rather than 404 for a non-fuel car. Add message templates for validation.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_web.py tests/test_settings.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/routers skoda_mate/messages.py tests/test_web.py tests/test_settings.py
git commit -m "feat: expose capability profile and fuel API"
```

---

## Task 6: Demo and Test Fixtures for PHEV and Diesel

**Files:**
- Modify: `tests/fixtures.py`, `skoda_mate/demo.py`, `skoda_mate/web.py`, `skoda_mate/config.py`
- Test: `tests/test_demo.py`, `tests/test_web.py`

**Interfaces:**
- Produces `PHEV_RESPONSE` and `DIESEL_RESPONSE` fixtures shaped like the OpenAPI response.
- Extends `demo.seed(..., drivetrain='bev', battery_kwh=77.0, tank_capacity=None, fuel_price=None)`; returns the vehicle id.
- `DEMO_CARS=3` adds `DEMO_VIN3`, a PHEV, in `web.py`; its history goes through `recorder.ingest`.

- [ ] **Step 1: Write the failing fixture tests**

```python
def test_phev_fixture_has_charging_and_fuel():
    p = normalise.parse(fixtures.PHEV_RESPONSE, '2026-11-29T10:00:00Z')
    assert p.part_state['charging'] == 'present' and p.part_state['fuelStatus'] == 'present'
    assert p.sections['fuel']['car_type'] == 'HYBRID'

def test_demo_seed_can_seed_a_phev(tmp_path):
    conn = schema.connect(str(tmp_path / 'demo.db'))
    vid = demo.seed(conn, days=2, vin='TMBDEMO0000000003', name='Demo PHEV',
                    drivetrain='phev', battery_kwh=13.0, tank_capacity=45, fuel_price=1.80)
    p = profile.load(conn, vid)
    assert (p.drivetrain, p.has_battery, p.has_fuel) == ('phev', True, True)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_demo.py -k 'fixture or phev'`
Expected: FAIL: missing fixture and `drivetrain` argument.

- [ ] **Step 3: Implement the fixtures and demo car**

Add a PHEV response with 55 km EV range and a 45 L tank, and a diesel with AdBlue and a 640 km total range. `demo.seed` writes the chosen profile columns before the first `recorder.ingest`; for a fuel car it adds `fuel_pct` to the reading and drops it by 1-3 points per simulated trip, using the same recorder path. Keep the existing BEV demo numbers unchanged. In `web.py`, seed the third car when `DEMO_CARS=3`; in `DemoApi.get_vehicle`, answer `DEMO_VIN3` with its fuel fields.

- [ ] **Step 4: Run the tests to verify they pass and inspect the demo**

Run: `uv run --extra dev pytest -q tests/test_demo.py`
Run: `DEMO=1 DEMO_CARS=3 DB_PATH=/tmp/skoda-mate-phev-demo.db uv run uvicorn --factory skoda_mate.web:app --port 8766`
Expected: three cars, the third reports PHEV; stop the server after the check.

- [ ] **Step 5: Commit**

```bash
git add tests/fixtures.py skoda_mate/demo.py skoda_mate/web.py skoda_mate/config.py tests/test_demo.py
git commit -m "test: add PHEV and diesel fixtures and demo car"
```

---

## Task 7: Capability Navigation, Route Guards and Statistics Tabs

**Files:**
- Create: `skoda_mate/static/lib/capabilities.js`, `scripts/dom-smoke/capabilities.test.mjs`
- Modify: `skoda_mate/static/app.js`, `skoda_mate/static/pages/stats.js`, `skoda_mate/static/lib/icons.js`, `static/i18n/de.json`
- Test: `scripts/dom-smoke/capabilities.test.mjs`, `scripts/dom-smoke/browser_e2e.mjs`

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

Add the pure helper, then use it in `app.js` for `navPages`, the mobile tabbar, `moreMenu`, preloading and the route guard. Add `requires` to Charges, Battery and the new Fuel page; keep Prices ungated. The guard renders the friendly card for a known profile and allows the page for `unknown`. In `stats.js`, build tabs as `overview`, optional `charging`, `driving`, optional `parked`; reset a remembered unavailable tab to `overview`. Add a gas icon and the `Fuel` label.

- [ ] **Step 4: Run the checks to verify they pass**

Run: `node --test scripts/dom-smoke/capabilities.test.mjs`
Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: PASS; the BEV still has Charges and Battery, no Fuel; the PHEV demo has all three; direct `#/fuel` on a BEV shows the guard.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/static/lib/capabilities.js skoda_mate/static/app.js skoda_mate/static/pages/stats.js skoda_mate/static/lib/icons.js skoda_mate/static/i18n/de.json scripts/dom-smoke/capabilities.test.mjs scripts/dom-smoke/browser_e2e.mjs
git commit -m "feat: gate navigation by vehicle capability"
```

---

## Task 8: Overview, Trip Detail and Trip List

**Files:**
- Modify: `skoda_mate/static/pages/overview.js`, `skoda_mate/static/pages/trip.js`, `skoda_mate/static/pages/trips.js`, `skoda_mate/static/lib/format.js`, `static/i18n/de.json`
- Test: `scripts/dom-smoke/browser_e2e.mjs`

**Interfaces:**
- Consumes `overview.vehicle.profile`, `needs_*`, `total_range_km`, `fuel_pct`, `fuel_range_km`, `adblue_range_km`.
- Trip rows gain `electric_cost`, `fuel_cost`, `cost_partial`; use null checks, not truthiness.

- [ ] **Step 1: Add failing browser assertions**

```javascript
// PHEV demo: the overview shows Total range and Fuel, and no battery-capacity banner.
await expectText(page, 'Total range');
await expectText(page, 'Fuel');
await expectNoText(page, 'Set battery capacity');
// Diesel demo: the trip detail shows fuel used and no Energy card.
await expectText(page, 'Fuel used');
await expectNoText(page, 'Energy used');
```

- [ ] **Step 2: Run the checks to verify they fail**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: FAIL on the missing PHEV/diesel text.

- [ ] **Step 3: Implement the capability-aware cards**

Overview: hero battery only `has_battery`; fuel and total range `has_fuel`; charging/last charge only `can_charge`; AdBlue for diesel; `Set tank capacity` and `Set fuel price` banners. Trip detail: energy card only `energy_kwh != null`; fuel card only `fuel_l != null` or fuel percentages; separate kWh/100 and L/100; battery and fuel start/end gated; cost breakdown; refuel warning. Trip list: hide an unsupported column, add fuel amount and the `All/Electric/Fuel/Mixed` filter when `has_fuel`.

- [ ] **Step 4: Run the checks to verify they pass**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: PASS for the BEV, PHEV and diesel demo cars.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/static/pages/overview.js skoda_mate/static/pages/trip.js skoda_mate/static/pages/trips.js skoda_mate/static/lib/format.js skoda_mate/static/i18n/de.json scripts/dom-smoke/browser_e2e.mjs
git commit -m "feat: show fuel and combined range on overview and trips"
```

---

## Task 9: Fuel Page

**Files:**
- Create: `skoda_mate/static/pages/fuel.js`
- Modify: `skoda_mate/static/app.js` (`PAGES` entry), `skoda_mate/routers/reports.py` (if Task 5 left shaping here), `static/i18n/de.json`
- Test: `tests/test_web.py`, `scripts/dom-smoke/browser_e2e.mjs`

**Interfaces:**
- Consumes `GET /api/vehicles/{vid}/fuel?hours=`.
- Page sections: level/range cards, history chart, monthly fuel use/cost, settings prompts.

- [ ] **Step 1: Write the failing page test**

```python
def test_fuel_page_renders_for_diesel(client, seeded_diesel):
    body = client.get(f'/api/vehicles/{seeded_diesel}/fuel').json()
    assert body['available'] is True and body['latest']['fuel_pct'] is not None
    assert body['history'] and body['monthly']
```

Add a browser assertion that `#/fuel` shows `Fuel level`, `Fuel range` and `AdBlue range` for the diesel, and that a BEV link renders the guard.

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run --extra dev pytest -q tests/test_web.py -k fuel_page`
Expected: FAIL: no page/endpoint.

- [ ] **Step 3: Implement the page**

Follow the Battery page's card/chart/empty-state patterns. Hide AdBlue unless `fuel_type='diesel'` and a value exists. Link `Set tank capacity` to Settings and `Set fuel price` to Prices. Use `f.fuel(value, unit)` for amounts and `f.money` for cost.

- [ ] **Step 4: Run the checks to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_web.py -k fuel`
Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/static/pages/fuel.js skoda_mate/static/app.js skoda_mate/routers/reports.py skoda_mate/static/i18n/de.json tests/test_web.py scripts/dom-smoke/browser_e2e.mjs
git commit -m "feat: add fuel page for combustion and plug-in hybrid cars"
```

---

## Task 10: Prices, Settings and Control

**Files:**
- Modify: `skoda_mate/static/pages/prices.js`, `settings.js`, `control.js`, `static/i18n/de.json`
- Test: `scripts/dom-smoke/browser_e2e.mjs`, `tests/test_settings.py`

**Interfaces:**
- Settings uses `vehicle.profile.has_battery`, `can_charge`, `has_fuel`.
- Prices uses `can_charge`/`has_fuel` and saves `fuel_price` through `PUT /api/vehicles/{vid}`.

- [ ] **Step 1: Add failing browser assertions**

```javascript
// Diesel settings: tank capacity and unit visible; no battery capacity row.
await expectText(page, 'Tank capacity');
await expectText(page, 'Fuel unit');
await expectNoText(page, 'Battery capacity');
// PHEV prices: both electricity and fuel sections.
await expectText(page, 'Charge prices');
await expectText(page, 'Fuel price');
```

- [ ] **Step 2: Run the checks to verify they fail**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Expected: FAIL on the missing/hidden cards.

- [ ] **Step 3: Implement the conditional cards**

Settings: battery card only for vehicles with `has_battery`; default only for BEVs; fuel card with tank, unit select (`l`, `kg`, `m3`) and a link to Prices for `has_fuel`. Prices: dynamic title and cards; fuel price per car, labelled with the unit. Control: hide charging and charge-limit controls when `can_charge` is false; keep climate/status.

- [ ] **Step 4: Run the checks to verify they pass**

Run: `cd scripts/dom-smoke && BASE=http://localhost:8766 node browser_e2e.mjs`
Run: `uv run --extra dev pytest -q tests/test_settings.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/static/pages/prices.js skoda_mate/static/pages/settings.js skoda_mate/static/pages/control.js skoda_mate/static/i18n/de.json scripts/dom-smoke/browser_e2e.mjs tests/test_settings.py
git commit -m "feat: make prices and settings capability-aware"
```

---

## Task 11: Export and Import

**Files:**
- Modify: `skoda_mate/exporter.py`, `skoda_mate/importer.py`
- Test: `tests/test_csv_roundtrip.py`, `tests/test_importer.py`

**Interfaces:**
- `MATE_EXTRA` gains `Fuel used` before `Note`; `_mate_cells` writes it.
- `_phev_row` fills electricity cost, fuel cost, fuel price and fuel consumption; `trip_csv` loads the fuel price.
- Importer reads `Fuel used`; if absent and `fuel_l_100km` + distance exist, computes `fuel_l`.

- [ ] **Step 1: Write the failing round-trip test**

```python
from .test_csv_roundtrip import add_trip
from .test_importer import f, run, setup

def test_phev_fuel_round_trips():
    conn, vid = setup()
    add_trip(conn, vid, started_at="2026-11-23T06:02:44+00:00", ended_at="2026-11-23T06:34:06+00:00",
             distance_km=30.0, duration_min=31, energy_kwh=2.6, avg_kwh_100km=8.7,
             start_soc=60.0, end_soc=60.0, start_fuel_pct=60.0, end_fuel_pct=50.0,
             fuel_l=4.5, fuel_l_100km=15.0, energy_basis="mixed", odo_start=1000.0, odo_end=1030.0)
    csv_text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    assert "Fuel used" in csv_text and "4.5" in csv_text
    empty, vid2 = setup()
    run(empty, vid2, [f(exporter.trip_file_name(VIN), csv_text)])
    tr = empty.execute("SELECT fuel_l, energy_basis FROM trips").fetchone()
    assert tr["fuel_l"] == 4.5 and tr["energy_basis"] == "mixed"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run --extra dev pytest -q tests/test_csv_roundtrip.py -k fuel`
Expected: FAIL: missing column and empty fuel cost.

- [ ] **Step 3: Implement the export/import changes**

Replace `is_hybrid`'s detection with `profile.load(...).has_fuel` (keep the function name). Add the Mate column before `Note` so old files still parse. Fill the existing PHEV fuel columns. In the importer, map `Fuel used` to `fuel_l` and preserve `energy_basis` for Mate rows; compute `fuel_l` only when both inputs are present.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_csv_roundtrip.py tests/test_importer.py`
Expected: PASS, including old fixtures without `Fuel used`.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/exporter.py skoda_mate/importer.py tests/test_csv_roundtrip.py tests/test_importer.py
git commit -m "feat: round-trip fuel use in trip CSV export"
```

---

## Task 12: Home Assistant

**Files:**
- Modify: `skoda_mate/ha_mqtt.py`, `skoda_mate/ha_values.py`, `skoda_mate/cloud.py`, `skoda_mate/routers/setup.py`
- Test: `tests/test_ha_mqtt.py`, `tests/test_ha_values.py`

**Interfaces:**
- `discovery(..., profile: VehicleProfile | None = None)` filters entities.
- `Publisher.announce(vin, name, model=None, profile=None)`; `Publisher.vehicles[vin]` stores `(name, model, profile)`.
- `SENSORS` gains `total_range_km` and fuel consumption; `EXTRAS` gains last-trip fuel fields.

- [ ] **Step 1: Write the failing discovery tests**

```python
def test_diesel_discovery_has_no_battery_or_charging_entities():
    keys = {p['object_id'] for _, p in discovery('skoda_mate', 'VIN', 'Diesel', None, 'EUR',
                                                  profile=ICE_PROFILE)}
    assert 'fuel_level' in keys and 'battery_level' not in keys and 'charging' not in keys
    assert 'total_range' in keys

def test_phev_discovery_keeps_charging_and_fuel():
    keys = {p['object_id'] for _, p in discovery('skoda_mate', 'VIN', 'PHEV', None, 'EUR',
                                                  profile=PHEV_PROFILE)}
    assert {'battery_level', 'charging', 'fuel_level', 'total_range'} <= keys
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_ha_mqtt.py -k 'diesel or phev'`
Expected: FAIL: no `profile` parameter and no `total_range`.

- [ ] **Step 3: Implement profile-aware discovery and values**

Filter battery keys by `has_battery`, charging keys by `can_charge`, fuel keys by `has_fuel`; always keep status, mileage, position and total range when known. Publish `total_range_km` in `state_values`. Add last-trip fuel extras and gate the existing capacity/parked extras. Pass the profile from `cloud.py` and `setup.py`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_ha_mqtt.py tests/test_ha_values.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/ha_mqtt.py skoda_mate/ha_values.py skoda_mate/cloud.py skoda_mate/routers/setup.py tests/test_ha_mqtt.py tests/test_ha_values.py
git commit -m "feat: publish Home Assistant entities by vehicle capability"
```

---

## Task 13: Docs, Translations and Full Verification

**Files:**
- Modify: `docs/HOME-ASSISTANT.md`, `docs/DASHBOARD.md`, `docs/FEATURE-PARITY.md`, `README.md` only if a setting is user-facing
- Generated: `skoda_mate/static/i18n/de.json` via the i18n scripts

**Interfaces:**
- Documents the profile, fuel settings, new page and entity matrix.

- [ ] **Step 1: Update the docs**

Add a short `PHEV and diesel` section to Dashboard (capability cards, combined range, fuel estimates), the entity matrix to Home Assistant, and a parity row for Diesel/PHEV. Do not claim CNG/LPG/HEV full support; say they are recognised.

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
git add docs README.md skoda_mate/static/i18n/de.json
git commit -m "docs: document PHEV and diesel support"
```
