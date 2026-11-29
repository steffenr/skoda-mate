# Škoda Mate — PHEV and Diesel support

**Status:** design for approval · **Date:** 2026-11-29 · **Tracking issue:** [#58](https://github.com/steffenr/skoda-mate/issues/58)
**Scope:** one capability profile, fuel accounting, conditional navigation, PHEV/diesel UI, export and Home Assistant. Three phases.

## 1. Intent

Škoda Mate currently behaves as if every car were a battery-electric car. It records state of charge, derives energy from the
SoC delta, prices every trip at the home electricity tariff, and gives every car the same sidebar, Statistics tabs and
Home Assistant entity set. The official MyŠkoda Public API already says what the car is, but Mate throws that information
away after parsing.

This program adds Diesel and plug-in hybrid support through one capability layer. It does not add three hardcoded menus,
and it does not pretend that a fuel percentage is a measured litre count. The rules that make Mate trustworthy stay:

- **No new calls to Škoda.** Everything is derived from the data Mate already polls. The request budget does not change.
- **One source of truth.** A single profile module answers `has_battery`, `can_charge`, `has_fuel`, `fuel_type` and
  `fuel_unit`; routers and pages do not re-infer the drivetrain from columns.
- **Say what a number is.** Measured, derived from readings, and estimated values stay distinct. A missing tank capacity
  produces a prompt, not `0.0 kWh/100 km`.
- **No false precision.** Fuel level is reported in whole percent. Short trips and single-percent drops are not turned
  into litres per 100 km.
- **Unknown is a first-class state.** A transient missing part or an unrecognised `carType` must not lock a page away or
  silently reclassify a known PHEV as a diesel.
- **The existing visual language stays.** Cards, segmented controls, charts, banners and mobile breakpoints are reused.

## 2. What the official API guarantees

The contract is the public MyŠkoda API (`https://public.api.connect.skoda-auto.cz/docs`, v1.2.0). The relevant parts:

| Fact | Consequence |
| --- | --- |
| `Charging` is returned only for BEVs and PHEVs. | The presence of a usable `charging` part is the plug-in discriminator. |
| `FuelStatus` is returned only for cars with a combustion engine, including hybrids. | The presence of a usable `fuelStatus` part means `has_fuel`. |
| `FuelStatus.carType` is `HYBRID`, `GASOLINE`, `DIESEL`, `CNG`, `LPG` or `UNKNOWN`; new values may appear. | Unknown values are tolerated, never crash the app. |
| `FuelStatus.totalRangeInKm` is the vehicle's total range. | Use it as the authoritative combined range; do not add EV and fuel range. |
| `BatteryStatus.remainingCruisingRangeInMeters` is the HV battery range. | It is EV range for a BEV or PHEV, not total range. |
| `EngineRange.engineType` is `ELECTRIC`, `GASOLINE`, `DIESEL`, `CNG`, `LPG` or `UNKNOWN`. | It identifies the fuel when `carType` alone is `HYBRID` or `UNKNOWN`. |
| The API reports no tank capacity, fuel price, trip history or battery health. | Tank capacity and fuel price are user settings; fuel use is Mate-derived. |
| Missing, disabled and unavailable parts are normal transient states. | Only an explicit `present` / `unsupported` pair may change a stored profile. |

Classification:

```text
charging = parts.charging == 'present'
fuel     = parts.fuelStatus == 'present'
carType  = sections.fuel.car_type

charging and fuel                  -> phev
charging and not fuel              -> bev
not charging and fuel and HYBRID   -> hev
not charging and fuel              -> ice
neither, or both unsupported       -> unknown (keep the last known profile)
```

`carType == HYBRID` alone is not enough: a PHEV and a non-plug-in hybrid both report it. The `charging` part is the
discriminator. A known PHEV whose `fuelStatus` is disabled for one poll must stay a PHEV; a known diesel whose
`charging` part is missing must not become a BEV.

## 3. The capability profile

### 3.1 Module and shape

A new `skoda_mate/profile.py` owns classification, persistence and the effective fuel unit. It has no FastAPI or router
dependency and is safe to call from the recorder, routers and Home Assistant.

```python
@dataclass(frozen=True)
class VehicleProfile:
    drivetrain: str      # bev | phev | hev | ice | unknown
    fuel_type: str       # petrol | diesel | cng | lpg | unknown
    fuel_unit: str       # default unit: l | kg | m3 (load() applies the vehicle override)
    has_battery: bool
    can_charge: bool
    has_fuel: bool
    confidence: str      # known | partial | unknown
    source: str          # api | cache | snapshot | unknown
    seen_at: str | None
```

`profile.load(conn, vid)` returns the cached profile, falling back to a fresh derivation from the stored sections and the
last snapshot. `profile.refresh(conn, vid, sections, part_state, snapshot, at)` updates the cache after a poll.
`profile.backfill(conn)` fills the cache for existing databases at migration time. `profile.derive(sections, part_state,
snapshot, previous)` is a pure function and is the only place where the classification table lives.

### 3.2 Derivation rules

| Evidence | Result |
| --- | --- |
| `charging` present, `fuelStatus` present | `phev`, `has_battery=True`, `can_charge=True`, `has_fuel=True` |
| `charging` present, `fuelStatus` unsupported | `bev`, `has_battery=True`, `can_charge=True`, `has_fuel=False` |
| `charging` unsupported, `fuelStatus` present, `carType=HYBRID` | `hev`, `has_battery=True`, `can_charge=False`, `has_fuel=True` |
| `charging` unsupported, `fuelStatus` present, other `carType` | `ice`, `has_battery=False`, `can_charge=False`, `has_fuel=True` |
| Both clearly unsupported | `unknown` |
| One side missing/disabled/unavailable | Keep the previous classification; lower confidence |
| No part evidence and no cache, but a snapshot has SoC and fuel level | `unknown` with both capabilities true; confidence `partial` |

`has_battery` is true for a PHEV or BEV; for an HEV it is true when an engine reports `currentSoCInPercent` or the
snapshot has a SoC. `has_battery` does not imply `can_charge`. This distinction is what keeps the Battery page for an HEV
while hiding Charges.

`fuel_type` comes from `carType` first: `GASOLINE -> petrol`, `DIESEL -> diesel`, `CNG -> cng`, `LPG -> lpg`. For
`HYBRID`, use the first non-electric `EngineRange.engineType`; if that is absent, `unknown`. For an unrecognised value,
`unknown`; do not guess petrol.

### 3.3 Effective fuel unit

Tank capacity and fuel price are meaningless without a unit. The API does not report one. The profile supplies a
default and the vehicle row may override it:

| Fuel type | Default unit |
| --- | --- |
| Petrol, diesel | `l` |
| LPG | `l` (autogas is sold by litre in Mate's target markets) |
| CNG | `kg` |
| Unknown | `l` |

`m3` is offered because some markets price gas by volume. The unit is stored with the vehicle and shown next to every
amount and price. Mate never converts between units; changing the unit changes how the stored number is interpreted, so
the UI warns that history is not converted.

### 3.4 Confidence, unknown and stale data

`confidence=known` means the current poll had explicit present/unsupported answers for both energy parts.
`partial` means one side was kept from the cache or inferred from a snapshot. `unknown` means there is no usable evidence.

`drivetrain=unknown` never hides a page or blocks a direct link. It shows all pages and a banner that asks for a reading.
This is deliberate: a transient API failure must not look like a car without a battery.

## 4. Data model and migration

All changes are additive columns through `schema.EXTRA_COLUMNS`; no table is rebuilt and no user setting is deleted.

| Table | Column | Type | Meaning |
| --- | --- | --- | --- |
| `vehicles` | `drivetrain` | TEXT | cached `bev/phev/hev/ice/unknown` |
| `vehicles` | `fuel_type` | TEXT | cached `petrol/diesel/cng/lpg/unknown` |
| `vehicles` | `tank_capacity` | REAL | user setting, in the effective fuel unit |
| `vehicles` | `fuel_unit` | TEXT | user override (`l`, `kg`, `m3`); NULL means use the profile default |
| `vehicles` | `fuel_price` | REAL | user setting, currency per fuel unit |
| `vehicles` | `profile_seen_at` | TEXT | when the cached profile was last confirmed |
| `snapshots` | `total_range_km` | REAL | car-reported total range (`FuelStatus.totalRangeInKm`); BEV fallback is the EV range |
| `trips` | `fuel_l` | REAL | derived fuel amount for this trip, in the vehicle's unit |

`trips.fuel_l_100km`, `trips.start_fuel_pct`, `trips.end_fuel_pct`, `trips.energy_basis` and `trips.cost` already exist.
`fuel_l_100km` is finally written by the recorder; it is not a new column.

Migration rules:

1. `schema.migrate()` adds the columns, then calls `profile.backfill(conn)` once. Backfill derives from stored sections and
   the last snapshot and writes the cache. It never overwrites a `tank_capacity`, `fuel_unit` or `fuel_price` the user set.
2. Existing BEV rows keep their `battery_kwh` and their current numbers. A global `settings.battery_kwh` still applies to a
   BEV without a per-car value, but never to a PHEV, HEV or ICE.
3. Existing trip rows are left untouched. They have no `fuel_l`; the UI shows the fuel percentage drop when available and
   no litre estimate. A later import can fill `fuel_l`.
4. The backfill is idempotent and safe to run on every start.

### 4.1 `range_km` versus `total_range_km`

`range_km` becomes the electric/HV range: the `charging` battery range, or the engine SoC range when there is no charging
part. For an ICE it is `None`. `total_range_km` is the car-reported total: `fuelStatus.totalRangeInKm` when present, else
`range_km` for a BEV. The UI labels them `Electric range` and `Total range`; no page uses `range_km` as a total.

`fuel_range_km` remains the combustion range from the fuel engine. It is not added to `range_km`; if `totalRangeInKm` is
absent, the UI may show the components separately and say that the total was not reported.

## 5. Energy and fuel accounting

### 5.1 Electric energy

Electric energy is derived only when the car can charge and a usable battery capacity is known:

```text
if can_charge and battery_kwh and start_soc > end_soc:
    energy_kwh = (start_soc - end_soc) * battery_kwh / 100
else:
    energy_kwh = None
```

A zero or negative SoC delta is unknown, not `0.0`. An HEV does not derive electric energy from its buffer SoC: its SoC
moves as the hybrid system manages the battery and is not a plug-in energy meter.

### 5.2 Fuel

Fuel is derived only when the car has fuel, a tank capacity is set, the trip covers at least 2 km, and both fuel levels
are known:

```text
drop = start_fuel_pct - end_fuel_pct
if has_fuel and tank_capacity and km >= 2 and drop > 0:
    fuel_l = drop / 100 * tank_capacity
    fuel_l_100km = fuel_l / km * 100
else:
    fuel_l = None
    fuel_l_100km = None
```

Rules:

- A drop of exactly zero is below the one-percent resolution. Do not claim `0.0 L`; store `None` and show the level
  change instead.
- A fuel level that rises during the trip is a refuel. Do not compute a negative consumption; show a `Refuelled during
  this trip` warning from `end_fuel_pct > start_fuel_pct`.
- A trip shorter than 2 km gets no fuel amount, even if the level moved one percent. Show `Too short to estimate`.
- The values are stored in `trips.fuel_l` and `trips.fuel_l_100km`. `fuel_l` means litres, kilograms or cubic metres
  according to the vehicle profile; the column name is historical.

### 5.3 `energy_basis`

`energy_basis` describes how the trip's energy was obtained. It is never inferred from the mere presence of a column.

| Basis | Meaning |
| --- | --- |
| `soc_delta` | Electric energy from the SoC drop; no fuel amount. |
| `fuel` | Fuel amount only; no electric energy. |
| `mixed` | Both electric energy and fuel amount are known and positive. |
| `none` | A finished trip with no usable electric or fuel estimate. |
| `car` | Figures came from the car's own CSV export (import). |
| NULL | Legacy/imported row with no recorded basis. |

`trip.js` must branch on `energy_basis` and the profile, not on `energy_kwh == null` alone.

### 5.4 Costs

Costs are computed on read, like charge costs, so a price change recalculates history. Nothing is frozen into
`trips.cost` except imported values.

```text
electric_cost = energy_kwh * tariff.home_kwh          when energy_kwh is known
fuel_cost     = fuel_l * effective_fuel_price         when fuel_l and a price are known
total         = sum of the known parts
partial       = one part is applicable but unknown
```

`effective_fuel_price` is `vehicles.fuel_price`; there is no global fuel price in the first release. A fuel car without
a price shows `Set fuel price`, not `€0.00`. The response carries `electric_cost`, `fuel_cost`, `cost`, and
`cost_partial`; `cost` stays the number the existing UI reads.

Fuel prices are per vehicle because a household can own a petrol and a diesel car. Electricity keeps the existing home
tariff. Public charging during a trip is still not netted out; the existing limitation and wording stay.

### 5.5 Statistics definitions

Monthly and total figures must use the same denominators. Add fields rather than redefining existing ones silently:

| Field | Definition |
| --- | --- |
| `electric_km` | distance of trips with `energy_kwh > 0` |
| `fuel_km` | distance of trips with `fuel_l IS NOT NULL` |
| `trip_km` | distance of all finished trips with a distance |
| `kwh_100km` | `sum(energy_kwh) / electric_km * 100` |
| `fuel_l_100km` | `sum(fuel_l) / fuel_km * 100` |
| `cost` | charging cost (kept for compatibility) |
| `electric_cost` | same as `cost`, explicit name |
| `fuel_cost` | `sum(fuel_l * fuel_price)` |
| `total_cost` | `electric_cost + fuel_cost` |
| `cost_per_100km` | `cost / trip_km * 100` (kept, charging-only) |
| `total_cost_per_100km` | `total_cost / trip_km * 100` |

`analytics._consumption` uses `electric_km` for `kwh_100km`; a new fuel series uses `fuel_km`. The chart and the monthly
table therefore agree with the total card. A PHEV's electricity figure is labelled `Electricity use per total km`, not
`Consumption`, because EV-only kilometres cannot be isolated reliably.

## 6. Menu and page contract

### 6.1 `PAGES` metadata

The one `PAGES` table gains an optional capability requirement. The sidebar, mobile tab bar, router, nav highlight and
preloading all keep deriving from it.

```javascript
{ path: 'charges', name: 'charges', label: 'Charges', icon: 'plug', requires: 'can_charge' }
{ path: 'charges/:id', name: 'charge', section: 'charges', requires: 'can_charge' }
{ path: 'battery', name: 'battery', label: 'Battery', icon: 'battery', requires: 'has_battery' }
{ path: 'fuel', name: 'fuel', label: 'Fuel', icon: 'gas', requires: 'has_fuel' }
```

`allowed(page, profile)` returns true when the page has no requirement, when the profile is missing or `unknown`, or when
the named capability is true. Unknown shows everything with an explanation instead of hiding pages.

### 6.2 Menu matrix

| Page | BEV | PHEV | HEV | ICE | Gate |
| --- | --- | --- | --- | --- | --- |
| Overview | yes | yes | yes | yes | always |
| Trips | yes | yes | yes | yes | always |
| Charges | yes | yes | no | no | `can_charge` |
| Battery | yes | yes | yes | no | `has_battery` |
| Fuel | no | yes | yes | yes | `has_fuel` |
| Prices | yes | yes | yes | yes | always; content follows capabilities |
| Control | yes | yes | yes | yes | always; charging commands follow `can_charge` |
| Statistics | yes | yes | yes | yes | always; tabs follow capabilities |
| Map, Places, Activity | yes | yes | yes | yes | always |
| Settings, System | yes | yes | yes | yes | always |

`Prices` stays visible for a BEV and for an ICE because it still holds the home place and the other price card. Its title
and cards change, but the route does not disappear.

### 6.3 Direct links

A hidden page opened by URL renders a card: `Not available for this car`, with the reason (`This car does not charge`,
`This car reports no battery`, `This car reports no fuel`) and a link back to Overview. It is not a 404 and it does not
silently render a BEV page.

### 6.4 Statistics tabs

One list, filtered at render time:

```text
overview  always
charging  can_charge
driving   always
parked    has_battery
```

If a remembered tab is no longer available, fall back to `overview`. The tab bar stays visible in loading and error
states, as it is today.

## 7. Surface-by-surface

### 7.1 Overview

- Hero: battery/EV range only when `has_battery`; fuel level, fuel range and total range when `has_fuel`; total range
  prominent for PHEV, HEV and ICE. For a BEV, total range is the EV range.
- Charging state, charger card and last charge only when `can_charge`.
- SoC history chart and parked-loss card only when `has_battery`.
- Combined `last_trip` card uses the trip cost breakdown; a fuel-only trip must not say `Energy 0.0 kWh`.
- AdBlue range line when `fuel_type=diesel` and the API reported it.
- Banners: `Set battery capacity` only when `needs_capacity`; `Set tank capacity` when `needs_tank`; `Set fuel price` when
  `needs_fuel_price`; `Drivetrain not recognised` when `drivetrain=unknown`.

### 7.2 Trips and trip detail

- List columns: distance, duration, electric energy, fuel amount, cost. Hide a column that no car in the profile supports;
  for a mixed fleet keep both and show a dash.
- Filter chips `All`, `Electric`, `Fuel`, `Mixed` when `has_fuel`; `All` only for a BEV.
- Detail cards: energy only if `energy_kwh != null`; fuel only if `fuel_l != null` or a fuel percentage is known;
  consumption cards for kWh/100 km and L/100 km separately; battery start/end only `has_battery`; fuel start/end only
  `has_fuel`.
- Cost card shows electricity, fuel and total; `partial` is labelled.
- Refuel warning when `end_fuel_pct > start_fuel_pct`; `Set tank capacity` when the drop is known but the tank is not.

### 7.3 Statistics

- Overview cards: Odometer, Distance, Electricity use (if `has_battery`), Energy charged and Charging cost (if
  `can_charge`), Fuel used, Fuel use and Fuel cost (if `has_fuel`), Total cost and Cost per 100 km (always).
- `Home vs public` only when `can_charge`.
- Charts: distance and total cost always; energy charged/charging cost only `can_charge`; electricity use only
  `has_battery`; fuel use/fuel cost only `has_fuel`.
- Notes explain only the cards on screen. A diesel must not read a note about charging losses.

### 7.4 Battery page

- Route visible when `has_battery`.
- Capacity estimate only when `can_charge` (it comes from AC charges). For an HEV, show SoC and range history but no
  capacity/charging estimate.
- Projected range: BEV band 200-1000 km, PHEV band 20-250 km, HEV band 2-100 km; return `reason=no_battery` or
  `reason=not_enough_readings` instead of a silent empty card.
- PHEV card is labelled `EV range`, not `Range`.

### 7.5 Fuel page

New page at `#/fuel`, visible when `has_fuel`. It is the fuel analogue of Battery, not a duplicate of Overview:

- Latest fuel level, fuel range, total range and AdBlue range (diesel).
- Fuel level/range history for the selected period.
- Monthly fuel use, fuel cost and cost per 100 km.
- Tank capacity and unit with a link to Settings; fuel price with a link to Prices.
- Empty states: no readings yet, no tank capacity, no fuel price. Never a zero-filled chart.

### 7.6 Prices, Settings and Control

- Prices: title `Charge prices` for a BEV, `Fuel prices` for an ICE, `Energy prices` for a PHEV. Electric card only
  `can_charge`; fuel card only `has_fuel`, one price per fuel car with its unit.
- Settings: battery capacity card only for cars with `has_battery`; battery default only for BEVs; fuel card (tank
  capacity, unit) only for `has_fuel`; charge-price link only `can_charge`.
- Control: charging and charge-limit controls only `can_charge`; climate, ventilation and status stay. The API operation
  gate in `features.py` remains authoritative.

### 7.7 Export and import

- `exporter.is_hybrid` becomes `profile.load(...).has_fuel`; the name stays for compatibility.
- The fuel layout keeps its existing header names so old files still import. `Fuel cost`, `Fuel price per litre` and
  `Average fuel consumption in l/100km` are filled from the derived values; for an ICE the electric columns stay empty.
- Add `Fuel used` to the Mate-only columns at the end, so `fuel_l` round-trips. The importer accepts files with and
  without it; if absent and `fuel_l_100km` and distance are known, it computes `fuel_l`.
- Imported app rows keep `energy_basis=car`; live rows use `soc_delta`, `fuel`, `mixed` or `none`.

### 7.8 Home Assistant

- Discovery is profile-aware. Battery/charging entities only `has_battery`/`can_charge`; fuel entities only `has_fuel`;
  `range_km` is labelled electric range; `total_range_km` is added for every car.
- `EXTRAS`: last-trip kWh/consumption only `has_battery`; last-trip fuel amount/consumption/fuel cost only `has_fuel`;
  last-charge entities only `can_charge`; `range_at_100_km` only `has_battery`.
- `Publisher.announce` accepts the profile and stores it per VIN; `publish_state` can refresh it from the sections.
- `docs/HOME-ASSISTANT.md` lists the entities and which drivetrain gets them.

### 7.9 Demo

P0 and P1 are covered by fixtures: a BEV, a PHEV that alternates electric and fuel trips, and a diesel with AdBlue.
The demo generator gets a PHEV (and a diesel if the generator stays readable) in P2, behind `DEMO_CARS=3`. The demo must
keep using the recorder, not hand-written trip rows.

## 8. API changes

| Endpoint | Change |
| --- | --- |
| `GET /api/vehicles` | Each row gains `profile`; existing fields stay. |
| `GET /api/vehicles/{vid}/overview` | `vehicle.profile`, `vehicle.capacity_kwh`, `vehicle.tank_capacity`, `vehicle.fuel_unit`, `vehicle.fuel_price`; top-level `needs_capacity`, `needs_tank`, `needs_fuel_price`. |
| `GET /api/vehicles/{vid}/stats` | Monthly/totals gain fuel and total-cost fields; existing fields keep their meaning. |
| `GET /api/vehicles/{vid}/battery` | Adds `available`, `reason`; `projected_range` adds `reason` and a profile-aware band. |
| `GET /api/vehicles/{vid}/fuel` | New: `available`, `reason`, `profile`, `latest`, `history`, `monthly`, `totals`, `currency`. |
| `GET /api/settings` | `vehicles[]` gains `profile`, `tank_capacity`, `fuel_unit`, `fuel_price`. |
| `PUT /api/vehicles/{vid}` | Accepts `battery_kwh`, `tank_capacity`, `fuel_unit`, `fuel_price`; validates ranges and unit choices. |
| `PUT /api/settings` | No new fields required; battery default remains for BEVs. |

`GET /fuel` and `GET /battery` return `available=false` with a reason for a car that does not support them, rather than
404. A direct page link still renders the friendly guard. `404` stays for an unknown vehicle, `401` for no session.

Backend validation messages live in `skoda_mate/messages.py`; frontend strings go through `t()`. New keys:
`TANK_NUMBER`, `TANK_RANGE`, `FUEL_UNIT_CHOICE`, `FUEL_PRICE_RANGE`, `CAPABILITY_NOT_AVAILABLE`.

## 9. Non-goals

- No full HEV energy accounting in this program. The profile recognises an HEV and hides charging; fuel accounting works.
- No CNG/LPG-specific UI beyond the fuel unit and price. Their engine types are recognised, but a dedicated gas page is
  later.
- No refuel log, fuel-station matching or fuel-price history.
- No change to the request budget, poller cadence or official API client.
- No automatic unit conversion between litres, kilograms and cubic metres.
- No new Statistics tab; the existing four are filtered and their cards become capability-aware.

## 10. Risks and decisions

| Risk | Decision |
| --- | --- |
| A transient missing part reclassifies a PHEV as ICE | Only `present`/`unsupported` change the profile; otherwise keep the cache and lower confidence. |
| Global 77 kWh battery default reaches a PHEV or diesel | Global default applies only to a BEV. PHEV needs an explicit per-car capacity; fuel cars never get one. |
| Whole-percent fuel level creates fake precision | Derive only a positive drop over at least 2 km; zero/negative drop is unknown or a refuel. |
| Unit changes reinterpret history | Store one unit per vehicle, show it everywhere, warn that history is not converted. |
| A partial cost looks complete | `cost_partial` and a visible `Set fuel price` / `Set tank capacity` prompt. |
| Export header changes break old files | Add `Fuel used` only at the end of Mate's own columns; importer accepts both shapes. |
| Unknown drivetrain locks the UI | Unknown shows all pages and a banner; capability gates allow unknown. |
| Statistics change breaks BEV numbers | BEV denominators are unchanged in practice; totals are added, not redefined. |

## 11. Testing and acceptance

Unit and integration tests:

- `profile.derive`: every row of the classification table, transient missing/disabled parts, unknown `carType`, new
  `carType`, fuel-type inference from engines, unit defaults, backfill idempotence.
- `normalise`: `total_range_km` from `FuelStatus.totalRangeInKm`; PHEV keeps EV `range_km`; ICE has no EV range; BEV
  duplicates EV range as total.
- `recorder._finish`: PHEV mixed, fuel-only, electric-only, zero drop, one-percent drop on a 2 km trip, refuel, missing
  tank, missing capacity, HEV SoC ignored, BEV unchanged.
- `costs.trip_cost`: electric-only, fuel-only, mixed, partial, no price, unit formatting.
- `stats.monthly`/`totals`: equal denominators, fuel fields, total cost, no divide-by-zero.
- `analytics.projected_range`: PHEV 44-80 km accepted; BEV 200-1000 unchanged; no battery and insufficient readings
  return reasons.
- API: overview profile/needs, settings vehicle fields, PUT validation, `/fuel` available/unavailable, `/battery`
  available/unavailable.
- Export/import: `fuel_l` round-trip, ICE fuel layout, old files without `Fuel used`, `car` basis preserved.
- HA: discovery excludes battery entities for ICE and charging entities for HEV/PHEV; includes total range and fuel.

Frontend checks:

- Sidebar and mobile tabs for BEV, PHEV, HEV, ICE and unknown.
- Direct link to a hidden page shows the guard, not a 404 or a BEV page.
- PHEV trip detail shows both energy and fuel; diesel trip shows fuel only.
- Statistics tabs hidden/shown and the remembered-tab fallback.
- All new strings extract and translate; `i18n_coverage.mjs` passes.

Acceptance:

- [ ] Diesel: no Charges/Battery entries, no charging cards, no battery prompt; fuel use and cost visible.
- [ ] PHEV: petrol-only trip shows fuel and cost; mixed trip shows both; electric-only trip stays `soc_delta`.
- [ ] PHEV projected EV range is non-empty at 40-80 km.
- [ ] `range_km` and `total_range_km` are labelled and never confused.
- [ ] BEV numbers and pages are unchanged.
- [ ] `pytest`, `ruff`, `mypy`, `i18n_extract.mjs --check`, `i18n_coverage.mjs` and the DOM smoke tests pass.

## 12. Delivery

**P0 — stop the wrong numbers.** Profile, schema, `needs_capacity`/`needs_tank`, recorder fuel basis, trip cost, PHEV
projected range, nav/tab filtering and direct-link guards.

**P1 — show the complete picture.** Overview, trip detail, Statistics fuel/electric split, Fuel page, Prices/Settings,
export/import and Home Assistant.

**P2 — robustness and coverage.** HEV/CNG/LPG edge cases, refuel log, demo PHEV/diesel, docs and DOM coverage.

P0 and P1 ship together for Diesel and PHEV. P2 can follow without changing the profile or the database shape.