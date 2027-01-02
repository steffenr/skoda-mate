"""The setup guide (issue #126): which steps a car gets, when each counts as done, and what the owner can mark."""
import pytest

from skoda_mate import costs, guide, places, pricing, recorder, store

from .test_demo import demo_client
from .test_web import connected


def steps(c, vid):
    return {s["key"]: s["status"] for s in c.get(f"/api/vehicles/{vid}/overview").json()["guide"]["steps"]}


def as_diesel(conn, vid):
    conn.execute("UPDATE vehicles SET drivetrain='ice', fuel_type='diesel' WHERE id=?", (vid,))
    conn.commit()


def test_a_fresh_install_has_every_step_open_in_order():
    c, conn, _, vid = connected()
    g = c.get(f"/api/vehicles/{vid}/overview").json()["guide"]
    assert g["hidden"] is False
    assert [s["key"] for s in g["steps"]] == ["capacity", "prices", "home", "import", "backup", "mqtt", "evcc", "webhooks"]
    assert {s["status"] for s in g["steps"]} == {"open"}


def test_the_steps_follow_the_drivetrain():
    c, conn, _, vid = connected()
    as_diesel(conn, vid)
    assert list(steps(c, vid)) == ["fuel", "import", "backup", "mqtt", "webhooks"]
    conn.execute("UPDATE vehicles SET drivetrain='phev', fuel_type='petrol' WHERE id=?", (vid,))
    conn.commit()
    assert list(steps(c, vid))[:4] == ["capacity", "fuel", "prices", "home"]


def test_values_entered_anywhere_tick_their_step():
    c, conn, _, vid = connected()
    c.put(f"/api/vehicles/{vid}", json={"battery_kwh": 77})
    places.upsert_home(conn, 50.0, 8.0)
    assert steps(c, vid)["capacity"] == "done" and steps(c, vid)["home"] == "done"
    assert steps(c, vid)["prices"] == "open"  # the home place is mirrored into the tariff: that sets no price
    c.put("/api/settings", json={"tariff": {"home_kwh": 0.30, "public_ac_kwh": 0.55, "public_dc_kwh": 0.79}})
    assert steps(c, vid)["prices"] == "done"  # saved on the Prices page, even though these are the example prices


def test_fuel_needs_both_the_tank_and_the_price():
    c, conn, _, vid = connected()
    as_diesel(conn, vid)
    c.put(f"/api/vehicles/{vid}", json={"tank_capacity": 50})
    assert steps(c, vid)["fuel"] == "open"
    c.put(f"/api/vehicles/{vid}", json={"fuel_price": 1.69})
    assert steps(c, vid)["fuel"] == "done"


def test_integrations_and_import_count_once_they_are_in_use():
    c, conn, _, vid = connected()
    c.post("/api/webhooks", json={"name": "x", "url": "http://192.168.1.2/x", "events": ["trip.ended"], "enabled": False})
    store.set_setting(conn, "evcc", '{"enabled": false, "url": "http://192.168.1.2:7070"}')
    store.set_setting(conn, "mqtt", '{"enabled": false, "host": "192.168.1.2"}')
    assert {steps(c, vid)[k] for k in ("webhooks", "evcc", "mqtt", "import")} == {"open"}
    conn.execute("UPDATE webhooks SET enabled=1")
    conn.execute("INSERT INTO trips(vehicle_id, cloud_id, started_at, ended_at, source) VALUES(?,'x1',?,?,'import')",
                 (vid, "2026-10-01T08:00:00+00:00", "2026-10-01T09:00:00+00:00"))
    store.set_setting(conn, "evcc", '{"enabled": true, "url": "http://192.168.1.2:7070"}')
    store.set_setting(conn, "mqtt", '{"enabled": true, "host": "192.168.1.2"}')
    assert {steps(c, vid)[k] for k in ("webhooks", "evcc", "mqtt", "import")} == {"done"}


@pytest.mark.parametrize("change", [
    lambda conn: costs.save_tariff(conn, {"home_kwh": 0.27}),
    lambda conn: pricing.add_point(conn, "home_kwh", 0.30, "2026-01-01"),
    lambda conn: pricing.set_offpeak(conn, {"tz": "UTC", "windows": [{"days": [0], "from": "23:00", "to": "06:00", "price": 0.2}]}),
])
def test_an_older_install_with_its_own_prices_is_not_asked_again(change):
    c, conn, _, vid = connected()
    change(conn)
    assert steps(c, vid)["prices"] == "done"


def test_the_first_prices_replace_the_examples_for_the_past_too():
    """On a new install: saved "from now on", a trip imported later would get the example price of 0.30."""
    c, conn, _, vid = connected()
    r = c.put("/api/guide/prices", json={"currency": "chf", "home_kwh": 0.20, "public_ac_kwh": 0.50, "public_dc_kwh": 0.79})
    assert r.status_code == 200 and r.json()["home_kwh"] == 0.20 and r.json()["currency"] == "CHF"
    electric = [(p["kind"], p["price"], p["valid_from"]) for p in pricing.history(conn)]
    assert sorted(electric) == [("home_kwh", 0.20, pricing.EPOCH), ("public_ac_kwh", 0.50, pricing.EPOCH), ("public_dc_kwh", 0.79, pricing.EPOCH)]
    assert steps(c, vid)["prices"] == "done"
    c.put("/api/guide/prices", json={"home_kwh": 0.25})  # a second save is a price change: the past keeps its price
    assert [p["price"] for p in pricing.history(conn, "home_kwh")] == [0.20, 0.25]


def charge_costs(c, vid):
    return [x["cost"] for x in c.get(f"/api/vehicles/{vid}/charges").json()["items"]]


def existing_install():
    """An install from before the guide: a charge is recorded and was shown with the prices of that time."""
    c, conn, _, vid = connected()
    conn.execute("INSERT INTO charges(vehicle_id, started_at, ended_at, start_soc, end_soc, energy_kwh) VALUES(?,?,?,20,80,50)",
                 (vid, "2026-10-05T20:00:00+00:00", "2026-10-06T02:00:00+00:00"))
    conn.commit()
    return c, conn, vid


def test_prices_saved_in_the_guide_leave_the_costs_of_an_existing_install_alone():
    """Regression: a price that really was 0.30 cannot be told from the example, and the past was rewritten."""
    c, conn, vid = existing_install()
    assert c.get(f"/api/vehicles/{vid}/overview").json()["guide"]["has_past"] is True
    before = charge_costs(c, vid)
    assert before == [15.0]
    c.put("/api/guide/prices", json={"home_kwh": 0.40})
    assert charge_costs(c, vid) == before
    assert [p["price"] for p in pricing.history(conn, "home_kwh")] == [0.30, 0.40]
    assert steps(c, vid)["prices"] == "done"


def test_the_past_is_repriced_only_when_asked_for_and_never_over_own_prices():
    c, conn, vid = existing_install()
    c.put("/api/guide/prices", json={"home_kwh": 0.40, "past": True})
    assert charge_costs(c, vid) == [20.0]
    c.put("/api/guide/prices", json={"home_kwh": 0.10, "past": True})  # by now they are the owner's own prices
    assert charge_costs(c, vid) == [20.0]


def test_prices_are_checked():
    c, conn, _, vid = connected()
    assert c.put("/api/guide/prices", json={"home_kwh": -1}).status_code == 400
    assert c.put("/api/guide/prices", json={"home_kwh": "abc"}).status_code == 400
    assert steps(c, vid)["prices"] == "open"


def test_a_step_can_be_skipped_and_taken_back_but_not_the_needed_ones():
    c, conn, _, vid = connected()
    url = f"/api/vehicles/{vid}/guide"
    assert c.put(url, json={"step": "evcc", "mark": "skipped"}).status_code == 200
    assert steps(c, vid)["evcc"] == "skipped"
    c.put(url, json={"step": "evcc", "mark": None})
    assert steps(c, vid)["evcc"] == "open"
    c.put(url, json={"step": "backup", "mark": "done"})
    assert steps(c, vid)["backup"] == "done"
    for body in ({"step": "capacity", "mark": "skipped"}, {"step": "fuel", "mark": "skipped"}, {"step": "mqtt", "mark": "done"},
                 {"step": "nope", "mark": "skipped"}, {"step": "evcc", "mark": "nope"}):
        assert c.put(url, json=body).status_code == 400, body
    assert c.put("/api/vehicles/999/guide", json={"hidden": True}).status_code == 404


def test_a_skipped_step_that_is_done_after_all_counts_as_done():
    c, conn, _, vid = connected()
    c.put(f"/api/vehicles/{vid}/guide", json={"step": "home", "mark": "skipped"})
    places.upsert_home(conn, 50.0, 8.0)
    assert steps(c, vid)["home"] == "done"


def test_the_import_is_skipped_for_one_car_only():
    c, conn, _, vid = connected()
    other = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999998")
    guide.set_mark(conn, vid, "import", "skipped")
    guide.set_mark(conn, vid, "mqtt", "skipped")
    second = {s["key"]: s["status"] for s in guide.view(conn, other, False)["steps"]}
    assert second["import"] == "open" and second["mqtt"] == "skipped"


def test_hiding_keeps_the_marks_and_a_broken_setting_starts_over():
    c, conn, _, vid = connected()
    url = f"/api/vehicles/{vid}/guide"
    c.put(url, json={"step": "evcc", "mark": "skipped"})
    assert c.put(url, json={"hidden": True}).json()["hidden"] is True
    assert steps(c, vid)["evcc"] == "skipped"
    for broken in ("[]", "nonsense", '{"marks": 3, "hidden": "x"}'):
        store.set_setting(conn, "guide", broken)
        assert guide.view(conn, vid, False)["hidden"] is False and steps(c, vid)["evcc"] == "open"


def test_the_demo_does_not_push_its_guide():
    with demo_client() as c:
        vid = c.get("/api/vehicles").json()[0]["id"]
        g = c.get(f"/api/vehicles/{vid}/overview").json()["guide"]
    assert g["hidden"] is True and {s["key"]: s["status"] for s in g["steps"]}["capacity"] == "done"
