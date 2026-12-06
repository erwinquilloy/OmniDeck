#!/usr/bin/env python3
"""Generate the default PX4 PARAMS lists (tools/px4lists/px4_copter_default.txt, px4_plane_default.txt) from PX4's own
parameter reference, so every row's name, type, range, unit and option names are PX4's.

    python tools/gen_px4_lists.py <parameter_reference.md> [outdir, default tools/px4lists]
    python tools/gen_px4_builtin.py      (then: the built-in px4clist.lua / px4plist.lua from them)

parameter_reference.md: docs/en/advanced_config/parameter_reference.md at the PX4 tag
(v1.17.0: https://raw.githubusercontent.com/PX4/PX4-Autopilot/v1.17.0/docs/en/advanced_config/parameter_reference.md).
The rows picked are below (PICKS); a name PX4 doesn't have stops the script. The files are
plain text the user may edit on the radio's SD card (see the header written into them).
"""
import os
import re
import sys

PX4_VERSION = '1.17.0'

# [GROUP] (flight = editable in flight with "Params: edit in flight"), then NAME | label rows.
# Steps come from PX4's "increment" where it has one, else from here, else a default.
PICKS = {
    'copter': [
        ('FLIGHT', False, [
            ('MPC_XY_VEL_MAX', 'Max horiz speed', 0.5),
            ('MPC_XY_CRUISE', 'Cruise speed', 0.5),
            ('MPC_Z_VEL_MAX_UP', 'Max climb', 0.5),
            ('MPC_Z_VEL_MAX_DN', 'Max descent', 0.5),
            ('MPC_TILTMAX_AIR', 'Max tilt', 1),
            ('MPC_MAN_TILT_MAX', 'Max tilt manual', 1),
            ('MPC_MAN_Y_MAX', 'Max yaw rate', 5),
            ('MPC_THR_HOVER', 'Hover throttle', 0.01),
        ]),
        ('TKO/LAND', False, [
            ('MIS_TAKEOFF_ALT', 'Takeoff alt', 0.5),
            ('MPC_TKO_SPEED', 'Takeoff speed', 0.1),
            ('MPC_LAND_SPEED', 'Land speed', 0.1),
            ('MPC_LAND_ALT1', 'Slow down alt', 0.5),
            ('MPC_LAND_ALT2', 'Land speed alt', 0.5),
            ('COM_DISARM_LAND', 'Disarm after land', 0.5),
        ]),
        ('RETURN', False, [
            ('RTL_RETURN_ALT', 'Return alt', 1),
            ('RTL_DESCEND_ALT', 'Descend alt', 1),
            ('RTL_LAND_DELAY', 'Land delay', 1),
            ('RTL_TYPE', 'Return type', None),
        ]),
        ('FAILSAFE', False, [
            ('COM_RC_LOSS_T', 'RC loss time', 0.5),
            ('NAV_RCL_ACT', 'RC loss action', None),
            ('COM_DL_LOSS_T', 'Data loss time', 1),
            ('NAV_DLL_ACT', 'Data loss action', None),
            ('COM_LOW_BAT_ACT', 'Low battery action', None),
            ('GF_ACTION', 'Geofence action', None),
            ('GF_MAX_HOR_DIST', 'Fence max dist', 10),
            ('GF_MAX_VER_DIST', 'Fence max alt', 5),
        ]),
        ('BATTERY', False, [
            ('BAT_LOW_THR', 'Low level', 0.01),
            ('BAT_CRIT_THR', 'Critical level', 0.01),
            ('BAT_EMERGEN_THR', 'Emergency level', 0.01),
        ]),
        ('RATE PID', True, [
            ('MC_ROLLRATE_P', 'Roll rate P', 0.005),
            ('MC_ROLLRATE_I', 'Roll rate I', 0.005),
            ('MC_ROLLRATE_D', 'Roll rate D', 0.0005),
            ('MC_PITCHRATE_P', 'Pitch rate P', 0.005),
            ('MC_PITCHRATE_I', 'Pitch rate I', 0.005),
            ('MC_PITCHRATE_D', 'Pitch rate D', 0.0005),
            ('MC_YAWRATE_P', 'Yaw rate P', 0.01),
            ('MC_YAWRATE_I', 'Yaw rate I', 0.01),
        ]),
        ('ATTITUDE', True, [
            ('MC_ROLL_P', 'Roll P', 0.1),
            ('MC_PITCH_P', 'Pitch P', 0.1),
            ('MC_YAW_P', 'Yaw P', 0.1),
        ]),
    ],
    'plane': [
        ('FLIGHT', False, [
            ('FW_AIRSPD_STALL', 'Stall speed', 0.5),
            ('FW_AIRSPD_MIN', 'Min airspeed', 0.5),
            ('FW_AIRSPD_TRIM', 'Cruise airspeed', 0.5),
            ('FW_AIRSPD_MAX', 'Max airspeed', 0.5),
            ('FW_R_LIM', 'Max bank', 1),
            ('FW_P_LIM_MAX', 'Max pitch up', 1),
            ('FW_P_LIM_MIN', 'Max pitch down', 1),
            ('FW_THR_MIN', 'Min throttle', 0.01),
            ('FW_THR_TRIM', 'Cruise throttle', 0.01),
            ('FW_THR_MAX', 'Max throttle', 0.01),
        ]),
        ('TECS', False, [
            ('FW_T_CLMB_MAX', 'Max climb rate', 0.5),
            ('FW_T_SINK_MIN', 'Min sink rate', 0.1),
            ('FW_T_SINK_MAX', 'Max sink rate', 0.5),
            ('FW_T_SPDWEIGHT', 'Speed weight', 0.1),
        ]),
        ('LAUNCH', False, [
            ('FW_LAUN_DETCN_ON', 'Launch detection', None),
            ('FW_LAUN_AC_THLD', 'Launch accel', 1),
            ('FW_LAUN_MOT_DEL', 'Motor delay', 0.1),
            ('MIS_TAKEOFF_ALT', 'Takeoff alt', 1),
        ]),
        ('LANDING', False, [
            ('FW_LND_ANG', 'Glide slope', 0.5),
            ('FW_LND_FLALT', 'Flare alt', 0.5),
            ('FW_LND_AIRSPD', 'Landing airspeed', 0.5),
        ]),
        ('RETURN', False, [
            ('RTL_RETURN_ALT', 'Return alt', 5),
            ('RTL_DESCEND_ALT', 'Descend alt', 5),
            ('RTL_TYPE', 'Return type', None),
            ('NAV_LOITER_RAD', 'Loiter radius', 5),
        ]),
        ('FAILSAFE', False, [
            ('COM_RC_LOSS_T', 'RC loss time', 0.5),
            ('NAV_RCL_ACT', 'RC loss action', None),
            ('COM_DL_LOSS_T', 'Data loss time', 1),
            ('NAV_DLL_ACT', 'Data loss action', None),
            ('COM_LOW_BAT_ACT', 'Low battery action', None),
            ('GF_ACTION', 'Geofence action', None),
            ('GF_MAX_HOR_DIST', 'Fence max dist', 50),
            ('GF_MAX_VER_DIST', 'Fence max alt', 10),
        ]),
        ('BATTERY', False, [
            ('BAT_LOW_THR', 'Low level', 0.01),
            ('BAT_CRIT_THR', 'Critical level', 0.01),
            ('BAT_EMERGEN_THR', 'Emergency level', 0.01),
        ]),
        ('RATE PID', True, [
            ('FW_RR_P', 'Roll rate P', 0.005),
            ('FW_RR_I', 'Roll rate I', 0.005),
            ('FW_RR_FF', 'Roll rate FF', 0.05),
            ('FW_PR_P', 'Pitch rate P', 0.005),
            ('FW_PR_I', 'Pitch rate I', 0.005),
            ('FW_PR_FF', 'Pitch rate FF', 0.05),
            ('FW_YR_P', 'Yaw rate P', 0.005),
            ('FW_YR_FF', 'Yaw rate FF', 0.05),
        ]),
        ('ATTITUDE', True, [
            ('FW_R_TC', 'Roll time const', 0.05),
            ('FW_P_TC', 'Pitch time const', 0.05),
        ]),
    ],
}

# PX4's option names are sentences in places; the radio shows these instead (value: name)
OPT_SHORT = {
    'RTL_TYPE': '0:Home or rally,1:Not home,2:Mission landing,3:Closest,4:Mission or reverse',
    'COM_LOW_BAT_ACT': '0:Warning,2:Land,3:Return then land',
    'NAV_RCL_ACT': '1:Hold,2:Return,3:Land,5:Terminate,6:Disarm',
    'NAV_DLL_ACT': '0:Disabled,1:Hold,2:Return,3:Land,5:Terminate,6:Disarm',
    'GF_ACTION': '0:None,1:Warning,2:Hold,3:Return,4:Terminate,5:Land',
}
OPT_MAX = 20   # longest option name shown; a longer PX4 name stops the script (add it to OPT_SHORT)

HEADER = '''# OmniDeck PARAMS page: the PX4 {kind} parameters it shows ({file})
# Made from the PX4 {ver} parameter reference (tools/gen_px4_lists.py). OmniDeck has this list built
# in ({lua}, made from this file by tools/gen_px4_builtin.py). To change the list, copy this file to
# {own} in the widget folder and edit that copy: add, remove or reorder rows. OmniDeck uses
# {own} instead of the built-in list when it is there; an update never touches it.
# EdgeTX: /WIDGETS/OmniDeck/   Restart the radio (or reselect the model) after editing.
#
#   [GROUP]          the rows below go to this tab (max 14 tabs)
#   [GROUP] flight   these rows may be changed in flight ("Params: edit in flight" = "Gains and trim")
#   NAME | label | step | min | max | unit | options
#                    only NAME is needed (16 characters at most). options: value:name pairs, e.g.
#                    1:Hold,2:Return. Without min/max the wheel is not limited (PX4 checks nothing).
# Lines starting with # are skipped. At most 100 rows; lines that can't be read are skipped (the
# Sensor check page shows how many). Whole-number and decimal parameters are told apart by what
# the aircraft reports, so a row works for either.
'''


def parse_ref(path):
    txt = open(path, encoding='utf-8').read()
    out = {}
    for m in re.finditer(r'^### (\w+) \(`(\w+)`\)[^\n]*\n(.*?)(?=^### |^## |\Z)', txt, re.S | re.M):
        name, typ, body = m.group(1), m.group(2), m.group(3)
        vals = re.findall(r'^- `(-?\d+)`: (.+)$', body, re.M)
        row = re.search(r'^\| (&check;|&nbsp;)\s*\|([^\n]*)$', body, re.M)
        mn = mx = inc = default = unit = ''
        reboot = False
        if row:
            reboot = row.group(1) == '&check;'
            cells = [c.strip() for c in row.group(2).split('|')]
            cells += [''] * (5 - len(cells))
            mn, mx, inc, default, unit = cells[:5]
        out[name] = dict(type=typ, values=vals, min=mn, max=mx, inc=inc, default=default, unit=unit, reboot=reboot)
    return out


def fmt_num(s):
    try:
        v = float(s)
    except ValueError:
        return ''
    return ('%d' % v) if v == int(v) else ('%g' % v)


def main():
    ref = parse_ref(sys.argv[1])
    outdir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'px4lists')
    missing, notes = [], []
    for kind, groups in PICKS.items():
        fname, own = 'px4_%s_default.txt' % kind, 'px4_%s.txt' % kind
        lines = [HEADER.format(kind=kind, file=fname, own=own, ver=PX4_VERSION, lua='px4%slist.lua' % kind[0])]
        rows = 0
        for g, flight, items in groups:
            lines.append('[%s]%s' % (g, ' flight' if flight else ''))
            for name, label, step in items:
                p = ref.get(name)
                if not p:
                    missing.append(name)
                    continue
                assert len(name) <= 16, name
                if p['reboot']:
                    notes.append('%s needs a reboot' % name)
                if name in OPT_SHORT:
                    opts = OPT_SHORT[name]
                    assert {o.split(':')[0] for o in opts.split(',')} == {v for v, _ in p['values']}, name
                elif p['values']:
                    opts = ','.join('%s:%s' % (v, n.strip()) for v, n in p['values'])
                elif p['type'] == 'INT32' and re.match(r'^(Disabled|Enabled) \(\d\)$', p['default']):
                    opts = '0:Off,1:On'        # PX4 boolean: default "Disabled (0)" / "Enabled (1)"
                else:
                    opts = ''
                for o in filter(None, opts.split(',')):
                    v, n = o.split(':', 1)
                    assert len(n) <= OPT_MAX and not set(n) & set('|,:'), (name, n)
                # the step picked here is deliberate (PX4's increment is coarse in places)
                st = '' if opts else (('%g' % step) if step else fmt_num(p['inc']))
                unit = '' if p['unit'] == 'norm' else p['unit'].replace('|', '/')
                fields = [name, label, st, fmt_num(p['min']), fmt_num(p['max']), unit, opts]
                while fields and fields[-1] == '':
                    fields.pop()
                lines.append(' | '.join(fields))
                rows += 1
            lines.append('')
        assert rows <= 100 and len(groups) <= 14
        with open(os.path.join(outdir, fname), 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(lines))
        print('%s: %d rows, %d tabs' % (fname, rows, len(groups)))
    for n in notes:
        print('note:', n)
    if missing:
        sys.exit('not in PX4 %s: %s' % (PX4_VERSION, ', '.join(missing)))


if __name__ == '__main__':
    main()
