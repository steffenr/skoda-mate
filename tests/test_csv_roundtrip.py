"""The trip CSV export and import are one format: the MyŠkoda app's layout. These tests keep them that way."""
import csv
import io

from skoda_mate import exporter, importer, profile

from .fixtures import VIN
from .test_importer import HEADER, WORK, f, run, setup, trips
from .test_importer import PHEV_HEADER as APP_PHEV_HEADER
from .test_importer import csv as app_csv


def add_trip(conn, vid, **cols):
    cols = {"vehicle_id": vid, "cloud_id": "t-" + str(cols["started_at"]), **cols}
    names = ", ".join(cols)
    marks = ", ".join("?" for _ in cols)
    conn.execute(f"INSERT INTO trips({names}) VALUES({marks})", tuple(cols.values()))
    conn.commit()


def two_trips(conn, vid):
    add_trip(conn, vid, started_at="2026-11-23T06:02:44.974000+00:00", ended_at="2026-11-23T06:34:06.972000+00:00",
             distance_km=32.0, duration_min=31, driving_min=31, avg_speed_kmh=61.0, avg_kwh_100km=26.5, energy_kwh=8.47,
             start_soc=47.0, end_soc=36.0, start_place="@Home", end_place="Work Rd 2", note="=my note", cost=1.25,
             odo_start=44307.0, odo_end=44339.0, start_lat=53.08704, start_lon=8.588568, end_lat=53.109781,
             end_lon=8.258703, short_trip=0, public_stops=1, public_soc_gained=12.0)
    add_trip(conn, vid, started_at="2026-07-01T06:00:00+00:00", ended_at="2026-07-01T06:30:00+00:00",
             distance_km=30.0, duration_min=30, avg_speed_kmh=60.0, energy_kwh=6.0, start_soc=80.0, end_soc=70.0,
             start_place="Home St 1", end_place="Work Rd 2", short_trip=1, odo_start=1000.0, odo_end=1030.0)


def test_the_export_uses_the_apps_layout_and_a_note_column():
    conn, vid = setup()
    two_trips(conn, vid)
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    app_header = next(csv.reader(io.StringIO(HEADER)))
    header = next(csv.reader(io.StringIO(text)))
    assert header[:len(app_header)] == app_header and header[-1] == "Note"  # the app's columns first, in its order
    row = [r for r in csv.DictReader(io.StringIO(text)) if r["Start of trip"].endswith(".11.2026 07:02")][0]
    assert row["Start of trip"] == "23.11.2026 07:02"  # CET: local time, like the app
    assert row["End of trip"] == "23.11.2026 07:34"
    assert (row["Distance in km"], row["Electricity consumption in kWh"],
            row["Average electricity consumption in kWh/100km"]) == ("32", "8.47", "26.5")
    assert row["Start coordinates"] == "53.087040,8.588568" and row["Short trip"] == "false"
    assert (row["Public charging stops"], row["Public charge SoC gained in %"], row["Total cost"]) == ("1", "12", "1.25")
    assert row["Start address"] == "'@Home" and row["Note"] == "'=my note"  # a spreadsheet cannot run these
    assert exporter.trip_file_name(VIN) == f"tripStatistics_{VIN}.csv"


def test_the_export_imports_back_with_every_figure_and_the_note():
    conn, vid = setup()
    two_trips(conn, vid)
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    empty, vid2 = setup()  # a new instance: nothing is known yet
    r = run(empty, vid2, [f(exporter.trip_file_name(VIN), text)])
    assert not r["files"][0]["errors"] and r["new"] == 2 and r["files"][0]["vin"] == VIN
    a, b = trips(empty)
    assert (a["started_at"], a["ended_at"]) == ("2026-07-01T06:00:00+00:00", "2026-07-01T06:30:00+00:00")  # CEST: 08:00 local
    # Mate's exact UTC columns, not the app's local minute: the seconds come back as well
    assert (b["started_at"], b["ended_at"]) == ("2026-11-23T06:02:44.974000+00:00", "2026-11-23T06:34:06.972000+00:00")
    assert (b["distance_km"], b["energy_kwh"], b["avg_kwh_100km"], b["start_soc"], b["end_soc"]) == (32, 8.47, 26.5, 47, 36)
    assert (b["start_lat"], b["start_lon"], b["end_lat"], b["end_lon"]) == (53.08704, 8.588568, 53.109781, 8.258703)
    assert (b["odo_start"], b["odo_end"], b["duration_min"], b["driving_min"], b["avg_speed_kmh"]) == (44307, 44339, 31, 31, 61)
    assert (b["start_place"], b["end_place"], b["note"]) == ("@Home", "Work Rd 2", "=my note")  # no apostrophe leaks in
    assert (b["cost"], b["public_stops"], b["public_soc_gained"], b["short_trip"]) == (1.25, 1, 12.0, 0)
    assert (b["source"], b["energy_basis"], b["approx"]) == ("import", None, 0)  # Mate's basis was unknown: it stays so
    assert (a["distance_km"], a["short_trip"], a["note"]) == (30, 1, None)
    again = run(empty, vid2, [f(exporter.trip_file_name(VIN), text)])
    assert (again["new"], again["unchanged"], again["updated"]) == (0, 2, 0)  # importing the export again changes nothing

def hybrid_trips(conn, vid):
    add_trip(conn, vid, started_at="2026-11-15T19:33:00+00:00", ended_at="2026-11-15T20:19:00+00:00",
             distance_km=60.0, duration_min=46, driving_min=44, avg_speed_kmh=79.0, avg_kwh_100km=11.4,
             energy_kwh=6.84, start_soc=41.0, end_soc=38.0, start_place="@Home", end_place="Work Rd 2",
             note="=petrol day", cost=5.53, odo_start=3851.0, odo_end=3911.0, fuel_l_100km=3.2,
             aux_kwh_100km=0.4, recup_kwh_100km=1.1, start_lat=53.08704, start_lon=8.588568,
             end_lat=53.109781, end_lon=8.258703, short_trip=0, public_stops=1, public_soc_gained=12.0,
             start_fuel_pct=55.0, end_fuel_pct=48.0)
    add_trip(conn, vid, started_at="2026-11-25T14:00:00+00:00", ended_at="2026-11-25T14:16:00+00:00",
             distance_km=6.0, duration_min=16, driving_min=15, avg_speed_kmh=24.0, avg_kwh_100km=42.9,
             energy_kwh=2.57, start_soc=60.0, end_soc=52.0, start_place="Home St 1", end_place="Shop",
             short_trip=1, odo_start=3984.0, odo_end=3990.0, fuel_l_100km=0.0, aux_kwh_100km=0.0,
             recup_kwh_100km=0.0, cost=0.69, start_fuel_pct=48.0, end_fuel_pct=46.0)


def test_a_hybrid_export_leads_with_the_apps_phev_layout():
    conn, vid = setup()
    hybrid_trips(conn, vid)
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    app = next(csv.reader(io.StringIO(APP_PHEV_HEADER)))
    header = next(csv.reader(io.StringIO(text)))
    assert header[:len(app)] == app and header[-1] == "Note"  # the app layout for a fuel car, then Mate's extras
    row = [r for r in csv.DictReader(io.StringIO(text)) if r["End of trip"] == "15.11.2026 21:19"][0]
    assert (row["Start mileage in km"], row["End mileage in km"], row["Mileage in km"]) == ("3851", "3911", "60")
    assert (row["Travel time in minutes"], row["Average speed in km/h"]) == ("46", "79")
    assert (row["Total cost"], row["Total cost currency"]) == ("5.53", "EUR")
    assert (row["Average electric consumption in kWh/100km"], row["Average fuel consumption in l/100km"]) == ("11.4", "3.2")
    assert (row["Average auxiliary consumption in kWh/100km"], row["Average recuperation in kWh/100km"]) == ("0.4", "1.1")
    assert row["Start address"] == "'@Home" and row["Note"] == "'=petrol day"
    assert row["Start of trip"] == "15.11.2026 20:33"  # Mate adds the start the app's PHEV layout leaves out


def test_a_hybrid_export_imports_back_with_fuel_cost_and_the_note():
    conn, vid = setup()
    hybrid_trips(conn, vid)
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    empty, vid2 = setup()
    r = run(empty, vid2, [f(exporter.trip_file_name(VIN), text)])
    assert not r["files"][0]["errors"] and r["new"] == 2 and exporter.is_hybrid(empty, vid2)
    a, b = trips(empty)
    assert (a["started_at"], a["ended_at"]) == ("2026-11-15T19:33:00+00:00", "2026-11-15T20:19:00+00:00")
    assert (a["distance_km"], a["duration_min"], a["driving_min"], a["avg_speed_kmh"]) == (60, 46, 44, 79)
    assert (a["odo_start"], a["odo_end"]) == (3851, 3911)
    assert (a["avg_kwh_100km"], a["energy_kwh"]) == (11.4, 6.84)
    assert (a["fuel_l_100km"], a["aux_kwh_100km"], a["recup_kwh_100km"]) == (3.2, 0.4, 1.1)
    assert (a["start_soc"], a["end_soc"]) == (41, 38)
    assert (a["start_lat"], a["start_lon"], a["end_lat"], a["end_lon"]) == (53.08704, 8.588568, 53.109781, 8.258703)
    assert (a["start_place"], a["end_place"], a["note"]) == ("@Home", "Work Rd 2", "=petrol day")
    assert (a["cost"], a["public_stops"], a["public_soc_gained"], a["short_trip"]) == (5.53, 1, 12.0, 0)
    assert (b["distance_km"], b["short_trip"], b["fuel_l_100km"], b["cost"]) == (6, 1, 0.0, 0.69)
    # The imported trips have fuel figures, so the next export keeps the PHEV layout; importing it again changes nothing.
    again = run(empty, vid2, [f(exporter.trip_file_name(VIN), exporter.trip_csv(empty, vid2, "Europe/Berlin"))])
    assert (again["new"], again["unchanged"], again["updated"]) == (0, 2, 0)

def test_diesel_csv_uses_the_fuel_layout_and_computes_cost():
    conn, vid = setup()
    profile.refresh(conn, vid, {"fuel": {"car_type": "DIESEL"}},
                    {"charging": "unsupported", "fuelStatus": "present"}, {"fuel_pct": 55}, "2026-11-29T10:00:00Z")
    conn.execute("UPDATE vehicles SET fuel_price=1.75, tank_capacity=55 WHERE id=?", (vid,))
    add_trip(conn, vid, started_at="2026-11-29T09:00:00+00:00", ended_at="2026-11-29T10:00:00+00:00",
             distance_km=100.0, fuel_l=5.0, fuel_l_100km=5.0, start_fuel_pct=60.0, end_fuel_pct=55.0)
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    header = next(csv.reader(io.StringIO(text)))
    assert tuple(header[:len(exporter.PHEV_HEADER)]) == exporter.PHEV_HEADER
    row = next(csv.DictReader(io.StringIO(text)))
    assert (row["Total cost"], row["Total cost currency"]) == ("8.75", "EUR")
    assert (row["Fuel cost"], row["Fuel cost currency"], row["Fuel price per litre"]) == ("8.75", "EUR", "1.75")
    assert (row["Electricity cost"], row["Electricity cost currency"], row["Electricity price per kWh"]) == ("", "", "")
    assert row["Average fuel consumption in l/100km"] == "5"


def test_an_explicit_total_is_exported_with_its_energy_split():
    conn, vid = setup()
    profile.refresh(conn, vid, {"fuel": {"car_type": "HYBRID"}, "charging": {"range_km": 55}},
                    {"charging": "present", "fuelStatus": "present"},
                    {"soc": 55, "fuel_pct": 48}, "2026-11-29T10:00:00Z")
    conn.execute("UPDATE vehicles SET fuel_price=1.80 WHERE id=?", (vid,))
    add_trip(conn, vid, started_at="2026-11-29T09:00:00+00:00", ended_at="2026-11-29T10:00:00+00:00",
             distance_km=100.0, energy_kwh=10.0, fuel_l=2.0, cost=4.0)
    row = next(csv.DictReader(io.StringIO(exporter.trip_csv(conn, vid, "Europe/Berlin"))))
    # the electricity is the home price plus charging losses (#100): 10 kWh × 0.30 / 0.9 = 3.33 against 3.60 of fuel
    assert (row["Total cost"], row["Electricity cost"], row["Fuel cost"]) == ("4", "1.92", "2.08")
    assert (row["Electricity price per kWh"], row["Fuel price per litre"]) == ("0.3333", "1.8")


def test_phev_csv_round_trip_keeps_fuel_and_basis():
    conn, vid = setup()
    profile.refresh(conn, vid, {"fuel": {"car_type": "HYBRID"}, "charging": {"range_km": 55}},
                    {"charging": "present", "fuelStatus": "present"},
                    {"soc": 55, "fuel_pct": 48}, "2026-11-29T10:00:00Z")
    add_trip(conn, vid, started_at="2026-11-29T09:00:00+00:00", ended_at="2026-11-29T10:50:00+00:00",
             distance_km=110.0, energy_kwh=1.95, start_soc=70.0, end_soc=55.0,
             fuel_l=5.4, fuel_l_100km=4.91, start_fuel_pct=60.0, end_fuel_pct=48.0, energy_basis="mixed")
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    empty, vid2 = setup()
    r = run(empty, vid2, [f(exporter.trip_file_name("TMBJB9NY5RF999999"), text)])
    assert not r["files"][0]["errors"]
    imported = trips(empty)
    assert any(t["fuel_l"] == 5.4 for t in imported)
    assert any(t["energy_basis"] == "mixed" for t in imported)


def test_fuel_used_round_trips_exactly_on_a_long_trip():
    """Rebuilt from l/100 km × km, 31.37 l over 612 km came back as 31.4 l; Mate's own column carries the amount."""
    conn, vid = setup()
    profile.refresh(conn, vid, {"fuel": {"car_type": "DIESEL"}}, {"charging": "unsupported", "fuelStatus": "present"},
                    {"fuel_pct": 30}, "2026-11-29T10:00:00Z")
    add_trip(conn, vid, started_at="2026-11-29T04:00:00+00:00", ended_at="2026-11-29T10:30:00+00:00",
             distance_km=612.0, fuel_l=31.37, fuel_l_100km=5.13, start_fuel_pct=90.0, end_fuel_pct=33.0, energy_basis="fuel")
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    assert next(csv.DictReader(io.StringIO(text)))["Fuel used"] == "31.37"
    empty, vid2 = setup()
    assert not run(empty, vid2, [f(exporter.trip_file_name(VIN), text)])["files"][0]["errors"]
    assert [t["fuel_l"] for t in trips(empty)] == [31.37]


def test_a_known_bev_keeps_the_bev_layout_even_with_a_stale_fuel_trip():
    conn, vid = setup()
    profile.refresh(conn, vid, {"charging": {"range_km": 400}},
                    {"charging": "present", "fuelStatus": "unsupported"}, {"soc": 70}, "2026-11-29T10:00:00Z")
    add_trip(conn, vid, started_at="2026-11-29T09:00:00+00:00", ended_at="2026-11-29T10:00:00+00:00",
             distance_km=30.0, fuel_l=2.0, fuel_l_100km=6.67)
    header = next(csv.reader(io.StringIO(exporter.trip_csv(conn, vid, "Europe/Berlin"))))
    assert tuple(header[:len(exporter.HEADER)]) == exporter.HEADER


def test_diesel_csv_round_trip_has_fuel_without_electric_energy():
    conn, vid = setup()
    profile.refresh(conn, vid, {"fuel": {"car_type": "DIESEL"}},
                    {"charging": "unsupported", "fuelStatus": "present"}, {"fuel_pct": 55}, "2026-11-29T10:00:00Z")
    conn.execute("UPDATE vehicles SET fuel_price=1.75, tank_capacity=55 WHERE id=?", (vid,))
    add_trip(conn, vid, started_at="2026-11-29T09:00:00+00:00", ended_at="2026-11-29T10:00:00+00:00",
             distance_km=100.0, fuel_l=5.0, fuel_l_100km=5.0, start_fuel_pct=60.0, end_fuel_pct=55.0,
             energy_basis="fuel")
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    empty, vid2 = setup()
    r = run(empty, vid2, [f(exporter.trip_file_name("TMBJB9NY5RF999999"), text)])
    assert not r["files"][0]["errors"]
    t = trips(empty)[0]
    assert (t["energy_kwh"], t["fuel_l"], t["energy_basis"]) == (None, 5.0, "fuel")
    assert t["cost"] == 8.75


OLD_HEADER = ("id,vehicle_id,cloud_id,started_at,ended_at,distance_km,duration_min,avg_speed_kmh,avg_kwh_100km,energy_kwh,"
              "start_soc,end_soc,start_place,end_place,note,cost,fuel_l_100km,recup_kwh_100km,aux_kwh_100km,short_trip,"
              "start_lat,start_lon,end_lat,end_lon,odo_start,odo_end,approx,energy_basis,start_fuel_pct,end_fuel_pct,source,"
              "driving_min,public_stops,public_soc_gained,merged_json,start_geofence_id,end_geofence_id")


def old_mate_export(*rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(OLD_HEADER.split(","))
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def test_the_old_mate_export_still_imports_with_its_iso_timestamps():
    text = old_mate_export(["1", "1", "01a2078c-b375-728a-b71e-81a8b708ca0a",
                            "2026-11-23T06:02:44.974000+00:00", "2026-11-23T06:34:06.972000+00:00",
                            "32.0", "31", "61.0", "26.5", "8.47", "47.0", "36.0", "Street 1, 12345 Town",
                            "Street 2, 12345 City", "=note", "1.25", "", "", "", "0", "53.08704", "8.588568",
                            "53.109781", "8.258703", "44307.0", "44339.0", "0", "car", "", "", "import", "31", "0",
                            "0.0", "", "1", "2"])
    rows, rep = importer.parse_file("skoda-mate-trips.csv", text, importer.get_tz("Europe/Berlin"))
    assert not rep.errors and rep.parsed == 1
    r = rows[0]
    # The file carries its own UTC offset: the time zone chosen on the import page must not move it.
    assert r["start"].isoformat() == "2026-11-23T06:02:44.974000+00:00"
    assert r["end"].isoformat() == "2026-11-23T06:34:06.972000+00:00"
    assert (r["distance_km"], r["duration_min"], r["driving_min"], r["avg_speed_kmh"]) == (32.0, 31, 31, 61.0)
    assert (r["start_lat"], r["start_lon"], r["end_lat"], r["end_lon"]) == (53.08704, 8.588568, 53.109781, 8.258703)
    assert (r["note"], r["short_trip"], r["cost"]) == ("=note", 0, 1.25)
    elsewhere, _ = importer.parse_file("x.csv", text, importer.get_tz("America/New_York"))
    assert elsewhere[0]["start"] == r["start"]  # an ISO timestamp is absolute


def recorded_trips(conn, vid):
    """Trips as Mate's recorder stores them: not imported, an estimated one, energy from the battery level."""
    add_trip(conn, vid, cloud_id="odo-1", started_at="2026-11-20T07:00:00+00:00", ended_at="2026-11-20T07:40:00+00:00",
             distance_km=35.0, duration_min=40, energy_kwh=7.0, avg_kwh_100km=20.0, energy_basis="soc_delta", approx=1,
             start_soc=80.0, end_soc=70.0, odo_start=1000.0, odo_end=1035.0, source="recorder", note="estimated one")
    add_trip(conn, vid, cloud_id="drv-2", started_at="2026-11-21T07:00:12+00:00", ended_at="2026-11-21T07:25:48+00:00",
             distance_km=20.0, duration_min=26, energy_kwh=4.0, avg_kwh_100km=20.0, energy_basis="soc_delta", approx=0,
             start_soc=70.0, end_soc=64.0, odo_start=1035.0, odo_end=1055.0, source="recorder", end_place="Work Rd 2")


def test_importing_the_export_into_its_own_database_changes_nothing():
    # The import page says a Mate export can be imported. Into the database it came from, it must not rewrite what
    # Mate recorded: no estimate turned exact, no energy basis or provenance replaced, no time cut to the minute.
    conn, vid = setup()
    recorded_trips(conn, vid)
    before = trips(conn)
    r = run(conn, vid, [f(exporter.trip_file_name(VIN), exporter.trip_csv(conn, vid, "Europe/Berlin"))])
    assert (r["new"], r["updated"], r["unchanged"]) == (0, 0, 2)
    assert trips(conn) == before


def test_a_mate_export_only_fills_what_a_stored_trip_lacks():
    conn, vid = setup()
    recorded_trips(conn, vid)
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    conn.execute("UPDATE trips SET end_place=NULL, start_soc=99 WHERE cloud_id='drv-2'")  # changed after the export
    conn.commit()
    r = run(conn, vid, [f(exporter.trip_file_name(VIN), text)])
    assert (r["new"], r["updated"], r["unchanged"]) == (0, 1, 1)
    t = [x for x in trips(conn) if x["cloud_id"] == "drv-2"][0]
    assert (t["end_place"], t["start_soc"], t["source"], t["energy_basis"]) == ("Work Rd 2", 99, "recorder", "soc_delta")


def test_a_fresh_database_gets_estimates_energy_basis_and_seconds_back():
    conn, vid = setup()
    recorded_trips(conn, vid)
    empty, vid2 = setup()
    r = run(empty, vid2, [f(exporter.trip_file_name(VIN), exporter.trip_csv(conn, vid, "Europe/Berlin"))])
    assert r["new"] == 2
    a, b = trips(empty)
    assert (a["approx"], a["energy_basis"], a["note"]) == (1, "soc_delta", "estimated one")
    assert (b["approx"], b["energy_basis"]) == (0, "soc_delta")
    assert (b["started_at"], b["ended_at"]) == ("2026-11-21T07:00:12+00:00", "2026-11-21T07:25:48+00:00")


def test_the_zone_on_the_import_page_cannot_move_a_mate_export():
    # Downloaded without ?tz (UTC local columns), imported with another zone: the exact UTC columns decide.
    conn, vid = setup()
    recorded_trips(conn, vid)
    text = exporter.trip_csv(conn, vid)
    empty, vid2 = setup()
    run(empty, vid2, [f(exporter.trip_file_name(VIN), text)], tz="America/New_York")
    assert [t["started_at"] for t in trips(empty)] == ["2026-11-20T07:00:00+00:00", "2026-11-21T07:00:12+00:00"]
    run(conn, vid, [f(exporter.trip_file_name(VIN), text)], tz="Asia/Tokyo")
    assert len(trips(conn)) == 2 and trips(conn)[1]["started_at"] == "2026-11-21T07:00:12+00:00"


def test_two_trips_in_the_repeated_dst_hour_import_back_apart():
    conn, vid = setup()
    add_trip(conn, vid, started_at="2026-10-25T00:30:00+00:00", ended_at="2026-10-25T00:40:00+00:00", distance_km=8.0)
    add_trip(conn, vid, started_at="2026-10-25T01:30:00+00:00", ended_at="2026-10-25T01:40:00+00:00", distance_km=9.0)
    text = exporter.trip_csv(conn, vid, "Europe/Berlin")
    assert [r["Start of trip"] for r in csv.DictReader(io.StringIO(text))] == ["25.10.2026 02:30"] * 2  # local: the same
    empty, vid2 = setup()
    r = run(empty, vid2, [f(exporter.trip_file_name(VIN), text)])
    assert r["new"] == 2
    assert [t["started_at"] for t in trips(empty)] == ["2026-10-25T00:30:00+00:00", "2026-10-25T01:30:00+00:00"]


def test_app_rows_starting_in_the_same_minute_do_not_fail_the_import():
    # The app's own file has no UTC column: two trips at 02:30 on the night the clocks go back read as one start time.
    # Both are kept (one an hour off) rather than the whole import failing on the unique trip id.
    first = '"25.10.2026 02:30","25.10.2026 02:40","","","","","","8","100","108","10","10","48","","","","","0","0","false"'
    second = '"25.10.2026 02:30","25.10.2026 02:45","","","","","","12","108","120","15","15","48","","","","","0","0","false"'
    conn, vid = setup()
    dry = run(conn, vid, [f("tripStatistics_x.csv", app_csv(first, second))], dry=True)
    r = run(conn, vid, [f("tripStatistics_x.csv", app_csv(first, second))])
    assert dry["new"] == r["new"] == 2
    assert len({t["cloud_id"] for t in trips(conn)}) == 2


def test_trips_without_a_distance_are_not_exported():
    conn, vid = setup()
    add_trip(conn, vid, started_at="2026-11-01T10:00:00+00:00", ended_at="2026-11-01T10:05:00+00:00", distance_km=0.0)
    add_trip(conn, vid, started_at="2026-11-02T10:00:00+00:00", ended_at="2026-11-02T10:05:00+00:00", distance_km=None)
    add_trip(conn, vid, started_at="2026-11-03T10:00:00+00:00", ended_at="2026-11-03T10:25:00+00:00", distance_km=12.0)
    rows = list(csv.DictReader(io.StringIO(exporter.trip_csv(conn, vid))))
    assert [r["Distance in km"] for r in rows] == ["12"]


def test_the_apps_text_keeps_a_leading_apostrophe():
    # Only Mate escapes formulas with an apostrophe; in the app's file it is the user's own text.
    row = f'"01.07.2026 08:00","01.07.2026 08:30","","\'-5 °C test",{WORK},"","","30","1000","1030","28","30","60","","","","","0","0","false"'
    rows, rep = importer.parse_file("tripStatistics_x.csv", app_csv(row), importer.get_tz("Europe/Berlin"))
    assert not rep.errors and rows[0]["start_place"] == "'-5 °C test"
