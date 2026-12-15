"""Issue #73 acceptance: an upgrade changes no figure, and the price history survives a restore and a car's removal."""
from skoda_mate import pricing, schema
from skoda_mate.store import set_setting

from .helpers import client_for, make_app, sign_up
from .test_multicar import KEY, VIN1, VIN2, PerVinApi


def _seed_events(conn) -> int:
    """A PHEV with one old trip and one old charge, priced the pre-#73 way: a flat tariff and a flat fuel price."""
    vid = conn.execute("INSERT INTO vehicles(vin,name,fuel_price) VALUES('TMBVIN00000000073','Car',1.70)").lastrowid
    conn.execute("INSERT INTO trips(vehicle_id,cloud_id,started_at,ended_at,distance_km,energy_kwh,fuel_l) "
                 "VALUES(?,'t1','2025-03-01T08:00:00+00:00','2025-03-01T09:00:00+00:00',80,10,3)", (vid,))
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,charge_type) "
                 "VALUES(?,'2025-03-02T20:00:00+00:00','2025-03-02T23:00:00+00:00',20,'AC')", (vid,))
    set_setting(conn, "tariff", '{"currency": "EUR", "home_kwh": 0.27, "public_ac_kwh": 0.49, "public_dc_kwh": 0.69}')
    conn.commit()
    return vid


def _figures(c, vid) -> tuple:
    trip = c.get(f"/api/vehicles/{vid}/trips").json()["items"][0]
    charge = c.get(f"/api/vehicles/{vid}/charges").json()["items"][0]
    return trip["cost"], trip["electric_cost"], trip["fuel_cost"], charge["cost"]


def test_upgrading_and_then_changing_prices_leaves_every_existing_figure_as_it_was(tmp_path):
    db = str(tmp_path / "old.db")
    conn = schema.connect(db)
    vid = _seed_events(conn)
    # Before the upgrade: no timeline, so every figure comes from the flat current prices, as the old code did.
    assert pricing.Book(conn, {"home_kwh": 0.27}).effective("home_kwh")[1] == "current"
    # #100: the trip's electricity is the home price plus charging losses (no priced charge before it, default 0.90).
    trip_cost = round(10 * 0.27 / 0.9, 2) + round(3 * 1.70, 2)
    before = (trip_cost, 3.0, 5.1, 5.4)  # charge: 20 kWh at the home price (no home set: priced as a guess at home)
    conn.close()

    app, conn = make_app(db_path=db)  # the upgrade: start-up seeds the timeline at 1970
    with client_for(app) as c:
        sign_up(c)
        assert [p["valid_from"] for p in pricing.history(conn, "home_kwh")] == [pricing.EPOCH]
        assert _figures(c, vid) == before
        # Now new prices from today: nothing that happened before changes.
        assert c.put("/api/settings", json={"tariff": {"home_kwh": 0.45, "public_ac_kwh": 0.59}}).status_code == 200
        assert c.put(f"/api/vehicles/{vid}", json={"fuel_price": 1.99}).status_code == 200
        assert c.get("/api/prices").json()["current"]["home_kwh"] == 0.45  # the new price did land
        assert _figures(c, vid) == before


def test_the_price_history_survives_a_backup_and_restore(tmp_path):
    app, conn = make_app(db_path=str(tmp_path / "live.db"))
    with client_for(app) as c:
        sign_up(c)
        vid = _seed_events(conn)
        assert c.post("/api/prices/history", json={"kind": "home_kwh", "price": 0.41, "valid_from": "2025-03-01"}).status_code == 200
        assert c.post("/api/prices/history", json={"kind": "fuel", "price": 1.85, "valid_from": "2025-02-01",
                                                   "vehicle_id": vid}).status_code == 200
        history, figures = c.get(f"/api/prices?vid={vid}").json()["history"], _figures(c, vid)
        restored = tmp_path / "restored.db"
        restored.write_bytes(c.get("/api/backup").content)
    app2, _ = make_app(db_path=str(restored))  # restore = start Mate on the downloaded file
    with client_for(app2) as c2:
        assert c2.post("/api/login", json={"email": "me@example.com", "password": "pw-12345"}).status_code == 200
        assert c2.get(f"/api/prices?vid={vid}").json()["history"] == history
        assert _figures(c2, vid) == figures


def test_a_cars_fuel_history_survives_removing_and_re_adding_it():
    app, conn = make_app(api_factory=lambda key: PerVinApi())
    with client_for(app) as c:
        sign_up(c)
        assert c.post("/api/setup/skoda", json={"api_key": KEY, "vins": f"{VIN1}, {VIN2}"}).status_code == 200
        vid = {x["vin"]: x["id"] for x in c.get("/api/vehicles").json()}[VIN2]
        assert c.post("/api/prices/history", json={"kind": "fuel", "price": 1.70, "valid_from": "2025-01-01",
                                                   "vehicle_id": vid}).status_code == 200
        assert c.post("/api/prices/history", json={"kind": "fuel", "price": 1.90, "valid_from": "2025-06-01",
                                                   "vehicle_id": vid}).status_code == 200
        before = [p for p in c.get(f"/api/prices?vid={vid}").json()["history"] if p["kind"] == "fuel"]
        assert c.delete(f"/api/setup/vehicles/{VIN2}").status_code == 200
        assert c.post("/api/setup/vehicles", json={"vin": VIN2}).status_code == 200
        again = {x["vin"]: x["id"] for x in c.get("/api/vehicles").json()}[VIN2]
        assert again == vid
        assert [p for p in c.get(f"/api/prices?vid={again}").json()["history"] if p["kind"] == "fuel"] == before
