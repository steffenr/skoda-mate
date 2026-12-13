"""Demo mode (DEMO=1): a believable Enyaq without any Škoda account, for trying the dashboard and for development.

`DemoApi` stands in for the HTTP client and answers in the exact shape of the official API; `seed()` writes ~75 days
of history through the same recorder the real poller uses, so every page has something to show. Nothing here talks
to the network.
"""
from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any

from . import costs, places, pricing, profile, recorder, store, webhooks
from .client import ApiResult, RateInfo
from .secrets_store import SecretBox

DEMO_VIN = "TMBDEMO0000000001"
DEMO_VIN2 = "TMBDEMO0000000002"  # second car, only with DEMO_CARS=2 (to try switching between cars)
DEMO_VIN3 = "TMBDEMO0000000003"  # plug-in hybrid, DEMO_CARS=3
DEMO_VIN4 = "TMBDEMO0000000004"  # diesel, DEMO_CARS=3
PHEV: dict[str, Any] = {"name": "Demo Superb iV", "plate": "F-DM 2027", "model": "Superb iV", "soc": 62.0, "fuel_pct": 58.0}
DIESEL: dict[str, Any] = {"name": "Demo Octavia TDI", "plate": "F-DM 2028", "model": "Octavia 2.0 TDI", "fuel_pct": 72.0}
# A real Škoda render for the demo car (the API host the CSP already allows); None would draw the silhouette.
RENDER_URL = ("https://iprenders.blob.core.windows.net/base5azv23200005/"
              "5X5XPawIvAgN0CK-W9Zpg0iQkduqX6JN8mR-9Z0uKAb2IOPUxtyih6_B-Mwqxg09cEBhHk3YT16uJsbRolW8-"
              "CKGNEBJ-19201080dayvext_side1080.png")
SECOND: dict[str, Any] = {"name": "Demo Elroq", "plate": "F-DM 2027", "model": "Elroq 85", "soc": 42.0, "odo": 3120}
HOME = (50.1109, 8.6821, "Römerberg 1, 60311 Frankfurt am Main, Germany")
WORK = (50.0686, 8.2386, "Kaiser-Friedrich-Ring 5, 65185 Wiesbaden, Germany")
SHOP = (50.1213, 8.6564, "Zeil 90, 60313 Frankfurt am Main, Germany")
FAR = (49.8728, 8.6512, "Luisenplatz 5, 64283 Darmstadt, Germany")
PLACES = [WORK, SHOP, FAR]
# The real poller reads a parked car every 20 minutes (poller.DEFAULT_IDLE_S). The seed writes one parked reading per
# hour: no false reading gaps (quality, timeline) and unbroken parked runs (activity.RUN_GAP_H), at a third of the rows.
PARKED_EVERY = timedelta(hours=1)
# Standby loss of a parked car (12 V system, connectivity module), drawn per stand. The API reports whole percent, so
# short stands land below the detection floor and longer ones show a measurable loss, as on a real car.
PARKED_DRAIN_PCT_PER_DAY = (0.8, 2.0)
KM_PER_PCT = 5.6  # reported range per percent of battery, the same figure the live DemoApi answers with
RANGE_NOISE = 0.015  # day-to-day scatter of the reported range
# (below this level of charge, kW): a fast charger slows down as the battery fills
DC_TAPER = ((40, 125.0), (55, 105.0), (70, 78.0), (101, 52.0))
DC_TARGET = 80
DC_STEP = timedelta(minutes=2)


def vehicle_response(now: datetime, soc: float | None, charging: bool, parked_at=HOME, moving=False, odo=14820,
                     climate="OFF", target_soc=80, vin=DEMO_VIN, name="Demo Enyaq", plate="F-DM 2026",
                     can_charge=True, fuel_pct=None, fuel_range_km=None, fuel_type=None, ev_range_km=None,
                     charge_current="chargingCurrent", charge_current_a=16, charge_body=None) -> dict:
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    state = "CHARGING" if charging else "READY_FOR_CHARGING"
    veh = {
        "vin": vin, "name": name, "licensePlate": plate,
        # the API reports the car's picture here; carView() scales it, the silhouette shows if it cannot load
        "renderUrl": RENDER_URL if vin == DEMO_VIN else None,
        "status": {"overall": {"doorsLocked": "YES", "locked": "YES", "doors": "CLOSED", "windows": "CLOSED", "lights": "OFF",
                               "reliableLockStatus": "LOCKED"},
                   "detail": {"sunroof": "UNSUPPORTED", "trunk": "CLOSED", "bonnet": "CLOSED"}, "carCapturedTimestamp": ts},
        "odometer": {"mileageInKm": int(odo), "carCapturedTimestamp": ts},
        "parkingPosition": {"state": "IN_MOTION"} if moving else {
            "state": "PARKED", "gpsCoordinates": {"latitude": parked_at[0], "longitude": parked_at[1]},
            "formattedAddress": parked_at[2], "carCapturedTimestamp": ts},
        "airConditioning": {"state": climate, "targetTemperature": {"value": 21.0, "unit": "CELSIUS"},
                            "airConditioningWithoutExternalPower": True, "airConditioningAtUnlock": False,
                            "windowHeating": {"enabled": True, "front": "OFF", "rear": "OFF"}, "carCapturedTimestamp": ts},
        "charging": {
            "isVehicleInSavedLocation": parked_at == HOME, "carCapturedTimestamp": ts,
            "status": {"state": state, "chargeType": "AC" if charging else "OFF", "plugConnectionState": "CONNECTED" if parked_at == HOME else "DISCONNECTED",
                       "plugLockState": "LOCKED" if charging else "UNLOCKED",
                       "battery": {"stateOfChargeInPercent": round(soc or 0),
                                   "remainingCruisingRangeInMeters": int((ev_range_km if ev_range_km is not None
                                                                           else (soc or 0) * 5.6) * 1000)},
                       **({"chargePowerInKw": 10.8, "chargingRateInKilometersPerHour": 56.0,
                           "remainingTimeToFullyChargedInMinutes": int(max(0, (target_soc - soc)) * 0.95)} if charging else {})},
            "settings": {"targetStateOfChargeInPercent": target_soc, "batteryCareModeTargetValueInPercent": 80,
                         "preferredChargeMode": "MANUAL", "availableChargeModes": ["MANUAL", "TIMER", "PREFERRED_CHARGING_TIMES"],
                         "chargingCareMode": "DEACTIVATED", "autoUnlockPlugWhenCharged": "PERMANENT",
                         "maxChargeCurrentAc": (charge_body or {}).get("chargingCurrent") or "MAXIMUM",
                         "maxChargeCurrentAcAmpere": (charge_body or {}).get("maxChargingCurrentAmpere") or charge_current_a}},
        "chargingProfiles": {
            "carCapturedTimestamp": ts,
            "profiles": [{"id": 1, "name": "Home",
                          "settings": {"maxChargingCurrent": "MAXIMUM", "targetStateOfChargeInPercent": 80, "autoUnlockPlugWhenCharged": "PERMANENT",
                                       "minBatteryStateOfCharge": {"enabled": True, "minimumBatteryStateOfChargeInPercent": 20}},
                          "preferredChargingTimes": [{"id": 1, "enabled": True, "startTime": "22:00", "endTime": "06:00"}],
                          "timers": [{"id": 1, "enabled": False, "time": "07:30", "type": "RECURRING", "recurringOn": ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"]}]},
                         {"id": 2, "name": "Office",
                          "settings": {"maxChargingCurrent": "REDUCED", "targetStateOfChargeInPercent": 90, "autoUnlockPlugWhenCharged": "OFF",
                                       "minBatteryStateOfCharge": {"enabled": False, "minimumBatteryStateOfChargeInPercent": 20}},
                          "preferredChargingTimes": [], "timers": []}],
            "currentVehiclePositionProfile": {"id": 1, "name": "Home", "targetStateOfChargeInPercent": 80, "nextChargingTime": "22:00"}},
        # API 1.3.0: every operation says whether its request needs the S-PIN; the charging current names the one
        # field this car accepts
        "operations": [{"name": n, "requiresSpin": False, "vehicleDependentParameters": []} for n in
                       ("startCharging", "stopCharging", "setChargingLimit", "setChargeMode", "updateChargingProfile",
                        "startAirConditioning", "stopAirConditioning")] +
                      ([{"name": "setChargingCurrent", "requiresSpin": False,
                         "vehicleDependentParameters": [{"name": charge_current}]}] if can_charge else []),
    }
    if fuel_pct is not None and fuel_type:
        is_hybrid = fuel_type == "HYBRID"
        ev_km = ev_range_km if ev_range_km is not None else (round((soc or 0) * 0.69) if is_hybrid else None)
        primary = ({"engineType": "ELECTRIC", "currentSoCInPercent": round(soc or 0), "remainingRangeInKm": ev_km}
                   if is_hybrid else {"engineType": fuel_type, "currentFuelLevelInPercent": fuel_pct,
                                      "remainingRangeInKm": fuel_range_km})
        fuel = {"carType": fuel_type, "totalRangeInKm": (ev_km or 0) + (fuel_range_km or 0),
                "carCapturedTimestamp": ts, "primaryEngineRange": primary}
        if is_hybrid:
            fuel["secondaryEngineRange"] = {"engineType": "GASOLINE", "currentFuelLevelInPercent": fuel_pct,
                                            "remainingRangeInKm": fuel_range_km}
        elif fuel_type == "DIESEL":
            fuel["adBlueRange"] = 4200
        veh["fuelStatus"] = fuel
    if not can_charge:
        for key in ("charging", "chargingProfiles"):
            veh.pop(key, None)
        veh["operations"] = [o for o in veh["operations"] if o["name"] in ("startAirConditioning", "stopAirConditioning")]
    errors = [dict(e) for e in API_ERRORS if not (fuel_pct is not None and e["type"] == "FUEL_STATUS_UNSUPPORTED")]
    if not can_charge:
        errors.append({"type": "CHARGING_UNSUPPORTED", "description": "No high-voltage battery"})
    return {"vehicle": veh, "errors": errors}


API_ERRORS = (
    {"type": "FUEL_STATUS_UNSUPPORTED", "description": "Battery-electric vehicle"},
    {"type": "AUXILIARY_HEATING_UNSUPPORTED", "description": "The vehicle has no auxiliary heater"},
    {"type": "ACTIVE_VENTILATION_UNSUPPORTED", "description": "The vehicle has no active ventilation"},
)


class DemoApi:
    """Evolves a little with wall-clock time: charges at night, drives in the morning, sits parked otherwise."""

    def __init__(self, clock=None, odo: float = 14820, soc: float = 64.0, vins: list[str] | None = None,
                 phev_soc: float | None = None, phev_fuel: float | None = None, phev_odo: float | None = None,
                 diesel_fuel: float | None = None, diesel_odo: float | None = None):
        import time

        self.clock = clock or time.time
        self.calls = 0
        self.soc = soc
        self.climate = "OFF"
        self.target = 80
        self.charging_forced: bool | None = None
        self.charge_current: dict[str, dict] = {}  # VIN -> the last setChargingCurrent body, so the demo shows it
        self.odo = odo  # continue from the seeded history, or the first reading looks like a 1000 km trip
        self.vins = vins or [DEMO_VIN]
        self.phev_soc = phev_soc if phev_soc is not None else PHEV["soc"]
        self.phev_fuel = phev_fuel if phev_fuel is not None else PHEV["fuel_pct"]
        self.phev_odo = phev_odo if phev_odo is not None else 2400.0
        self.diesel_fuel = diesel_fuel if diesel_fuel is not None else DIESEL["fuel_pct"]
        self.diesel_odo = diesel_odo if diesel_odo is not None else 68400.0

    async def get_vehicle(self, vin, include=None):
        self.calls += 1
        now = datetime.fromtimestamp(self.clock(), UTC)
        hour = now.hour
        charging = self.charging_forced if self.charging_forced is not None else (hour >= 22 or hour < 5) and self.soc < self.target
        if charging:
            self.soc = min(self.target, self.soc + 1.2)
        if vin == DEMO_VIN3:
            charging = (hour >= 22 or hour < 6) and self.phev_soc < self.target and self.phev_fuel > 5
            if charging:
                self.phev_soc = min(self.target, self.phev_soc + 1.5)
            data = vehicle_response(now, self.phev_soc, charging, odo=self.phev_odo, vin=DEMO_VIN3,
                                    name=PHEV["name"], plate=PHEV["plate"], fuel_pct=round(self.phev_fuel),
                                    fuel_range_km=round(self.phev_fuel * 10.5), fuel_type="HYBRID",
                                    ev_range_km=round(self.phev_soc * 0.69),
                                    # this car takes the current in amperes, the Enyaq as REDUCED/MAXIMUM
                                    charge_current="maxChargingCurrentAmpere", charge_current_a=10,
                                    charge_body=self.charge_current.get(DEMO_VIN3))
        elif vin == DEMO_VIN4:
            data = vehicle_response(now, None, False, odo=self.diesel_odo, vin=DEMO_VIN4,
                                    name=DIESEL["name"], plate=DIESEL["plate"], can_charge=False,
                                    fuel_pct=round(self.diesel_fuel), fuel_range_km=round(self.diesel_fuel * 9.4),
                                    fuel_type="DIESEL")
        elif vin == DEMO_VIN2:  # the second demo car just sits parked, with its own level and odometer
            data = vehicle_response(now, SECOND["soc"], False, odo=SECOND["odo"], vin=DEMO_VIN2, name=SECOND["name"], plate=SECOND["plate"])
        else:
            data = vehicle_response(now, self.soc, charging, odo=self.odo, climate=self.climate, target_soc=self.target,
                                    charge_body=self.charge_current.get(vin))
        return ApiResult(data=data, rate=RateInfo(20, max(0, 20 - self.calls % 20), 3000, self.clock()),
                         key_expires_at=(now + timedelta(days=60)).strftime("%Y-%m-%dT%H:%M:%SZ"))

    async def operate(self, vin, operation, body=None, **path_args):
        if operation == "setChargingLimit":
            self.target = int(body["targetStateOfChargeInPercent"])
        elif operation == "startAirConditioning":
            self.climate = "HEATING"
        elif operation == "stopAirConditioning":
            self.climate = "OFF"
        elif operation == "startCharging":
            self.charging_forced = True
        elif operation == "stopCharging":
            self.charging_forced = False
        elif operation == "setChargingCurrent":
            self.charge_current[vin] = dict(body or {})
        return ApiResult(data={}, rate=RateInfo(20, 12, 3000, self.clock()), status=202)

    async def close(self):
        pass


def _save_demo_car(conn, vid, vin, name, plate, model, render_url, sections, at):
    store.save_sections(conn, vid, {
        "info": {"vin": vin, "name": name, "license_plate": plate, "render_url": render_url},
        **sections,
    }, at.isoformat())


def _trip_snap(t, *, soc, fuel, odo, lat, lon, address, moving=False):
    out = {"ts": t.isoformat(), "charging": False, "in_motion": moving, "mileage_km": int(odo),
           "lat": lat, "lon": lon, "address": address, "locked": True, "plug_connected": False,
           "charge_state": None, "climate_state": "OFF", "climate_target": 21.0}
    if soc is not None:
        out["soc"] = round(soc)
    if fuel is not None:
        out["fuel_pct"] = round(fuel)
        # A hybrid's fuel part is real fuel range; an ICE's total range is that fuel range. The demo computes both the
        # same way the live DemoApi answers, so the seeded history and the first live poll do not contradict each other.
        per_pct = 10.5 if soc is not None else 9.4
        out["fuel_range_km"] = round(fuel * per_pct)
        if soc is not None:
            out["range_km"] = round(soc * 0.69, 1)
            out["total_range_km"] = out["fuel_range_km"] + out["range_km"]
        else:
            out["total_range_km"] = out["fuel_range_km"]
    return out


def seed_phev(conn, days: int = 60, now: datetime | None = None, rng_seed: int = 21) -> int:
    """A plug-in hybrid with both plugs and a petrol tank: electric commute, occasional fuel-only drive."""
    rng = random.Random(rng_seed)
    now = now or datetime.now(UTC)
    vid = recorder.upsert_vehicle(conn, DEMO_VIN3, PHEV["name"], PHEV["model"], 13.0)
    conn.execute("UPDATE vehicles SET tank_capacity=45 WHERE id=?", (vid,))
    pricing.set_fuel_price(conn, vid, 1.80)
    _save_demo_car(conn, vid, DEMO_VIN3, PHEV["name"], PHEV["plate"], PHEV["model"], None,
                   {"fuel": {"car_type": "HYBRID"}}, now)
    profile.refresh(conn, vid, {"fuel": {"car_type": "HYBRID", "primary": {"engine_type": "ELECTRIC"},
                                     "secondary": {"engine_type": "GASOLINE"}}},
                    {"charging": "present", "fuelStatus": "present"}, {}, now.isoformat())
    soc, fuel, odo = PHEV["soc"], PHEV["fuel_pct"], 2400.0
    start = (now - timedelta(days=days)).replace(hour=6, minute=0, second=0, microsecond=0)
    pricing.record(conn, "fuel", 1.95, at=start.isoformat(), vehicle_id=vid)
    here, dest = HOME, WORK
    day = start
    while day < now:
        trips = 2 if day.weekday() < 5 else (1 if rng.random() < 0.65 else 0)
        for n in range(trips):
            hour = 8 if n == 0 else 17
            t = day.replace(hour=hour, minute=rng.randint(5, 40))
            if t >= now:
                break
            dist = round(rng.uniform(18, 38), 1)
            recorder.ingest(conn, vid, _trip_snap(t, soc=soc, fuel=fuel, odo=odo, lat=here[0], lon=here[1], address=here[2]))
            t2 = t + timedelta(minutes=6)
            recorder.ingest(conn, vid, _trip_snap(t2, soc=soc, fuel=fuel, odo=odo, lat=None, lon=None, address=None, moving=True))
            soc = max(12.0, soc - dist * rng.uniform(0.25, 0.36))
            fuel = max(8.0, fuel - dist * rng.uniform(0.065, 0.095))
            odo += dist
            t3 = t + timedelta(minutes=max(12, round(dist * 1.4)))
            recorder.ingest(conn, vid, _trip_snap(t3, soc=soc, fuel=fuel, odo=odo, lat=dest[0], lon=dest[1], address=dest[2]))
            here = dest
            dest = HOME if here is WORK else WORK
        if fuel < 22:
            # After the day's drives and before the nightly charge. Stamping this at 06:00 used to put it before
            # trips that were already written for later that day, so the chart jumped and the odometer ran backwards.
            fuel = 88.0
            recorder.ingest(conn, vid, _trip_snap(min(day.replace(hour=19, minute=0), now), soc=soc, fuel=fuel, odo=odo,
                                                   lat=HOME[0], lon=HOME[1], address=HOME[2]))
        if soc < 30:
            t = day.replace(hour=22, minute=0)
            recorder.ingest(conn, vid, {**_trip_snap(t, soc=soc, fuel=fuel, odo=odo, lat=HOME[0], lon=HOME[1], address=HOME[2]),
                                        "charging": True, "charge_state": "CHARGING", "charge_power_kw": 3.6,
                                        "charge_type": "AC", "plug_connected": True, "target_soc": 80})
            steps = 0
            while soc < 80 and steps < 12:
                soc += 6
                t += timedelta(minutes=20)
                recorder.ingest(conn, vid, {**_trip_snap(min(t, now), soc=soc, fuel=fuel, odo=odo, lat=HOME[0], lon=HOME[1], address=HOME[2]),
                                            "charging": True, "charge_state": "CHARGING", "charge_power_kw": 3.6,
                                            "charge_type": "AC", "plug_connected": True, "target_soc": 80})
                steps += 1
            recorder.ingest(conn, vid, {**_trip_snap(min(t, now), soc=soc, fuel=fuel, odo=odo, lat=HOME[0], lon=HOME[1], address=HOME[2]),
                                        "charge_state": "READY_FOR_CHARGING", "plug_connected": True})
            here = HOME
        day += timedelta(days=1)
    recorder.ingest(conn, vid, _trip_snap(now, soc=soc, fuel=fuel, odo=odo, lat=HOME[0], lon=HOME[1], address=HOME[2]))
    _seed_duplicate_trip(conn, vid, now)
    conn.commit()
    return vid


def seed_diesel(conn, days: int = 60, now: datetime | None = None, rng_seed: int = 31) -> int:
    """A diesel with no high-voltage parts: fuel level, range and consumption come from fuelStatus alone."""
    rng = random.Random(rng_seed)
    now = now or datetime.now(UTC)
    vid = recorder.upsert_vehicle(conn, DEMO_VIN4, DIESEL["name"], DIESEL["model"], None)
    conn.execute("UPDATE vehicles SET tank_capacity=55, fuel_unit='l' WHERE id=?", (vid,))
    pricing.set_fuel_price(conn, vid, 1.75)
    _save_demo_car(conn, vid, DEMO_VIN4, DIESEL["name"], DIESEL["plate"], DIESEL["model"], None,
                   {"fuel": {"car_type": "DIESEL"}}, now)
    profile.refresh(conn, vid, {"fuel": {"car_type": "DIESEL"}},
                    {"charging": "unsupported", "fuelStatus": "present"}, {}, now.isoformat())
    fuel, odo = DIESEL["fuel_pct"], 68400.0
    start = (now - timedelta(days=days)).replace(hour=6, minute=0, second=0, microsecond=0)
    pricing.record(conn, "fuel", 1.95, at=start.isoformat(), vehicle_id=vid)
    here, dest = HOME, WORK
    day = start
    while day < now:
        trips = 2 if day.weekday() < 5 else (1 if rng.random() < 0.7 else 0)
        for n in range(trips):
            hour = 7 if n == 0 else 16
            t = day.replace(hour=hour, minute=rng.randint(5, 50))
            if t >= now:
                break
            dist = round(rng.uniform(30, 95), 1)
            recorder.ingest(conn, vid, _trip_snap(t, soc=None, fuel=fuel, odo=odo, lat=here[0], lon=here[1], address=here[2]))
            recorder.ingest(conn, vid, _trip_snap(t + timedelta(minutes=8), soc=None, fuel=fuel, odo=odo,
                                                   lat=None, lon=None, address=None, moving=True))
            fuel = max(6.0, fuel - dist * rng.uniform(5.2, 6.4) / 55)
            odo += dist
            t3 = t + timedelta(minutes=max(18, round(dist * 0.9)))
            recorder.ingest(conn, vid, _trip_snap(t3, soc=None, fuel=fuel, odo=odo, lat=dest[0], lon=dest[1], address=dest[2]))
            here = dest
            dest = HOME if here is WORK else WORK
        if fuel < 18:
            # The same ordering rule as the PHEV: the refuel belongs after both of the day's drives, never in the
            # middle of them. At 06:00 it sorted before the 16:xx trip and produced a 92 % -> 16 % spike.
            fuel = 92.0
            recorder.ingest(conn, vid, _trip_snap(min(day.replace(hour=19, minute=0), now), soc=None, fuel=fuel, odo=odo,
                                                   lat=HOME[0], lon=HOME[1], address=HOME[2]))
        day += timedelta(days=1)
    recorder.ingest(conn, vid, _trip_snap(now, soc=None, fuel=fuel, odo=odo, lat=HOME[0], lon=HOME[1], address=HOME[2]))
    _seed_duplicate_trip(conn, vid, now)
    conn.commit()
    return vid

def seed_webhook(conn, box: SecretBox) -> None:
    """A webhook to look at on the Automation card. Disabled, so the demo sends nothing anywhere."""
    if not webhooks.listing(conn, box):
        hook, _secret = webhooks.create(conn, box, {"name": "Home Assistant (example)", "enabled": False,
                                           "url": "http://homeassistant.local:8123/api/webhook/skoda-mate",
                                           "events": ["charge.completed", "soc.low", "geofence.entered"]})
        # One failed test in its log, so the delivery log has something to show: the demo itself never sends one.
        at = datetime.now(UTC) - timedelta(hours=2)
        event = {"event": webhooks.TEST_EVENT, "at": at.isoformat(timespec="seconds"), "vehicle": None,
                 "data": {"message": "Test delivery from Škoda Mate"}}
        conn.execute("INSERT INTO webhook_deliveries(webhook_id,event,payload,status,attempts,next_at,last_error,created_at) "
                     "VALUES(?,?,?,?,?,?,?,?)", (hook["id"], event["event"], webhooks.body_of(event), "failed", 1,
                                                 at.timestamp(), str(webhooks.NO_CONNECTION), at.timestamp()))
        conn.commit()


def _seed_places(conn) -> None:
    """The four named places the demo drives between. Created before the first snapshot, so every row links."""
    places.upsert_home(conn, HOME[0], HOME[1], 180)
    have = {place["name"] for place in places.list_places(conn)}
    for place_name, coords, kind in (("Work", WORK, "work"), ("Shop", SHOP, "place"), ("Darmstadt", FAR, "place")):
        if place_name not in have:
            places.create(conn, {"name": place_name, "kind": kind, "lat": coords[0], "lon": coords[1], "radius_m": 150})


def _seed_duplicate_trip(conn, vid: int, now: datetime) -> None:
    """Store the newest finished trip of the last week a second time, ending one second later, so the data-quality card
    has a real, important finding. Same start and distance, different end: the quality check groups it, but the
    startup clean-up (`schema.dedupe_trips`, exact start and end only) leaves it alone. Unlike an open trip, it
    survives the live demo's first poll and a restart until the owner uses Fix or Mark as reviewed."""
    row = conn.execute("SELECT * FROM trips WHERE vehicle_id=? AND ended_at IS NOT NULL AND distance_km IS NOT NULL "
                       "AND started_at >= ? ORDER BY started_at DESC LIMIT 1",
                       (vid, (now - timedelta(days=6)).isoformat())).fetchone()
    if row is None:
        return
    copy = {k: v for k, v in dict(row).items() if k != "id"}
    copy["cloud_id"] = f"{row['cloud_id']}-copy"
    copy["ended_at"] = (datetime.fromisoformat(row["ended_at"]) + timedelta(seconds=1)).isoformat()
    conn.execute(f"INSERT INTO trips({', '.join(copy)}) VALUES({', '.join('?' * len(copy))})", tuple(copy.values()))


def seed(conn, days: int = 75, now: datetime | None = None, rng_seed: int = 7, vin: str = DEMO_VIN, name: str = "Demo Enyaq",
         plate: str = "F-DM 2026", model: str = "Enyaq 85", render_url: str | None = RENDER_URL) -> int:
    """Write believable history through the real recorder. Returns the vehicle id."""
    rng = random.Random(rng_seed)
    now = now or datetime.now(UTC)
    vid = recorder.upsert_vehicle(conn, vin, name, model, 77.0)
    # The demo shows a real Škoda render (1920×1080, transparent) instead of the drawn silhouette;
    # carView() scales it to fit, and if it cannot load, the silhouette shows as usual.
    store.save_sections(conn, vid, {"info": {"vin": vin, "name": name, "license_plate": plate, "render_url": render_url}},
                        now.isoformat())
    profile.refresh(conn, vid, {}, {"charging": "present", "fuelStatus": "unsupported"}, {}, now.isoformat())
    costs.save_tariff(conn, {"home_lat": HOME[0], "home_lon": HOME[1], "home_kwh": 0.28, "public_ac_kwh": 0.52,
                             "public_dc_kwh": 0.74, "currency": "EUR"})
    _seed_places(conn)
    soc, odo = 70.0, 9800.0
    start = (now - timedelta(days=days)).replace(hour=6, minute=0, second=0, microsecond=0)
    # An older price for the same kinds: the demo's past trips then show which price they really used. The startup
    # ensure() already put the defaults at EPOCH (before the demo existed); a 1970 row would only confuse the demo.
    for kind, old in (("home_kwh", 0.32), ("public_ac_kwh", 0.58), ("public_dc_kwh", 0.82)):
        conn.execute("DELETE FROM price_history WHERE kind=? AND vehicle_id IS NULL AND valid_from=?", (kind, pricing.EPOCH))
        pricing.record(conn, kind, old, at=start.isoformat())
    # Cheaper home times for the last three weeks (#94): the nightly charges since then (22:00 UTC, 23:00 in Berlin) are
    # split at 23:30, the older ones keep the plain home price.
    pricing.set_offpeak(conn, {"tz": "Europe/Berlin", "windows": [{"days": list(range(7)), "from": "23:30", "to": "06:00",
                                                                     "price": 0.18}]},
                        at=(now - timedelta(days=21)).replace(hour=0, minute=0, second=0, microsecond=0).isoformat())

    last: dict = {}  # the newest reading written: its time, its fields and the unrounded level behind its soc
    drain = random.Random(rng_seed + 1)  # its own stream, so trips and charges stay the same for a given seed
    scatter = random.Random(rng_seed + 2)  # likewise for the reported range

    def write(t, reading, level):
        km = round(reading["soc"] * KM_PER_PCT * (1 + scatter.uniform(-RANGE_NOISE, RANGE_NOISE)))
        recorder.ingest(conn, vid, {**reading, "range_km": km, "ts": t.isoformat()})
        last.update(t=t, reading=reading, level=level)

    def stand_until(until):
        """Repeat the newest reading every PARKED_EVERY up to `until` while the car stands still (never mid-drive or
        mid-charge, whose own readings are close enough). The battery drains meanwhile, as a parked car's does.

        It drains from the level of the last reading WRITTEN: the schedule may already have moved `soc` on for events
        after `now` that were never written (a 22:00 charge), and those must not leak into the history."""
        nonlocal soc
        if not last or last["reading"]["in_motion"] or last["reading"]["charging"]:
            return
        still = {k: v for k, v in last["reading"].items() if k != "park_captured_at"}
        per_hour = drain.uniform(*PARKED_DRAIN_PCT_PER_DAY) / 24
        level = last["level"]
        t = last["t"] + PARKED_EVERY
        while t < until:
            level -= per_hour
            write(t, {**still, "soc": round(level)}, level)
            t += PARKED_EVERY
        soc = level

    def snap(t, **kw):
        if t > now:  # a day's schedule can run past midnight: that is not history yet, the live demo continues
            return
        stand_until(t)
        # whole percent and whole km, exactly as the API (and the live DemoApi via vehicle_response) reports them
        base = {"soc": round(soc), "charging": False, "mileage_km": int(odo), "in_motion": False,
                "lat": HOME[0], "lon": HOME[1], "address": HOME[2], "locked": True, "plug_connected": False, "charge_state": None,
                "climate_state": "OFF", "climate_target": 21.0}
        base.update(kw)
        write(t, base, soc)

    def fast_charge(t):
        """A public DC stop in Darmstadt: readings every two minutes while the power tapers, then unplugged."""
        nonlocal soc
        at = {"lat": FAR[0], "lon": FAR[1], "address": FAR[2]}
        while soc < DC_TARGET:
            kw = next(power for below, power in DC_TAPER if soc < below)
            snap(t, charging=True, charge_state="CHARGING", charge_power_kw=kw, charge_type="DC", plug_connected=True,
                 target_soc=DC_TARGET, **at)
            soc = min(DC_TARGET, soc + kw * DC_STEP.total_seconds() / 3600 / 77 * 100 * 0.93)
            t += DC_STEP
        snap(t, charge_state="READY_FOR_CHARGING", plug_connected=False, **at)

    # One weekday-morning pre-heat in the last week, parked before the commute. It is written on that morning whether
    # or not the commute happens: tied to the random commute it could slip to a morning after `now` and vanish.
    preheat_day = (now - timedelta(days=2)).date()
    while preheat_day.weekday() >= 5:
        preheat_day -= timedelta(days=1)

    day = start
    here = HOME
    while day < now:
        wk = day.weekday() < 5
        t = day
        snap(t, lat=here[0], lon=here[1], address=here[2])
        if day.date() == preheat_day:  # 06:40-07:00, before the earliest commute (07:10); no rng, so the rest is unchanged
            for minute, state in ((40, "HEATING"), (50, "HEATING"), (60, "OFF")):
                snap(day.replace(hour=6) + timedelta(minutes=minute), climate_state=state, lat=here[0], lon=here[1],
                     address=here[2])
        if wk:  # commute
            for dest, back in ((WORK, False), (HOME, True)):
                if rng.random() < 0.08:
                    break
                km = round(rng.uniform(34, 41), 1)
                t0 = day.replace(hour=7, minute=rng.randint(10, 50)) if not back else day.replace(hour=17, minute=rng.randint(0, 50))
                snap(t0, lat=here[0], lon=here[1], address=here[2])
                snap(t0 + timedelta(minutes=8), in_motion=True, lat=None, lon=None, address=None)
                soc -= km * rng.uniform(0.27, 0.36)
                odo += km
                end = t0 + timedelta(minutes=round(km * 1.15))
                snap(t0 + timedelta(minutes=round(km * 0.6)), in_motion=True, lat=None, lon=None, address=None)
                snap(end, lat=dest[0], lon=dest[1], address=dest[2], park_captured_at=(end - timedelta(minutes=2)).isoformat())
                here = dest
        elif rng.random() < 0.8:  # weekend errand, sometimes far
            dest = rng.choice([SHOP, SHOP, FAR])
            km = round(rng.uniform(4, 12) if dest is SHOP else rng.uniform(55, 70), 1)
            t0 = day.replace(hour=rng.randint(9, 15), minute=rng.randint(0, 59))
            snap(t0, lat=here[0], lon=here[1], address=here[2])
            snap(t0 + timedelta(minutes=6), in_motion=True, lat=None, lon=None, address=None)
            soc -= km * rng.uniform(0.28, 0.4)
            odo += km
            end = t0 + timedelta(minutes=max(8, round(km * 1.3)))  # a short hop still arrives after the moving reading
            snap(end, lat=dest[0], lon=dest[1], address=dest[2])
            here = dest
            if dest is FAR and soc < DC_TARGET - 10:
                fast_charge(end + timedelta(minutes=4))
        # evening home charge when low
        if here is not HOME and soc < 35:
            here = HOME
        if soc < 45 or (day.weekday() == 6):
            t = day.replace(hour=22, minute=0)
            target = rng.choice([80, 80, 90])
            kind, kw = ("AC", 10.8)
            steps = 0
            while soc < target and steps < 40:
                snap(t, charging=True, charge_state="CHARGING", charge_power_kw=kw + rng.uniform(-0.3, 0.3), charge_type=kind,
                     plug_connected=True, target_soc=target, lat=HOME[0], lon=HOME[1], address=HOME[2])
                soc = min(target, soc + kw * 0.5 / 77 * 100 * 0.93)
                t += timedelta(minutes=30)
                steps += 1
            snap(t, charge_state="READY_FOR_CHARGING", plug_connected=True, lat=HOME[0], lon=HOME[1], address=HOME[2])
            here = HOME
        day += timedelta(days=1)
    stand_until(now)  # up to the moment the live demo takes over
    _seed_duplicate_trip(conn, vid, now)
    conn.commit()
    return vid
