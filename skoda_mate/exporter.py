"""The trip CSV export: the MyŠkoda app's layout for the car, so that a file a user downloads can be imported again
through the dashboard (importer.py) and a spreadsheet opens it without renaming columns.

The app writes two layouts: the English one for battery-electric cars, the PHEV one for cars that burn fuel (issue
#11). Mate uses the cached vehicle profile for that choice and falls back to the car's own fuel figures for an older
database without one. Each layout then carries the columns the app leaves out (cost/fuel for the English one; start
time, addresses, coordinates and SoC for the PHEV one), so an export imports back without losing anything.

Both layouts end with Mate's own columns (MATE_EXTRA). Their presence tells the importer that the file is Mate's, not
the app's: it then restores what Mate knew (estimated trips, how the energy was obtained, the note) and never treats
the file as a better source than the database it came from.

The app's time columns are local wall-clock times without a zone, exactly like the app's export; the caller passes the
zone (`?tz=` on the export link). They are for people and spreadsheets. The importer reads the exact UTC columns
instead, so neither the zone chosen on the import page nor the repeated hour at the end of daylight saving time can
move a trip.
"""
from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

from . import pricing, profile
from .costs import load_tariff, trip_cost
from .importer import get_tz
from .presenters import csv_cell

# Mate's own columns, last in both layouts. "Note" stays the last column.
# "Fuel used" carries the amount itself: rebuilt from l/100 km × distance it drifts by a few hundredths on a long trip.
MATE_EXTRA = ("Start of trip (UTC)", "End of trip (UTC)", "Estimated", "Energy basis", "Fuel used", "Note")

# The MyŠkoda app's English trip export, then the app's further figures and Mate's own columns.
HEADER = (
    "Start of trip", "End of trip", "Classification", "Start address", "End address", "Start coordinates",
    "End coordinates", "Distance in km", "Start odometer in km", "End odometer in km", "Driving time in minutes",
    "Travel time in minutes", "Average speed in km/h", "Electricity consumption in kWh",
    "Average electricity consumption in kWh/100km", "Start SoC in %", "End SoC in %", "Public charging stops",
    "Public charge SoC gained in %", "Short trip", "Total cost", "Average fuel consumption in l/100km",
    "Average auxiliary consumption in kWh/100km", "Average recuperation in kWh/100km", *MATE_EXTRA,
)

# The app's PHEV export (no start time, no addresses, no SoC), then the English columns the PHEV layout omits and
# Mate's own columns, so an export of a fuel car also imports back completely.
PHEV_EXTRA = (
    "Start of trip", "Start address", "End address", "Start coordinates", "End coordinates", "Driving time in minutes",
    "Electricity consumption in kWh", "Start SoC in %", "End SoC in %", "Public charging stops",
    "Public charge SoC gained in %", "Short trip", *MATE_EXTRA,
)
PHEV_HEADER = (
    "End of trip", "Start mileage in km", "End mileage in km", "Mileage in km", "Travel time in minutes",
    "Average speed in km/h", "Total cost", "Total cost currency", "Average electric consumption in kWh/100km",
    "Electricity cost", "Electricity cost currency", "Electricity price per kWh",
    "Average auxiliary consumption in kWh/100km", "Average recuperation in kWh/100km",
    "Average fuel consumption in l/100km", "Fuel cost", "Fuel cost currency", "Fuel price per litre", *PHEV_EXTRA,
)


def _n(v) -> str:
    """A number as the export writes it: empty when unknown, whole numbers without a trailing ".0" (the app writes
    "30", not "30.0"), otherwise up to six decimals without trailing zeros."""
    if v is None or v == "":
        return ""
    f = float(v)
    if f.is_integer():
        return str(int(f))
    return f"{f:.6f}".rstrip("0").rstrip(".")


def _utc(iso) -> datetime | None:
    if not iso:
        return None
    d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    return d.replace(tzinfo=UTC) if d.tzinfo is None else d.astimezone(UTC)


def _local(iso, tz) -> str:
    """A stored UTC timestamp -> the app's local "DD.MM.YYYY HH:MM" (the export carries no zone)."""
    d = _utc(iso)
    return d.astimezone(tz).strftime("%d.%m.%Y %H:%M") if d else ""


def _exact(iso) -> str:
    """A stored timestamp -> ISO-8601 UTC with its seconds, as stored (the importer's exact time)."""
    d = _utc(iso)
    return d.isoformat() if d else ""


def _xy(lat, lon) -> str:
    """'50.1,8.6' like the app. The importer reads it back with its own _xy()."""
    if lat is None or lon is None:
        return ""
    return f"{float(lat):.6f},{float(lon):.6f}"


def trip_file_name(vin: str) -> str:
    """The app's file name; the VIN also lets the importer refuse another car's file."""
    return f"tripStatistics_{vin}.csv"


def is_hybrid(conn, vid: int) -> bool:
    """Whether the car burns fuel, which makes the app export the PHEV layout. The cached profile answers this; an
    older database without one falls back to the car's own fuel figures."""
    known = profile.load(conn, vid)
    if known.drivetrain != "unknown":
        return known.has_fuel
    for sql in (
        "SELECT 1 FROM trips WHERE vehicle_id=? AND (fuel_l_100km IS NOT NULL OR start_fuel_pct IS NOT NULL"
        " OR end_fuel_pct IS NOT NULL) LIMIT 1",
        "SELECT 1 FROM snapshots WHERE vehicle_id=? AND fuel_pct IS NOT NULL LIMIT 1",
    ):
        if conn.execute(sql, (vid,)).fetchone():
            return True
    return False


def _trips(conn, vid: int):
    # A row of the app's export is a finished drive: both times and a distance. Anything else (a trip still open, a
    # 0 km entry) would be dropped by the importer, so it is left out rather than written as a row that cannot come back.
    return conn.execute("SELECT * FROM trips WHERE vehicle_id=? AND started_at IS NOT NULL AND ended_at IS NOT NULL "
                        "AND distance_km > 0 ORDER BY started_at", (vid,))


def _mate_cells(t) -> list[str]:
    return [_exact(t["started_at"]), _exact(t["ended_at"]), "true" if t["approx"] else "false",
            t["energy_basis"] or "", _n(t["fuel_l"]), csv_cell(t["note"])]


def _app_row(t, tz) -> list[str]:
    return [
        _local(t["started_at"], tz), _local(t["ended_at"], tz), "", csv_cell(t["start_place"]),
        csv_cell(t["end_place"]), _xy(t["start_lat"], t["start_lon"]), _xy(t["end_lat"], t["end_lon"]),
        _n(t["distance_km"]), _n(t["odo_start"]), _n(t["odo_end"]), _n(t["driving_min"]), _n(t["duration_min"]),
        _n(t["avg_speed_kmh"]), _n(t["energy_kwh"]), _n(t["avg_kwh_100km"]), _n(t["start_soc"]), _n(t["end_soc"]),
        _n(t["public_stops"]), _n(t["public_soc_gained"]), "true" if t["short_trip"] else "false", _n(t["cost"]),
        _n(t["fuel_l_100km"]), _n(t["aux_kwh_100km"]), _n(t["recup_kwh_100km"]), *_mate_cells(t),
    ]


def _phev_row(t, tz, currency: str) -> list[str]:
    cost = _n(t["cost"])
    electric, fuel = _n(t["electric_cost"]), _n(t["fuel_cost"])
    has_cost, has_electric, has_fuel = t["cost"] is not None, t["electric_cost"] is not None, t["fuel_cost"] is not None
    return [
        _local(t["ended_at"], tz), _n(t["odo_start"]), _n(t["odo_end"]), _n(t["distance_km"]), _n(t["duration_min"]),
        _n(t["avg_speed_kmh"]), cost, currency if has_cost else "", _n(t["avg_kwh_100km"]), electric,
        currency if has_electric else "", _n(t["electric_price"]),
        _n(t["aux_kwh_100km"]), _n(t["recup_kwh_100km"]), _n(t["fuel_l_100km"]), fuel,
        currency if has_fuel else "", _n(t["fuel_price"]),
        _local(t["started_at"], tz), csv_cell(t["start_place"]), csv_cell(t["end_place"]),
        _xy(t["start_lat"], t["start_lon"]), _xy(t["end_lat"], t["end_lon"]), _n(t["driving_min"]),
        _n(t["energy_kwh"]), _n(t["start_soc"]), _n(t["end_soc"]), _n(t["public_stops"]), _n(t["public_soc_gained"]),
        "true" if t["short_trip"] else "false", *_mate_cells(t),
    ]


def trip_csv(conn, vid: int, tz_name: str = "UTC") -> str:
    """The trips of one vehicle as the app's export for that car. Raises importer.ImportError_ for an unknown zone."""
    tz = get_tz(tz_name)
    phev = is_hybrid(conn, vid)
    tariff = load_tariff(conn)
    book = pricing.Book(conn, tariff)
    currency = tariff.get("currency", "EUR") if phev else ""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(PHEV_HEADER if phev else HEADER)
    for row in _trips(conn, vid):
        t = dict(row)
        t_tariff, fuel_price, _ = book.trip(vid, t)  # each trip at its own date, like the dashboard
        c = trip_cost(t, t_tariff, fuel_price)  # the dashboard's figure, not only an imported one
        # the price of the energy in the battery (blend.py), rounded like the trip API's `electric_price`
        e_price = round(t_tariff["home_kwh"], 4) if c["electric_cost"] is not None and t_tariff.get("home_kwh") is not None else None
        t.update(cost=c["cost"], electric_cost=c["electric_cost"], fuel_cost=c["fuel_cost"], electric_price=e_price,
                 fuel_price=fuel_price if c["fuel_cost"] is not None else None)
        w.writerow(_phev_row(t, tz, currency) if phev else _app_row(t, tz))
    return buf.getvalue()


__all__ = ["HEADER", "MATE_EXTRA", "PHEV_HEADER", "is_hybrid", "trip_csv", "trip_file_name"]
