"""Issue #77: a place's own rate has a dated history, like the tariff and fuel prices (#73).

A change applies from its date; charges before it keep the rate they had, wherever a figure is shown."""
from skoda_mate import cloud, pricing, schema
from skoda_mate.config import Config
from skoda_mate.secrets_store import SecretBox

from .helpers import client_for, make_app, sign_up

OFFICE = (52.5, 13.4)
OLD, NEW = "2026-03-02T08:00:00+00:00", "2026-11-16T08:00:00+00:00"


def _seed(conn) -> tuple[int, int]:
    """A pre-#77 database: one office at 0.40 €/kWh plus a 1 € fee, and a 10 kWh charge there in 2026."""
    vid = conn.execute("INSERT INTO vehicles(vin,name) VALUES('TMBVIN00000000077','Car')").lastrowid
    pid = conn.execute("INSERT INTO geofences(name,kind,lat,lon,radius_m,price_kwh,session_fee) "
                       "VALUES('Office','work',?,?,150,0.40,1.0)", OFFICE).lastrowid
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,duration_min,charge_type,lat,lon,"
                 "geofence_id) VALUES(?,?,?,10,60,'AC',?,?,?)", (vid, OLD, "2026-03-02T09:00:00+00:00", *OFFICE, pid))
    conn.commit()
    return vid, pid


def _add_charge(conn, vid: int, pid: int, at: str) -> None:
    conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,duration_min,charge_type,lat,lon,"
                 "geofence_id) VALUES(?,?,?,10,60,'AC',?,?,?)", (vid, at, at.replace("08:", "09:"), *OFFICE, pid))
    conn.commit()


def _place_body(**rate) -> dict:
    return {"name": "Office", "kind": "work", "lat": OFFICE[0], "lon": OFFICE[1], "radius_m": 150, **rate}


def _figures(c, conn, vid: int, pid: int) -> dict:
    """The 2026 charge's cost wherever the dashboard, Home Assistant and webhooks show it."""
    charges = {x["started_at"]: x["cost"] for x in c.get(f"/api/vehicles/{vid}/charges").json()["items"]}
    detail = {x["started_at"]: x["cost"] for x in c.get(f"/api/places/{pid}").json()["charges"]}
    months = {m["month"]: m["electric_cost"] for m in c.get(f"/api/vehicles/{vid}/stats").json()["monthly"]}
    insight = c.get(f"/api/vehicles/{vid}/insights/charging?to=2026-06-30").json()["totals"]
    return {"list": charges[OLD], "detail": detail[OLD], "stats": months["2026-03"], "insight": insight["cost"],
            "fees": insight["session_fees"]}


def test_upgrading_keeps_the_place_rate_and_a_change_leaves_older_charges_alone(tmp_path):
    db = str(tmp_path / "old.db")
    conn = schema.connect(db)
    vid, pid = _seed(conn)
    conn.close()

    app, conn = make_app(db_path=db)  # the upgrade: start-up seeds the place's rate at 1970
    with client_for(app) as c:
        sign_up(c)
        assert [p["valid_from"] for p in pricing.place_history(conn, pid)] == [pricing.EPOCH]
        before = _figures(c, conn, vid, pid)
        assert before == {"list": 5.0, "detail": 5.0, "stats": 5.0, "insight": 5.0, "fees": 1.0}

        r = c.put(f"/api/places/{pid}", json=_place_body(price_kwh=0.50, session_fee=2.0, price_from="2026-11-01"))
        assert r.status_code == 200, r.text
        assert (r.json()["price_kwh"], r.json()["session_fee"]) == (0.50, 2.0)  # the new rate is the current one
        _add_charge(conn, vid, pid, NEW)

        assert _figures(c, conn, vid, pid) == before
        assert {x["started_at"]: x["cost"] for x in c.get(f"/api/vehicles/{vid}/charges").json()["items"]}[NEW] == 7.0
        # Home Assistant publishes the last charge (November): the new rate.
        assert cloud.Cloud(conn, SecretBox(None), Config()).values.for_vin("TMBVIN00000000077")["last_charge_cost"] == 7.0


def test_a_save_that_keeps_the_rate_adds_no_point_and_a_new_place_starts_at_epoch():
    app, conn = make_app()
    with client_for(app) as c:
        sign_up(c)
        pid = c.post("/api/places", json=_place_body(price_kwh=0.40)).json()["id"]
        assert [(p["valid_from"], p["price_kwh"]) for p in pricing.place_history(conn, pid)] == [(pricing.EPOCH, 0.40)]
        assert c.put(f"/api/places/{pid}", json=_place_body(price_kwh=0.40, radius_m=200)).status_code == 200
        assert len(pricing.place_history(conn, pid)) == 1


def test_a_future_rate_waits_for_its_day_and_points_can_be_edited_and_deleted():
    app, conn = make_app()
    with client_for(app) as c:
        sign_up(c)
        pid = c.post("/api/places", json=_place_body(price_kwh=0.40)).json()["id"]
        r = c.post(f"/api/places/{pid}/prices", json={"free": True, "valid_from": "2099-01-01"})
        assert r.status_code == 400  # more than two years ahead
        future = c.post(f"/api/places/{pid}/prices", json={"price_kwh": 0.30, "valid_from": "2027-12-31"})
        assert future.status_code == 200, future.text
        place = c.get(f"/api/places/{pid}").json()
        assert place["price_kwh"] == 0.40  # not yet: the current rate stays until that day
        assert [p["price_kwh"] for p in place["price_history"]] == [0.30, 0.40]  # newest first

        point = future.json()["id"]
        edited = c.put(f"/api/places/{pid}/prices/{point}", json={"free": True, "valid_from": "2026-01-01"})
        assert edited.status_code == 200, edited.text
        assert c.get(f"/api/places/{pid}").json()["free"] == 1  # its day has come: it is the current rate now
        bad = c.put(f"/api/places/{pid}/prices/{point}", json={"free": True, "price_kwh": 0.2})
        assert bad.status_code == 400 and "free place" in bad.json()["detail"]

        assert c.delete(f"/api/places/{pid}/prices/{point}").json() == {"ok": True}
        assert c.get(f"/api/places/{pid}").json()["price_kwh"] == 0.40  # back to the point before
        seed = pricing.place_history(conn, pid)[0]["id"]
        assert c.delete(f"/api/places/{pid}/prices/{seed}").status_code == 400  # the last point stays
        other = c.post("/api/places", json={**_place_body(), "name": "Gym", "lat": 48.1}).json()["id"]
        assert c.delete(f"/api/places/{other}/prices/{seed}").status_code == 404  # another place's point


def test_catch_up_moves_the_stored_rate_and_deleting_a_place_drops_its_history():
    conn = schema.connect(":memory:")
    pid = conn.execute("INSERT INTO geofences(name,kind,lat,lon,price_kwh) VALUES('P','place',1,1,0.4)").lastrowid
    pricing.ensure_places(conn)
    pricing.record_place(conn, pid, {"price_kwh": 0.6, "price_minute": None, "session_fee": None, "free": 0},
                         at="2020-01-01")  # written behind the columns' back, as if its day came while Mate was off
    pricing.catch_up_places(conn)
    assert conn.execute("SELECT price_kwh FROM geofences WHERE id=?", (pid,)).fetchone()[0] == 0.6

    book = pricing.Book(conn, {})
    place = dict(conn.execute("SELECT * FROM geofences WHERE id=?", (pid,)).fetchone())
    assert book.place_at(place, "2019-06-01T00:00:00+00:00")["price_kwh"] == 0.4
    assert book.place_at(place, "2021-06-01T00:00:00+00:00")["price_kwh"] == 0.6
    assert book.place_at(None, None) is None

    from skoda_mate import places
    places.delete(conn, pid)
    assert pricing.place_history(conn, pid) == []


def test_a_place_without_points_keeps_its_stored_rate_and_gets_a_seed_before_a_change():
    conn = schema.connect(":memory:")
    pid = conn.execute("INSERT INTO geofences(name,kind,lat,lon,price_kwh) VALUES('P','place',1,1,0.4)").lastrowid
    place = dict(conn.execute("SELECT * FROM geofences WHERE id=?", (pid,)).fetchone())
    assert pricing.Book(conn, {}).place_at(place, None) is place
    pricing.set_place_rate(conn, pid, {**place, "price_kwh": 0.5}, at="2026-06-01")
    assert [(p["valid_from"], p["price_kwh"]) for p in pricing.place_history(conn, pid)] == [
        (pricing.EPOCH, 0.4), ("2026-06-01T00:00:00+00:00", 0.5)]
