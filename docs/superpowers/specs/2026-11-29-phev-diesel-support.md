# Škoda Mate — PHEV and Diesel support

**Status:** design for approval · **Date:** 2026-11-29 · **Tracking issue:** [#58](https://github.com/steffenr/skoda-mate/issues/58)
**Analysis:** [docs/ANALYSIS-PHEV-ICE.md](../../ANALYSIS-PHEV-ICE.md)

## 1. Intent

Škoda Mate currently behaves as if every car were battery-electric. It records state of charge, derives energy from the
SoC delta, prices every trip at the home electricity tariff, and gives every car the same sidebar, Statistics tabs and
Home Assistant entities. The official MyŠkoda Public API already reports whether the car has a battery, a combustion
engine and a plug. Mate stores those parts but never turns them into a capability profile, so the dashboard cannot
answer the two questions a mixed garage asks: *what can this car do?* and *what did this drive cost?*

This design adds plug-in hybrid and diesel support through **one capability and fuel layer**. It does not add three
hardcoded menus, and it does not add an `is_phev` flag. The same layer recognises a non-plug-in hybrid and a CNG/LPG
car well enough not to lie about them, but only PHEV and Diesel receive complete accounting and page coverage in this
release.

The rules that make Mate trustworthy stay:

- **No new calls to Škoda.** Everything is derived from data Mate already polls. The request budget does not change.
- **One source of truth.** A single profile module answers `has_battery`, `can_charge`, `has_fuel`, `fuel_type` and
  `fuel_unit`; routers and pages do not re-infer the drivetrain from columns or from a colour.
- **Say what a number is.** Measured, derived from readings, estimated and unknown stay distinct. A missing tank
  capacity produces a prompt, not `0.0 kWh/100 km`; a missing fuel price produces `cost_partial`, not a free trip.
- **No false precision.** Fuel level is reported in whole percent. Short trips and single-percent drops are not turned
  into litres per 100 km.
- **Unknown is a first-class state.** A transient missing part or an unrecognised `carType` must not lock a page away or
  silently reclassify a known PHEV as a diesel.
- **The existing visual language stays.** Cards, segmented controls, charts, banners and mobile breakpoints are reused.

## 2. What is missing today

| Gap | Evidence in the current code | Consequence |
| --- | --- | --- |
| No persisted drivetrain | `vehicles` has only `battery_kwh`; `normalise` keeps `carType` in `sections.fuel` | Navigation and accounting cannot ask what the car can do |
| `needs_capacity` is a battery-size test | `routers/vehicles.py` sets it from `recorder.battery_kwh(...) is None` | A diesel owner is told to enter a traction-battery capacity |
| Static navigation and tabs | `static/app.js` renders every `NAV` entry; `stats.js` has four fixed tabs | ICE owners see Charges and Battery dead ends; PHEV owners see no Fuel entry |
| Fuel never reaches trip energy | `recorder._finish` computes only the SoC delta; `trips.fuel_l` is never written | A 110 km petrol drive reports `0.0 kWh` and no cost |
| Fuel has no price | `DEFAULT_TARIFF` has only €/kWh keys; `trip_cost` multiplies only `energy_kwh` | The dominant running cost of a PHEV or diesel is impossible to show |
| Statistics are electric-only | `stats.monthly` and `totals` use `energy_kwh` denominators and charging cost | kWh/100 and cost/100 are presented as whole-car figures when they are electric-only |
| Overview is battery-centric | `overview.js` treats `parts.charging.available` as the truth and always renders battery cards | Total range, fuel range, fuel level and AdBlue are missing or mislabelled |
| Settings and prices cannot represent fuel | no tank capacity, fuel unit or fuel price; capacity card is unconditional | PHEV/diesel owners cannot enter the data the calculations need |
| Export, import and Home Assistant assume a BEV shape | `exporter.is_hybrid` guesses from fuel columns; no `fuel_l`; HA announces charge entities for every car | A fuel car exports or announces values that do not apply |

The full evidence, screenshots and line references are in the analysis; this spec turns that analysis into the
contract the implementation must satisfy.

## 3. Scope decisions

### In scope

- PHEV: electric and fuel energy in one trip, both ranges, both costs, charging and fuel pages.
- Diesel: fuel-only trips, total range, L/100 km, fuel cost, AdBlue range, no battery or charging pages.
- Petrol: the same fuel path as diesel, including the `GASOLINE` `carType`.
- One capability profile shared by API, recorder, statistics, navigation, pages, export and Home Assistant.
- A Fuel page and capability-filtered navigation, including direct-link guards.
- Per-vehicle tank capacity, fuel unit and fuel price; profile-aware validation.
- Demo PHEV and diesel cars, fixtures and browser checks.

### Recognised but deferred

- **HEV (non-plug-in hybrid):** recognised as `hev`, has fuel and may show a battery SoC, but Mate does not derive
  electric energy from a mild/full hybrid. No HEV charge accounting, no HEV electric cost, no dedicated HEV polish.
- **CNG/LPG:** recognised as `cng`/`lpg` with the correct default unit (`kg` for CNG, `l` for LPG). There is no
  dedicated CNG/LPG page, station map or unit-conversion feature.
- **AdBlue level and tank:** only `adBlueRange` is shown when the API reports it. No AdBlue fill log.
- **Refuel log, fuel-station prices, route fuel modelling, battery health.** None of these are required for the
  shared model; they can follow without changing it.

### Explicitly not doing

- No new Škoda endpoint, no extra poll, no new runtime dependency, no build step.
- No `is_phev`, `is_diesel` or `if car_type == ...` branch in the shell. The shell asks capabilities.
- No destructive migration and no rewriting of historical trips.
- No CNG/LPG conversion between `kg`, `m3` and `l`. A unit is a label and a price basis, not a physics engine.

## 4. The official API contract

The contract is the public MyŠkoda API (`https://public.api.connect.skoda-auto.cz/docs`, v1.2.0). The relevant parts:

| Fact | Consequence |
| --- | --- |
| `Charging` is returned only for BEVs and PHEVs. | A usable `charging` part is the plug-in discriminator; absence alone is not proof of a diesel. |
| `FuelStatus` is returned only for cars with a combustion engine, including hybrids. | A usable `fuelStatus` part means `has_fuel`. |
| `FuelStatus.carType` is `HYBRID`, `GASOLINE`, `DIESEL`, `CNG`, `LPG` or `UNKNOWN`; new values may appear. | Unknown values are tolerated and never crash the app. |
| `FuelStatus.totalRangeInKm` is the vehicle's total range. | Use it as the authoritative combined range; do not add EV and fuel range. |
| `BatteryStatus.remainingCruisingRangeInMeters` is the HV battery range. | It is electric range for a BEV or PHEV, not total range. |
| `EngineRange.engineType` is `ELECTRIC`, `GASOLINE`, `DIESEL`, `CNG`, `LPG` or `UNKNOWN`. | It identifies the fuel when `carType` alone is `HYBRID` or `UNKNOWN`. |
| The API reports no tank capacity, fuel price, trip history or battery health. | Tank capacity and fuel price are user settings; fuel use is Mate-derived. |
| Missing, disabled and unavailable parts are normal transient states. | Only an explicit `present` or `unsupported` pair is evidence strong enough to change a stored profile. |

### 4.1 Profile fields

```text
VehicleProfile
  drivetrain   bev | phev | hev | ice | unknown
  fuel_type    petrol | diesel | cng | lpg | unknown | None
  fuel_unit    l | kg | m3 | None
  has_battery  the car reports a traction battery / SoC
  can_charge   the car reports a usable charging part
  has_fuel     the car reports a usable fuelStatus part
  confidence   known | partial | unknown
  source       api | cache | backfill
  seen_at      last confirmed profile timestamp, or None
```

`fuel_type=None` and `fuel_unit=None` for a BEV. `can_charge` is never true for an ICE or HEV. `has_battery` can be
true for an HEV when the API reports SoC, but `needs_capacity` is false because HEV electric energy is not calculated.

### 4.2 Classification

Let `charging` and `fuel` be the part states. Only `present` and `unsupported` are evidence; `missing`, `disabled`,
`unavailable` and an absent key are absence of evidence. A previous profile is sticky: a present part may upgrade it,
but an absent part never downgrades it.

```text
charging present AND fuel present                  -> phev
charging present AND fuel explicitly unsupported   -> bev
fuel present AND charging explicitly unsupported   -> hev if carType HYBRID or an electric engine is present
                                                      otherwise ice
fuel present AND charging missing/disabled         -> phev if previous.can_charge
                                                      otherwise hev/ice by carType
charging present AND fuel missing/disabled         -> phev if previous.has_fuel
                                                      otherwise bev
neither present, previous exists                   -> keep previous, confidence partial
neither present, no previous                       -> unknown
```

`carType == HYBRID` alone is not enough to call a car a PHEV: a PHEV and a non-plug-in hybrid both report it. The
`charging` part is the discriminator. A PHEV whose `fuelStatus` is disabled for one poll stays a PHEV; a diesel whose
`charging` part is missing stays a diesel. If both parts are explicitly unsupported but a profile exists, the profile is
kept: car hardware does not change between polls, and a transient API state must not erase the owner's pages.

Fuel type mapping:

| `carType` / engine evidence | `fuel_type` | default `fuel_unit` |
| --- | --- | --- |
| `GASOLINE`, or a `GASOLINE` engine inside a `HYBRID` | `petrol` | `l` |
| `DIESEL`, or a `DIESEL` engine inside a `HYBRID` | `diesel` | `l` |
| `CNG`, or a `CNG` engine inside a `HYBRID` | `cng` | `kg` |
| `LPG`, or an `LPG` engine inside a `HYBRID` | `lpg` | `l` |
| `HYBRID` with only `ELECTRIC`/`UNKNOWN` engines | `unknown` | `l` |
| `UNKNOWN` or absent | `unknown` | `l` |

A per-vehicle `fuel_unit` override is applied after mapping. `derive` returns the default; `load` and `refresh` apply
the stored override. `refresh` never overwrites a non-null override, and a null `fuel_unit` means *use the default*.

### 4.3 Confidence and fallbacks

`confidence=known` means both relevant parts were explicitly `present` or `unsupported` in the same reading.
`partial` means the profile came from a previous reading or a one-sided backfill. `unknown` means Mate has never seen
enough evidence.

Backfill (first start after this release) reads the stored `vehicle_state` sections and the latest snapshot. If the
stored `part_state` is absent, a `charging` section or a non-null SoC counts as evidence for `charging`, and a `fuel`
section or a non-null fuel level counts as evidence for `fuel`. Backfill writes only null profile columns; it never
changes a profile the poller already wrote.

## 5. Data model and migration

All changes are additive through `schema.EXTRA_COLUMNS`; no table is rebuilt and no user data is deleted.

| Table | Column | Meaning |
| --- | --- | --- |
| `vehicles` | `drivetrain TEXT` | cached `bev`/`phev`/`hev`/`ice`/`unknown` |
| `vehicles` | `fuel_type TEXT` | cached `petrol`/`diesel`/`cng`/`lpg`/`unknown`/NULL |
| `vehicles` | `tank_capacity REAL` | user setting, in the effective fuel unit |
| `vehicles` | `fuel_unit TEXT` | user override: `l`, `kg` or `m3`; NULL means default |
| `vehicles` | `fuel_price REAL` | user setting, per fuel unit and in the app currency |
| `vehicles` | `profile_confidence TEXT` | `known`/`partial`/`unknown` |
| `vehicles` | `profile_seen_at TEXT` | last confirmed profile timestamp |
| `snapshots` | `total_range_km REAL` | authoritative total range from `fuelStatus.totalRangeInKm`, or EV range for a BEV |
| `trips` | `fuel_l REAL` | derived fuel used in the trip, in the vehicle's effective unit |

`trips.fuel_l_100km` already exists. `vehicles.battery_kwh` remains the per-car usable capacity. The global
`settings.battery_kwh` remains for BEVs only and is never used for a PHEV, HEV or ICE.

Validation:

- `battery_kwh`: `10 <= value <= 200`, existing rule. Required per PHEV when it is missing; a global default is not used.
- `tank_capacity`: `10 <= value <= 200`, in `fuel_unit`. A PHEV with a 45 L tank stores `45` and `l`.
- `fuel_unit`: one of `l`, `kg`, `m3`. Defaults are `l` for petrol/diesel/LPG and `kg` for CNG.
- `fuel_price`: `0 <= value <= 100`, in `tariff.currency` per effective unit. `0` is a valid free fuel price; empty clears it.
- Unknown/HEV values are accepted with a warning rather than a hard block; they are user data, not a type assertion.

## 6. Range semantics

`range_km` becomes the **electric/HV battery range only**. It is read from `charging.status.battery` for a BEV or PHEV
and is `None` for a diesel or petrol car. A non-plug-in hybrid gets `range_km=None` unless it reports a usable charging
part.

`total_range_km` is the **authoritative total range**:

- PHEV/HEV/ICE: `fuelStatus.totalRangeInKm` when present; otherwise `None`. Do not add electric and fuel ranges.
- BEV: `charging` electric range, because there is no fuel part and the electric range is the total range.
- PHEV with `totalRangeInKm` absent: leave `total_range_km=None`; the Overview still shows electric range and fuel range
  as separate values. The app does not invent a combined figure.

This is a deliberate semantic change for ICE only (they previously copied the total into `range_km`) and for a BEV
with no electric range. BEV and PHEV `range_km` values do not change. Every page and Home Assistant entity that means
*total* uses `total_range_km`; every page that means *electric* uses `range_km` and labels it `Electric range`.

## 7. Fuel and energy accounting

### 7.1 Trip formula

At trip finish, with `km = distance_km`, `start_fuel_pct` and `end_fuel_pct` stored on the trip:

```text
tank = per-vehicle tank_capacity (effective fuel unit)
drop = start_fuel_pct - end_fuel_pct
fuel  = drop / 100 * tank        only if tank is set, drop > 0 and km >= 2
fuel_per_100 = fuel / km * 100

electric = (start_soc - end_soc) * per_car_battery_kwh / 100
           only if start_soc > end_soc and per_car_battery_kwh is set
```

`energy_kwh` is the electric value, or `NULL` when there is no electric evidence. It is **not** `0.0` for a fuel-only
trip. `fuel_l` is the fuel value, or `NULL` when there is no tank/drop evidence. A refuel (`drop <= 0`) produces no
negative consumption and no fuel energy. A trip shorter than 2 km does not produce a fuel consumption figure, because
whole-percent fuel level is too coarse for it.

### 7.2 Energy basis

`trips.energy_basis` describes the whole trip:

| Basis | Meaning |
| --- | --- |
| `soc_delta` | electric energy from the SoC delta, no fuel |
| `fuel` | fuel energy only, no electric evidence |
| `mixed` | both electric and fuel energy |
| `none` | neither is known (no battery capacity, no tank, no measurable drop, or a refuel) |
| `car` | imported or car-reported energy, not Mate-derived |

Live recorder writes never use `car`; that value is reserved for imports. A PHEV that burns fuel but moves the SoC by
zero must not be written as `0.0 kWh`/`soc_delta`.

### 7.3 Battery capacity

`recorder.battery_kwh(conn, vid)` returns the per-car value. It falls back to the global `settings.battery_kwh` **only
when the profile is `bev`**. For a PHEV, HEV or ICE the fallback is `None`; a PHEV without an explicit capacity has no
electric energy until the owner enters it. This closes the silent mixed-garage corruption path.

### 7.4 Cost

`costs.trip_cost(trip, tariff, fuel_price)` returns:

```text
{ electric_cost, fuel_cost, cost, cost_partial }
```

- `electric_cost = energy_kwh * tariff['home_kwh']` when `energy_kwh` is present; otherwise `None`.
- `fuel_cost = fuel_l * fuel_price` when both are present; otherwise `None`.
- `cost` is the sum of known components. It is `None` when no applicable component is known.
- `cost_partial` is true when an applicable component is missing. A fuel-only trip with no fuel price has
  `cost=None`, `fuel_cost=None`, `cost_partial=True`; it is never `0.0`.
- A missing electric price and a missing fuel price are independent; the UI says which part is unknown.

### 7.5 Statistics denominators

Electric and fuel consumption use the distance over which that energy was actually known, not a mixed denominator:

- `kwh_100km = sum(energy_kwh) / sum(distance_km for trips with energy_kwh) * 100`.
- `fuel_l_100km = sum(fuel_l) / sum(distance_km for trips with fuel_l) * 100`.
- `cost_per_100km = total cost / all trip km * 100`.

Each figure carries its own denominator count (`electric_km`, `fuel_km`). A BEV's `kwh_100km` therefore does not
change just because a trip with no SoC reading exists. `cost` becomes the total of electric charge cost plus fuel
trip cost; `electric_cost` and `fuel_cost` remain separately available. `cost_partial` is true when either component
is incomplete. An aggregate component is `None` when there are no trips with that energy, not `0.0`.

## 8. Capability API

`GET /api/vehicles` and `GET /api/vehicles/{vid}/overview` include `vehicle.profile` (`as_dict` of the fields in
section 4.1) plus `tank_capacity`, `fuel_unit` and `fuel_price`. `overview` also exposes:

```text
needs_capacity     profile.can_charge and recorder.battery_kwh(conn, vid) is None
needs_tank         profile.has_fuel and tank_capacity is None
needs_fuel_price   profile.has_fuel and fuel_price is None
```

`needs_capacity` no longer means battery size is missing for every car. A BEV with a global default has `false`; a
PHEV without a per-car value has `true`; a diesel has `false`.

`PUT /api/vehicles/{vid}` accepts `battery_kwh`, `tank_capacity`, `fuel_unit` and `fuel_price`. Empty string clears the
setting; `null` is treated the same way. Validation is profile-aware and returns the app's normal `UserError` shape.

`GET /api/vehicles/{vid}/fuel` returns:

```text
available, reason, profile, unit, currency, tank_capacity, fuel_price,
latest {fuel_pct, fuel_range_km, total_range_km, adblue_range_km},
history [{t, fuel_pct, fuel_range_km}], monthly, totals
```

`available=false` with a translated reason for a BEV; `404` only for an unknown vehicle. `GET /battery` returns
`available=false` with a reason for an ICE and does not compute battery estimates. `/stats` keeps its shape and adds
the fuel fields described in 7.5.

## 9. Pages and navigation

`PAGES` remains the single route table. Each entry may carry `requires: 'can_charge' | 'has_battery' | 'has_fuel'`.
`allowed(page, profile)` returns true when there is no requirement, when the profile is missing/unknown, or when the
capability is true. The sidebar, mobile tab bar, More menu, preloading and the router all use the same helper.

| Entry | BEV | PHEV | ICE (petrol/diesel/CNG/LPG) | HEV | Unknown |
| --- | --- | --- | --- | --- | --- |
| Overview, Trips, Control, Statistics, Map, Places, Activity, Settings, System | yes | yes | yes | yes | yes |
| Charges | yes | yes | no | no | show, with explanation |
| Battery | yes | yes | no | yes, SoC only | show, with explanation |
| Fuel | no | yes | yes | yes | show, with explanation |
| Prices | yes | yes | yes | yes | yes |

Prices is always present because the page shows whichever price cards apply. A direct link to a hidden page does not
404: `route()` renders a small card saying `Not available for this car`, with the reason, a car switcher and a link to
Overview. This preserves bookmarks and avoids a confusing missing page.

Statistics tabs:

| Tab | BEV | PHEV | ICE | HEV |
| --- | --- | --- | --- | --- |
| Overview | yes | yes | yes | yes |
| Charging | yes | yes | no | no |
| Driving | yes | yes | yes | yes |
| Parked | yes | yes | no | yes, SoC-based only |

A remembered tab that is no longer available resets to Overview. For an unknown profile, show the full set and one
banner: `Mate has not recognised this car's energy type yet. Some pages may not apply.` Hiding a page the owner needs
because one poll failed is worse than showing an extra page with an explanation.

## 10. Page behaviour

### Overview

- Total range from `total_range_km`; label it `Total range`.
- Electric range from `range_km` for `has_battery`; label it `Electric range`.
- Fuel range and fuel level for `has_fuel`; label the fuel from `fuel_type` (`Diesel range`, `Petrol range`, `CNG range`).
- SoC card for `has_battery`; fuel card for `has_fuel`; both for PHEV.
- Last trip card shows `energy_kwh`, `fuel_l`, the basis and the split cost. Last charge card only for `can_charge`.
- `needs_capacity` banner only when `can_charge`; `needs_tank` and `needs_fuel_price` are small inline hints, not a
  full-width blue banner on every page.
- AdBlue range appears as a line on the fuel card when the API reports it.

### Trips and trip detail

- A basis chip: `Electric`, `Fuel`, `Mixed` or `Unknown`.
- Energy card only when `energy_kwh` is present; fuel card only when `fuel_l` is present. No zero-value electric card
  for a diesel.
- Cost card shows the total and, when both parts exist, the electric/fuel split. `cost_partial` renders `partly
  unknown`, never `€0.00`.
- Trip list totals show electric and fuel values with their units; no `kWh` headline for a fuel-only car.

### Fuel

- Current fuel level, fuel range, total range, AdBlue range when present.
- Fuel-level history chart from `snapshots.fuel_pct`; gaps are gaps, not zero.
- L/100 km (or kg/100 km, m3/100 km) from trips, with the measured distance and sample count.
- Monthly fuel use and fuel cost; `needs_tank`/`needs_fuel_price` prompts link to Settings/Prices.
- No charging cards, no battery capacity, no electric range on this page.

### Battery

- `requires: has_battery`. For a PHEV it keeps the existing SoC, charging, capacity and projected-range cards.
- For an HEV it shows SoC only and hides charging cards when `!can_charge`.
- For an ICE the route is hidden and a direct link is guarded.

### Statistics

- Overview: distance, trip count, electric cost, fuel cost, total cost, kWh/100, L/100, charges only when `can_charge`.
- Charging tab only when `can_charge`; Parked tab only when `has_battery`; Driving always.
- A diesel's `kWh/100` is absent, not `0.0`; a PHEV shows both figures and the sample distances.

### Prices

- Electricity tariffs only for `can_charge`.
- A fuel price card for `has_fuel`, labelled with the effective unit and the current car; it is per vehicle, not global.
- For an unknown profile, show both cards with the unknown-type banner.

### Settings

- Battery capacity card only for `can_charge`. The global default remains, with the note that it applies to BEVs only.
- Tank capacity card for `has_fuel`, in the effective unit; a unit selector for `l`, `kg`, `m3`.
- Fuel price stays on Prices, not duplicated here.
- The capacity card no longer appears for a diesel, and the tank card no longer appears for a BEV.

### Control

- Charging, plug and charge-limit cards only when `can_charge`.
- Climate, ventilation and heater controls stay available; they are not drivetrain features.
- No empty charging card for an ICE.

## 11. Export and import

`exporter.is_hybrid(conn, vid)` becomes a compatibility wrapper around `profile.load(...).has_fuel`; the PHEV/fuel CSV
layout is used for PHEV, HEV, petrol and diesel alike. `trip_csv` computes each row's total cost with the same
`trip_cost` function and the car's fuel price, so the exported cost matches the dashboard.

An explicit imported or manual total remains authoritative. `trip_cost` splits it without changing it: a single
energy source takes the whole total; with two priced sources they are split in proportion to their estimated shares;
with one priced source the other is the non-negative residual. If neither source can be priced consistently, the total
is still returned and the split stays unknown. The split is a derived view, not a new stored cost.

`importer` reads the existing `fuel100` column and derives `fuel_l = fuel100 * distance_km / 100` when the file has no
explicit fuel amount. `energy_basis` becomes `mixed` when both electric and fuel values are present, `fuel` for fuel
only, `car` when the file carries car-reported electric energy, and `none` otherwise. The import must round-trip a PHEV
and a diesel CSV without inventing electric energy.

## 12. Home Assistant

`ha_mqtt.discovery` accepts the vehicle profile and announces only entities that apply:

- `soc`, `range_km` (renamed `Electric range`), charge power, charge limit, time to full, charge state and charge
  errors only for `has_battery`/`can_charge` as appropriate.
- `fuel_pct`, `fuel_range_km`, `total_range_km`, `last_trip_fuel_l`, `last_trip_fuel_consumption` and the fuel-cost
  extra only for `has_fuel`.
- Binary charging/plug entities only for `can_charge`; command buttons and the charge-limit number only for
  `can_charge`.
- `total_range_km` is a new sensor for every car. `range_km` keeps its key but is labelled `Electric range`.

`Publisher` stores the profile per VIN and re-announces when the capability set changes. `state_values` may still
carry every key; undiscovered entities are ignored by Home Assistant. `ha_values.Values` skips battery-only
computations for an ICE and adds the fuel extras without reading a non-existent battery capacity.

## 13. Demo and fixtures

`DEMO_CARS` keeps its meaning: `1` is the Enyaq, `2` adds the second BEV, `3` shows the Enyaq with a PHEV and a diesel. The demo
uses the real recorder, so the profile is derived exactly as in production. The PHEV demo alternates electric, fuel and
mixed trips; the diesel demo has fuel-only trips and AdBlue range. `DemoApi` returns `fuelStatus` for both and no
`charging` part for the diesel.

Fixtures gain a PHEV and a diesel builder. Every test that needs a profile seeds it through the same helper the poller
uses; tests never hand-write a profile column just to make a page render.

## 14. Invariants and edge cases

- A BEV with a positive SoC drop produces the same energy, cost and pages as before.
- A diesel never gets a battery-capacity prompt, a charge card, a Charges entry or a `/battery` payload with numbers.
- A PHEV never uses the global battery default; without a per-car capacity its electric energy is `None`, not a
  plausible-looking wrong number.
- A missing/disabled part never downgrades a known profile. A profile is only replaced when new present evidence
  contradicts it; both parts unsupported keep the previous profile.
- A single-percent fuel drop on a short trip does not produce a consumption figure. A refuel does not produce negative
  fuel use.
- CNG stays in kilograms and LPG in litres unless the owner explicitly overrides the unit. No automatic conversion.
- An unknown profile shows the full navigation with one banner; direct links still work.
- A hidden page reached by URL shows `Not available for this car`, not a 404 and not an empty chart.
- `total_range_km` is never computed by adding electric and fuel range. If the API total is absent, it is absent.
- No new network call, no new dependency, no destructive migration.

## 15. Verification

- `uv run --extra dev pytest -q` covers profile, normalise, recorder, costs, stats, API, export/import and HA.
- `uv run --extra dev ruff check` and `uv run --extra dev mypy` stay clean.
- `node unit.mjs` (in `scripts/dom-smoke`) covers the pure navigation helper.
- `BASE=http://localhost:8766 node browser_e2e.mjs` covers BEV, PHEV and diesel menus, direct links, Overview, trip
  detail and Fuel.
- `i18n_extract.mjs --check`, `i18n_coverage.mjs` and `scripts/i18n_backend.py` cover every new string.
- The demo smoke uses `DEMO=1 DEMO_CARS=3` and a scratch database; no live `data/` database is touched.

## 16. Delivery

One coherent release where practical:

1. Profile, schema, backfill and range semantics.
2. Recorder fuel/energy, costs, statistics and analytics.
3. Capability API, navigation, Overview, trip detail, Fuel page, Prices and Settings.
4. Export/import, Home Assistant, demo, docs and translations.

HEV energy accounting, CNG/LPG-specific pages, AdBlue level logging and a refuel log are follow-ups. They can be added
without changing the profile contract or the database shape.
