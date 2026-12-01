# Price history and per-trip prices

**Status:** design for approval · **Date:** 2026-11-30 · **Issue:** [#73](https://github.com/steffenr/skoda-mate/issues/73)
**Plan:** [../plans/2026-11-30-price-history-and-trip-prices.md](../plans/2026-11-30-price-history-and-trip-prices.md)

## 1. Intent

Two promises, both about *which* price a figure was computed with:

1. **A trip can carry the price it was actually driven at.** A drive across a border, or a cheap station abroad,
   prices one trip without changing the global price for every other trip.
2. **Changing a price today never rewrites what a past trip cost.** A trip is priced with the price in effect on its
   own date; the current price stays editable for new trips, and the old one is kept as history.

Both are model changes, not new data capture. Mate already derives every cost on read from
`settings.tariff`, `vehicles.fuel_price`, a place's rate and `charges.cost_manual`; the missing piece is the time
dimension. No new Škoda request, no request-budget change, no new dependency, no schema rewrite.

## 2. What happens today

| Figure | Computed by | Reads | Problem |
|---|---|---|---|
| Trip electric and fuel cost | `costs.trip_cost()` | `tariff[home_kwh]`, `vehicles.fuel_price` | one price for all time; there is no per-trip price |
| Charge cost | `costs.charge_cost()` | `settings.tariff`, the linked place, evcc, `charges.cost_manual` | the tariff and the place rate are today's values, so old charges reprice |
| Monthly totals | `stats.monthly()` | `recorder.fuel_price()` once per car, `ctx.tariff()` once per request | one fuel price for every month ever |
| Any list or detail | `presenters.trip_out()` / `charge_out()` | the current tariff and fuel price | a price edit silently changes the past |
| Export, Home Assistant, webhooks, activity | `exporter.py`, `ha_values.py`, `automation.py`, `activity.py` | the same current values | same |

The Prices page even says so today: *"Changes recalculate the cost of every charge and trip without a manual price,
including past ones."* That sentence is the bug this spec fixes.

Overrides that already exist and keep working:

- `charges.cost_manual` — an absolute total, wins over every calculation.
- A place's `price_kwh` / `price_minute` / `session_fee` / `free` — wins over the tariff.
- `trips.cost` — an authoritative total from a MyŠkoda trip import.

## 3. Design decisions

### 3.1 Effective-dated price history, still computed on read

Rejected alternative: freeze `cost` on each trip and charge when it is first computed. It is simpler, but it bakes in
values that are wrong at the time: energy, battery capacity and a fuel price often arrive after the row (Mate's own
recorder fills them later), and a correction (a wrong battery capacity, a wrong tank size) would then never reach old
figures. It also makes a price edit all-or-nothing: either history is rewritten or nothing changes.

Chosen: keep computing on read, but resolve each price **at the event's timestamp** from a table of price points.
Corrections still propagate (recompute is unchanged), and the past is stable because the price for that date does not
change when today's price is edited.

### 3.2 The current price stays where it is; the timeline is additive

`settings.tariff` and `vehicles.fuel_price` remain the **current** price, read by everything that asks "what is the
price now" (`costs.load_tariff`, `recorder.fuel_price`, `needs_fuel_price`, the Prices page form). A new table holds the
points in time. Every write updates both, through one helper, so they cannot drift: when a value changes, the new point
is appended with `valid_from = now`.

### 3.3 A point means "from this moment on"

- The price for an event is the point with the **greatest `valid_from` at or before** the event's start.
- A date **before the first point** uses the first point. The migration seeds the first point at 1970 with today's
  value, so this cannot happen on a migrated install; it only covers a hand-edited database.
- A **future** point is allowed (a tariff change known in advance) and does not affect today until its date arrives.
- No point and no current value means **unknown** — never `0`, and never a guessed price.

### 3.4 Resolution order

Manual decisions always win, then the most specific source, then the price of the date.

| Figure | Order |
|---|---|
| Trip fuel cost | `trips.fuel_price_manual` → fuel point at the trip start → `vehicles.fuel_price` → unknown |
| Trip electric cost | `trips.electric_price_manual` → `home_kwh` point at the trip start → `tariff.home_kwh` → unknown |
| Trip total | `trips.cost` (import or explicit total) → the sum of the two computed parts |
| Charge cost | `charges.cost_manual` → `charges.price_kwh_manual` (+ place fee/minute) → evcc metered → place rate → point at the charge start → unknown |
| Monthly fuel cost | per trip: the trip's fuel price (including its override) × `fuel_l` |

A trip is priced at its **start**. A trip that spans a price change uses the price it started with; that is one number
the user can reason about, and it matches how a charge is priced at its start. The whole trip carries this one rate:
Mate does not average the charging sessions recorded during it (the reporter's choice, section 10).

### 3.5 Places and evcc

- A **place's** own rate is not versioned in this iteration. It is a per-place override, edited on one screen, and the
  per-charge price (`charges.price_kwh_manual`) is the exact escape hatch. Versioning place rates is the same table
  shape; it is the agreed next step after this plan lands (section 9).
- **evcc** already stores a metered price per session; a stored evcc figure is a historical fact and is never repriced.
  The tariff point only replaces the fallback that is used when evcc has no session for a charge.

### 3.6 Migration changes no number

`pricing.ensure()` runs at start-up and, for each kind with no points, inserts one point at
`1970-01-01T00:00:00+00:00` with the current value. Every existing trip and charge therefore resolves to exactly the
value used before the upgrade. A test compares a full statistics payload before and after the migration.

### 3.7 Currency and unit are not versioned

History stores numbers, not currencies. Changing the currency relabels old amounts (as it does today); converting them
is out of scope. The same holds for `fuel_unit`: a price is per the unit in effect when it was entered, and Mate does
not convert litres to kilograms. Both are called out in the UI copy where the history is edited.

## 4. Data model

Additive only (`schema.SCHEMA` and `schema.EXTRA_COLUMNS`):

```sql
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY,
    vehicle_id INTEGER,          -- NULL = the global electricity tariff; a vehicle = its fuel price
    kind TEXT NOT NULL,          -- home_kwh | public_ac_kwh | public_dc_kwh | fuel
    price REAL,                  -- NULL only for fuel: 'no price from here on'
    valid_from TEXT NOT NULL,    -- UTC ISO with seconds and +00:00
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+00:00','now'))
);
CREATE INDEX IF NOT EXISTS idx_price_history_kind ON price_history(kind, vehicle_id, valid_from);
```

New columns:

| Table | Column | Meaning |
|---|---|---|
| `trips` | `electric_price_manual REAL` | the price per kWh paid on this trip, `NULL` = the price of its date |
| `trips` | `fuel_price_manual REAL` | the price per litre or kilogram paid on this trip, `NULL` = the price of its date |
| `charges` | `price_kwh_manual REAL` | the price per kWh paid at this charger, `NULL` = place / evcc / price of its date |

Timestamps are canonicalised to `YYYY-MM-DDTHH:MM:SS+00:00` before they are stored or compared, because a trip's
`started_at` may carry `Z`, an offset or microseconds (the importer and the demo do).

Removing a car keeps its `price_history` rows, like its other history: the vehicle row and its id stay, so re-adding
the VIN brings the fuel points back. No foreign key cascade. The only `DELETE FROM vehicles` sites remove a VIN whose
first poll never answered and that has no snapshots (and therefore no fuel price, so no fuel points).

## 5. One resolver: `skoda_mate/pricing.py`

`costs.py` stays the place where an amount is computed. `pricing.py` answers *which price applies*. It imports only
`store`, so `costs` can import it without a cycle.

```python
ELECTRIC_KINDS = ("home_kwh", "public_ac_kwh", "public_dc_kwh")
KINDS = (*ELECTRIC_KINDS, "fuel")

def canonical(value: str) -> str: ...                     # UTC, seconds, +00:00
def ensure(conn, tariff: dict) -> None: ...               # seed a 1970 point per kind that has none
def effective(conn, kind, at=None, vehicle_id=None, current=None) -> tuple[float | None, str]: ...
def record(conn, kind, price, at=None, vehicle_id=None) -> int: ...
def record_tariff_changes(conn, old, new, at=None) -> list[str]: ...
def set_fuel_price(conn, vid, price, at=None) -> None: ...   # column + point in one write
def history(conn, kind=None, vehicle_id=None) -> list[dict]: ...
def add_point(conn, kind, price, valid_from, vehicle_id=None) -> dict: ...
def edit_point(conn, point_id, price, valid_from) -> dict: ...
def delete_point(conn, point_id) -> None: ...
def sync_current(conn, kind, vehicle_id=None) -> float | None: ...

class Book:
    """The prices for one request: loaded once, resolved per timestamp."""
    def __init__(self, conn, tariff: dict): ...
    def effective(self, kind, at=None, vehicle_id=None) -> tuple[float | None, str]: ...
    def tariff_at(self, at) -> dict: ...                    # the tariff keys, priced at `at`
    def fuel_at(self, vid, at) -> float | None: ...
    def trip(self, vid, trip) -> tuple[dict, float | None, dict]: ...  # tariff, fuel price, per-part basis
```

`effective()` returns the value and its **source**: `history` (a point), `current` (the flat value, used when the kind
has no points at all) or `none`. The source is what the dashboard shows as provenance; it never changes the number.

`Book` loads each kind's points once and resolves in Python (a few rows per kind), so a page of 500 trips does not run
500 queries.

`sync_current()` writes the flat value from the newest point at or before now. It is called after adding, editing or
deleting a point, so the Prices form, `needs_fuel_price` and "the price now" stay consistent with the timeline. For
fuel it writes `NULL` when the newest point is the "no price" one; for an electric kind it never writes `NULL`, because
`load_tariff` would turn that into a default and silently change figures.

## 6. API

All endpoints sit behind the existing session, use `ContextDep`, and live in a new `routers/prices.py`; `web.py` only
includes it. Amounts are numbers in the current currency, like every other price field.

| Method | Path | Body / query | Result |
|---|---|---|---|
| `GET` | `/api/prices?vid=` | — | `{currency, current: {home_kwh, public_ac_kwh, public_dc_kwh, fuel}, history: [...]}` |
| `POST` | `/api/prices/history` | `{kind, price, valid_from?, vehicle_id?}` | the created point |
| `PUT` | `/api/prices/history/{id}` | `{price, valid_from}` | the updated point |
| `DELETE` | `/api/prices/history/{id}` | — | `{ok: true}` |

Rules:

- `kind` is one of `home_kwh`, `public_ac_kwh`, `public_dc_kwh`, `fuel`.
- `fuel` requires `vehicle_id`; electricity kinds reject it.
- `price` is `0..1000` for a kWh kind (the existing cap that covers HUF and CZK) and `0..100` for fuel. `null` is allowed
  for `fuel` only and means "no price from here on".
- `valid_from` defaults to now; it must parse, and is clamped to `2000-01-01` … now + 2 years to catch typos.
- The **last** point of a kind cannot be deleted (edit it instead): a kind always keeps one point.
- Any change calls `sync_current()`, so a point that becomes the newest at or before now updates the current price; a
  future point does not.
- `PUT /api/settings` (`tariff`) and `PUT /api/vehicles/{vid}` (`fuel_price`) keep their shapes and now also append a
  point when the value actually changes. An unchanged value appends nothing.

## 7. Dashboard

One page list (`PAGES`) is unchanged; the feature extends three existing pages, no new page.

### 7.1 Prices (`static/pages/prices.js`)

- The save bar becomes **"Prices from now on"**: saving sets the current price and its point for today.
- A new **Price history** card: a table of points (date · kind · price · actions), newest first, an *Add a price change*
  dialog (kind, date, price), and edit/delete per row. The date is a local date; the page converts local midnight to a
  UTC instant with `new Date(y, m - 1, d)` so a DST change cannot shift it.
- The old warning is replaced by: *"A price applies from its date on. Past trips keep the price of their date; add a
  point to correct one."*
- The card is reachable from the banner on First-run pricing (section 7.4) and from the trip page.

### 7.2 Trip detail (`static/pages/trip.js`)

A **Price for this trip** card, shown only for a trip with electric or fuel energy:

- one field per kind the trip has, prefilled from `electric_price` / `fuel_price` and empty when no override exists;
- the fallback spelled out: *"Using the home price of 3 Jun 2026: 0.31 €/kWh"* or *"Using today's price"*;
- Save and *Use the price of the date* (clears both overrides);
- the cost stat's sub line links to the Prices page.

`PUT /api/trips/{tid}/price` takes `{electric_price?, fuel_price?, clear?}` and returns `{ok: true}` (the page reloads).

### 7.3 Charge detail (`static/pages/charge.js`)

Next to the existing manual total, a **price per kWh** field (stored in `charges.price_kwh_manual`). The explain line
gains a `manual-price` case: *"Energy at the price you entered; a linked place's fee and minute price still apply."* The
charge cost line also says which date's tariff was used when the price came from history.

### 7.4 Copy that changes

- `prices.js` banner and save-bar text (above).
- The Prices page intro on the dashboard, `README.md` and `docs/DASHBOARD.md` where they promise "costs recalculate
  everywhere".
- `docs/FEATURE-PARITY.md`: the *Prices* row gains the effective-dated history and the per-trip and per-charge prices.

## 8. Invariants and how they are tested

| Invariant | Test |
|---|---|
| A migrated database produces exactly the same figures | full `stats.monthly` + trips + charges before/after migration |
| Editing today's price does not change an old trip or charge | save a new price, assert the old cost is unchanged |
| A trip override wins for its kind only | override fuel on a PHEV trip, electric cost still follows the date |
| `trips.cost` (import) stays authoritative | existing `test_costs.py` cases |
| Unknown stays unknown, never 0 | a fuel trip after a `null` fuel point |
| A future point does not price today | add a point next month, assert today's cost |
| The last point cannot be deleted | `DELETE` returns 400 with a translated message |
| A point before the first one uses the first one | trip dated 2001 on a migrated DB |
| The flat current value and the timeline agree after every write | `sync_current` test for add/edit/delete |
| No new network call | the suite's `FakeApi` records zero calls; no client code changes |
| Translations cover every new string | `i18n_extract.mjs`, `i18n_coverage.mjs`, `i18n_backend.py` |

## 9. Deferred, and the agreed follow-up

- **Place rate history — the agreed next step, not part of this cut.** The reporter wants it for long-term integrity but
  ranks it below the trip feature; keeping it out holds this plan to one migration and one screen change. It needs no
  new idea: add `geofence_id INTEGER` to `price_history`, let `effective()` take `(kind, vehicle_id, geofence_id)`,
  append a point wherever a place's rate is saved (`places.upsert`), and have `Book` resolve a place's rate at the
  charge's start before falling back to the tariff. The per-charge price remains the exact escape hatch meanwhile.
- **Currency conversion / per-entry currency.** The reporter chose a single currency; a currency change relabels old
  amounts, exactly as today.
- **Fuel unit conversion** (`l` ↔ `kg`): a price is per the unit of its time; no conversion is shown.
- **Time-of-use and dynamic tariffs.** Still the reason evcc exists; this spec prices a window by one number.
- **A one-time "since when?" prompt on the first price change.** The reporter prefers the editable date on every
  change, so the dialog stays out.

## 10. Answers from the reporter

@Petahh answered the five questions in the issue (2026-12-01); these answers fix the scope above.

1. **Rate, not a total.** The per-kWh / per-litre price is right, because it preserves the energy and consumption
   figures. No extra "what this trip cost" field: an imported trip's `trips.cost` stays the only absolute total.
2. **One price for the whole trip.** A single blended rate is enough; do not link a trip to the charges recorded during
   it. So the trip uses the price of its date (or the rate the user enters), not a computed average of sessions.
3. **Editable date on every change.** No first-run "since when?" prompt.
4. **Place rates.** Not in the first cut; recorded above as the next iteration.
5. **One currency.** No per-entry currencies and no conversion; amounts follow the current currency label.

## 11. Acceptance criteria

- Saving a new home or fuel price changes no existing trip or charge; a new one uses the new price.
- A trip can set its own electric and/or fuel price; the other keeps following the date; clearing returns to the date.
- The Prices page shows, adds, edits and deletes price points, and cannot delete the last one.
- The price history survives a restart, a backup/restore and a car being removed and re-added.
- `pytest`, `ruff check`, `mypy`, the frontend unit checks and the i18n checks pass; the browser checks still pass at
  360 px in every offered language.
- No new Škoda request is made; the request budget is untouched.