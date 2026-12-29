"""Remote commands the official API offers, with parameter validation and request-body building.

Only what the contract (v1.3.0) defines exists here. In particular there is NO lock/unlock, honk or wake-up:
the dashboard must not pretend otherwise. `wake_up` is a workaround, not an endpoint: it sends the charge mode the car
already has, which changes nothing but has to reach the car, so the car usually reports within a minute. A car may support only a subset; `vehicle.operations` says which,
and `check_supported()` enforces it before a request (and a quota slot) is spent.
"""
from __future__ import annotations

import copy
import re

from . import messages

CHARGE_MODES = ("MANUAL", "TIMER", "TIMER_CHARGING_WITH_CLIMATISATION", "PREFERRED_CHARGING_TIMES",
                "ONLY_OWN_CURRENT", "IMMEDIATE_DISCHARGING", "HOME_STORAGE_CHARGING")
CHARGE_LIMIT_RANGE = (50, 100)  # percent; the same for the Control page, the JSON API and MQTT
DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class CommandError(ValueError):
    """Bad parameters or unsupported operation: nothing was sent."""


# command name -> (operationId, label, group, needs_spin)
COMMANDS: dict[str, dict] = {
    "start_charging": {"op": "startCharging", "label": "Start charging", "group": "charging"},
    "stop_charging": {"op": "stopCharging", "label": "Stop charging", "group": "charging"},
    "set_charge_limit": {"op": "setChargingLimit", "label": "Set charge limit", "group": "charging",
                         "params": {"percent": "int 50-100 (cars usually accept steps of 10)"}},
    "set_charge_mode": {"op": "setChargeMode", "label": "Set charge mode", "group": "charging",
                        "params": {"mode": "one of " + ", ".join(CHARGE_MODES)}},
    # API 1.3.0: exactly one of the two fields, whichever the car lists in its vehicleDependentParameters
    "set_charge_current": {"op": "setChargingCurrent", "label": "Set the charging current", "group": "charging",
                           "params": {"current": "REDUCED|MAXIMUM", "ampere": "5|10|13|32"}},
    # Until Škoda offers a real wake-up: the charge mode the car reported, sent again (see the module docstring).
    "wake_up": {"op": "setChargeMode", "label": "Wake up car", "group": "charging"},
    "update_charging_profile": {"op": "updateChargingProfile", "label": "Update charging profile", "group": "charging",
                                "params": {"profile_id": "int", "name": "str?", "target_soc": "int?",
                                           "max_current": "REDUCED|MAXIMUM?", "auto_unlock": "PERMANENT|OFF?",
                                           "min_soc_enabled": "bool?", "min_soc": "int?",
                                           "charging_times": "[{id,enabled,start,end}]?", "timers": "[...]?"}},
    "start_climate": {"op": "startAirConditioning", "label": "Start climate", "group": "climate",
                      "params": {"temperature": "number 15.5-30 °C", "without_external_power": "bool?"}},
    "stop_climate": {"op": "stopAirConditioning", "label": "Stop climate", "group": "climate"},
    "start_aux_heating": {"op": "startAuxiliaryHeating", "label": "Start auxiliary heating", "group": "climate",
                          "needs_spin": True,
                          "params": {"temperature": "number?", "duration_min": "int 5-60?", "mode": "HEATING|VENTILATION?"}},
    "stop_aux_heating": {"op": "stopAuxiliaryHeating", "label": "Stop auxiliary heating", "group": "climate"},
    "start_ventilation": {"op": "startActiveVentilation", "label": "Start ventilation", "group": "climate"},
    "stop_ventilation": {"op": "stopActiveVentilation", "label": "Stop ventilation", "group": "climate"},
}


def check_params(name: str, params: dict) -> None:
    """Refuse a parameter the command does not have. Ignoring it would send something else than was asked for: a
    mistyped `temperature` would start the climate at the default one. Only MQTT asks for this, so the text is English."""
    known = COMMANDS.get(name, {}).get("params", {})
    unknown = next((key for key in params if key not in known), None)
    if unknown is not None:
        hint = f"it takes {', '.join(known)}" if known else "it takes no parameters"
        raise CommandError(f"unknown parameter '{unknown[:40]}' for {name}: {hint}")


def _num(params: dict, key: str, lo: float, hi: float) -> float:
    v = params.get(key)
    if v is None or v == "":
        raise CommandError(messages.CMD_REQUIRED(key=key))
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):  # OverflowError: a JSON integer too long for a float
        raise CommandError(messages.CMD_NUMBER(key=key)) from None
    if not lo <= f <= hi:
        raise CommandError(messages.CMD_RANGE(key=key, lo=lo, hi=hi))
    return f


def _opt_num(params: dict, key: str, lo: float, hi: float) -> float | None:
    """A number the caller may leave out (None then), as opposed to one the operation needs."""
    return None if params.get(key) in (None, "") else _num(params, key, lo, hi)


# command parameter -> the request body field whose support depends on the car (API 1.2.0 `vehicleDependentParameters`)
VEHICLE_DEPENDENT = {"start_aux_heating": {"temperature": ("targetTemperature", messages.CMD_AUX_TEMPERATURE_UNSUPPORTED),
                                           "mode": ("startMode", messages.CMD_AUX_MODE_UNSUPPORTED)}}


def spin_required(name: str, operation_spin: dict[str, bool] | None = None) -> bool:
    """Whether this car's `requiresSpin` says the command needs the S-PIN. A cached payload from before API 1.3.0
    carries no flag for the operation, so Mate keeps its own requirement rather than sending a body that may draw 422."""
    reported = (operation_spin or {}).get(COMMANDS[name]["op"])
    return bool(COMMANDS[name].get("needs_spin")) if reported is None else reported


def _current_field(params: dict) -> tuple[str, str | int]:
    """API 1.3.0 `setChargingCurrent` takes exactly one of `chargingCurrent` (REDUCED/MAXIMUM) or
    `maxChargingCurrentAmpere`. -> (the field, its value)."""
    cur, amp = params.get("current"), params.get("ampere")
    if (cur in (None, "")) == (amp in (None, "")):
        raise CommandError(messages.CMD_CHARGING_CURRENT_ONE)
    if cur not in (None, ""):
        mode = str(cur).upper()
        if mode not in ("REDUCED", "MAXIMUM"):
            raise CommandError(messages.CMD_CHARGING_CURRENT)
        return "chargingCurrent", mode
    try:
        ampere = float(amp)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        raise CommandError(messages.CMD_CHARGING_CURRENT_AMPERE) from None
    if ampere not in (5, 10, 13, 32):
        raise CommandError(messages.CMD_CHARGING_CURRENT_AMPERE)
    return "maxChargingCurrentAmpere", int(ampere)


def check_supported(name: str, operations: list[str] | None, params: dict | None = None,
                    operation_params: dict[str, list[str]] | None = None) -> None:
    """Refuse before a request is spent: an operation the car lacks, or a vehicle-dependent field it does not list.

    Škoda answers the second with 422 `operation-not-supported`. A car that reported no list for the operation (older
    data, or an API before 1.2.0) is not refused: its support is unknown, not absent."""
    spec = COMMANDS.get(name)
    if spec is None:
        raise CommandError(messages.CMD_UNKNOWN(name=name))
    if operations is not None and spec["op"] not in operations:
        raise CommandError(messages.CMD_NOT_SUPPORTED)
    listed = (operation_params or {}).get(spec["op"])
    if name == "set_charge_current":
        field, _ = _current_field(params or {})
        if listed is None:
            return
        if not listed:
            # API 1.3.0: the list stays empty while the car's charging settings cannot be retrieved. That is
            # "retry later", not "supports none" as an empty list means for the auxiliary heater.
            raise CommandError(messages.CMD_CHARGING_CURRENT_UNKNOWN)
        if field not in listed:
            raise CommandError(messages.CMD_CHARGING_CURRENT_UNSUPPORTED(field=field, listed=", ".join(listed)))
        return
    if listed is None:
        return
    for param, (field, message) in VEHICLE_DEPENDENT.get(name, {}).items():
        if (params or {}).get(param) not in (None, "") and field not in listed:
            raise CommandError(message)


def build(name: str, params: dict | None, *, spin: str = "", raw_profiles: dict | None = None,
          charging: dict | None = None, operation_spin: dict[str, bool] | None = None) -> tuple[str, dict | None, dict]:
    """-> (operationId, JSON body or None, path args). Raises CommandError on bad input. `charging` is the last
    charging section (normalise), whose charge mode `wake_up` sends again."""
    params = params or {}
    spec = COMMANDS.get(name)
    if spec is None:
        raise CommandError(messages.CMD_UNKNOWN(name=name))
    op = spec["op"]

    if name == "set_charge_limit":
        pct = _num(params, "percent", *CHARGE_LIMIT_RANGE)
        return op, {"targetStateOfChargeInPercent": int(pct)}, {}
    if name == "set_charge_mode":
        mode = str(params.get("mode", "")).upper()
        if mode not in CHARGE_MODES:
            raise CommandError(messages.CMD_CHARGE_MODE(choices=", ".join(CHARGE_MODES)))
        return op, {"chargeMode": mode}, {}
    if name == "set_charge_current":
        field, value = _current_field(params)
        return op, {field: value}, {}
    if name == "wake_up":
        settings = (charging or {}).get("settings") or {}
        current, available = settings.get("preferred_mode"), settings.get("available_modes") or []
        if current not in CHARGE_MODES or (available and current not in available):
            raise CommandError(messages.CMD_WAKE_NO_MODE)
        return op, {"chargeMode": current}, {}
    if name == "start_climate":
        t = _num(params, "temperature", 15.5, 30)
        body: dict = {"targetTemperature": {"value": round(t * 2) / 2, "unit": "CELSIUS"}}
        battery = params.get("without_external_power")
        if battery is not None:
            if battery not in (True, False):  # the text "false" (a template in an automation) must not count as yes
                raise CommandError(messages.SETTING_CHOICE(key="without_external_power", choices="true, false"))
            body["airConditioningWithoutExternalPower"] = bool(battery)
        return op, body, {}
    if name == "start_aux_heating":
        needs = spin_required(name, operation_spin)
        if needs and not spin:
            raise CommandError(messages.CMD_NEEDS_SPIN)
        body = {"spin": spin} if needs else {}
        temp = _opt_num(params, "temperature", 15.5, 30)
        if temp is not None:
            body["targetTemperature"] = {"value": round(temp * 2) / 2, "unit": "CELSIUS"}
        d = _opt_num(params, "duration_min", 5, 60)
        if d is not None:
            body["durationInSeconds"] = int(d) * 60
        if params.get("mode"):
            mode = str(params["mode"]).upper()
            if mode not in ("HEATING", "VENTILATION"):
                raise CommandError(messages.CMD_AUX_MODE)
            body["startMode"] = mode
        return op, body, {}
    if name == "update_charging_profile":
        return op, *_profile_body(params, raw_profiles)
    return op, None, {}


def _profile_body(params: dict, raw_profiles: dict | None) -> tuple[dict, dict]:
    """The API takes the whole profile, so edit a copy of the last one the car reported."""
    pid = params.get("profile_id")
    if pid is None:
        raise CommandError(messages.CMD_PROFILE_REQUIRED)
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        raise CommandError(messages.CMD_PROFILE_INTEGER) from None
    current = next((p for p in (raw_profiles or {}).get("profiles", []) if p.get("id") == pid), None)
    if current is None:
        raise CommandError(messages.CMD_PROFILE_UNKNOWN)
    p = copy.deepcopy(current)
    s = p.setdefault("settings", {})
    if params.get("name") is not None:
        name = str(params["name"]).strip()
        if not name:
            raise CommandError(messages.CMD_NAME_EMPTY)
        p["name"] = name[:60]
    t = _opt_num(params, "target_soc", 1, 100)
    if t is not None:
        s["targetStateOfChargeInPercent"] = int(t)
    if params.get("max_current") is not None:
        if str(params["max_current"]).upper() not in ("REDUCED", "MAXIMUM"):
            raise CommandError(messages.CMD_MAX_CURRENT)
        s["maxChargingCurrent"] = str(params["max_current"]).upper()
    if params.get("auto_unlock") is not None:
        if str(params["auto_unlock"]).upper() not in ("PERMANENT", "OFF"):
            raise CommandError(messages.CMD_AUTO_UNLOCK)
        s["autoUnlockPlugWhenCharged"] = str(params["auto_unlock"]).upper()
    if params.get("min_soc_enabled") is not None or params.get("min_soc") is not None:
        m = s.setdefault("minBatteryStateOfCharge", {})
        if params.get("min_soc_enabled") is not None:
            m["enabled"] = bool(params["min_soc_enabled"])
        ms = _opt_num(params, "min_soc", 1, 100)
        if ms is not None:
            m["minimumBatteryStateOfChargeInPercent"] = int(ms)
    if params.get("charging_times") is not None:
        times = []
        for t_ in params["charging_times"]:
            st, en = str(t_.get("start", "")), str(t_.get("end", ""))
            if not (HHMM.match(st) and HHMM.match(en)):
                raise CommandError(messages.CMD_CHARGING_TIMES)
            times.append({"id": int(t_["id"]), "enabled": bool(t_.get("enabled", True)), "startTime": st, "endTime": en})
        p["preferredChargingTimes"] = times
    if params.get("timers") is not None:
        timers = []
        for t_ in params["timers"]:
            tm = t_.get("time")
            if tm is not None and not HHMM.match(str(tm)):
                raise CommandError(messages.CMD_TIMER_TIME)
            typ = str(t_.get("type", "")).upper()
            if typ not in ("ONE_OFF", "RECURRING"):
                raise CommandError(messages.CMD_TIMER_TYPE)
            days = [str(d).upper() for d in (t_.get("recurring_on") or [])]
            if any(d not in DAYS for d in days):
                raise CommandError(messages.CMD_TIMER_DAYS)
            one = t_.get("one_off_day")
            if one is not None and str(one).upper() not in DAYS:
                raise CommandError(messages.CMD_ONE_OFF_DAY)
            timer = {"id": int(t_["id"]), "enabled": bool(t_.get("enabled", True)), "type": typ}
            if tm is not None:
                timer["time"] = str(tm)
            if one is not None:
                timer["oneOffDay"] = str(one).upper()
            if days:
                timer["recurringOn"] = days
            timers.append(timer)
        p["timers"] = timers
    return p, {"id": pid}


def catalogue(operations: list[str] | None, operation_spin: dict[str, bool] | None = None) -> list[dict]:
    """For the UI: every command with whether this car supports it, and whether it needs the S-PIN."""
    out = []
    for name, spec in COMMANDS.items():
        out.append({"name": name, "label": spec["label"], "group": spec["group"],
                    "params": spec.get("params", {}), "needs_spin": spin_required(name, operation_spin),
                    "supported": None if operations is None else spec["op"] in operations})
    return out
