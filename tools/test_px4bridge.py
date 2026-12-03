#!/usr/bin/env python3
"""params.lua with PX4 over the mLRS bridge (Tx Ser Port = cbridge): the PX4 lists from the txt
files, PX4's typed parameters (INT32 bytewise, REAL32), saves of both kinds, the pilot's own list
file, plane / copter / VTOL lists, and the page's PX4 messages. Also: the busiest update stays
well under EdgeTX's 20,000-instruction limit.

    python tools/test_px4bridge.py [edgetx]
"""
import os
import shutil
import sys
import tempfile

import lupa
from lupa import lua52

from fake_px4 import FakePX4

HERE = os.path.dirname(os.path.abspath(__file__))
TGT = {'edgetx': 'targets/edgetx/WIDGETS/OmniDeck', 'x20': 'targets/ethos/x20', 'x18': 'targets/ethos/x18'}
target = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in TGT else 'edgetx'
DIR = os.path.join(HERE, '..', TGT[target])

fails = []
def check(what, cond):
    print(('PASS ' if cond else 'FAIL ') + what)
    if not cond: fails.append(what)

PEAK = {'n': 0, 'where': ''}
LOADS = []


def setup(mav_type=2, list_dir=None, hb_from=0.0, builtin=True):
    """a fresh widget + a fake PX4; list_dir: the folder a pilot's own PX4 txt files are read from;
    builtin=False: the built-in list files are missing"""
    L = (lupa.lua54 if target != 'edgetx' else lua52).LuaRuntime()   # (Ethos: Lua 5.4)
    L.execute('OD_ENV = _ENV')
    L.execute('debug = debug or require("debug")')
    ap = FakePX4(mav_type)
    ap.hb_from = hb_from
    state = {'t': 0.0}
    L.globals().os.clock = lambda: state['t']
    T = L.eval('''function(push) local T = {}
      T.alive = function() return true end
      T.split32 = function(v) if v < 0 then v = v + 4294967296 end return v % 65536, math.floor(v / 65536) end
      T.crsfPush = function(c, d) return push(c, d) end
      return T end''')(lambda c, d: (ap.from_radio(c, [d[i] for i in range(1, len(d) + 1)]), True)[1])
    P = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
    APL = L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read())
    d = (list_dir or DIR).replace('\\', '/').rstrip('/') + '/'
    FILES = {'rover': 'rplist.lua', 'px4': 'px4.lua', 'px4copter': 'px4clist.lua', 'px4plane': 'px4plist.lua'}
    LOADS.clear()
    def load(kind):   # ui.lua's loader: the file, run (an error when it is missing)
        LOADS.append(kind)
        f = os.path.join(DIR, FILES.get(kind, 'cplist.lua'))
        if not builtin and kind != 'px4': raise lupa.LuaError('cannot open ' + FILES.get(kind, 'cplist.lua'))
        return L.execute(open(f, encoding='utf-8').read())
    P.init(T, APL, d + 'params.txt', None, None, load)
    S = L.eval('{ fc = "ArduPilot", link = "CRSF", armed = false, msgs = {}, homeLat = 47.39, homeLon = 8.54 }')
    CNT = L.execute('return function(f) local n = 0 debug.sethook(function() n = n + 1 end, "", 1) f() debug.sethook() return n end')

    def run(sec, dt=0.05, label=''):
        for _ in range(int(sec / dt)):
            state['t'] += dt
            ap.tick(state['t'])
            T.bridgeAt = state['t']
            frs = [L.table_from(f[1:] if c == 0x82 else f) for c, f in ap.frames()]
            def body():
                for f in frs: T.onMavEnv(f)
                P.wakeup(S)
            n = CNT(body)
            if n > PEAK['n']: PEAK['n'], PEAK['where'] = n, label
    return L, P, S, ap, run, state


def helpers(L, P, S, run):
    def LIST():
        return P._list()
    def rows():
        l = LIST()
        return [(l[i][1], l[i][2]) for i in range(1, len(l) + 1)]
    def to_tabs():
        if P.editing(): P.key(S, 'back')
        if P._focus() == 'rows': P.key(S, 'back')
    def tab_names():
        to_tabs()
        for _ in range(60): P.key(S, 'left')
        seen = [P._hi()]
        for _ in range(60):
            P.key(S, 'right')
            if P._hi() == seen[-1]: break
            seen.append(P._hi())
        return seen
    def hi_to(tab):
        to_tabs()
        for _ in range(60): P.key(S, 'left')
        for _ in range(60):
            if P._hi() == tab: return True
            h = P._hi(); P.key(S, 'right')
            if P._hi() == h: return False
        return False
    def rows_of(tab):
        return [n for g, n in rows() if g == tab]
    def read_tab(tab, sec=60):
        hi_to(tab); P.key(S, 'enter'); P.key(S, 'back')
        for _ in range(sec):
            if all(P.valueOf(n) is not None for n in rows_of(tab)): return True
            run(1, label='reading ' + tab)
        return all(P.valueOf(n) is not None for n in rows_of(tab))
    def goto(name):
        hi_to(next(g for g, n in rows() if n == name))
        P.key(S, 'enter')
        for _ in range(120):
            if P._row() == name: break
            P.key(S, 'right')
        run(1)
    def row(name):
        l = LIST()
        for i in range(1, len(l) + 1):
            if l[i][2] == name: return l[i]
    return rows, tab_names, read_tab, goto, row, rows_of


# 1 copter: waits for the heartbeat, then the built-in copter list (px4clist.lua)
L, P, S, ap, run, state = setup(mav_type=2, hb_from=2.0)
rows, tab_names, read_tab, goto, row, rows_of = helpers(L, P, S, run)
run(1.5)
check('nothing asked before the HEARTBEAT (%d reads)' % ap.reads_before_hb, ap.reads_before_hb == 0 and P._list()[1][2] != 'MPC_XY_VEL_MAX')
run(2, label='list load')
check('PX4 copter HEARTBEAT: autopilot %s, MAV_TYPE %s' % (P.mav.ap, P.mav.vtype), P.mav.ap == 12 and P.mav.vtype == 2)
names = [n for _, n in rows()]
check('built-in copter list (%s, %d rows, loaded %s)' % (P.px4x.file, len(names), list(LOADS)),
      P.px4x.file == 'px4clist.lua' and names[0] == 'MPC_XY_VEL_MAX' and len(names) == 40 and P.px4x.skipped == 0
      and LOADS == (['px4copter'] if target == 'edgetx' else ['px4', 'px4copter']))   # (Ethos: px4.lua first, on the first PX4)
tabs = tab_names()
check('copter tabs %s' % tabs, tabs == ['FLIGHT', 'TKO/LAND', 'RETURN', 'FAILSAFE', 'BATTERY', 'RATE PID', 'ATTITUDE'])
check('page not blocked (%s)' % (P._blocked(S),), P._blocked(S) is None)
ok_all = True
for tb in tabs:
    if not read_tab(tb): ok_all = False
bad = []
for n in names:
    ty, v = ap.px[n]
    got = P.valueOf(n)
    if got is None or got is False or (abs(got - v) > (1e-6 if ty == 6 else max(1e-6, abs(v) * 1e-6))):
        bad.append((n, ty, v, got))
check('every copter row read, ints and floats as PX4 has them (bad: %s)' % bad[:4], ok_all and not bad)
r = row('NAV_RCL_ACT')
check('NAV_RCL_ACT %s shown as "%s" (options with gaps: %s)' % (P.valueOf('NAV_RCL_ACT'), r.om[2], list(r.ov.values())),
      P.valueOf('NAV_RCL_ACT') == 2 and r.om[2] == 'Return' and list(r.ov.values()) == [1, 2, 3, 5, 6])

# 2 INT32 option save: 2 -> 3 -> 5 (4 has no name, skipped), sent as INT32, read back
goto('NAV_RCL_ACT')
P.key(S, 'enter'); run(1)
P.key(S, 'right'); P.key(S, 'right')
d = P._draft()
check('wheel on options skips 4: draft %s' % (d[0],), d[0] == 5)
P.key(S, 'left'); P.key(S, 'right')
P.key(S, 'enter'); run(4, label='save int')
check('NAV_RCL_ACT saved as INT32 5 (%s), nothing refused (%s)' % (ap.set_log[-1:], ap.refused),
      ap.px['NAV_RCL_ACT'] == (6, 5) and not ap.refused)
check('"Saved and verified" (%s)' % P.phase(), P.phase() == 'Saved and verified')
P.key(S, 'back'); P.key(S, 'back')

# 3 REAL32 save: MPC_XY_VEL_MAX 12 -> 13 (2 x 0.5)
goto('MPC_XY_VEL_MAX')
P.key(S, 'enter'); run(1)
P.key(S, 'right'); P.key(S, 'right')
P.key(S, 'enter'); run(4, label='save float')
check('MPC_XY_VEL_MAX saved as REAL32 13 (%s)' % (ap.px['MPC_XY_VEL_MAX'],), ap.px['MPC_XY_VEL_MAX'] == (9, 13.0))
check('"Saved and verified" (%s)' % P.phase(), P.phase() == 'Saved and verified')
P.key(S, 'back'); P.key(S, 'back')

# 4 armed: view only
S.armed = True
goto('MPC_XY_VEL_MAX')
P.key(S, 'enter'); run(1)
before = ap.sets
P.key(S, 'right'); P.key(S, 'enter'); run(3)
check('armed: nothing saved (%d sets)' % (ap.sets - before), ap.sets == before)
P.key(S, 'back'); P.key(S, 'back')
S.armed = False

# 5 Params page = User: the pilot's own lists/px4_copter.txt replaces the built-in list; a negative
# INT32; bad lines counted. Auto: the file is not read
own = tempfile.mkdtemp()
os.makedirs(os.path.join(own, 'lists'))
shutil.copy(os.path.join(HERE, 'px4lists', 'px4_copter_default.txt'), own)   # (not read: only lists/px4_copter.txt is)
with open(os.path.join(own, 'lists', 'px4_copter.txt'), 'w', encoding='utf-8') as f:
    f.write('# mine\n[MINE]\nRTL_LAND_DELAY | Land delay | 1 | -1 |  | s\nNAV_DLL_ACT | DL action |  |  |  |  | 0:Off,1:Hold,2:Return\n'
            'not a name\nMPC_XY_VEL_MAX | speed | x\n[GEO] flight\nGF_MAX_HOR_DIST\n')
L, P, S, ap, run, state = setup(mav_type=2, list_dir=own)
run(3)
check('Auto: lists/px4_copter.txt not read (%s)' % P.px4x.file, P.px4x.file == 'px4clist.lua')
P.setListMode(2)
rows, tab_names, read_tab, goto, row, rows_of = helpers(L, P, S, run)
ap.px['RTL_LAND_DELAY'] = (9, -1.0)
ap.px['NAV_DLL_ACT'] = (6, 1)
run(3)
check("User: own lists/px4_copter.txt used (%s): 3 rows, 2 bad lines skipped (first line %s)" % (P.px4x.file, P.px4x.badLine),
      P.px4x.file == 'lists/px4_copter.txt' and [n for _, n in rows()] == ['RTL_LAND_DELAY', 'NAV_DLL_ACT', 'GF_MAX_HOR_DIST']
      and P.px4x.skipped == 2 and P.px4x.badLine == 5)
check('[GEO] flight: row may be edited in flight', row('GF_MAX_HOR_DIST').fl is True)
read_tab('MINE')
check('RTL_LAND_DELAY -1 read (%s)' % P.valueOf('RTL_LAND_DELAY'), P.valueOf('RTL_LAND_DELAY') == -1)
goto('NAV_DLL_ACT')
P.key(S, 'enter'); run(1); P.key(S, 'left'); P.key(S, 'enter'); run(4)
check('INT32 1 -> 0 saved (%s)' % (ap.px['NAV_DLL_ACT'],), ap.px['NAV_DLL_ACT'] == (6, 0) and P.phase() == 'Saved and verified')
shutil.rmtree(own, ignore_errors=True)

# 6 a negative INT32 through the bytes: -1 and -300 both ways
i2b, b2i = P._i2b, P._b2i
rt = [(v, b2i(*[i2b(v)[k] for k in range(1, 5)])) for v in (-1, -300, 0, 5, 70000, -70000)]
check('int32 bytes round trip %s' % rt, all(a == b for a, b in rt))

# 7 plane and VTOL lists
L, P, S, ap, run, state = setup(mav_type=1)
rows, tab_names, read_tab, goto, row, rows_of = helpers(L, P, S, run)
run(3)
pn = [n for _, n in rows()]
check('plane (MAV_TYPE 1): px4plist.lua, %d rows, first %s' % (len(pn), pn[0]),
      P.px4x.file == 'px4plist.lua' and len(pn) == 46 and pn[0] == 'FW_AIRSPD_STALL')
read_tab('LAUNCH')
check('FW_LAUN_DETCN_ON (INT32 boolean) %s shown "%s"' % (P.valueOf('FW_LAUN_DETCN_ON'), row('FW_LAUN_DETCN_ON').om[0]),
      P.valueOf('FW_LAUN_DETCN_ON') == 0 and row('FW_LAUN_DETCN_ON').om[0] == 'Off')
L, P, S, ap, run, state = setup(mav_type=22)
rows, tab_names, read_tab, goto, row, rows_of = helpers(L, P, S, run)
run(3)
vn = [n for _, n in rows()]
vt = tab_names()
check('VTOL (MAV_TYPE 22): plane + copter rows it lacks (%d rows, no name twice)' % len(vn),
      len(vn) == len(set(vn)) and vn[:46] == pn and 'MC_ROLLRATE_P' in vn and P.px4x.file == 'px4plist.lua + px4clist.lua')
check('VTOL tabs (%d) %s' % (len(vt), vt), len(vt) <= 14 and 'MC FLIGHT' in vt and 'MC RATE PID' in vt and 'MC FAILSAFE' not in vt)

vtl = vt
# 7b the built-in rows are the text files' rows: the same list through the text parser
for kind, mt in (('copter', 2), ('plane', 1)):
    own = tempfile.mkdtemp()
    os.makedirs(os.path.join(own, 'lists'))
    shutil.copy(os.path.join(HERE, 'px4lists', 'px4_%s_default.txt' % kind), os.path.join(own, 'lists', 'px4_%s.txt' % kind))
    L, P, S, ap, run, state = setup(mav_type=mt, list_dir=own)
    P.setListMode(2)
    a = P._px4List(kind)
    assert P.px4x.file == 'lists/px4_%s.txt' % kind, P.px4x.file   # (the text, through the parser)
    txt = [[a[i][k] for k in range(1, 11)] + [a[i].fl, a[i].free, a[i].ov and tuple(a[i].ov.values()), a[i].om and tuple(sorted(a[i].om.items()))] for i in range(1, len(a) + 1)]
    L2, P2, S2, ap2, run2, state2 = setup(mav_type=mt)
    b = P2._px4List(kind)
    blt = [[b[i][k] for k in range(1, 11)] + [b[i].fl, b[i].free, b[i].ov and tuple(b[i].ov.values()), b[i].om and tuple(sorted(b[i].om.items()))] for i in range(1, len(b) + 1)]
    check('built-in %s rows == px4_%s_default.txt through the parser (%d rows)' % (kind, kind, len(blt)), txt == blt and P2.px4x.file == ('px4%slist.lua' % kind[0]))
    shutil.rmtree(own, ignore_errors=True)
# 7c a built-in file missing: says which
L, P, S, ap, run, state = setup(mav_type=2, builtin=False)
run(3)
b = P._blocked(S)
check('px4clist.lua missing: %s' % (b,), b is not None and b[0] == 'PX4 parameter list did not load' and 'px4clist.lua' in b[1])

# 8 a PX4 rover: no list; PX4 without the bridge: the cbridge message
L, P, S, ap, run, state = setup(mav_type=10)
run(3)
b = P._blocked(S)
check('PX4 rover: %s' % (b,), b is not None and 'No PX4 parameter list' in b[0])
L, P, S, ap, run, state = setup(mav_type=2)
S.px4 = True
L.globals().os.clock = lambda: 1000.0
b = P._blocked(S)
check('PX4 without the bridge (FM-text guess): %s' % (b,), b is not None and 'cbridge' in b[0])

# 9 CPU: the busiest update of all of the above against EdgeTX's limit (hook every 200, 100 hooks)
if target == 'edgetx':   # (Ethos has no per-update instruction limit)
    check('busiest update %d Lua instructions (%s), %.0f%% of the 20,000 limit' % (PEAK['n'], PEAK['where'], PEAK['n'] / 200.0),
          PEAK['n'] < 14000)

print('%s px4: %d failed' % (target, len(fails)))
sys.exit(1 if fails else 0)
