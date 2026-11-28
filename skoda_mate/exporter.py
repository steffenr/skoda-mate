"""The trip CSV export: the MyŠkoda app's English export layout, so that the file a user downloads can be imported
again through the dashboard (importer.py) and a spreadsheet opens it without renaming columns.

The app's columns come first and in its order; Mate then appends the app's cost/fuel columns (a BEV export leaves them
empty) and, last, `Note`. The app knows no notes; the importer only uses that column for trips it adds, so re-importing
never overwrites a note that was edited after the export.

Times are local wall-clock times without a zone, exactly like the app's export. The caller passes the zone (`?tz=` on
the export link): it is the same zone the import page offers, so an export imports back to the minute it was recorded.
"""
from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

from .importer import get_tz
from .presenters import csv_cell

# The MyŠkoda app's English trip export, then the app's further figures and Mate's own note.
HEADER = (
    "Start of trip", "End of trip", "Classification", "Start address", "End address", "Start coordinates",
    "End coordinates", "Distance in km", "Start odometer in km", "End odometer in km", "Driving time in minutes",
    "Travel time in minutes", "Average speed in km/h", "Electricity consumption in kWh",
    "Average electricity consumption in kWh/100km", "Start SoC in %", "End SoC in %", "Public charging stops",
    "Public charge SoC gained in %", "Short trip", "Total cost", "Average fuel consumption in l/100km",
    "Average auxiliary consumption in kWh/100km", "Average recuperation in kWh/100km", "Note",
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


def _local(iso, tz) -> str:
    """A stored UTC timestamp -> the app's local "DD.MM.YYYY HH:MM" (the export carries no zone)."""
    if not iso:
        return ""
    d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return d.astimezone(tz).strftime("%d.%m.%Y %H:%M")


def _xy(lat, lon) -> str:
    """'50.1,8.6' like the app. The importer reads it back with its own _xy()."""
    if lat is None or lon is None:
        return ""
    return f"{float(lat):.6f},{float(lon):.6f}"


def trip_file_name(vin: str) -> str:
    """The app's file name; the VIN also lets the importer refuse another car's file."""
    return f"tripStatistics_{vin}.csv"


def trip_csv(conn, vid: int, tz_name: str = "UTC") -> str:
    """The trips of one vehicle as the app's export. Raises importer.ImportError_ for an unknown zone name."""
    tz = get_tz(tz_name)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(HEADER)
    # A trip without both times cannot be a row of the app's export (nor be imported): leave it out rather than write
    # a row the importer would reject.
    cur = conn.execute("SELECT * FROM trips WHERE vehicle_id=? AND started_at IS NOT NULL AND ended_at IS NOT NULL "
                       "ORDER BY started_at", (vid,))
    for t in cur:
        w.writerow([
            _local(t["started_at"], tz), _local(t["ended_at"], tz), "", csv_cell(t["start_place"]),
            csv_cell(t["end_place"]), _xy(t["start_lat"], t["start_lon"]), _xy(t["end_lat"], t["end_lon"]),
            _n(t["distance_km"]), _n(t["odo_start"]), _n(t["odo_end"]), _n(t["driving_min"]), _n(t["duration_min"]),
            _n(t["avg_speed_kmh"]), _n(t["energy_kwh"]), _n(t["avg_kwh_100km"]), _n(t["start_soc"]), _n(t["end_soc"]),
            _n(t["public_stops"]), _n(t["public_soc_gained"]), "true" if t["short_trip"] else "false", _n(t["cost"]),
            _n(t["fuel_l_100km"]), _n(t["aux_kwh_100km"]), _n(t["recup_kwh_100km"]), csv_cell(t["note"]),
        ])
    return buf.getvalue()


__all__ = ["HEADER", "trip_csv", "trip_file_name"]
