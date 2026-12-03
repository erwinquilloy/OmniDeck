#!/usr/bin/env python3
"""Params page = User (params.lua P.UL): the pilot's own lists/<key>.txt, off-radio, over S.Port.

ArduPilot (fake_mavlite.FakeAP), INAV (fake_inav_settings.FakeInav), Betaflight (fake_bf.FakeBF):
  - Auto reads no lists/ file; User without a file for this aircraft = the built-in list
  - a pilot's list: its tabs and order, a built-in row keeps its details (options, arming-check bits,
    Q_ENABLE gating, in-flight editing), the line's label / step / range, other names (ArduPilot,
    INAV), what is skipped (and said on the page), values read and a save
  - Betaflight: only its own settings; the rate rows follow rates_type in the pilot's list too
  - an empty list falls back to the built-in one; going back to Auto
  - EdgeTX: the busiest update stays under its per-update Lua limit (4 lines read per update)

    python tools/test_user_lists.py [edgetx|x20|x18]
"""
import os
import sys
import tempfile

import lupa

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fake_mavlite import FakeAP
from fake_inav_settings import FakeInav, _s
from fake_bf import FakeBF

TGT = {'edgetx': 'targets/edgetx/WIDGETS/OmniDeck', 'x20': 'targets/ethos/x20', 'x18': 'targets/ethos/x18'}
tgt = next((a for a in sys.argv[1:] if a in TGT), 'edgetx')
DIR = os.path.join(HERE, '..', TGT[tgt])
LUA54 = tgt != 'edgetx'

fails = []
def check(what, cond):
    print(('PASS ' if cond else 'FAIL ') + what)
    if not cond: fails.append(what)

PEAK = {'n': 0}


def env(fc, files, mode=2, frame=1, extra=None, ptxt=None):
    """a fresh params.lua on S.Port to a fake flight controller; files: {'ap_plane.txt': text, ...} in lists/"""
    L = (lupa.lua54 if LUA54 else lupa.lua52).LuaRuntime(unpack_returned_tuples=True)
    G = L.globals()
    st = {'t': 0.0}
    G.os.clock = lambda: st['t']
    for k in ('RIGHT', 'CENTERED'): G[k] = 0
    if fc == 'ap':
        dev = FakeAP({'Q_ENABLE': 1.0, 'AIRSPEED_CRUISE': 18.0, 'ARMING_SKIPCHK': 0.0, 'RLL_RATE_P': 0.08,
                      'Q_ASSIST_SPEED': 12.0, 'SERVO2_TRIM': 1500.0, 'NAVL1_DAMPING': 0.75, 'ATC_ANGLE_MAX': 30.0,
                      'WP_SPD': 10.0, 'TRIM_THROTTLE': 45.0})
        def push(t):
            dev.uplink(int(t['appId']), int(t['value'])); return True
    else:
        dev = FakeBF(api=47) if fc == 'bf' else FakeInav()
        dev.texts = []
        dev.set.update(extra or {})
        def push(t):
            dev.sport_push(0x0D, int(t['primId']), int(t['appId']), int(t['value'])); return True
    def pop():
        if fc == 'ap':
            if not dev.down: return None
            a, v = dev.down.pop(0)
        else:
            while dev.down and dev.down[0][0] != 'sport': dev.down.pop(0)
            if not dev.down: return None
            _, a, v = dev.down.pop(0)
        if LUA54 and v >= 2**31: v -= 2**32
        return L.eval('function(a, v) return { primId = function() return 0x32 end, appId = function() return a end, value = function() return v end } end')(a, v)
    sensor = L.eval('function(push, pop) return { pushFrame = function(self, t) return push(t) end, popFrame = function(self) return pop() end } end')(push, pop)
    G.sport = L.eval('function(sn) return { getSensor = function(arg) return sn end } end')(sensor)
    T = L.eval('''function() local T = {}
      T.alive = function() return true end
      T.split32 = function(v) if v < 0 then v = v + 4294967296 end return v % 65536, math.floor(v / 65536) end
      return T end''')()
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, 'lists'))
    for n, text in files.items():
        open(os.path.join(d, 'lists', n), 'w', encoding='utf-8').write(text)
    if ptxt is not None: open(os.path.join(d, 'params.txt'), 'w', encoding='utf-8').write(ptxt)
    P = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
    lst = lambda f: L.execute(open(os.path.join(DIR, f), encoding='utf-8').read())
    LOADED = []
    def apload(kind):
        LOADED.append(kind)
        return lst({'rover': 'rplist.lua', 'px4': 'px4.lua', 'px4copter': 'px4clist.lua', 'px4plane': 'px4plist.lua'}.get(kind, 'cplist.lua'))
    P.init(T, lst('plist.lua'), d.replace('\\', '/') + '/params.txt', lst('iplist.lua'), lambda: lst('bfplist.lua'), apload)
    P.setListMode(mode)
    S = L.eval('{ fc = "%s", link = "S.Port", armed = false, msgs = {} }' % ('ArduPilot' if fc == 'ap' else 'INAV/BF'))
    if fc == 'ap': S.frame = frame
    CNT = L.execute('return function(f, s) local n = 0 debug.sethook(function() n = n + 1 end, "", 1) f(s) debug.sethook() return n end')
    def run(sec, dt=0.05):
        for _ in range(int(sec / dt)):
            st['t'] += dt
            for tx in getattr(dev, 'texts', []): L.eval('function(s, t) s.msgs[#s.msgs+1] = { text = t, sev = 4 } end')(S, tx)
            if hasattr(dev, 'texts'): dev.texts.clear()
            n = CNT(P.wakeup, S)
            PEAK['n'] = max(PEAK['n'], n)
    E = type('E', (), {})()
    E.L, E.P, E.S, E.dev, E.run, E.st, E.loaded = L, P, S, dev, run, st, LOADED
    def rows():
        l = P._list()
        return {l[i][2]: l[i] for i in range(1, len(l) + 1)}
    def names():
        l = P._list()
        return [l[i][2] for i in range(1, len(l) + 1)]
    def tabs():
        l = P._list(); out = []
        for i in range(1, len(l) + 1):
            if l[i][1] not in out: out.append(l[i][1])
        return out
    E.rows, E.names, E.tabs = rows, names, tabs
    return E


PLANE = '''# my plane list
[MY FLT]
AIRSPEED_CRUISE | Cruise | 1
ARMING_SKIPCHK
RLL_RATE_P
[VTOL]
Q_ASSIST_SPEED
[EXTRA] flight
SERVO2_TRIM | Elev trim | 1 | 1000 | 2000 | us
NAVL1_DAMPING
bad name!
AIRSPEED_CRUISE
[OOPS] maybe
TOO_LONG_NAME_FOR_MAVLINK
'''

# 1 Auto: lists/ is not read
E = env('ap', {'ap_plane.txt': PLANE}, mode=1)
E.run(3)
check('Auto: the built-in plane list (%d rows), lists/ap_plane.txt not read' % len(E.names()),
      len(E.names()) == 77 and not E.P.phase().startswith('Your list'))

# 2 User: the pilot's plane list
E = env('ap', {'ap_plane.txt': PLANE})
E.run(0.1)
b = E.P._blocked(E.S)
E.run(7)
n, r, t = E.names(), E.rows(), E.tabs()
check('User: lists/ap_plane.txt (%s)' % n, n == ['AIRSPEED_CRUISE', 'ARMING_SKIPCHK', 'RLL_RATE_P', 'Q_ASSIST_SPEED', 'SERVO2_TRIM', 'NAVL1_DAMPING'])
check('User: tabs in the file\'s order %s' % t, t == ['MY FLT', 'VTOL', 'EXTRA'])
check('built-in row keeps its details, takes the line\'s label and step (Cruise, step 1, unit %s)' % r['AIRSPEED_CRUISE'][4],
      r['AIRSPEED_CRUISE'][3] == 'Cruise' and r['AIRSPEED_CRUISE'][7] == 1 and r['AIRSPEED_CRUISE'][4] == 'm/s')
check('ARMING_SKIPCHK keeps its check-by-check editor (bits)', r['ARMING_SKIPCHK'][10] == 'bits')
check('RLL_RATE_P keeps in-flight editing under another tab name (built-in PID tab)', r['RLL_RATE_P'].fl is True)
check('AIRSPEED_CRUISE stays view only in flight (not a gain)', not r['AIRSPEED_CRUISE'].fl)
check('Q_ASSIST_SPEED keeps its Q gating (q row)', r['Q_ASSIST_SPEED'][10] == 'q')
check('SERVO2_TRIM (not built in): label, step 1, range 1000-2000 us, in flight ([EXTRA] flight)',
      r['SERVO2_TRIM'][3] == 'Elev trim' and r['SERVO2_TRIM'][7] == 1 and r['SERVO2_TRIM'][5] == 1000 and r['SERVO2_TRIM'][6] == 2000
      and r['SERVO2_TRIM'][4] == 'us' and r['SERVO2_TRIM'].fl and not r['SERVO2_TRIM'].free)
check('NAVL1_DAMPING (not built in, no range): ArduPilot checks it (free)', r['NAVL1_DAMPING'].free is True)
ph = E.P.phase()
check('the page says which list and what was skipped (%s)' % ph, ph.startswith('Your list: lists/ap_plane.txt') and '4 lines skipped' in ph and 'line 11' in ph)
check('while it is read: "Loading your parameter list" (%s)' % (b,), b is not None and b[0] == 'Loading your parameter list')
check('values read: AIRSPEED_CRUISE 18, Q_ENABLE asked (quadplane: Q rows shown)',
      E.P.valueOf('AIRSPEED_CRUISE') == 18 and E.P.isQuadplane() is True)
check('the open tab read (ARMING_SKIPCHK %s, RLL_RATE_P %s)' % (E.P.valueOf('ARMING_SKIPCHK'), E.P.valueOf('RLL_RATE_P')),
      E.P.valueOf('ARMING_SKIPCHK') == 0 and abs(E.P.valueOf('RLL_RATE_P') - 0.08) < 1e-6)

# 3 User, no file for this aircraft: the built-in list
E = env('ap', {'ap_plane.txt': PLANE}, frame=2)
E.run(5)
check('User, copter, no lists/ap_copter.txt: the built-in copter list (%d rows)' % len(E.names()),
      len(E.names()) == 51 and 'ATC_ANGLE_MAX' in E.names())
E = env('ap', {'ap_copter.txt': '[FAST]\nWP_SPD | WP speed | 1\nATC_ANGLE_MAX\nATC_RAT_RLL_P\n'}, frame=2)
E.run(6)
r = E.rows()
check('User, copter: lists/ap_copter.txt (%s)' % E.names(), E.names() == ['WP_SPD', 'ATC_ANGLE_MAX', 'ATC_RAT_RLL_P']
      and r['ATC_RAT_RLL_P'].fl is True and E.P.valueOf('WP_SPD') == 10 and E.P.isQuadplane() is False)

# 4 a file with no rows: the built-in list, and the page says so
E = env('ap', {'ap_plane.txt': '# nothing yet\n\n[EMPTY]\n'})
E.run(4)
check('a list without rows: the built-in list (%d rows), "%s"' % (len(E.names()), E.P.phase()),
      len(E.names()) == 77 and 'no rows' in E.P.phase())

# 5 back to Auto
E = env('ap', {'ap_plane.txt': PLANE})
E.run(6)
E.P.setListMode(1)
E.run(4)
check('User -> Auto: the built-in plane list again (%d rows)' % len(E.names()), len(E.names()) == 77)

# 6 INAV
other = 'nav_fw_yaw_deadband'            # an INAV setting the built-in list doesn't have
OTHER = {other: _s(0, 0, 100, 5)}
fi = FakeInav(); fi.set.update(OTHER)
INAV = '''[RTH]
NAV_RTH_ALTITUDE | Home alt | 5
nav_rth_alt_mode
[MORE]
%s | Mine | 1
not_a_setting_at_all_here
bad-name
''' % other
E = env('inav', {'inav.txt': INAV}, extra=OTHER)
E.run(12)
r = E.rows()
check('INAV User: lists/inav.txt (%s)' % E.names(), E.names() == ['nav_rth_altitude', 'nav_rth_alt_mode', other, 'not_a_setting_at_all_here'])
check('INAV: built-in row keeps its scale and takes the label (Home alt, k %s, step 5)' % r['nav_rth_altitude'].k,
      r['nav_rth_altitude'][3] == 'Home alt' and r['nav_rth_altitude'].k == 0.01 and r['nav_rth_altitude'][7] == 5)
check('INAV: values read (nav_rth_altitude %s m)' % E.P.valueOf('nav_rth_altitude'), E.P.valueOf('nav_rth_altitude') == 50)
check('INAV: a lookup setting gets INAV\'s names (%s)' % r['nav_rth_alt_mode'][9], r['nav_rth_alt_mode'][9] == 'lookup')
# only the open tab is read: open MORE (tabs: wheel / right to it, ENTER)
for _ in range(10): E.P.key(E.S, 'left')
for _ in range(10):
    if E.P._hi() == 'MORE': break
    E.P.key(E.S, 'right')
E.P.key(E.S, 'enter')
E.run(25)
r = E.rows()
mn, mx = fi.set[other]['min'], fi.set[other]['max']
check('INAV: a setting not in the built-in list (%s) is read, with INAV\'s range %s-%s (%s, %s-%s)' % (other, mn, mx, E.P.valueOf(other), r[other][5], r[other][6]),
      E.P.valueOf(other) == fi._val(fi.set[other]) and r[other][5] == mn and r[other][6] == mx)
check('INAV: a name INAV doesn\'t know ends n/a', E.P.valueOf('not_a_setting_at_all_here') is False)
check('INAV: "bad-name" skipped (%s)' % E.P.phase(), '1 lines skipped' in E.P.phase())

# 7 Betaflight: only its own settings; rate rows follow rates_type
fb = FakeBF(api=47)
Lb = (lupa.lua54 if LUA54 else lupa.lua52).LuaRuntime()
bm = Lb.execute(open(os.path.join(DIR, 'bfplist.lua'), encoding='utf-8').read())
bm.forVersion(47)
brows = [bm.rows[i] for i in range(1, len(bm.rows) + 1)]
rate = next(x[2] for x in brows if x.rt)
pid = next(x[2] for x in brows if x[1] == 'PID' or 'p_' in x[2])
BF = '''[MINE]
%s
%s | My label
not_in_betaflight_list
''' % (rate, pid)
E = env('bf', {'bf.txt': BF})
E.run(15)
r = E.rows()
base = {x[2]: x for x in brows}
check('BF User: lists/bf.txt, only its own settings (%s)' % E.names(), E.names() == [rate, pid])
check('BF: the unknown name skipped (%s)' % E.P.phase(), '1 lines skipped' in E.P.phase())
check('BF: the rate row follows rates_type like the built-in one (%s / k %s)' % (r[rate][3], r[rate].k),
      r[rate].k is not None and E.P.valueOf(rate) is not None)
check('BF: label from the line (%s)' % r[pid][3], r[pid][3] == 'My label')

# 8 each shipped example, used as it is (copied to lists/<key>.txt), gives the built-in list back:
# the same rows in the same tabs, labels, steps, ranges, options and in-flight editing
EXD = os.path.join(HERE, '..', 'targets', 'edgetx', 'WIDGETS', 'OmniDeck', 'lists') if tgt == 'edgetx' else os.path.join(HERE, '..', 'targets', 'ethos', 'lists')
FG = {'PID', 'Q PID', 'TRIM', 'FW PID', 'MC PID'}   # params.lua FLIGHT_GROUPS: editable in flight by tab name
def sig(r):   # (in flight: the row's own flag or its built-in tab's name; same rule as params.lua)
    return (r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10], bool(r.fl) or r[1] in FG, r.k)
for key, fc, frame, src in (('ap_plane', 'ap', 1, 'plist.lua'), ('ap_copter', 'ap', 2, 'cplist.lua'), ('ap_rover', 'ap', 10, 'rplist.lua'),
                            ('inav', 'inav', 1, 'iplist.lua')):
    ex = open(os.path.join(EXD, key + '_example.txt'), encoding='utf-8').read()
    U = env(fc, {key + '.txt': ex}, frame=frame)
    A = env(fc, {}, mode=1, frame=frame)
    U.run(14); A.run(6)
    lu, la = U.P._list(), A.P._list()
    su = [sig(lu[i]) for i in range(1, len(lu) + 1)]
    sa = [sig(la[i]) for i in range(1, len(la) + 1)]
    diff = [(a, b) for a, b in zip(su, sa) if a != b][:2]
    check('%s_example.txt as the own list = the built-in %s (%d rows, user list %s)%s' % (key, src, len(sa), bool(lu.user), (' diff %s' % diff) if diff else ''),
          lu.user is not None and su == sa and U.P.phase() == 'Your list: lists/%s.txt' % key)
ex = open(os.path.join(EXD, 'bf_example.txt'), encoding='utf-8').read()
U = env('bf', {'bf.txt': ex}); A = env('bf', {}, mode=1)
U.run(20); A.run(20)
lu, la = U.P._list(), A.P._list()
su = [sig(lu[i]) for i in range(1, len(lu) + 1)]
sa = [sig(la[i]) for i in range(1, len(la) + 1)]
check('bf_example.txt as the own list = the built-in Betaflight list (%d rows)' % len(sa), lu.user is not None and su == sa)

# 9 each shipped sample (lists/<key>_sample.txt), copied to lists/<key>.txt: every line loads, nothing skipped
def want_rows(text):
    return [l.split('|')[0].strip() for l in (x.split('#')[0].strip() for x in text.splitlines()) if l and not l.startswith('[')]
for key, fc, frame in (('ap_plane', 'ap', 1), ('ap_copter', 'ap', 2), ('ap_rover', 'ap', 10), ('inav', 'inav', 1), ('bf', 'bf', 1)):
    sm = open(os.path.join(EXD, key + '_sample.txt'), encoding='utf-8').read()
    U = env(fc, {key + '.txt': sm}, frame=frame)
    U.run(14 if fc != 'bf' else 20)
    lu = U.P._list()
    got = [lu[i][2] for i in range(1, len(lu) + 1)]
    w = want_rows(sm)
    check('%s_sample.txt: %d rows loaded, nothing skipped (%s)' % (key, len(w), U.P.phase()),
          lu.user is not None and lu.user.skipped == 0 and [g.lower() for g in got] == [x.lower() for x in w])
if tgt == 'edgetx':
    sm = open(os.path.join(EXD, 'px4_copter_sample.txt'), encoding='utf-8').read()
    U = env('ap', {'px4_copter.txt': sm})
    lst = U.P._px4List('copter')
    X = U.P.px4x
    check('px4_copter_sample.txt: %d rows loaded, nothing skipped (%s, skipped %s)' % (len(want_rows(sm)), X.file, X.skipped),
          lst is not None and X.skipped == 0 and X.file == 'lists/px4_copter.txt' and len(lst) == len(want_rows(sm)))

# 9b params.txt vehicle sections (@copter ...): rows before any @ line are the plane's
PTXT = """# mine
[FLIGHT]
THROTTLE_NUDGE | Nudge
@copter
[FLIGHT]
LOIT_BRK_ACC_M | Climb | 10
@rover
WP_ACCEL
@bogus
NOT_SHOWN
@px4_copter
[MY MC]
MPC_TKO_SPEED | Takeoff spd | 0.1
FW_AIRSPD_TRIM
MPC_YAWRAUTO_MAX
@px4_plane
[MY FW]
FW_T_CLMB_MAX
FW_PSP_OFF
"""
E = env('ap', {}, mode=1, frame=1, ptxt=PTXT); E.run(3); n = E.names()
check('params.txt @: plane gets the rows before any @ (THROTTLE_NUDGE), none of the others; @bogus flagged (skipped %s, line %s)'
      % (E.P.extra.skipped, E.P.extra.badLine),
      'THROTTLE_NUDGE' in n and not any(x in n for x in ('LOIT_BRK_ACC_M', 'WP_ACCEL', 'NOT_SHOWN', 'MPC_TKO_SPEED'))
      and E.P.extra.added == 1 and E.P.extra.badLine == 9)
E = env('ap', {}, mode=1, frame=2, ptxt=PTXT); E.run(8); n = E.names(); r = E.rows()
check('params.txt @copter: LOIT_BRK_ACC_M in FLIGHT with its step, no plane / rover rows (%d rows)' % len(n),
      'LOIT_BRK_ACC_M' in n and r['LOIT_BRK_ACC_M'][1] == 'FLIGHT' and r['LOIT_BRK_ACC_M'][7] == 10
      and 'THROTTLE_NUDGE' not in n and 'WP_ACCEL' not in n and len(n) == 52)
E = env('ap', {}, mode=1, frame=10, ptxt=PTXT); E.run(8); n = E.names()
check('params.txt @rover: WP_ACCEL added (%d rows)' % len(n), 'WP_ACCEL' in n and 'LOIT_BRK_ACC_M' not in n and len(n) == 36)
E = env('ap', {}, mode=1, frame=2, ptxt='[FLIGHT]\nTHROTTLE_NUDGE\n'); E.run(8); n = E.names()
check('params.txt without @ lines: plane rows only, a copter shows none (the X20S n/a rows)', 'THROTTLE_NUDGE' not in n and len(n) == 51)
E = env('ap', {}, mode=1, frame=2, ptxt=PTXT)
l = E.P._px4List('copter'); n = [l[i][2] for i in range(1, len(l) + 1)]; r = {l[i][2]: l[i] for i in range(1, len(l) + 1)}
check('params.txt @px4_copter: MPC_TKO_SPEED built in (skipped); FW_AIRSPD_TRIM + MPC_YAWRAUTO_MAX added (%d rows, x %s)'
      % (len(n), l.x and l.x.added),
      'FW_AIRSPD_TRIM' in n and 'MPC_YAWRAUTO_MAX' in n and r['MPC_YAWRAUTO_MAX'][1] == 'MY MC' and 'FW_PSP_OFF' not in n
      and l.x.added == 2 and n.count('MPC_TKO_SPEED') == 1)
E = env('ap', {}, mode=1, frame=20, ptxt=PTXT)
l = E.P._px4List('vtol'); r = {l[i][2]: l[i] for i in range(1, len(l) + 1)}
tabs = []
for i in range(1, len(l) + 1):
    if l[i][1] not in tabs: tabs.append(l[i][1])
check('params.txt PX4 VTOL: @px4_plane row in MY FW, @px4_copter row in "MC MY MC" or OTHER at 14 tabs (%s, x %s)' % ([x for x in tabs if 'MY' in x], l.x and l.x.added),
      r['FW_PSP_OFF'][1] == 'MY FW' and r['MPC_YAWRAUTO_MAX'][1] in ('MC MY MC', 'OTHER') and r['FW_T_CLMB_MAX'][1] != 'MY FW'
      and l.x.added == 2 and len(tabs) <= 15)   # 14 + OTHER
E = env('ap', {'ap_copter.txt': '[MINE]\nATC_ANGLE_MAX\n'}, mode=2, frame=2, ptxt=PTXT); E.run(8); n = E.names()
check('params.txt with Params page = User and lists/ap_copter.txt: that file is the whole list (%s)' % n, n == ['ATC_ANGLE_MAX'])

# the shipped params_example.txt as params.txt: each vehicle its own rows, nothing skipped
EXP = open(os.path.join(DIR, '..', '..', '..', 'ethos', 'params_example.txt') if tgt == 'edgetx' else os.path.join(DIR, '..', 'params_example.txt'), encoding='utf-8').read()
_got = {}
for nm, frame in (('plane', 1), ('copter', 2), ('rover', 10)):
    E = env('ap', {}, mode=1, frame=frame, ptxt=EXP); E.run(8 if frame != 1 else 2)
    x = E.P._list().x
    _got[nm] = (x.added, x.skipped) if x else None
for nm in ('copter', 'plane'):
    E = env('ap', {}, mode=1, frame=2, ptxt=EXP); l = E.P._px4List(nm)
    _got['px4_' + nm] = (l.x.added, l.x.skipped) if l and l.x else None
check('params_example.txt: rows added / skipped per vehicle %s' % _got,
      _got == {'plane': (8, 0), 'copter': (2, 0), 'rover': (2, 0), 'px4_copter': (1, 0), 'px4_plane': (1, 0)})

# 10 PX4's code is loaded only for a PX4 (Ethos: px4.lua; Lua memory on X18 and smaller radios)
_l = []
for fc, frame in (('ap', 1), ('ap', 2), ('inav', 1), ('bf', 1)):
    E = env(fc, {}, mode=1, frame=frame); E.run(8); _l += list(E.loaded)
check('ArduPilot plane / copter, INAV, Betaflight: px4.lua and the PX4 lists never loaded (%s)' % sorted(set(_l)),
      not any(k.startswith('px4') for k in _l))

if tgt == 'edgetx':
    check('EdgeTX: busiest update %d Lua instructions (%.0f %% of the 20,000 limit)' % (PEAK['n'], PEAK['n'] / 200.0), PEAK['n'] < 14000)

print('\n%s user lists: %d failed' % (tgt, len(fails)))
sys.exit(1 if fails else 0)
