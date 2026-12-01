# Price History and Per-Trip Prices Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a trip carry the fuel and electricity price it was driven at, and keep every past cost on the price of its own date — without a new Škoda request and without changing a single existing figure on upgrade.

**Architecture:** A new additive `price_history` table stores effective-dated price points for the global electricity tariff and each car's fuel price. A new pure `skoda_mate/pricing.py` resolves the point in effect at an event's timestamp (`Book`), while `settings.tariff` and `vehicles.fuel_price` stay the *current* price. Costs stay computed on read; only the price they are computed with becomes time-aware. Two nullable columns on `trips` and one on `charges` add manual per-event prices, which always win. A new `routers/prices.py` exposes the timeline; the Prices, Trip and Charge pages gain the controls.

**Tech Stack:** Python 3.12+, FastAPI, SQLite, pytest, ruff, mypy; vanilla ES modules with no build step; Node 26 only for the DOM smoke checks.

**Spec:** `docs/superpowers/specs/2026-11-30-price-history-and-trip-prices.md`

**Issue:** [#73](https://github.com/steffenr/skoda-mate/issues/73)

## Global Constraints

- **Additive schema only.** New table through `schema.SCHEMA` and `schema.COLUMN_INDEXES`, new columns through `schema.EXTRA_COLUMNS` (a `{column: type}` dict); never rebuild, drop or rewrite user data.
- **No new network calls and no budget change.** `client.py`, `poller.py` and `budget.py` are untouched. Tests keep using `FakeApi`; zero calls.
- **No number changes on upgrade.** `pricing.ensure()` seeds a 1970 point from the current value. A migration test compares full statistics payloads.
- **`costs.trip_cost()` keeps its exact return shape.** Several tests compare the whole dict. Effective prices are passed in, never added to its result; the presenter attaches `electric_price`, `fuel_price` and `price_basis`.
- **Manual first, then specific, then the date, then unknown.** A price on the trip or charge wins; then the place or evcc; then the point in effect; then unknown. Unknown is never `0`.
- **No new page.** Never add a second route list; extend `prices`, `trip` and `charge` only.
- **No endpoint in `web.py`.** New endpoints live in `routers/prices.py` and take `ContextDep`.
- **Translations.** Every visible string is `t()`/`tn()` with entries in every catalog; backend user text is a `messages.Template` in `skoda_mate/messages.py`; variable text is `N_()`. Run all three i18n commands.
- **Tests first, one commit per task.** Write the failing test, run it red, implement the minimum, run it green, commit.
- **Run the gates.** `uv run --extra dev pytest -q`, `uv run --extra dev ruff check`, `uv run --extra dev mypy`; the frontend and i18n checks wherever strings or pages change.

## Review Focus

These are the five ways this change can look right and be wrong.

1. **A test that assumes retroactive repricing.** `tests/test_web.py::test_charges_costs_home_vs_public_and_manual_override` changes `home_kwh` and expects an existing charge to reprice from 0.30 to 0.20. That is exactly the behaviour the issue calls a bug. Rewrite it to the new rule (the old charge keeps 0.30, a new charge at the new price uses 0.20); never backdate a save to keep the old assertion green.
2. **One fuel price for a whole history.** `stats.monthly()` reads `recorder.fuel_price()` once and multiplies every trip by it. Resolve per trip, or the month totals keep lying while the trip page is correct.
3. **A raw-SQL writer with no history row.** Tests (`test_csv_roundtrip.py`, `test_ha_values.py`) and the demo write `vehicles.fuel_price` directly. With no fuel points, `Book.effective()` must fall back to the flat value (`source == "current"`), or those paths lose their price.
4. **The current value drifting from the timeline.** `sync_current()` must run after add, edit *and* delete of a point, and must ignore a future point when it computes the price now. Moving the newest point into the future must lower the current price.
5. **A timestamp that never matches.** Imported and demo trip times may be `...Z`, carry an offset, or have microseconds. `pricing.canonical()` normalises before storing and before comparing, or a `Z` trip sorts before the 1970 point and prices wrongly.

## File Structure

| File | Responsibility |
|---|---|
| `skoda_mate/pricing.py` (new) | Price points: canonical timestamps, seeding, writing, resolving (`Book`), syncing the flat current value. Imports only `store` and `datetime`. |
| `skoda_mate/schema.py` | `price_history` table and index; three `EXTRA_COLUMNS` entries. |
| `skoda_mate/costs.py` | `save_tariff()` records changes; `charge_cost()` gains the `manual-price` branch. The arithmetic itself is unchanged. |
| `skoda_mate/presenters.py` | `trip_out()`/`charge_out()` take an optional `Book` and expose the prices used and their basis. |
| `skoda_mate/routers/prices.py` (new) | `GET /api/prices`, history CRUD. |
| `skoda_mate/routers/trips.py` | `PUT /api/trips/{tid}/price`. |
| `skoda_mate/routers/charges.py` | `price_kwh` / `clear_price` in `ChargePatch`. |
| `skoda_mate/routers/vehicles.py`, `routers/settings.py` | Write fuel price through `pricing.set_fuel_price()`; pass a `Book` to the presenters. |
| `skoda_mate/stats.py`, `analytics.py`, `activity.py`, `places.py`, `exporter.py`, `ha_values.py`, `automation.py` | Resolve each event at its own timestamp. |
| `skoda_mate/static/pages/prices.js` | Price-history card, dialogs, new copy. |
| `skoda_mate/static/pages/trip.js` | "Price for this trip" card. |
| `skoda_mate/static/pages/charge.js` | Price per kWh field and the `manual-price` explanation. |
| `skoda_mate/messages.py` | Validation templates for the new endpoints. |
| `tests/test_pricing.py` (new), `tests/test_prices_api.py` (new) | Unit and API coverage. |
| `docs/FEATURE-PARITY.md`, `docs/DASHBOARD.md`, `README.md` | The promise changes from "recalculates everywhere" to "applies from its date". |

---

## Task 1: Price Points and Their Resolver

**Files:**
- Create: `skoda_mate/pricing.py`, `tests/test_pricing.py`
- Modify: `skoda_mate/schema.py`

**Interfaces:**
- Produces: `ELECTRIC_KINDS = ("home_kwh", "public_ac_kwh", "public_dc_kwh")`, `KINDS = (*ELECTRIC_KINDS, "fuel")`, `EPOCH = "1970-01-01T00:00:00+00:00"`.
- Produces: `canonical(value: str) -> str`; `effective(conn, kind, at=None, vehicle_id=None, current=None) -> tuple[float | None, str]`; `record(conn, kind, price, at=None, vehicle_id=None) -> int`; `history(conn, kind=None, vehicle_id=None) -> list[dict]` (ascending by `valid_from`); `ensure(conn, tariff: dict) -> None`.
- Produces table `price_history(id, vehicle_id, kind, price, valid_from, created_at)` and columns `trips.electric_price_manual`, `trips.fuel_price_manual`, `charges.price_kwh_manual`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from skoda_mate import costs, pricing, schema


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
    assert "electric_price_manual" in {r["name"] for r in conn.execute("PRAGMA table_info(trips)")}
    assert "price_kwh_manual" in {r["name"] for r in conn.execute("PRAGMA table_info(charges)")}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_pricing.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'skoda_mate.pricing'` (and, after that import exists, missing `price_history`).

- [ ] **Step 3: Implement the schema and the timeline**

Add to `schema.SCHEMA`:

```sql
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY,
    vehicle_id INTEGER,          -- NULL = the global electricity tariff; a vehicle = its fuel price
    kind TEXT NOT NULL,          -- home_kwh | public_ac_kwh | public_dc_kwh | fuel
    price REAL,                  -- NULL only for fuel: 'no price from here on'
    valid_from TEXT NOT NULL,    -- UTC ISO, seconds, +00:00
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+00:00','now'))
);
```

and to `EXTRA_COLUMNS`:

```python
"trips": {"electric_price_manual": "REAL", "fuel_price_manual": "REAL"},
"charges": {"price_kwh_manual": "REAL"},
```

Add `CREATE INDEX IF NOT EXISTS idx_price_history_kind ON price_history(kind, vehicle_id, valid_from);` to `schema.COLUMN_INDEXES`.

Implement `pricing.py` (docstring: `"""Which price applied when. Costs are still computed on read; this module only answers the price part."""`):

- `canonical(value)`: `datetime.fromisoformat(value.replace("Z", "+00:00"))`; a naive value means UTC; convert with `astimezone(timezone.utc)`, `replace(microsecond=0)`, return `isoformat()` (which ends in `+00:00`).
- `_now()`: `datetime.now(timezone.utc).replace(microsecond=0).isoformat()` (one helper, used wherever a write omits its instant).
- `record()`: `at = canonical(at or _now())`; `SELECT id FROM price_history WHERE kind=? AND vehicle_id IS ? AND valid_from=?` — update that row's `price`, else insert; `conn.commit()`; return the id.
- `effective()`: `rows = SELECT * ... WHERE kind=? AND vehicle_id IS ? ORDER BY valid_from`; no rows → `(current, "current")` when `current is not None`, else `(None, "none")`; `at` defaults to now; the answer is the last row with `valid_from <= at`, or the first row when `at` is before all of them; source `"history"`.
- `history()`: same select, optional filters, `ORDER BY valid_from` ascending, `[dict(r) for r in ...]`.
- `ensure(conn, tariff)`: for each electric kind with **no row** (`vehicle_id IS NULL`) and a non-`None` `tariff.get(kind)`, `record(..., at=EPOCH)`; for each vehicle with `fuel_price IS NOT NULL` and no fuel rows, the same.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_pricing.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/pricing.py skoda_mate/schema.py tests/test_pricing.py
git commit -m "feat(prices): a price timeline whose points are read at an event's time"
```

---

## Task 2: The Book — Prices for One Request

**Files:**
- Modify: `skoda_mate/pricing.py`
- Test: `tests/test_pricing.py`

**Interfaces:**
- Produces `class Book(conn, tariff: dict)` with `effective(kind, at=None, vehicle_id=None) -> tuple[float | None, str]`, `point(kind, at=None, vehicle_id=None) -> dict | None`, `tariff_at(at) -> dict`, `fuel_at(vid, at) -> float | None`, `trip(vid, trip) -> tuple[dict, float | None, dict]`.
- `trip()` returns `(tariff_at_the_start, fuel_price, basis)` where `basis` is `{"electric": "manual" | "history" | "current" | "none", "fuel": ...}` plus `"total": "manual"` when `trip["cost"]` is set.

- [ ] **Step 1: Write the failing tests**

```python
def test_book_prices_a_trip_at_its_start(conn):
    vid = _vehicle(conn, "VIN")
    pricing.record(conn, "home_kwh", 0.30, at="2026-01-01T00:00:00+00:00")
    pricing.record(conn, "home_kwh", 0.42, at="2026-06-01T00:00:00+00:00")
    pricing.record(conn, "fuel", 1.80, at="2026-01-01T00:00:00+00:00", vehicle_id=vid)
    book = pricing.Book(conn, {**costs.DEFAULT_TARIFF, "home_kwh": 0.42})
    t = {"vehicle_id": vid, "started_at": "2026-05-31T22:00:00Z", "energy_kwh": 10.0, "fuel_l": 2.0}
    tariff, fuel, basis = book.trip(vid, t)
    assert (tariff["home_kwh"], fuel) == (0.30, 1.80)
    assert basis == {"electric": "history", "fuel": "history"}
    assert costs.trip_cost(t, tariff, fuel) == {"electric_cost": 3.0, "fuel_cost": 3.6, "cost": 6.6, "cost_partial": False}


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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_pricing.py -k book`
Expected: FAIL with `AttributeError: module 'skoda_mate.pricing' has no attribute 'Book'`.

- [ ] **Step 3: Implement `Book`**

Cache rows per `(kind, vehicle_id)` on first use (`self._rows: dict[tuple[str, int | None], list[dict]]`), because a page may ask about 500 trips. Resolve in Python against the canonicalised `at`; the fallback for a kind with no rows is `self.tariff[kind]` for electricity and `SELECT fuel_price FROM vehicles WHERE id=?` for fuel (do not import `recorder`; it would close an import cycle). `tariff_at(at)` returns `{**self.tariff, **{k: value for k in ELECTRIC_KINDS if value is not None}}`. `trip()` starts from `at = trip.get("started_at") or trip.get("ended_at")`, applies `electric_price_manual` over the tariff's `home_kwh` and `fuel_price_manual` over `fuel_at()`, and sets `basis["total"] = "manual"` when `trip.get("cost") is not None`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_pricing.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/pricing.py tests/test_pricing.py
git commit -m "feat(prices): a request-scoped book that prices each event at its own time"
```

---

## Task 3: Recording a Change and Keeping "Now" in Step

**Files:**
- Modify: `skoda_mate/pricing.py`, `skoda_mate/costs.py`, `skoda_mate/routers/vehicles.py`, `skoda_mate/web.py`
- Test: `tests/test_pricing.py`

**Interfaces:**
- Produces: `record_tariff_changes(conn, old, new, at=None) -> list[str]`, `set_fuel_price(conn, vid, price, at=None) -> None`, `sync_current(conn, kind, vehicle_id=None) -> float | None`, `add_point(conn, kind, price, valid_from, vehicle_id=None) -> dict`, `edit_point(conn, point_id, price, valid_from) -> dict`, `delete_point(conn, point_id) -> None` (raises `ValueError` for the last point of a kind).
- Changes: `costs.save_tariff()` appends a point when a price actually changes; `update_vehicle()` writes fuel through `set_fuel_price()`; `create_app()` seeds the timeline.

- [ ] **Step 1: Write the failing tests**

```python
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


def test_sync_current_ignores_a_future_point(conn):
    pricing.record(conn, "home_kwh", 0.30, at="2026-01-01T00:00:00+00:00")
    future = pricing.add_point(conn, "home_kwh", 0.60, "2099-01-01T00:00:00+00:00")
    assert pricing.sync_current(conn, "home_kwh") == 0.30
    assert costs.load_tariff(conn)["home_kwh"] == 0.30
    pricing.delete_point(conn, future["id"])
    assert pricing.sync_current(conn, "home_kwh") == 0.30


def test_editing_the_newest_point_moves_the_current_price(conn):
    first = pricing.add_point(conn, "home_kwh", 0.30, "2026-01-01T00:00:00+00:00")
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
```

Use `from tests.helpers import make_app` at the top of the module for the last test.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_pricing.py -k "tariff or fuel or sync or last_point or start_up"`
Expected: FAIL with `AttributeError: module 'skoda_mate.pricing' has no attribute 'set_fuel_price'`.

- [ ] **Step 3: Implement the write path**

`sync_current()` — the flat value follows the newest point at or before now, never a future one:

```python
def sync_current(conn, kind: str, vehicle_id: int | None = None) -> float | None:
    """Write the flat current price from the newest point at or before now; returns it."""
    value, _ = effective(conn, kind, None, vehicle_id)
    if kind == "fuel":
        # no guard on None: a NULL point means "no fuel price from here on", and the column must say the same
        conn.execute("UPDATE vehicles SET fuel_price=? WHERE id=?", (value, vehicle_id))
    elif value is None:
        return None  # never write NULL into the tariff: load_tariff would fall back to a default and change figures
    else:
        raw = json.loads(get_setting(conn, "tariff", "{}") or "{}")
        raw[kind] = value
        set_setting(conn, "tariff", json.dumps(raw))
    conn.commit()
    return value
```

`add_point()` = validate nothing here, `record()` at `valid_from`, `sync_current()`, return the stored row. `edit_point()` = update `price` and canonical `valid_from`, `sync_current()` for its kind/vehicle, return the row. `delete_point()` = read the row, count the rows of its kind and vehicle, raise `ValueError("last point")` when the count is 1, delete, `sync_current()`. `record_tariff_changes(old, new, at=None)` = for each electric kind where `new.get(k) is not None` and `old.get(k) != new[k]`: seed `old[k]` at `EPOCH` when that kind has no rows, then `record(k, new[k], at)`. `set_fuel_price(vid, price, at=None)` = `record("fuel", price, at, vid)` then `sync_current("fuel", vid)`.

Then wire, in this order:

1. `costs.save_tariff()` — capture `old = load_tariff(conn)` before writing, and call `pricing.record_tariff_changes(conn, old, {**DEFAULT_TARIFF, **clean})` after `set_setting`. Import `pricing` at the top of `costs.py` (no cycle: `pricing` imports only `store`).
2. `routers/vehicles.py::update_vehicle` — replace the raw `UPDATE vehicles SET fuel_price=?` with `pricing.set_fuel_price(ctx.conn, vid, price)`. Leave the `fuel_unit` branch alone: a unit change does not reprice, as documented.
3. `web.create_app()` — just before building `ctx`, call `pricing.ensure(conn, costs.load_tariff(conn))`. Add `pricing` to the module imports. In `_start_demo`, call `pricing.ensure(conn, costs.load_tariff(conn))` after the demo cars exist, because the demo is seeded in the lifespan, after `create_app`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_pricing.py tests/test_web.py tests/test_multicar.py`
Expected: PASS for the new tests; `test_web.py` may still pass because nothing reads the history yet.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/pricing.py skoda_mate/costs.py skoda_mate/routers/vehicles.py skoda_mate/web.py tests/test_pricing.py
git commit -m "feat(prices): every price change appends a point and moves the current price"
```

---

## Task 4: Per-Trip and Per-Charge Prices in the Cost Engine

**Files:**
- Modify: `skoda_mate/costs.py`, `skoda_mate/presenters.py`
- Test: `tests/test_costs.py`, `tests/test_pricing.py`

**Interfaces:**
- Produces `charge_cost()` branch `basis == "manual-price"` from `charge["price_kwh_manual"]`.
- Produces `trip_out(t, tariff, fuel_price=None, detail=False, book=None)` and `charge_out(c, tariff, conn, book=None)`; both attach `electric_price`, `fuel_price` (trip) and `electric_price_from` (charge), plus `price_basis` on a trip.
- `costs.trip_cost()` is unchanged.

- [ ] **Step 1: Write the failing tests**

The first test belongs in `tests/test_costs.py` (it already owns `TARIFF`); the two presenter tests belong in `tests/test_pricing.py`, which then imports `from skoda_mate import costs, presenters, pricing`.

```python
def test_a_manual_charge_price_prices_the_energy_and_keeps_a_places_fee():
    place = {"free": 0, "session_fee": 1.0, "price_minute": 0.05, "price_kwh": 0.9}
    c = {"energy_kwh": 20.0, "duration_min": 30, "price_kwh_manual": 0.49, "charge_type": "DC"}
    cc = costs.charge_cost(c, TARIFF, place)
    assert (cc["basis"], cc["amount"]) == ("manual-price", round(0.49 * 20 + 1.0 + 30 * 0.05, 2))
    assert costs.charge_cost({**c, "energy_kwh": None}, TARIFF, place)["amount"] is None
    assert costs.charge_cost({**c, "cost_manual": 4.0}, TARIFF, place)["basis"] == "manual"


def test_trip_out_reports_the_price_it_used_and_its_basis(conn):
    vid = _vehicle(conn, "VIN")
    pricing.record(conn, "home_kwh", 0.30, at="2026-01-01T00:00:00+00:00")
    book = pricing.Book(conn, {**costs.DEFAULT_TARIFF, "home_kwh": 0.30})
    t = {"id": 1, "vehicle_id": vid, "started_at": "2026-02-01T10:00:00+00:00", "ended_at": "2026-02-01T11:00:00+00:00",
         "energy_kwh": 10.0, "cost": None, "route_json": None, "merged_json": None}
    out = presenters.trip_out(t, book.tariff, book=book)
    assert (out["electric_price"], out["cost"], out["price_basis"]) == (0.30, 3.0, {"electric": "history", "fuel": "none"})


def test_trip_out_still_works_without_a_book():
    t = {"id": 2, "energy_kwh": 10.0, "cost": None, "route_json": None, "merged_json": None, "ended_at": "2026-02-01T11:00:00Z"}
    out = presenters.trip_out(t, {**costs.DEFAULT_TARIFF, "home_kwh": 0.30}, 1.80)
    assert out["price_basis"] == {"electric": "current", "fuel": "current"}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_costs.py -k manual_charge_price`
Expected: FAIL; the basis is still `place`, because the manual price is not read yet.

- [ ] **Step 3: Implement the branch and the presenters**

In `costs.charge_cost()`, immediately after the `cost_manual` branch:

```python
if charge.get("price_kwh_manual") is not None:
    kwh = charge.get("energy_kwh")
    if not kwh:
        return {"amount": None, "kind": kind, "basis": "manual-price"}  # unknown, never zero
    fee = 0.0 if place is None or place.get("free") else (
        (charge.get("duration_min") or 0) * (place.get("price_minute") or 0) + (place.get("session_fee") or 0))
    return {"amount": round(kwh * charge["price_kwh_manual"] + fee, 2), "kind": kind, "basis": "manual-price"}
```

Update the docstring's basis list. In `presenters.trip_out()`, capture `explicit = t.get("cost") is not None` **before** assigning `cc`, resolve through `book.trip()` when a book is given, and always set `price_basis` (fallback `{"electric": "current" if tariff.get("home_kwh") is not None else "none", "fuel": "current" if fuel_price is not None else "none"}` plus `"total": "manual"` when explicit). Set `electric_price`/`fuel_price` to the prices actually used, `None` when that part is unknown.

In `charge_out()`, price with `book.tariff_at(c.get("started_at"))` when a book is given. Set `electric_price` to `cost_manual`-independent rate actually used (`price_kwh_manual`, the place's `price_kwh`, or the tariff's key) and `electric_price_from` to the applied point's `valid_from` when the basis is `tariff`/`tariff-guess` and the rate came from history, else `None`. Keep every existing basis value.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_costs.py tests/test_pricing.py`
Expected: PASS, including every pre-existing `trip_cost` dict assertion.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/costs.py skoda_mate/presenters.py tests/test_costs.py tests/test_pricing.py
git commit -m "feat(costs): price a trip and a charge with an optional manual price"
```

---

## Task 5: Every Read Path Resolves at the Event's Time

**Files:**
- Modify: `skoda_mate/routers/trips.py`, `routers/vehicles.py`, `routers/charges.py`,
  `skoda_mate/stats.py`, `analytics.py`, `activity.py`, `places.py`, `exporter.py`, `ha_values.py`, `automation.py`
- Test: `tests/test_stats.py`, `tests/test_web.py`, `tests/test_csv_roundtrip.py`, `tests/test_ha_values.py`

**Interfaces:**
- Consumes `pricing.Book`.
- Produces the resolved prices in every payload that already carried a cost: trip detail/list, charge detail/list, overview, monthly and annual statistics, analytical charts, place detail, activity days, exports, Home Assistant values and webhooks.

- [ ] **Step 1: Write the failing tests**

In `tests/test_web.py`, replace `test_charges_costs_home_vs_public_and_manual_override` with the new rule (old charge keeps its price, a new one uses the new price) and add:

```python
def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def add_trip(conn, vid, **cols):
    cols = {"vehicle_id": vid, "cost": None, **cols}
    names = ",".join(cols)
    return conn.execute(f"INSERT INTO trips({names}) VALUES({','.join('?' * len(cols))})", list(cols.values())).lastrowid


def add_charge(conn, vid, **cols):
    cols = {"vehicle_id": vid, **cols}
    names = ",".join(cols)
    return conn.execute(f"INSERT INTO charges({names}) VALUES({','.join('?' * len(cols))})", list(cols.values())).lastrowid


def test_a_price_change_leaves_an_old_trip_alone():
    c, conn, api, vid = connected()
    tid = add_trip(conn, vid, started_at="2026-01-10T08:00:00+00:00", energy_kwh=10.0)
    c.put("/api/settings", json={"tariff": {"home_kwh": 0.60}})
    t = c.get(f"/api/vehicles/{vid}/trips/{tid}").json()
    assert (t["cost"], t["electric_price"]) == (3.0, 0.30)


def test_a_price_change_leaves_an_old_charge_alone_and_prices_a_new_one():
    c, conn, api, vid = connected()
    old = add_charge(conn, vid, started_at="2026-01-10T08:00:00+00:00", energy_kwh=20.0, charge_type="DC")
    c.put("/api/settings", json={"tariff": {"public_dc_kwh": 0.99}})
    assert c.get(f"/api/vehicles/{vid}/charges/{old}").json()["cost"] == round(20 * 0.79, 2)
    new = add_charge(conn, vid, started_at=now_iso(), energy_kwh=20.0, charge_type="DC")
    assert c.get(f"/api/vehicles/{vid}/charges/{new}").json()["cost"] == round(20 * 0.99, 2)


def test_monthly_fuel_cost_uses_each_trips_price():
    c, conn, api, vid = connected()
    pricing.set_fuel_price(conn, vid, 1.80, at="2026-01-01T00:00:00+00:00")
    pricing.set_fuel_price(conn, vid, 2.20, at="2026-02-01T00:00:00+00:00")
    add_trip(conn, vid, started_at="2026-01-05T08:00:00+00:00", ended_at="2026-01-05T09:00:00+00:00", distance_km=100.0, fuel_l=10.0)
    add_trip(conn, vid, started_at="2026-02-05T08:00:00+00:00", ended_at="2026-02-05T09:00:00+00:00", distance_km=100.0, fuel_l=10.0)
    months = {m["month"]: m for m in stats.monthly(conn, vid, costs.load_tariff(conn))}
    assert months["2026-01"]["fuel_cost"] == 18.0 and months["2026-02"]["fuel_cost"] == 22.0
```

All three tests use `connected()` from the top of `tests/test_web.py`; the two insert helpers return the new row id and take any column by keyword. Add `from datetime import datetime, timezone` and `from skoda_mate import costs, pricing, stats` to that module.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_web.py tests/test_stats.py -k "price_change or fuel_price"`
Expected: FAIL — the old trip shows 6.0 at the new price, and January's fuel cost uses 2.20.

- [ ] **Step 3: Pass a book at every read site**

One `book = pricing.Book(ctx.conn, ctx.tariff())` (or `Book(conn, tariff)` in a pure module) per request/function, then:

- `routers/trips.py`: every `trip_out(...)` gets `book=book`.
- `routers/vehicles.py::overview`: `book=book` for the last and open trip; `charge_out(..., book=book)` for the last charge.
- `routers/charges.py`: one book; `charge_out(c, tariff, conn, book=book)`.
- `stats.monthly()`: resolve fuel per trip — `book.fuel_at(vid, t["started_at"] or t["ended_at"])`, overridden by `t["fuel_price_manual"]` when set. Keep the `None` → `fuel_unpriced` rule and the docstring note that a trip's electric price is not part of monthly electricity (charges are).
- `analytics.py`, `places.py`, `activity.py`, `automation.py`: `charge_cost(c, book.tariff_at(c.get("started_at")), place)`; `activity.days()` prices parked loss at the start of the stand.
- `exporter.py`: `book.trip(vid, t)` per row so the CSV's `electric_price`/`fuel_price` columns carry the effective values.
- `ha_values.py`: one book per publish; last trip and last charge resolved through it.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q`
Expected: PASS. Expect to update assertions in `test_csv_roundtrip.py`/`test_ha_values.py` only where they hard-coded the flat price for an old date.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/routers/trips.py skoda_mate/routers/vehicles.py skoda_mate/routers/charges.py skoda_mate/stats.py skoda_mate/analytics.py skoda_mate/activity.py skoda_mate/places.py skoda_mate/exporter.py skoda_mate/ha_values.py skoda_mate/automation.py tests/
git commit -m "feat(prices): resolve every cost at the timestamp of its event"
```

---

## Task 6: The Prices API

**Files:**
- Create: `skoda_mate/routers/prices.py`, `tests/test_prices_api.py`
- Modify: `skoda_mate/web.py`, `skoda_mate/messages.py`

**Interfaces:**
- Consumes `pricing.add_point`, `edit_point`, `delete_point`, `history`, `ensure`, `canonical`; `recorder.fuel_price`.
- Produces `GET /api/prices?vid=`, `POST /api/prices/history`, `PUT /api/prices/history/{id}`, `DELETE /api/prices/history/{id}`.
- Produces messages `PRICE_KIND`, `PRICE_FUEL_VEHICLE`, `PRICE_ELECTRIC_NO_VEHICLE`, `PRICE_RANGE`, `PRICE_DATE`, `PRICE_LAST_POINT`.

- [ ] **Step 1: Write the failing tests**

```python
from .helpers import client_for, make_app, sign_up


def _app(db_path=":memory:"):
    app, conn = make_app(db_path=db_path)
    c = client_for(app)
    c.__enter__()
    sign_up(c)
    return c, conn


def test_history_round_trip():
    c, conn = _app()
    r = c.post("/api/prices/history", json={"kind": "home_kwh", "price": 0.41, "valid_from": "2026-06-01"})
    assert r.status_code == 200 and r.json()["price"] == 0.41
    pid = r.json()["id"]
    assert c.put(f"/api/prices/history/{pid}", json={"price": 0.45, "valid_from": "2026-06-02"}).status_code == 200
    assert c.get("/api/prices").json()["current"]["home_kwh"] == 0.45
    assert c.delete(f"/api/prices/history/{pid}").status_code == 200
    assert c.get("/api/prices").json()["current"]["home_kwh"] == 0.30  # back to the seeded point
    base = c.get("/api/prices").json()["history"][0]["id"]
    assert c.delete(f"/api/prices/history/{base}").status_code == 400  # the last point of a kind


def test_fuel_needs_a_vehicle_and_electricity_rejects_one():
    c, conn = _app()
    vid = conn.execute("INSERT INTO vehicles(vin,name) VALUES('VIN','Car')").lastrowid
    assert c.post("/api/prices/history", json={"kind": "fuel", "price": 1.8}).status_code == 400
    assert c.post("/api/prices/history", json={"kind": "home_kwh", "price": 0.4, "vehicle_id": vid}).status_code == 400
    assert c.post("/api/prices/history", json={"kind": "fuel", "price": 1.8, "vehicle_id": vid}).status_code == 200
    assert c.get(f"/api/prices?vid={vid}").json()["current"]["fuel"] == 1.8


def test_invalid_price_and_date_are_refused():
    c, _ = _app()
    assert c.post("/api/prices/history", json={"kind": "home_kwh", "price": -1}).status_code == 400
    assert c.post("/api/prices/history", json={"kind": "home_kwh", "price": 2000}).status_code == 400
    assert c.post("/api/prices/history", json={"kind": "home_kwh", "price": 0.4, "valid_from": "not-a-date"}).status_code == 400
    assert c.post("/api/prices/history", json={"kind": "nope", "price": 0.4}).status_code == 400
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --extra dev pytest -q tests/test_prices_api.py`
Expected: FAIL with `404` for every new path.

- [ ] **Step 3: Implement the router and messages**

`routers/prices.py` follows `routers/places.py`: `router = APIRouter()`, every endpoint `ctx: ContextDep`, pydantic bodies. `GET /api/prices` first calls `pricing.ensure(ctx.conn, ctx.tariff())`, then returns:

```python
{
  "currency": tariff["currency"],
  "current": {**{k: tariff[k] for k in pricing.ELECTRIC_KINDS},
              "fuel": recorder.fuel_price(ctx.conn, vid) if vid is not None else None},
  "history": list(reversed(pricing.history(ctx.conn))),  # newest first for the table
}
```

Validation order for a write: `kind in pricing.KINDS` → `PRICE_KIND`; `kind == "fuel"` requires `vehicle_id`, the others refuse it (`PRICE_FUEL_VEHICLE` / `PRICE_ELECTRIC_NO_VEHICLE`); price range (`0..1000` for a kWh kind, `0..100` for fuel, `None` allowed only for fuel) → `PRICE_RANGE(lo=..., hi=...)`; `valid_from` in `2000-01-01` … now + 2 years → `PRICE_DATE` (a bare date `YYYY-MM-DD` becomes midnight UTC; everything goes through `pricing.canonical`). `DELETE` catches `ValueError` from `pricing.delete_point` and raises `UserError(400, messages.PRICE_LAST_POINT)`. `PUT` updates `price` and `valid_from`.

Add the templates to `messages.py` and import the router in `web.py`'s `from .routers import ...` line and its include loop. Add `prices` to the module docstring's route list.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --extra dev pytest -q tests/test_prices_api.py tests/test_auth.py`
Expected: PASS; the auth test confirms the new paths are guarded like every other `/api` path.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/routers/prices.py skoda_mate/web.py skoda_mate/messages.py tests/test_prices_api.py
git commit -m "feat(prices): expose and edit the price timeline"
```

---

## Task 7: A Trip's Own Price

**Files:**
- Modify: `skoda_mate/routers/trips.py`, `skoda_mate/static/pages/trip.js`, `skoda_mate/static/i18n/*.json`
- Test: `tests/test_web.py`

**Interfaces:**
- Produces `PUT /api/trips/{tid}/price` with `{electric_price?, fuel_price?, clear?}` → `{"ok": True}`.
- The trip payload from Task 4 already carries `electric_price`, `fuel_price` and `price_basis`.

- [ ] **Step 1: Write the failing test**

In `tests/test_web.py`:

```python
def test_a_trip_prices_one_drive_without_touching_others():
    c, conn, api, vid = connected()
    seed_trip(conn, vid)
    tid = conn.execute("SELECT id FROM trips WHERE vehicle_id=? ORDER BY id DESC LIMIT 1", (vid,)).fetchone()[0]
    before = c.get(f"/api/vehicles/{vid}/trips/{tid}").json()
    assert c.put(f"/api/trips/{tid}/price", json={"electric_price": 0.20}).json() == {"ok": True}
    after = c.get(f"/api/vehicles/{vid}/trips/{tid}").json()
    assert (after["electric_price"], after["price_basis"]["electric"]) == (0.20, "manual")
    assert after["cost"] == round(before["energy_kwh"] * 0.20, 2)
    assert c.put(f"/api/trips/{tid}/price", json={"clear": True}).json() == {"ok": True}
    assert c.get(f"/api/vehicles/{vid}/trips/{tid}").json()["price_basis"]["electric"] == "history"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run --extra dev pytest -q tests/test_web.py -k trip_prices`
Expected: FAIL with `405 Method Not Allowed` for `PUT /api/trips/{tid}/price`.

- [ ] **Step 3: Implement the endpoint and the card**

Endpoint, next to `trip_note`, with `TripPriceBody(electric_price: float | None = None, fuel_price: float | None = None, clear: bool = False)`: 404 when the trip does not exist; ranges `0..1000` (electric) and `0..100` (fuel); on `clear` set both columns to `NULL`; otherwise update only the fields present in the body (use `body.model_fields_set` so an omitted field keeps its value). Return `{"ok": True}`.

`trip.js`: after the cost stat, a card titled `t('Price for this trip')`, rendered only when `t.energy_kwh` or `t.fuel_l` is set. One field per present kind, value `t.electric_price` / `t.fuel_price`, and a hint:

- `price_basis.electric == "history"`: `t('Using the home price that applied from {date}.', { date: f.date(iso) })` — the date must come from the API; add `electric_price_from` / `fuel_price_from` to `trip_out` for this (the point's `valid_from`, `null` when the current value was used).
- `"manual"`: `t('Using the price you entered.')`.

Save calls `PUT`, shows `toast(t('Price saved'), 'good')`, reloads; `t('Use the price of the date')` sends `{clear: true}`. Use `field()`, `asyncButton()` and `toast()` from `lib/ui.js` as the neighbouring cards do.

- [ ] **Step 4: Run the test, extract and translate**

Run: `uv run --extra dev pytest -q tests/test_web.py`, then
`node scripts/dom-smoke/i18n_extract.mjs`, translate the new keys in every `skoda_mate/static/i18n/*.json`, `.venv/bin/python scripts/i18n_backend.py`, `node scripts/dom-smoke/i18n_coverage.mjs`.
Expected: PASS and full coverage.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/routers/trips.py skoda_mate/presenters.py skoda_mate/static/pages/trip.js skoda_mate/static/i18n tests/test_web.py
git commit -m "feat(trips): a trip can carry the price it was driven at"
```

---

## Task 8: A Charge's Own Price per kWh

**Files:**
- Modify: `skoda_mate/routers/charges.py`, `skoda_mate/static/pages/charge.js`, i18n
- Test: `tests/test_web.py`

**Interfaces:**
- `ChargePatch` gains `price_kwh: float | None` and `clear_price: bool`; the response carries `cost_basis == "manual-price"` and `electric_price`.

- [ ] **Step 1: Write the failing test**

```python
def test_patch_sets_and_clears_a_manual_kwh_price():
    c, conn, api, vid = connected()
    seed_charge(conn, vid)
    cid = conn.execute("SELECT id FROM charges WHERE vehicle_id=? ORDER BY id DESC LIMIT 1", (vid,)).fetchone()[0]
    p = c.patch(f"/api/vehicles/{vid}/charges/{cid}", json={"price_kwh": 0.49}).json()
    assert p["cost_basis"] == "manual-price"
    assert p["cost"] == round(p["energy_kwh"] * 0.49, 2)
    p = c.patch(f"/api/vehicles/{vid}/charges/{cid}", json={"clear_price": True}).json()
    assert p["cost_basis"] in ("tariff", "place", "evcc")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run --extra dev pytest -q tests/test_web.py -k manual_kwh_price`
Expected: FAIL — the basis stays `tariff`.

- [ ] **Step 3: Implement the patch field and the charge card**

`ChargePatch`: `price_kwh: float | None = None`, `clear_price: bool = False`. In `patch_charge`, before the note branch: `clear_price` → `price_kwh_manual=NULL`; else `price_kwh is not None` → range `0..1000` (`messages.PRICE_RANGE(lo=0, hi=1000)`), set the column. Keep `cost_manual` and `price_kwh_manual` independent: the total still wins in `charge_cost`.

`charge.js`: in the manual-cost block, a second input `t('Price per kWh')`, saved with the same patch call. The explain function gains the `manual-price` case (`t('Energy at the price you entered; a linked place\'s fee and minute price still apply.')`). When `c.electric_price_from` is set, add a line `t('Using the price that applied from {date}.', ...)`. Clearing the total (`clear_cost`) must not clear this price, and vice versa; label the clear buttons distinctly.

- [ ] **Step 4: Run the test and the i18n checks**

Run: `uv run --extra dev pytest -q tests/test_web.py`, then the three i18n commands as in Task 7.
Expected: PASS and full coverage.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/routers/charges.py skoda_mate/static/pages/charge.js skoda_mate/static/i18n tests/test_web.py
git commit -m "feat(charges): a charge can carry its own price per kWh"
```

---

## Task 9: The Price History Card on the Prices Page

**Files:**
- Modify: `skoda_mate/static/pages/prices.js`, `skoda_mate/static/i18n/*.json`
- Test: the DOM smoke run and the browser pass (no unit test for markup)

**Interfaces:**
- Consumes `GET /api/prices`, its CRUD endpoints and `charge_out`/`trip_out` provenance.

- [ ] **Step 1: Load the timeline and render the table**

Add `ctx.api.get('/api/prices?vid=' + ctx.vid)` to the existing `Promise.all`, and below the current-price form `card(t('Price history'), table(...))` with columns `Date | What | Price | ''`. Newest first (the API already reverses). `What` maps `home_kwh` → `t('Home')`, `public_ac_kwh` → `t('Public AC')`, `public_dc_kwh` → `t('Public DC')`, `fuel` → `t('Fuel')`. Price uses the existing money/price formatters and `t('per kWh')` / `t('per {unit}', { unit: ... })`. Row actions: an edit `button('', { ic: 'edit', title: t('Edit'), onClick })` and a delete `button('', { ic: 'trash', title: t('Delete'), onClick })`, disabled with a title when it is the only point of its kind.

- [ ] **Step 2: Add and edit a point**

`modal(t('Add a price change'), body, [cancel, save])` (the edit dialog uses `t('Edit a price change')`) with a `seg()` for the kind (electricity kinds for the global list; `fuel` only when the current car has one), `<input type="date">` (today by default, bounded to 2000 … now + 2 years) and a number input. `POST /api/prices/history` or `PUT /api/prices/history/{id}`, then re-render. Convert a local date without letting a DST change shift the day:

```js
const utcOfLocalDate = (iso) => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d).toISOString(); };
const localDateOf = (iso) => { const d = new Date(iso); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
```

Deleting asks `confirmDialog()` first; a `400` is shown as `toast(e.message, 'bad')`: the API client already turns `detail_i18n` into that message.

- [ ] **Step 3: Rewrite the copy**

Replace the banner and the save-bar sentence: saving here sets the price **from now on**; past trips keep the price of their date. Link `#/prices` history from the trip page's price card and from the banner. Keep the evcc feed-in note and the home position fields untouched.

- [ ] **Step 4: Extract, translate, check**

Run: `node scripts/dom-smoke/i18n_extract.mjs`, translate every new key in all catalogs, `.venv/bin/python scripts/i18n_backend.py`, `node scripts/dom-smoke/i18n_coverage.mjs`.
Then a demo server plus `BASE=http://localhost:8766 E2E_PART=click node scripts/dom-smoke/browser_e2e.mjs` and the 360 px layout pass (`E2E_PART=layout`).
Expected: no overflow at 360 px, the dialog opens, saves and the table reloads.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/static/pages/prices.js skoda_mate/static/i18n
git commit -m "feat(prices): a price history card and copy that says when a price applies"
```

---

## Task 10: Demo Data and Documentation

**Files:**
- Modify: `skoda_mate/demo.py`, `README.md`, `docs/DASHBOARD.md`, `docs/FEATURE-PARITY.md`, `docs/PLACES.md`
- Test: `tests/test_demo.py`

**Interfaces:**
- The demo gains a visible timeline; no endpoint changes.

- [ ] **Step 1: Write the failing demo test**

```python
def test_the_demo_shows_a_price_history():
    with demo_client() as c:
        vid = c.get("/api/vehicles").json()[0]["id"]
        history = c.get(f"/api/prices?vid={vid}").json()["history"]
        assert len([p for p in history if p["kind"] == "home_kwh"]) >= 2
        trip = c.get(f"/api/vehicles/{vid}/trips?limit=1").json()["items"][0]
        assert trip["price_basis"]["electric"] == "history"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run --extra dev pytest -q tests/test_demo.py -k price_history`
Expected: FAIL — only the single seeded 1970 point exists.

- [ ] **Step 3: Seed the demo history and update the docs**

In `demo.seed()` replace the raw settings `INSERT` with `costs.save_tariff(conn, {...same values...})`, and the raw `UPDATE vehicles SET ... fuel_price=...` in `seed_phev`/`seed_diesel` with `pricing.set_fuel_price(conn, vid, 1.80)` (diesel: `1.75`, its current value). After `start` is computed, add the older points that make the history visible:

```python
pricing.record(conn, "home_kwh", 0.32, at=start.isoformat())
pricing.record(conn, "public_ac_kwh", 0.58, at=start.isoformat())
pricing.record(conn, "public_dc_kwh", 0.82, at=start.isoformat())
pricing.record(conn, "fuel", 1.95, at=start.isoformat(), vehicle_id=vid)  # only for a car with fuel
```

Order matters: `save_tariff`/`set_fuel_price` record "now", the older points go in afterwards, so no demo figure changes except the older trips now honestly using the older price. Update `tests/test_demo.py` assertions only where a month's cost legitimately changes.

Documentation:

- `README.md` Prices row: "Your kWh prices and a fuel price, with a price history so a past trip keeps the price of its date; a trip or a charge can carry its own price."
- `docs/DASHBOARD.md` data facts: replace "costs come from the user's tariff" with the precedence (manual trip/charge price → place/evcc → the point in effect at the event → unknown) and name the new columns and the `price_history` table.
- `docs/FEATURE-PARITY.md` **Prices** row: home/AC/DC and fuel prices are effective-dated; a trip and a charge can override; evcc unchanged. Leave time-of-use and dynamic tariffs under "Deliberately not built".
- `docs/PLACES.md` cost precedence: a place rate still beats the tariff; a charge's own price wins over both.

- [ ] **Step 4: Run the demo and doc checks**

Run: `uv run --extra dev pytest -q tests/test_demo.py tests/test_web.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skoda_mate/demo.py tests/test_demo.py README.md docs/DASHBOARD.md docs/FEATURE-PARITY.md docs/PLACES.md
git commit -m "docs(prices): document the price timeline and show it in the demo"
```

---

## Task 11: Verification

**Files:** none (a failing gate sends you back to the task that owns it).

- [ ] **Step 1: Full backend suite**

Run: `uv run --extra dev pytest -q`
Expected: PASS. If `tests/test_web.py` still asserts retroactive repricing anywhere, fix the assertion to the new rule, not the code.

- [ ] **Step 2: Quality gates**

Run: `uv run --extra dev ruff check` and `uv run --extra dev mypy`
Expected: both clean.

- [ ] **Step 3: Frontend and i18n**

Run: `cd scripts/dom-smoke && node unit.mjs && node i18n_extract.mjs --check && node i18n_coverage.mjs`
Expected: PASS; no missing key in any catalog.

- [ ] **Step 4: Browser pass against the demo**

Run: `DEMO=1 DEMO_CARS=3 DB_PATH=<scratch>/demo73.db uv run uvicorn --factory skoda_mate.web:app --port 8766`, then from `scripts/dom-smoke`:
`BASE=http://localhost:8766 node browser_e2e.mjs`, `BASE=http://localhost:8766 E2E_PART=layout node browser_e2e.mjs`, and `BASE=http://localhost:8766 node longrun.mjs`.
Expected: the Price history card and dialog work at 360 px in every language, and the tick loop is unaffected.

- [ ] **Step 5: Upgrade and budget check**

Build a pre-change database without touching yours: `git worktree add /tmp/skoda-main main`, start that worktree with `DEMO=1 DEMO_CARS=3 DB_PATH=/tmp/before73.db uv run uvicorn --factory skoda_mate.web:app --port 8767`, save `curl -s localhost:8767/api/vehicles/1/stats`, stop it, then start this branch against the same file on 8766 and diff the two payloads. Every month's `cost`, `electric_cost` and `fuel_cost` must be identical. Then `git diff --stat main...HEAD -- skoda_mate/client.py skoda_mate/poller.py skoda_mate/budget.py` must be empty.
Expected: identical numbers, empty diff on the network modules.

---

## Done Means

- A past trip's and charge's cost does not change when today's price changes; a new one uses the new price.
- A trip and a charge can carry their own price, and clearing returns to the date's price.
- The timeline is visible and editable on the Prices page, survives a restart and a backup/restore, and every existing figure is unchanged on upgrade.
- No new Škoda request, no new dependency, no new page, all tests and gates green.