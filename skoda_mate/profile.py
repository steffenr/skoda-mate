"""What the car can actually do, derived from the parts Mate already polls.

The official API does not expose a PHEV/HEV flag. `charging` exists for BEV and PHEV; `fuelStatus`
exists for combustion and hybrid cars. Their presence, plus `FuelStatus.carType` and the engine types,
classifies the car without a new request. The result is cached on `vehicles` so every page, export and
MQTT value reads the same answer.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from . import store

UNITS = ('l', 'kg', 'm3')
DRIVETRAINS = ('bev', 'phev', 'hev', 'ice', 'unknown')
FUEL_TYPES = ('petrol', 'diesel', 'cng', 'lpg')


@dataclass(frozen=True)
class VehicleProfile:
    drivetrain: str
    fuel_type: str | None
    fuel_unit: str | None
    has_battery: bool
    can_charge: bool
    has_fuel: bool
    confidence: str
    source: str
    seen_at: str | None


def _upper(value) -> str | None:
    return value.upper() if isinstance(value, str) else None


def _engines(sections: dict) -> list[dict]:
    fuel = sections.get('fuel') or {}
    return [e for e in (fuel.get('primary'), fuel.get('secondary')) if isinstance(e, dict)]


def _fuel_type(sections: dict) -> str | None:
    fuel = sections.get('fuel') or {}
    kinds = {_upper(fuel.get('car_type'))}
    kinds.update(_upper(e.get('engine_type')) for e in _engines(sections))
    # A plain hybrid's carType is HYBRID; its non-electric engine names the fuel.
    for value, kind in (('DIESEL', 'diesel'), ('CNG', 'cng'), ('LPG', 'lpg'), ('GASOLINE', 'petrol')):
        if value in kinds:
            return kind
    return None


def _is_hybrid(sections: dict, part_state: dict) -> bool:
    fuel = sections.get('fuel') or {}
    if _upper(fuel.get('car_type')) == 'HYBRID':
        return True
    return any(_upper(e.get('engine_type')) == 'ELECTRIC' for e in _engines(sections))


def _unit(fuel_type: str | None, override: str | None) -> str | None:
    if override in UNITS:
        return override
    if fuel_type == 'cng':
        return 'kg'
    return 'l' if fuel_type else None


def _flags(drivetrain: str) -> tuple[bool, bool, bool]:
    return {
        'bev': (True, True, False),
        'phev': (True, True, True),
        'hev': (True, False, True),
        'ice': (False, False, True),
    }.get(drivetrain, (False, False, False))


def _profile(drivetrain: str, fuel_type: str | None, unit_override: str | None, confidence: str,
             source: str, at: str | None) -> VehicleProfile:
    has_battery, can_charge, has_fuel = _flags(drivetrain)
    fuel_type = fuel_type if has_fuel else None
    return VehicleProfile(drivetrain, fuel_type, _unit(fuel_type, unit_override), has_battery,
                          can_charge, has_fuel, confidence, source, at)


def derive(sections: dict, part_state: dict[str, str], snapshot: dict, previous: VehicleProfile | None = None,
           fuel_unit: str | None = None, at: str | None = None) -> VehicleProfile:
    """Classify one reading. Only `present` and `unsupported` are evidence for a part.

    `missing`, `disabled` and `unavailable` are transient: they keep the previous drivetrain and
    lower confidence, so a fuelStatus that is briefly off does not turn a PHEV into a BEV.
    """
    ch = part_state.get('charging')
    fuel = part_state.get('fuelStatus')
    ch_present, ch_unsupported = ch == 'present', ch == 'unsupported'
    fuel_present, fuel_unsupported = fuel == 'present', fuel == 'unsupported'
    ch_known = ch in ('present', 'unsupported')
    fuel_known = fuel in ('present', 'unsupported')
    hybrid = _is_hybrid(sections, part_state)
    ftype = _fuel_type(sections)

    if ch_present and fuel_present:
        drivetrain = 'phev'
    elif ch_present and fuel_unsupported:
        drivetrain = 'bev'
    elif fuel_present and ch_unsupported:
        drivetrain = 'hev' if hybrid else 'ice'
    elif fuel_present and not ch_present:
        # With the charging part merely disabled this poll, a known PHEV stays a PHEV.
        drivetrain = 'phev' if previous and previous.can_charge else ('hev' if hybrid else 'ice')
    elif ch_present and not fuel_present:
        drivetrain = 'phev' if previous and previous.has_fuel else 'bev'
    else:
        drivetrain = None

    if drivetrain is None:
        if previous is not None:
            return replace(previous, fuel_type=previous.fuel_type if previous.has_fuel else None,
                           fuel_unit=_unit(previous.fuel_type, fuel_unit) if previous.has_fuel else None,
                           confidence='partial', source=previous.source, seen_at=at)
        return _profile('unknown', None, fuel_unit, 'unknown', 'api', at)

    if ftype is None and previous is not None and previous.has_fuel:
        ftype = previous.fuel_type  # a fuelStatus that is briefly off must not lose the known fuel
    confidence = 'known' if (ch_known and fuel_known) else 'partial'
    return _profile(drivetrain, ftype, fuel_unit, confidence, 'api', at)


def _row_profile(row, source: str) -> VehicleProfile:
    drivetrain = row['drivetrain'] or 'unknown'
    has_battery, can_charge, has_fuel = _flags(drivetrain)
    ftype = row['fuel_type'] if has_fuel else None
    return VehicleProfile(drivetrain, ftype, _unit(ftype, row['fuel_unit']),
                          has_battery, can_charge, has_fuel,
                          row['profile_confidence'] or 'unknown', source, row['profile_seen_at'])


def _from_sections(conn, row, at: str | None, source: str) -> VehicleProfile:
    sections = store.load_sections(conn, row['id'])
    states = {part: ('present' if sections.get(part) is not None else 'missing')
              for part in ('charging', 'fuel')}
    states['fuelStatus'] = states.pop('fuel')
    snap = conn.execute('SELECT * FROM snapshots WHERE vehicle_id=? ORDER BY id DESC LIMIT 1', (row['id'],)).fetchone()
    p = derive(sections, states, dict(snap) if snap else {}, previous=None, fuel_unit=row['fuel_unit'], at=at)
    return replace(p, source=source)


def _write(conn, vid: int, p: VehicleProfile) -> None:
    conn.execute('UPDATE vehicles SET drivetrain=?, fuel_type=?, profile_confidence=?, profile_seen_at=? WHERE id=?',
                 (p.drivetrain, p.fuel_type, p.confidence, p.seen_at, vid))


def refresh(conn, vid: int, sections: dict, part_state: dict[str, str], snapshot: dict, at: str) -> VehicleProfile:
    """Derive from a fresh poll and cache it. Writes without committing (the poller commits)."""
    row = conn.execute('SELECT * FROM vehicles WHERE id=?', (vid,)).fetchone()
    previous = _row_profile(row, 'cache') if row and row['drivetrain'] else None
    override = row['fuel_unit'] if row else None
    p = derive(sections, part_state, snapshot, previous=previous, fuel_unit=override, at=at)
    _write(conn, vid, p)
    return p


def load(conn, vid: int) -> VehicleProfile:
    row = conn.execute('SELECT * FROM vehicles WHERE id=?', (vid,)).fetchone()
    if row is None:
        return _profile('unknown', None, None, 'unknown', 'cache', None)
    if row['drivetrain']:
        return _row_profile(row, 'cache')
    at = row['profile_seen_at'] or None
    return _from_sections(conn, row, at, 'backfill')


def backfill(conn) -> int:
    """Fill cached profiles for cars that have sections but no profile yet. Returns how many."""
    n = 0
    for row in conn.execute('SELECT * FROM vehicles WHERE drivetrain IS NULL').fetchall():
        p = _from_sections(conn, row, row['profile_seen_at'] or None, 'backfill')
        if p.drivetrain == 'unknown':
            continue
        _write(conn, row['id'], p)
        n += 1
    return n


def as_dict(p: VehicleProfile) -> dict:
    return asdict(p)
