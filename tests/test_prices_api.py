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


def test_the_seeded_1970_point_can_be_edited_while_it_keeps_its_date():
    c, _ = _app()
    seed = next(p for p in c.get("/api/prices").json()["history"] if p["kind"] == "public_dc_kwh")
    assert seed["valid_from"] == "1970-01-01T00:00:00+00:00"
    r = c.put(f"/api/prices/history/{seed['id']}", json={"price": 0.69})  # what the dialog sends for an untouched date
    assert r.status_code == 200 and r.json()["valid_from"] == seed["valid_from"]
    assert c.get("/api/prices").json()["current"]["public_dc_kwh"] == 0.69
    # Moving it to a new date is still range-checked.
    assert c.put(f"/api/prices/history/{seed['id']}", json={"price": 0.69, "valid_from": "1990-01-01"}).status_code == 400
