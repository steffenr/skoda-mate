import pytest

from skoda_mate import commands as c

from .fixtures import BEV


def test_no_lock_honk_or_wakeup_commands_exist():
    assert not {"lock", "unlock", "honk_flash", "flash", "wakeup"} & set(c.COMMANDS)  # not in the official API


def test_wake_up_is_the_charge_mode_command_with_the_cars_own_mode():
    """No wake-up endpoint exists: the workaround re-sends what the car has, so it changes nothing."""
    assert c.COMMANDS["wake_up"]["op"] == "setChargeMode"
    ch = {"settings": {"preferred_mode": "TIMER", "available_modes": ["MANUAL", "TIMER"]}}
    assert c.build("wake_up", None, charging=ch) == ("setChargeMode", {"chargeMode": "TIMER"}, {})
    assert c.build("wake_up", {"mode": "MANUAL"}, charging=ch)[1] == {"chargeMode": "TIMER"}  # a mode passed in is ignored
    for bad in (None, {}, {"settings": {"preferred_mode": None}}, {"settings": {"preferred_mode": "TURBO"}},
                {"settings": {"preferred_mode": "TIMER", "available_modes": ["MANUAL"]}}):
        with pytest.raises(c.CommandError):
            c.build("wake_up", None, charging=bad)


def test_simple_bodies():
    assert c.build("start_charging", None) == ("startCharging", None, {})
    assert c.build("set_charge_limit", {"percent": "80"}) == ("setChargingLimit", {"targetStateOfChargeInPercent": 80}, {})
    assert c.build("set_charge_mode", {"mode": "timer"})[1] == {"chargeMode": "TIMER"}
    op, body, _ = c.build("start_climate", {"temperature": 21.3, "without_external_power": True})
    assert op == "startAirConditioning" and body == {"targetTemperature": {"value": 21.5, "unit": "CELSIUS"},
                                                     "airConditioningWithoutExternalPower": True}
    assert c.build("stop_ventilation", {})[0] == "stopActiveVentilation"


@pytest.mark.parametrize("name,params", [
    ("set_charge_limit", {}), ("set_charge_limit", {"percent": 0}), ("set_charge_limit", {"percent": 101}),
    ("set_charge_limit", {"percent": 49}), ("set_charge_limit", {"percent": 10 ** 400}),
    ("set_charge_limit", {"percent": "abc"}), ("set_charge_mode", {"mode": "TURBO"}),
    ("set_charge_current", {"ampere": 10 ** 400}),
    ("start_climate", {}), ("start_climate", {"temperature": 5}), ("start_climate", {"temperature": 99}),
    ("start_climate", {"temperature": 21, "without_external_power": "false"}),  # any text used to count as yes
    ("nonsense", {})])
def test_bad_parameters_are_rejected_before_anything_is_sent(name, params):
    with pytest.raises(c.CommandError):
        c.build(name, params)


def test_a_parameter_the_command_does_not_have_is_refused_by_name():
    c.check_params("start_climate", {"temperature": 21, "without_external_power": True})
    c.check_params("stop_charging", {})
    with pytest.raises(c.CommandError, match="'temprature'.*temperature, without_external_power"):
        c.check_params("start_climate", {"temprature": 21})
    with pytest.raises(c.CommandError, match="takes no parameters"):
        c.check_params("stop_charging", {"percent": 80})


def test_aux_heating_needs_spin_and_validates():
    with pytest.raises(c.CommandError, match="S-PIN"):
        c.build("start_aux_heating", {"temperature": 21})
    op, body, _ = c.build("start_aux_heating", {"temperature": 22, "duration_min": 30, "mode": "heating"}, spin="1234")
    assert op == "startAuxiliaryHeating"
    assert body == {"spin": "1234", "targetTemperature": {"value": 22.0, "unit": "CELSIUS"}, "durationInSeconds": 1800,
                    "startMode": "HEATING"}
    assert c.build("start_aux_heating", {}, spin="1234")[1] == {"spin": "1234"}
    for bad in ({"duration_min": 2}, {"duration_min": 90}, {"mode": "BAKE"}):
        with pytest.raises(c.CommandError):
            c.build("start_aux_heating", bad, spin="1234")


def test_aux_heating_fields_the_car_does_not_list_are_refused_before_sending():
    ops = ["startAuxiliaryHeating"]
    listed = {"startAuxiliaryHeating": ["targetTemperature"]}
    c.check_supported("start_aux_heating", ops, {"temperature": 22, "duration_min": 30}, listed)
    with pytest.raises(c.CommandError, match="choose between heating and ventilation"):
        c.check_supported("start_aux_heating", ops, {"mode": "HEATING"}, listed)
    with pytest.raises(c.CommandError, match="target temperature"):
        c.check_supported("start_aux_heating", ops, {"temperature": 22}, {"startAuxiliaryHeating": []})
    c.check_supported("start_aux_heating", ops, {"temperature": "", "mode": None}, {"startAuxiliaryHeating": []})  # left out
    # no list reported for the operation: unknown, so the API decides
    c.check_supported("start_aux_heating", ops, {"temperature": 22, "mode": "HEATING"}, {})
    c.check_supported("start_aux_heating", ops, {"temperature": 22, "mode": "HEATING"}, None)


def test_the_cars_requires_spin_decides_the_aux_heating_body():
    # API 1.3.0: the operation says whether its request needs the S-PIN
    assert c.build("start_aux_heating", {}, spin="1234", operation_spin={"startAuxiliaryHeating": True})[1] == {"spin": "1234"}
    assert c.build("start_aux_heating", {}, operation_spin={"startAuxiliaryHeating": False})[1] == {}
    with pytest.raises(c.CommandError, match="S-PIN"):
        c.build("start_aux_heating", {}, operation_spin={"startAuxiliaryHeating": True})
    # a cached payload from before 1.3.0 carries no flag: Mate keeps its own requirement instead of sending a body the
    # car may reject with 422
    assert c.build("start_aux_heating", {}, spin="1234", operation_spin={})[1] == {"spin": "1234"}
    with pytest.raises(c.CommandError, match="S-PIN"):
        c.build("start_aux_heating", {}, operation_spin={})


def test_charge_current_takes_exactly_one_of_its_two_fields():
    assert c.build("set_charge_current", {"current": "reduced"}) == ("setChargingCurrent", {"chargingCurrent": "REDUCED"}, {})
    assert c.build("set_charge_current", {"ampere": "10"}) == ("setChargingCurrent", {"maxChargingCurrentAmpere": 10}, {})
    for bad in ({}, {"current": "MAXIMUM", "ampere": 10}, {"current": "TURBO"}, {"ampere": 7}, {"ampere": "x"}, {"ampere": "10.5"}):
        with pytest.raises(c.CommandError):
            c.build("set_charge_current", bad)


def test_charge_current_support_follows_the_one_field_the_car_lists():
    ops = ["setChargingCurrent"]
    c.check_supported("set_charge_current", ops, {"current": "MAXIMUM"}, {"setChargingCurrent": ["chargingCurrent"]})
    c.check_supported("set_charge_current", ops, {"ampere": 10}, {"setChargingCurrent": ["maxChargingCurrentAmpere"]})
    with pytest.raises(c.CommandError, match="accepts chargingCurrent"):
        c.check_supported("set_charge_current", ops, {"ampere": 10}, {"setChargingCurrent": ["chargingCurrent"]})
    # API 1.3.0: the list stays empty while the car's charging settings cannot be retrieved. That is "retry later",
    # not "supports none" (as it means for the auxiliary heater): the body needs exactly one of the fields.
    with pytest.raises(c.CommandError, match="Retry later"):
        c.check_supported("set_charge_current", ops, {"current": "MAXIMUM"}, {"setChargingCurrent": []})
    # no list reported at all: unknown, so the API decides
    c.check_supported("set_charge_current", ops, {"current": "MAXIMUM"}, {})
    c.check_supported("set_charge_current", ops, {"current": "MAXIMUM"}, None)
    with pytest.raises(c.CommandError, match="does not support"):
        c.check_supported("set_charge_current", ["startCharging"], {"current": "MAXIMUM"}, None)


def test_support_check_uses_the_cars_operation_list():
    ops = ["startCharging", "stopCharging"]
    c.check_supported("start_charging", ops)
    with pytest.raises(c.CommandError, match="does not support"):
        c.check_supported("start_climate", ops)
    c.check_supported("start_climate", None)  # unknown list: let the API decide (it answers 422 if unsupported)
    with pytest.raises(c.CommandError):
        c.check_supported("unlock", ops)


def raw():
    return BEV["vehicle"]["chargingProfiles"]


def test_profile_update_edits_a_copy_of_the_cars_profile():
    op, body, args = c.build("update_charging_profile", {"profile_id": 7, "target_soc": 70, "max_current": "reduced",
                                                         "auto_unlock": "permanent", "min_soc_enabled": False}, raw_profiles=raw())
    assert op == "updateChargingProfile" and args == {"id": 7}
    assert body["id"] == 7 and body["name"] == "Home"
    assert body["settings"]["targetStateOfChargeInPercent"] == 70 and body["settings"]["maxChargingCurrent"] == "REDUCED"
    assert body["settings"]["autoUnlockPlugWhenCharged"] == "PERMANENT"
    assert body["settings"]["minBatteryStateOfCharge"] == {"enabled": False, "minimumBatteryStateOfChargeInPercent": 20}
    assert body["preferredChargingTimes"] == raw()["profiles"][0]["preferredChargingTimes"]  # untouched parts survive
    assert raw()["profiles"][0]["settings"]["targetStateOfChargeInPercent"] == 90  # the original is not mutated


def test_profile_times_and_timers():
    _, body, _ = c.build("update_charging_profile", {
        "profile_id": 7,
        "charging_times": [{"id": 1, "enabled": True, "start": "21:00", "end": "05:30"}],
        "timers": [{"id": 1, "enabled": True, "type": "recurring", "time": "06:45", "recurring_on": ["monday", "friday"]},
                   {"id": 2, "enabled": False, "type": "ONE_OFF", "time": "08:00", "one_off_day": "sunday"}]}, raw_profiles=raw())
    assert body["preferredChargingTimes"] == [{"id": 1, "enabled": True, "startTime": "21:00", "endTime": "05:30"}]
    assert body["timers"][0] == {"id": 1, "enabled": True, "type": "RECURRING", "time": "06:45",
                                 "recurringOn": ["MONDAY", "FRIDAY"]}
    assert body["timers"][1]["oneOffDay"] == "SUNDAY"


@pytest.mark.parametrize("params", [
    {}, {"profile_id": 99}, {"profile_id": "x"}, {"profile_id": 7, "target_soc": 500}, {"profile_id": 7, "max_current": "LOTS"},
    {"profile_id": 7, "auto_unlock": "SOMETIMES"}, {"profile_id": 7, "name": "  "},
    {"profile_id": 7, "charging_times": [{"id": 1, "start": "25:00", "end": "05:00"}]},
    {"profile_id": 7, "timers": [{"id": 1, "type": "WEEKLY"}]},
    {"profile_id": 7, "timers": [{"id": 1, "type": "RECURRING", "recurring_on": ["FUNDAY"]}]}])
def test_profile_validation(params):
    with pytest.raises(c.CommandError):
        c.build("update_charging_profile", params, raw_profiles=raw())


def test_catalogue_marks_support():
    cat = {x["name"]: x for x in c.catalogue(["startCharging"])}
    assert cat["start_charging"]["supported"] is True and cat["start_climate"]["supported"] is False
    assert cat["start_aux_heating"]["needs_spin"] is True
    assert all(x["supported"] is None for x in c.catalogue(None))
    cat = {x["name"]: x for x in c.catalogue(["setChargingCurrent"], operation_spin={"setChargingCurrent": False})}
    assert cat["set_charge_current"]["supported"] is True and cat["set_charge_current"]["needs_spin"] is False
    # no flag from the car (API before 1.3.0): Mate keeps its own answer for the auxiliary heater
    assert {x["name"]: x for x in c.catalogue(["startAuxiliaryHeating"], operation_spin={})}["start_aux_heating"]["needs_spin"] is True
