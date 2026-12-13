"""A cheaper home price at set times (issue #94): validation, the split of a charge, its place in the price order, and
that nothing changes for anyone who has not set cheaper times up."""
from datetime import UTC, datetime

import pytest

from skoda_mate import costs, offpeak, pricing, schema

from .helpers import client_for, make_app, sign_up

UK = {"tz": "Europe/London", "windows": [{"days": [0, 1, 2, 3, 4, 5, 6], "from": "23:00", "to": "06:00", "price": 0.0618}]}
HOME = {**costs.DEFAULT_TARIFF, "home_kwh": 0.32, "evcc": None}


def _utc(s: str) -> datetime:
    return datetime.fromisoformat(s).astimezone(UTC)


def _charge(start, end, kwh=10.0, **kw):
    return {"started_at": start, "ended_at": end, "energy_kwh": kwh, "charge_type": "AC", "place_kind": "home", **kw}


@pytest.fixture
def conn():
    c = schema.connect(":memory:")
    yield c
    c.close()


# ---- validation ------------------------------------------------------------------------------------------------------

def test_clean_keeps_a_valid_configuration_and_writes_times_alike():
    conf = offpeak.clean({"tz": "Europe/London", "windows": [{"days": [6, 0], "from": "23:00", "to": "06:00", "price": "0.0618"}]})
    assert conf == {"tz": "Europe/London", "windows": [{"days": [0, 6], "from": "23:00", "to": "06:00", "price": 0.0618}]}


def test_no_windows_means_no_cheaper_times():
    assert offpeak.clean(None) is None
    assert offpeak.clean({"tz": "Europe/Berlin", "windows": []}) is None


@pytest.mark.parametrize("window", [
    {"days": [], "from": "23:00", "to": "06:00", "price": 0.1},           # no day
    {"days": [7], "from": "23:00", "to": "06:00", "price": 0.1},          # no such day
    {"days": [True], "from": "23:00", "to": "06:00", "price": 0.1},       # a bool is no day
    {"days": [1, 1], "from": "23:00", "to": "06:00", "price": 0.1},       # a day twice
    {"days": [1], "from": "24:00", "to": "06:00", "price": 0.1},          # no such time
    {"days": [1], "from": "7:00", "to": "06:00", "price": 0.1},           # HH:MM only
    {"days": [1], "from": "23:00", "to": "06:00", "price": -0.1},         # below 0
    {"days": [1], "from": "23:00", "to": "06:00", "price": 1001},         # above 1000
    {"days": [1], "from": "23:00", "to": "06:00", "price": "nan"},
    {"days": [1], "from": "23:00", "to": "06:00", "price": True},
    {"days": [1], "from": "23:00", "to": "06:00"},                        # no price
])
def test_an_incomplete_window_is_refused(window):
    with pytest.raises(ValueError):
        offpeak.clean({"tz": "Europe/Berlin", "windows": [window]})


def test_an_unknown_time_zone_and_too_many_windows_are_refused():
    with pytest.raises(ValueError):
        offpeak.clean({**UK, "tz": "Mars/Olympus"})
    with pytest.raises(ValueError):
        offpeak.clean({"tz": "Europe/Berlin", "windows": [{"days": [0], "from": "01:00", "to": "02:00", "price": 0.1}] * 8})


@pytest.mark.parametrize("windows", [
    [{"days": [0], "from": "22:00", "to": "06:00", "price": 0.1}, {"days": [1], "from": "05:00", "to": "07:00", "price": 0.2}],
    [{"days": [6], "from": "22:00", "to": "06:00", "price": 0.1}, {"days": [0], "from": "00:00", "to": "01:00", "price": 0.2}],
    [{"days": [2], "from": "10:00", "to": "10:00", "price": 0.1}, {"days": [2], "from": "12:00", "to": "13:00", "price": 0.2}],
])
def test_overlapping_windows_are_refused(windows):
    """Monday night into Tuesday morning, Sunday night into Monday (the week wraps), and a whole day with a window."""
    with pytest.raises(ValueError):
        offpeak.clean({"tz": "Europe/Berlin", "windows": windows})


def test_windows_that_only_touch_are_fine():
    conf = offpeak.clean({"tz": "Europe/Berlin", "windows": [
        {"days": [0], "from": "22:00", "to": "06:00", "price": 0.1}, {"days": [1], "from": "06:00", "to": "07:00", "price": 0.2}]})
    assert conf is not None and len(conf["windows"]) == 2


# ---- the split --------------------------------------------------------------------------------------------------------

def test_a_charge_inside_the_window_is_all_cheap():
    assert offpeak.shares(_utc("2026-12-01T23:30:00+00:00"), _utc("2026-12-02T04:30:00+00:00"), UK) == [(1.0, 0.0618)]


def test_a_charge_across_the_edge_is_split_by_its_time():
    # 21:00-01:00 London (winter, UTC): two of four hours in the window
    assert offpeak.shares(_utc("2026-12-01T21:00:00+00:00"), _utc("2026-12-02T01:00:00+00:00"), UK) == [(0.5, 0.0618)]


def test_a_daytime_boost_touches_no_window():
    assert offpeak.shares(_utc("2026-12-01T12:00:00+00:00"), _utc("2026-12-01T14:00:00+00:00"), UK) == []


def test_the_window_follows_local_time_in_summer():
    # 22:00-23:00 UTC is 23:00-00:00 in London in July (BST): inside
    assert offpeak.shares(_utc("2026-07-01T22:00:00+00:00"), _utc("2026-07-01T23:00:00+00:00"), UK) == [(1.0, 0.0618)]


def test_the_night_the_clocks_go_back_is_an_hour_longer():
    # 2026-10-25: 23:00 BST (22:00 UTC) to 06:00 GMT (06:00 UTC) is eight real hours, all in the window
    start, end = _utc("2026-10-24T22:00:00+00:00"), _utc("2026-10-25T06:00:00+00:00")
    assert offpeak.shares(start, end, UK) == [(1.0, 0.0618)]


def test_an_open_charge_counts_at_its_start():
    assert offpeak.shares(_utc("2026-12-01T23:30:00+00:00"), None, UK) == [(1.0, 0.0618)]
    assert offpeak.shares(_utc("2026-12-01T12:00:00+00:00"), None, UK) == []


def test_a_weekday_window_applies_on_its_day_only():
    weekend = {"tz": "Europe/Berlin", "windows": [{"days": [5], "from": "10:00", "to": "10:00", "price": 0.1}]}  # Sat, all day
    sat, fri = "2026-12-05", "2026-12-04"
    assert offpeak.shares(_utc(f"{sat}T12:00:00+01:00"), _utc(f"{sat}T13:00:00+01:00"), weekend) == [(1.0, 0.1)]
    assert offpeak.shares(_utc(f"{fri}T12:00:00+01:00"), _utc(f"{fri}T13:00:00+01:00"), weekend) == []
    # the whole-day window runs from Saturday 10:00 to Sunday 10:00
    assert offpeak.shares(_utc("2026-12-06T09:00:00+01:00"), _utc("2026-12-06T11:00:00+01:00"), weekend) == [(0.5, 0.1)]


# ---- in the price order -----------------------------------------------------------------------------------------------

def test_without_cheaper_times_a_charge_costs_what_it_always_did(conn):
    pricing.record(conn, "home_kwh", 0.32, at=pricing.EPOCH)
    tariff = pricing.Book(conn, HOME).tariff_at("2026-12-01T23:30:00+00:00")
    assert "home_offpeak" not in tariff
    c = _charge("2026-12-01T23:30:00+00:00", "2026-12-02T04:30:00+00:00")
    assert costs.charge_cost(c, tariff) == {"amount": 3.2, "kind": "home", "basis": "tariff"}


def test_cheaper_times_apply_from_their_date_only(conn):
    pricing.record(conn, "home_kwh", 0.32, at=pricing.EPOCH)
    pricing.set_offpeak(conn, UK, at="2026-12-01T00:00:00+00:00")
    book = pricing.Book(conn, HOME)
    before = _charge("2026-11-30T23:30:00+00:00", "2026-12-01T04:30:00+00:00")
    after = _charge("2026-12-01T23:30:00+00:00", "2026-12-02T04:30:00+00:00")
    assert costs.charge_cost(before, book.tariff_at(before["started_at"]))["amount"] == 3.2
    cc = costs.charge_cost(after, book.tariff_at(after["started_at"]))
    assert cc["amount"] == 0.62 and cc["basis"] == "tariff"
    assert cc["parts"] == [{"kwh": 10.0, "price": 0.0618, "offpeak": True}]


def test_a_split_charge_pays_both_prices(conn):
    pricing.set_offpeak(conn, UK, at=pricing.EPOCH)
    c = _charge("2026-12-01T21:00:00+00:00", "2026-12-02T01:00:00+00:00", kwh=8.0)
    cc = costs.charge_cost(c, pricing.Book(conn, HOME).tariff_at(c["started_at"]))
    assert cc["parts"] == [{"kwh": 4.0, "price": 0.0618, "offpeak": True}, {"kwh": 4.0, "price": 0.32, "offpeak": False}]
    assert cc["amount"] == round(4 * 0.0618 + 4 * 0.32, 2)


def test_switching_cheaper_times_off_ends_them(conn):
    pricing.set_offpeak(conn, UK, at="2026-12-01T00:00:00+00:00")
    pricing.set_offpeak(conn, None, at="2026-12-10T00:00:00+00:00")
    book = pricing.Book(conn, HOME)
    assert book.tariff_at("2026-12-05T23:30:00+00:00")["home_offpeak"] == UK
    assert "home_offpeak" not in book.tariff_at("2026-12-10T23:30:00+00:00")


def test_manual_prices_evcc_places_and_public_charges_keep_their_price(conn):
    pricing.set_offpeak(conn, UK, at=pricing.EPOCH)
    night = ("2026-12-01T23:30:00+00:00", "2026-12-02T04:30:00+00:00")
    tariff = pricing.Book(conn, HOME).tariff_at(night[0])
    assert costs.charge_cost(_charge(*night, cost_manual=9.0), tariff)["amount"] == 9.0
    assert costs.charge_cost(_charge(*night, price_kwh_manual=0.5), tariff)["amount"] == 5.0
    place = {"id": 1, "kind": "home", "price_kwh": 0.2, "price_minute": None, "session_fee": None, "free": 0}
    assert costs.charge_cost(_charge(*night), tariff, place)["amount"] == 2.0
    public = _charge(*night, place_kind="public")
    assert costs.charge_cost(public, tariff) == {"amount": 5.5, "kind": "public", "basis": "tariff"}
    evcc_tariff = {**tariff, "evcc": {"feedin_kwh": None, "evcc_feedin_kwh": None}}
    metered = _charge(*night, evcc_cost=1.11, evcc_kwh=10.0, evcc_solar_pct=0, evcc_sessions="[1]")
    assert costs.charge_cost(metered, evcc_tariff) == {"amount": 1.11, "kind": "home", "basis": "evcc"}


def test_with_evcc_a_charge_it_priced_keeps_evccs_price_and_one_it_did_not_gets_the_cheaper_times(conn):
    """evcc wins only where it delivered a price: a session without one (no tariff in evcc) or a charge evcc never saw
    (a granny charger) is priced from Mate's home price, cheaper times included."""
    pricing.set_offpeak(conn, UK, at=pricing.EPOCH)
    night = ("2026-12-01T23:30:00+00:00", "2026-12-02T04:30:00+00:00")
    tariff = {**pricing.Book(conn, HOME).tariff_at(night[0]), "evcc": {"feedin_kwh": None, "evcc_feedin_kwh": None}}
    unpriced = _charge(*night, evcc_cost=None, evcc_kwh=10.0, evcc_solar_pct=0, evcc_sessions="[1]")
    assert costs.charge_cost(unpriced, tariff)["amount"] == 0.62
    assert costs.charge_cost(_charge(*night), tariff)["amount"] == 0.62


def test_a_charge_mate_did_not_watch_keeps_the_home_price(conn):
    """An inferred or imported charge knows only the span between two readings (days, sometimes), not when it charged."""
    pricing.set_offpeak(conn, UK, at=pricing.EPOCH)
    night = ("2026-12-01T23:30:00+00:00", "2026-12-02T04:30:00+00:00")
    tariff = pricing.Book(conn, HOME).tariff_at(night[0])
    for source in costs.INFERRED_SOURCES:
        assert costs.charge_cost(_charge(*night, source=source), tariff) == {"amount": 3.2, "kind": "home", "basis": "tariff"}
    assert costs.charge_cost(_charge(*night, source="detected"), tariff)["amount"] == 0.62


def test_a_charge_with_a_guessed_end_keeps_the_home_price(conn):
    """An estimated end (e.g. the first reading after a quiet night) can lie hours after charging stopped: spreading
    the energy up to it would move it towards the peak price, so the charge is not split."""
    pricing.set_offpeak(conn, UK, at=pricing.EPOCH)
    night = ("2026-12-01T23:30:00+00:00", "2026-12-02T08:30:00+00:00")
    tariff = pricing.Book(conn, HOME).tariff_at(night[0])
    assert costs.charge_cost(_charge(*night, end_estimated=1), tariff) == {"amount": 3.2, "kind": "home", "basis": "tariff"}
    assert "parts" in costs.charge_cost(_charge(*night, end_estimated=0), tariff)


def test_a_guessed_place_is_split_like_home_and_says_so(conn):
    """An unknown place is priced at the home price as a guess; its amount is split, so it carries the parts."""
    pricing.set_offpeak(conn, UK, at=pricing.EPOCH)
    night = ("2026-12-01T23:00:00+00:00", "2026-12-02T03:00:00+00:00")
    cc = costs.charge_cost(_charge(*night, place_kind=None), pricing.Book(conn, HOME).tariff_at(night[0]))
    assert cc["basis"] == "tariff-guess" and cc["amount"] == 0.62 and [p["offpeak"] for p in cc["parts"]] == [True]


def test_parked_loss_and_trips_keep_the_plain_home_price(conn):
    pricing.set_offpeak(conn, UK, at=pricing.EPOCH)
    tariff = pricing.Book(conn, HOME).tariff_at("2026-12-01T23:30:00+00:00")
    assert costs.energy_cost({"energy_kwh": 1.0, "place_kind": "home"}, tariff)["amount"] == 0.32
    assert costs.trip_cost({"energy_kwh": 10.0}, tariff)["electric_cost"] == 3.2


# ---- the API ----------------------------------------------------------------------------------------------------------

def _app():
    app, conn = make_app(db_path=":memory:")
    c = client_for(app)
    c.__enter__()
    sign_up(c)
    return c, conn


def test_offpeak_round_trip_through_the_api():
    c, conn = _app()
    assert c.get("/api/prices").json()["offpeak"] == {"current": None, "history": []}
    r = c.put("/api/prices/offpeak", json={"config": UK, "valid_from": "2026-01-01"})
    assert r.status_code == 200 and r.json()["current"] == UK
    pid = r.json()["history"][0]["id"]
    off = c.put("/api/prices/offpeak", json={"config": None})
    assert off.status_code == 200 and off.json()["current"] is None and len(off.json()["history"]) == 2
    assert c.delete(f"/api/prices/offpeak/{pid}").status_code == 200
    assert c.delete(f"/api/prices/offpeak/{pid}").status_code == 404


def test_a_day_starts_at_midnight_in_the_windows_zone():
    """`valid_from` as a plain day is that day's midnight where the windows are, not in the browser's or UTC's zone;
    switching off uses the zone of the times in effect."""
    c, _ = _app()
    berlin = {**UK, "tz": "Europe/Berlin"}
    r = c.put("/api/prices/offpeak", json={"config": berlin, "valid_from": "2026-07-01"})
    assert r.json()["history"][0]["valid_from"] == "2026-06-30T22:00:00+00:00"
    off = c.put("/api/prices/offpeak", json={"config": None, "valid_from": "2026-12-01"})
    assert off.json()["history"][0]["valid_from"] == "2026-11-30T23:00:00+00:00"
    assert c.put("/api/prices/offpeak", json={"config": UK, "valid_from": "2026-13-01"}).status_code == 400


def test_a_date_before_the_newest_change_is_refused():
    """The form sets the times from its date on: a point before a newer one would be hidden by it at once and the save
    would look as if it did nothing. The newest change's own date updates it; deleting it frees earlier dates."""
    c, _ = _app()
    newer = c.put("/api/prices/offpeak", json={"config": UK, "valid_from": "2026-12-01"}).json()["history"][0]["id"]
    cheaper = {**UK, "windows": [{**UK["windows"][0], "price": 0.05}]}
    r = c.put("/api/prices/offpeak", json={"config": cheaper, "valid_from": "2026-11-01"})
    assert r.status_code == 400 and r.json()["detail_i18n"]["message"].startswith("A newer change of the cheaper times")
    same = c.put("/api/prices/offpeak", json={"config": cheaper, "valid_from": "2026-12-01"}).json()
    assert len(same["history"]) == 1 and same["current"] == cheaper
    assert c.delete(f"/api/prices/offpeak/{newer}").status_code == 200
    assert c.put("/api/prices/offpeak", json={"config": cheaper, "valid_from": "2026-11-01"}).status_code == 200


@pytest.mark.parametrize(("tz", "midnight"), [("Europe/Berlin", "2026-11-30T23:00:00+00:00"),
                                              ("America/New_York", "2026-12-01T05:00:00+00:00")])
def test_correcting_the_zone_on_the_same_day_edits_that_change(tz, midnight):
    """The first setup took the browser's zone (UTC); fixing it on the same day moves the point to that day's midnight
    in the new zone. East of UTC that instant lies before the point (it used to be refused), west after it (it used to
    leave a second point, with the old zone in effect for hours)."""
    c, _ = _app()
    utc = {**UK, "tz": "UTC"}
    pid = c.put("/api/prices/offpeak", json={"config": utc, "valid_from": "2026-12-01"}).json()["history"][0]["id"]
    r = c.put("/api/prices/offpeak", json={"config": {**UK, "tz": tz}, "valid_from": "2026-12-01"})
    assert r.status_code == 200
    assert [(p["id"], p["valid_from"], p["config"]["tz"]) for p in r.json()["history"]] == [(pid, midnight, tz)]
    # the day after is a new change as before, and the day before it is still refused
    assert len(c.put("/api/prices/offpeak", json={"config": utc, "valid_from": "2026-12-02"}).json()["history"]) == 2
    assert c.put("/api/prices/offpeak", json={"config": utc, "valid_from": "2026-12-01"}).status_code == 400


def test_the_api_refuses_overlaps_with_a_translatable_message():
    c, _ = _app()
    bad = {"tz": "Europe/Berlin", "windows": [{"days": [0], "from": "22:00", "to": "06:00", "price": 0.1},
                                              {"days": [1], "from": "05:00", "to": "07:00", "price": 0.2}]}
    r = c.put("/api/prices/offpeak", json={"config": bad})
    assert r.status_code == 400
    assert r.json()["detail_i18n"]["message"].startswith("Two time windows overlap")
    assert c.put("/api/prices/offpeak", json={"config": UK, "valid_from": "1990-01-01"}).status_code == 400


def test_a_charge_shows_how_its_cost_was_split():
    c, conn = _app()
    vid = conn.execute("INSERT INTO vehicles(vin,name) VALUES('VIN','Car')").lastrowid
    cid = conn.execute("INSERT INTO charges(vehicle_id,started_at,ended_at,energy_kwh,charge_type,place_kind) "
                       "VALUES(?,?,?,?,?,?)", (vid, "2026-12-01T21:00:00+00:00", "2026-12-02T01:00:00+00:00", 8.0, "AC", "home")).lastrowid
    conn.commit()
    plain = c.get(f"/api/vehicles/{vid}/charges/{cid}").json()
    assert plain["cost_parts"] is None
    c.put("/api/prices/offpeak", json={"config": UK, "valid_from": "2026-01-01"})
    split = c.get(f"/api/vehicles/{vid}/charges/{cid}").json()
    assert [p["offpeak"] for p in split["cost_parts"]] == [True, False]
    assert split["cost"] < plain["cost"]
