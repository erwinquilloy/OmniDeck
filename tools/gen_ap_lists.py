#!/usr/bin/env python3
"""Make the ArduCopter and Rover PARAMS lists (cplist.lua, rplist.lua) for every target.

    python tools/gen_ap_lists.py <ArduCopter apm.pdef.json> <Rover apm.pdef.json>

The json files come from ArduPilot's param_parse.py (--vehicle ArduCopter / Rover --format json) at
the tags Copter-4.7.3 / Rover-4.7.3. Every name below must exist there; a range given here must sit
inside ArduPilot's own range, and an option list must have one name per value ArduPilot lists.
Rows: (group, name, label, unit, min, max, step, decimals, options "a|b|c" for 0, 1, 2 ..., extra)
extra: "bits" = ARMING_SKIPCHK editor, "fl" = may be changed in flight."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, '..')
TARGETS = [os.path.join(REPO, 'targets', 'edgetx', 'WIDGETS', 'OmniDeck'),
           os.path.join(REPO, 'targets', 'ethos', 'x20'), os.path.join(REPO, 'targets', 'ethos', 'x18')]

FS_COPTER = 'Disabled|RTL|(unused)|Land|SmartRTL/RTL|SmartRTL/Land|Land start/RTL|Brake/Land'
BATT_COPTER = 'Warn only|Land|RTL|SmartRTL/RTL|SmartRTL/Land|Terminate|Land start/RTL|Brake/Land'
COPTER = [
    ('FLIGHT', 'ATC_ANGLE_MAX', 'Max lean angle', 'deg', 10, 80, 1, 0),
    ('FLIGHT', 'LOIT_SPEED_MS', 'Loiter speed', 'm/s', 0.2, 35, 0.5, 1),
    ('FLIGHT', 'LOIT_ANG_MAX', 'Loiter max angle', 'deg', 0, 45, 1, 0),
    ('FLIGHT', 'PILOT_SPD_UP', 'Climb speed', 'm/s', 0.5, 5, 0.1, 1),
    ('FLIGHT', 'PILOT_SPD_DN', 'Descent speed', 'm/s', 0, 5, 0.1, 1),
    ('FLIGHT', 'WP_SPD', 'WP speed', 'm/s', 0.1, 20, 0.5, 1),
    ('FLIGHT', 'WP_SPD_UP', 'WP climb speed', 'm/s', 0.1, 10, 0.1, 1),
    ('FLIGHT', 'WP_SPD_DN', 'WP descent speed', 'm/s', 0.1, 10, 0.1, 1),
    ('FLIGHT', 'WP_RADIUS_M', 'WP radius', 'm', 0.05, 10, 0.1, 2),
    ('FLIGHT', 'ACRO_RP_RATE', 'Acro roll/pitch rate', 'deg/s', 1, 1080, 10, 0),
    ('FLIGHT', 'MOT_THST_HOVER', 'Hover thrust', '', 0.125, 0.6875, 0.005, 3),
    ('TKO/LAND', 'PILOT_TKO_ALT_M', 'Takeoff alt', 'm', 0, 10, 0.1, 1),
    ('TKO/LAND', 'LAND_SPD_MS', 'Land speed', 'm/s', 0.3, 2, 0.1, 1),
    ('TKO/LAND', 'LAND_SPD_HIGH_MS', 'Land speed high', 'm/s', 0, 5, 0.1, 1),
    ('TKO/LAND', 'LAND_ALT_LOW_M', 'Slow-down alt', 'm', 1, 100, 0.5, 1),
    ('TKO/LAND', 'DISARM_DELAY', 'Disarm delay', 's', 0, 127, 1, 0),
    ('RTL', 'RTL_ALT_M', 'RTL altitude', 'm', 0.3, 3000, 1, 1),
    ('RTL', 'RTL_ALT_FINAL_M', 'Final altitude', 'm', 0, 10, 0.1, 1),
    ('RTL', 'RTL_SPEED_MS', 'RTL speed', 'm/s', 0, 20, 0.5, 1),
    ('RTL', 'RTL_CLIMB_MIN_M', 'Min climb', 'm', 0, 30, 0.5, 1),
    ('RTL', 'RTL_LOIT_TIME', 'Loiter time', 'ms', 0, 60000, 1000, 0),
    ('RTL', 'RTL_ALT_TYPE', 'Altitude type', '', 0, 1, 1, 0, 'Relative|Terrain'),
    ('FAILSAFE', 'FS_THR_ENABLE', 'Radio FS', '', 0, 7, 1, 0, FS_COPTER),
    ('FAILSAFE', 'FS_GCS_ENABLE', 'GCS FS', '', 0, 7, 1, 0,
     'Disabled|RTL|(unused)|SmartRTL/RTL|SmartRTL/Land|Land|Land start/RTL|Brake/Land'),
    ('FAILSAFE', 'FS_EKF_ACTION', 'EKF FS', '', 0, 3, 1, 0, 'Report only|Land|AltHold|Land (all modes)'),
    ('FAILSAFE', 'BATT_LOW_VOLT', 'Low volt', 'V', 0, 60, 0.1, 1),
    ('FAILSAFE', 'BATT_CRT_VOLT', 'Critical volt', 'V', 0, 60, 0.1, 1),
    ('FAILSAFE', 'BATT_FS_LOW_ACT', 'Low batt action', '', 0, 7, 1, 0, BATT_COPTER),
    ('FAILSAFE', 'BATT_FS_CRT_ACT', 'Crit batt action', '', 0, 7, 1, 0, BATT_COPTER),
    ('FAILSAFE', 'FENCE_ENABLE', 'Fence', '', 0, 1, 1, 0, 'Off|On'),
    ('FAILSAFE', 'FENCE_ALT_MAX', 'Fence max alt', 'm', 10, 1000, 5, 0),
    ('FAILSAFE', 'FENCE_RADIUS', 'Fence radius', 'm', 30, 10000, 10, 0),
    ('FAILSAFE', 'FENCE_ACTION', 'Fence action', '', 0, 5, 1, 0,
     'Report only|RTL/Land|Land|SmartRTL/RTL|Brake/Land|SmartRTL/Land'),
    ('ARMING', 'ARMING_SKIPCHK', 'Skip checks', '', -1, 1048575, 1, 0, None, 'bits'),
    ('ARMING', 'ARMING_RUDDER', 'Rudder arming', '', 0, 2, 1, 0, 'Disabled|Arming only|Arm or disarm'),
    ('ARMING', 'MOT_SPIN_ARM', 'Spin when armed', '', 0, 0.2, 0.01, 2),
    ('ARMING', 'MOT_SPIN_MIN', 'Spin minimum', '', 0, 0.25, 0.01, 2),
    ('RATE PID', 'ATC_RAT_RLL_P', 'Roll rate P', '', 0, 0.35, 0.005, 3, None, 'fl'),
    ('RATE PID', 'ATC_RAT_RLL_I', 'Roll rate I', '', 0, 0.6, 0.005, 3, None, 'fl'),
    ('RATE PID', 'ATC_RAT_RLL_D', 'Roll rate D', '', 0, 0.03, 0.0005, 4, None, 'fl'),
    ('RATE PID', 'ATC_RAT_PIT_P', 'Pitch rate P', '', 0, 0.35, 0.005, 3, None, 'fl'),
    ('RATE PID', 'ATC_RAT_PIT_I', 'Pitch rate I', '', 0, 0.6, 0.005, 3, None, 'fl'),
    ('RATE PID', 'ATC_RAT_PIT_D', 'Pitch rate D', '', 0, 0.03, 0.0005, 4, None, 'fl'),
    ('RATE PID', 'ATC_RAT_YAW_P', 'Yaw rate P', '', 0.18, 0.6, 0.005, 3, None, 'fl'),
    ('RATE PID', 'ATC_RAT_YAW_I', 'Yaw rate I', '', 0.01, 0.2, 0.005, 3, None, 'fl'),
    ('ANGLE', 'ATC_ANG_RLL_P', 'Roll angle P', '', 3, 12, 0.1, 2, None, 'fl'),
    ('ANGLE', 'ATC_ANG_PIT_P', 'Pitch angle P', '', 3, 12, 0.1, 2, None, 'fl'),
    ('ANGLE', 'ATC_ANG_YAW_P', 'Yaw angle P', '', 3, 12, 0.1, 2, None, 'fl'),
    ('ANGLE', 'ATC_INPUT_TC', 'Input time const', 's', 0, 1, 0.01, 2, None, 'fl'),
    ('ANGLE', 'AUTOTUNE_AGGR', 'Autotune aggr', '', 0.05, 0.1, 0.005, 3),
    ('ANGLE', 'AUTOTUNE_AXES', 'Autotune axes', '', 0, 7, 1, 0,
     'None|Roll|Pitch|Roll+Pitch|Yaw|Roll+Yaw|Pitch+Yaw|All'),
]

FS_ROVER = 'Disabled|Enabled|Continue in Auto'
BATT_ROVER = 'Warn only|RTL|Hold|SmartRTL|SmartRTL/Hold|Terminate|Loiter/Hold'
ROVER = [
    ('SPEED', 'CRUISE_SPEED', 'Cruise speed', 'm/s', 0, 100, 0.1, 1),
    ('SPEED', 'CRUISE_THROTTLE', 'Cruise throttle', '%', 0, 100, 1, 0),
    ('SPEED', 'WP_SPEED', 'WP speed', 'm/s', 0, 100, 0.1, 1),
    ('SPEED', 'SPEED_MAX', 'Max speed', 'm/s', 0, 30, 0.1, 1),
    ('SPEED', 'ATC_ACCEL_MAX', 'Max accel', 'm/s/s', 0, 10, 0.1, 1),
    ('SPEED', 'ATC_DECEL_MAX', 'Max decel', 'm/s/s', 0, 10, 0.1, 1),
    ('STEERING', 'ATC_STR_RAT_MAX', 'Max turn rate', 'deg/s', 0, 1000, 5, 0),
    ('STEERING', 'ACRO_TURN_RATE', 'Acro turn rate', 'deg/s', 0, 360, 5, 0),
    ('STEERING', 'TURN_RADIUS', 'Turn radius', 'm', 0, 10, 0.1, 1),
    ('STEERING', 'PILOT_STEER_TYPE', 'Steering type', '', 0, 3, 1, 0,
     'Default|Two paddles|Reversed backing up|Same backing up'),
    ('NAV', 'WP_RADIUS', 'WP radius', 'm', 0, 100, 0.1, 1),
    ('NAV', 'WP_PIVOT_ANGLE', 'Pivot angle', 'deg', 0, 360, 1, 0),
    ('NAV', 'LOIT_TYPE', 'Loiter type', '', 0, 2, 1, 0, 'Fwd or reverse|Face bow|Face stern'),
    ('NAV', 'LOIT_RADIUS', 'Loiter radius', 'm', 0, 20, 1, 0),
    ('NAV', 'RTL_SPEED', 'RTL speed', 'm/s', 0, 100, 0.1, 1),
    ('FAILSAFE', 'FS_ACTION', 'FS action', '', 0, 6, 1, 0,
     'Nothing|RTL|Hold|SmartRTL/RTL|SmartRTL/Hold|Terminate|Loiter/Hold'),
    ('FAILSAFE', 'FS_TIMEOUT', 'FS timeout', 's', 1, 100, 0.5, 1),
    ('FAILSAFE', 'FS_THR_ENABLE', 'Radio FS', '', 0, 2, 1, 0, FS_ROVER),
    ('FAILSAFE', 'FS_GCS_ENABLE', 'GCS FS', '', 0, 2, 1, 0, FS_ROVER),
    ('FAILSAFE', 'BATT_LOW_VOLT', 'Low volt', 'V', 0, 60, 0.1, 1),
    ('FAILSAFE', 'BATT_CRT_VOLT', 'Critical volt', 'V', 0, 60, 0.1, 1),
    ('FAILSAFE', 'BATT_FS_LOW_ACT', 'Low batt action', '', 0, 6, 1, 0, BATT_ROVER),
    ('FAILSAFE', 'BATT_FS_CRT_ACT', 'Crit batt action', '', 0, 6, 1, 0, BATT_ROVER),
    ('ARMING', 'ARMING_SKIPCHK', 'Skip checks', '', -1, 1048575, 1, 0, None, 'bits'),
    ('ARMING', 'ARMING_RUDDER', 'Rudder arming', '', 0, 2, 1, 0, 'Disabled|Arming only|Arm or disarm'),
    ('ARMING', 'MOT_THR_MIN', 'Min throttle', '%', 0, 20, 1, 0),
    ('ARMING', 'MOT_THR_MAX', 'Max throttle', '%', 5, 100, 1, 0),
    ('STEER PID', 'ATC_STR_RAT_P', 'Steer rate P', '', 0, 2, 0.005, 3, None, 'fl'),
    ('STEER PID', 'ATC_STR_RAT_I', 'Steer rate I', '', 0, 2, 0.005, 3, None, 'fl'),
    ('STEER PID', 'ATC_STR_RAT_D', 'Steer rate D', '', 0, 0.4, 0.001, 3, None, 'fl'),
    ('STEER PID', 'ATC_STR_RAT_FF', 'Steer rate FF', '', 0, 3, 0.005, 3, None, 'fl'),
    ('SPEED PID', 'ATC_SPEED_P', 'Speed P', '', 0.01, 2, 0.01, 2, None, 'fl'),
    ('SPEED PID', 'ATC_SPEED_I', 'Speed I', '', 0, 2, 0.01, 2, None, 'fl'),
    ('SPEED PID', 'ATC_SPEED_D', 'Speed D', '', 0, 0.4, 0.001, 3, None, 'fl'),
    ('SPEED PID', 'ATC_SPEED_FF', 'Speed FF', '', 0, 0.5, 0.01, 2, None, 'fl'),
]


def check(rows, meta_path):
    j = json.load(open(meta_path, encoding='utf-8'))
    flat = {n: v for g in j.values() for n, v in g.items()}
    seen = set()
    for r in rows:
        g, name, label, unit, mn, mx, step, dec = r[:8]
        opts = r[8] if len(r) > 8 else None
        assert name not in seen, name
        seen.add(name)
        assert len(g) <= 12 and len(name) <= 16, name
        m = flat.get(name)
        assert m, name + ' is not in ' + meta_path
        rng = m.get('Range')
        if rng and not opts and (len(r) < 10 or r[9] != 'bits'):
            lo, hi = float(rng['low']), float(rng['high'])
            assert lo - 1e-9 <= mn and mx <= hi + 1e-9, (name, mn, mx, lo, hi)
        if opts and m.get('Bitmask'):     # every combination of the bits, by name
            assert len(opts.split('|')) == 2 ** len(m['Bitmask']) == mx + 1, (name, opts)
        elif opts:
            vals = m.get('Values') or {}
            keys = sorted(int(float(k)) for k in vals)
            assert keys == list(range(len(keys))), (name, keys)
            assert len(opts.split('|')) == len(keys) == mx + 1, (name, opts, keys)
        assert abs(round(step * 10 ** dec) - step * 10 ** dec) < 1e-9, (name, step, dec)


def lua_num(v):
    return repr(v) if isinstance(v, float) else str(v)


HEAD = '''-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV). EdgeTX 2.9 breaks loadScript's
-- env argument (_ENV nil), so the module sets it itself; on Ethos OD_ENV is nil and nothing changes.
local _ENV = OD_ENV or _ENV
--[[
  OmniDeck PARAMS page: the %s parameters it shows, in this order (made by tools/gen_ap_lists.py
  from ArduPilot's parameter metadata at %s). Loaded by params.lua only when the telemetry says
  the vehicle is %s (MAV_TYPE %s). Same layout as plist.lua:
  { group, name, label, unit, min, max, step, decimals, options, kind }
    options  "a|b|c" = value 0, 1, 2 shown by name (nil: a number)
    kind     "bits" = ARMING_SKIPCHK check-by-check editor
    fl       may be changed in flight ("Params: edit in flight" = "Gains and trim")
  A parameter the flight controller doesn't have shows "n/a" and can't be edited.
]]
return {
'''


def emit(rows, what, tag, veh, types):
    out = [HEAD % (what, tag, veh, types)]
    for r in rows:
        g, name, label, unit, mn, mx, step, dec = r[:8]
        opts = r[8] if len(r) > 8 else None
        extra = r[9] if len(r) > 9 else None
        f = ['"%s"' % g, '"%s"' % name, '"%s"' % label, '"%s"' % unit, lua_num(mn), lua_num(mx), lua_num(step), str(dec)]
        if opts or extra == 'bits':
            f.append('"%s"' % opts if opts else 'nil')
        if extra == 'bits':
            f.append('"bits"')
        if extra == 'fl':
            f.append('fl = true')
        out.append('  { ' + ', '.join(f) + ' },\n')
    out.append('}\n')
    return ''.join(out)


def main():
    check(COPTER, sys.argv[1])
    check(ROVER, sys.argv[2])
    files = {'cplist.lua': emit(COPTER, 'ArduCopter', 'Copter-4.7.3', 'a copter or helicopter',
                                '2, 3, 4, 13, 14, 15, 29, 35'),
             'rplist.lua': emit(ROVER, 'Rover', 'Rover-4.7.3', 'a rover or boat', '10, 11')}
    for t in TARGETS:
        for name, text in files.items():
            with open(os.path.join(t, name), 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
    print('copter %d rows, rover %d rows -> %d targets' % (len(COPTER), len(ROVER), len(TARGETS)))


if __name__ == '__main__':
    main()
