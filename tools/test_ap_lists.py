"""
ArduCopter / Rover lists on the PARAMS page (cplist.lua, rplist.lua), off-radio. The same harness as
test_params.py: params.lua against a copy of ArduPilot's MAVlite
code (libraries/AP_Frsky_Telem/AP_Frsky_MAVlite_SPortToMAVlite.cpp / MAVliteToSPort.cpp and
AP_Frsky_MAVliteMsgHandler.cpp: PARAM_REQUEST_READ / PARAM_SET -> PARAM_VALUE).

  python tools/test_ap_lists.py [edgetx|x20|x18] [--lua54]
"""
import os, struct, sys, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lupa
HERE = os.path.dirname(os.path.abspath(__file__))
TGT = {'edgetx': 'targets/edgetx/WIDGETS/OmniDeck', 'x20': 'targets/ethos/x20', 'x18': 'targets/ethos/x18'}
tgt = next((a for a in sys.argv[1:] if a in TGT), 'edgetx')
DIR = os.path.join(HERE, '..', TGT[tgt])
L = (lupa.lua54 if '--lua54' in sys.argv else lupa.lua52).LuaRuntime(unpack_returned_tuples=True)

from fake_mavlite import FakeAP, ck

PARAMS = {'Q_ENABLE': 1.0, 'Q_ASSIST_SPEED': 0.2, 'Q_ASSIST_ALT': 0.0, 'AIRSPEED_CRUISE': 18.0, 'TRIM_THROTTLE': 45.0, 'ARMING_SKIPCHK': 0.0,
          'RLL_RATE_P': 0.08, 'PTCH_RATE_FF': 0.345, 'Q_A_RAT_RLL_D': 0.0036, 'FS_LONG_ACTN': 1.0}
ap = FakeAP(PARAMS, dup='--nodup' not in sys.argv)

# ---------------- Lua side
G = L.globals()
state = {'t': 0.0, 'busy': False}
def push(t):
    if state['busy']: state['busy'] = False; return False   # radio slot busy once: must be retried
    ap.uplink(int(t['appId']), int(t['value'])); return True
def pop():
    if not ap.down: return None
    a, v = ap.down.pop(0)
    if '--lua54' in sys.argv and v >= 2**31: v -= 2**32      # Ethos 32-bit Lua: value as int32
    return L.eval('function(a, v) return { primId = function() return 0x32 end, appId = function() return a end, value = function() return v end } end')(a, v)
sensor = L.eval('function(push, pop) return { pushFrame = function(self, t) return push(t) end, popFrame = function(self) return pop() end } end')(push, pop)
G.sport = L.eval('function(sn) return { getSensor = function(arg) return sn end } end')(sensor)
G.os.clock = lambda: state['t']
for k in ('RIGHT', 'CENTERED'): G[k] = 0
T = L.eval('''function() local T = {}
  T.alive = function() return true end
  T.split32 = function(v) if v < 0 then v = v + 4294967296 end return v % 65536, math.floor(v / 65536) end
  return T end''')()
P = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
LIST = L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read())
P.init(T, LIST)
S = L.eval('{ fc = "ArduPilot", frame = 1, link = "S.Port", armed = false, msgs = {} }')

fails = []
def check(what, cond):
    print(('PASS ' if cond else 'FAIL ') + what)
    if not cond: fails.append(what)
def run(sec, dt=0.05):
    n = int(sec / dt)
    for _ in range(n):
        state['t'] += dt
        for tx in ap.texts: L.eval('function(s, t) s.msgs[#s.msgs+1] = { text = t, sev = 4 } end')(S, tx)
        ap.texts.clear()
        P.wakeup(S)

import tempfile
# 9 ArduCopter / Rover lists (cplist.lua, rplist.lua): picked by the MAV_TYPE in the telemetry
# (s.frame), loaded only for that vehicle; params.txt is the plane list's only (its names are
# ArduPlane's: on a copter they only came up n/a, X20S 2026-12-03)
asked = []
_handle = ap.handle
def _log(mid, pl):
    if mid == 20: asked.append(pl[:16].decode().rstrip('\0'))
    return _handle(mid, pl)
ap.handle = _log
ap.p.update({'ATC_ANGLE_MAX': 30.0, 'WP_SPD': 10.0, 'LOIT_SPEED_MS': 12.5, 'CRUISE_SPEED': 2.0, 'SPEED_MAX': 4.0})
vtxt = os.path.join(tempfile.mkdtemp(), 'params.txt')
open(vtxt, 'w').write('[FLIGHT]\nPILOT_Y_RATE | Yaw rate | 5\n')
def vehicle(frame, loader=None):
    loads = []
    def load(kind):
        loads.append(kind)
        return L.execute(open(os.path.join(DIR, 'cplist.lua' if kind == 'copter' else 'rplist.lua'), encoding='utf-8').read())
    Pv = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
    Pv.init(T, L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read()), vtxt, None, None, loader or load)
    Sv = L.eval('{ fc = "ArduPilot", link = "S.Port", armed = false, msgs = {} }')
    Sv.frame = frame
    return Pv, Sv, loads
def runv(Pv, Sv, sec, dt=0.05):
    for _ in range(int(sec / dt)):
        state['t'] += dt
        for tx in ap.texts: L.eval('function(s, t) s.msgs[#s.msgs+1] = { text = t, sev = 4 } end')(Sv, tx)
        ap.texts.clear()
        Pv.wakeup(Sv)
def names(Pv):
    l = Pv._list()
    return [l[i][2] for i in range(1, len(l) + 1)]
def tabs(Pv):
    l = Pv._list(); out = []
    for i in range(1, len(l) + 1):
        if l[i][1] not in out: out.append(l[i][1])
    return out
ap.reset(); asked.clear()
Pv, Sv, loads = vehicle(2)
runv(Pv, Sv, 8)
n = names(Pv)
check('copter (MAV_TYPE 2): cplist.lua loaded once, its 51 rows only (%d)' % len(n), loads == ['copter'] and len(n) == 51)
check('copter tabs %s' % tabs(Pv), tabs(Pv) == ['FLIGHT', 'TKO/LAND', 'RTL', 'FAILSAFE', 'ARMING', 'RATE PID', 'ANGLE'])
check('copter: no params.txt rows (the plane list\'s file)', 'PILOT_Y_RATE' not in n and Pv.extra.added == 0)
check('copter: no plane rows, Q_ENABLE never asked', 'ROLL_LIMIT_DEG' not in n and 'Q_ENABLE' not in asked and Pv.isQuadplane() is False)
check('copter: first tab read (ATC_ANGLE_MAX 30, WP_SPD 10, LOIT_SPEED_MS 12.5)',
      Pv.valueOf('ATC_ANGLE_MAX') == 30 and Pv.valueOf('WP_SPD') == 10 and Pv.valueOf('LOIT_SPEED_MS') == 12.5)
check('copter: a row it lacks is n/a (ACRO_RP_RATE)', Pv.valueOf('ACRO_RP_RATE') is False)
for vt in (4, 13, 14):
    Pv, Sv, loads = vehicle(vt); runv(Pv, Sv, 1)
    check('MAV_TYPE %d (heli / hexa / octo): copter list' % vt, loads == ['copter'] and 'ATC_ANGLE_MAX' in names(Pv))
ap.reset(); asked.clear()
Pv, Sv, loads = vehicle(10)
runv(Pv, Sv, 8)
n = names(Pv)
check('rover (MAV_TYPE 10): rplist.lua, its 35 rows only (%d)' % len(n), loads == ['rover'] and len(n) == 35)
check('rover tabs %s' % tabs(Pv), tabs(Pv) == ['SPEED', 'STEERING', 'NAV', 'FAILSAFE', 'ARMING', 'STEER PID', 'SPEED PID'])
check('rover: first tab read (CRUISE_SPEED 2, SPEED_MAX 4)', Pv.valueOf('CRUISE_SPEED') == 2 and Pv.valueOf('SPEED_MAX') == 4)
Pv, Sv, loads = vehicle(11); runv(Pv, Sv, 1)
check('boat (MAV_TYPE 11): rover list', loads == ['rover'])
Pv, Sv, loads = vehicle(1); runv(Pv, Sv, 1)
check('plane (MAV_TYPE 1): params.txt row PILOT_Y_RATE added to the plane list', 'PILOT_Y_RATE' in names(Pv) and Pv.extra.added == 1)
for vt in (1, 20):
    Pv, Sv, loads = vehicle(vt); runv(Pv, Sv, 1)
    check('MAV_TYPE %d (plane / VTOL): plane list, nothing loaded' % vt, loads == [] and 'ROLL_LIMIT_DEG' in names(Pv))
# no type yet: the page waits (6 s at most), then the plane list; a type that shows up later switches
Pv, Sv, loads = vehicle(None)
runv(Pv, Sv, 2)
b = Pv._blocked(Sv)
check('no MAV_TYPE yet: "Reading the vehicle type" (%s)' % (b,), b and b[0] == 'Reading the vehicle type')
runv(Pv, Sv, 5)
check('no MAV_TYPE after 6 s: plane list (1.0.0)', Pv._blocked(Sv) is None and 'ROLL_LIMIT_DEG' in names(Pv) and loads == [])
Sv.frame = 2; runv(Pv, Sv, 1)
check('MAV_TYPE arrives later (2): switches to the copter list', loads == ['copter'] and 'ATC_ANGLE_MAX' in names(Pv))
# a list file that won't load: said so
Pv, Sv, loads = vehicle(2, L.eval('function() error("cplist.lua: not found", 0) end'))
runv(Pv, Sv, 2)
b = Pv._blocked(Sv)
check('cplist.lua missing: "ArduCopter parameter list did not load" (%s)' % (b,), b and b[0] == 'ArduCopter parameter list did not load')
ap.handle = _handle

print('\n%s: %d failed' % (tgt + (' lua54' if '--lua54' in sys.argv else ' lua52'), len(fails)))
sys.exit(1 if fails else 0)
