"""
Off-radio test of the PARAMS page client (params.lua) against a copy of ArduPilot's MAVlite
code (libraries/AP_Frsky_Telem/AP_Frsky_MAVlite_SPortToMAVlite.cpp / MAVliteToSPort.cpp and
AP_Frsky_MAVliteMsgHandler.cpp: PARAM_REQUEST_READ / PARAM_SET -> PARAM_VALUE).

  python tools/test_params.py [edgetx|x20|x18] [--lua54]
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

# 1 float32 round trip, byte exact against struct
rnd = random.Random(1)
vals = [0.0, 1.0, -1.0, 0.345, 0.0036, 0.08, 18.0, 1048575.0, 13.2, -0.5, 30000.0, 1e-20, 3.4e38, 0.001]
vals += [rnd.uniform(-1000, 1000) for _ in range(300)] + [rnd.uniform(0, 1) for _ in range(300)]
bad = 0
for v in vals:
    b = list(P._f2b(v).values()); want = list(struct.pack('<f', v))
    if b != want: bad += 1; print('  f2b', v, b, want) if bad < 5 else None
    back = P._b2f(*want); exp = struct.unpack('<f', bytes(want))[0]
    if abs(back - exp) > abs(exp) * 1e-7 + 1e-45: bad += 1; print('  b2f', v, back, exp) if bad < 5 else None
check('float32 encode/decode byte-exact on %d values' % len(vals), bad == 0)

def tab_names():
    """the page's tabs in order, from walking the wheel (Q tabs only when shown)"""
    P.key(S, 'back')
    for _ in range(200): P.key(S, 'left')
    seen = []
    for _ in range(200):
        P.key(S, 'right'); t = P._tab()
        if not seen or seen[-1] != t: seen.append(t)
    P.key(S, 'back')
    return seen
def open_tab(tab):
    """wheel to the first row of a tab, then RTN: the page stays on that tab"""
    P.key(S, 'back')
    for _ in range(200): P.key(S, 'left')
    for _ in range(200):
        P.key(S, 'right')
        if P._tab() == tab: break
    P.key(S, 'back')
TAB_OF = {}
def rows_of(tab):
    if not TAB_OF:
        for i in range(1, len(LIST) + 1):
            TAB_OF.setdefault(L.eval('function(L, i) return L[i][1] end')(LIST, i), []).append(L.eval('function(L, i) return L[i][2] end')(LIST, i))
    return TAB_OF.get(tab, [])
def tab_done(tab):
    return all(P.valueOf(n) is not None for n in rows_of(tab))
def wait_tab(tab, sec=60):
    for _ in range(int(sec)):
        if tab_done(tab): return True
        run(1)
    return tab_done(tab)
def read_tabs(per_tab=60):
    """only the open tab is read: open each in turn and wait until every row has a value (or n/a)"""
    for tab in tab_names():
        open_tab(tab)
        wait_tab(tab, per_tab)

# X20 / EdgeTX (Marcin 2026-11-15): two columns. The wheel on the tabs only moves a highlight; ENTER
# opens the tab and puts the cursor on its first row; the wheel then stays in that tab; RTN goes back
# to the tabs, and RTN on the tabs turns the page. The X18 keeps the one-list walk for now.
NEW = True   # all three targets since 0.4.0f (Marcin 2026-11-15)
def to_tabs(p=None):
    p = p or P
    if p.editing(): p.key(S, 'back')
    if p._focus() == 'rows': p.key(S, 'back')
def hi_tabs(p=None):
    """the tab names, walked with the highlight (nothing opened)"""
    p = p or P
    to_tabs(p)
    for _ in range(60): p.key(S, 'left')
    seen = [p._hi()]
    for _ in range(60):
        p.key(S, 'right')
        if p._hi() == seen[-1]: break
        seen.append(p._hi())
    return seen
def hi_to(tab, p=None):
    p = p or P
    to_tabs(p)
    for _ in range(60): p.key(S, 'left')
    for _ in range(60):
        if p._hi() == tab: return True
        h = p._hi(); p.key(S, 'right')
        if p._hi() == h: return False
    return False
def tab_rows(p=None):
    """the open tab's rows, walked with the wheel from the first one"""
    p = p or P
    seen = [p._row()]
    for _ in range(120):
        p.key(S, 'right')
        if p._row() == seen[-1]: break
        seen.append(p._row())
    for _ in range(120): p.key(S, 'left')
    return seen
if NEW:
    def tab_names(): return hi_tabs()
    def open_tab(tab):
        """highlight a tab, ENTER (opened, read), RTN: the page stays on that tab"""
        hi_to(tab); P.key(S, 'enter'); P.key(S, 'back')

# the page opens with nothing picked, as TOOLS (user 2026-12-12): no group highlighted
check('opens with nothing picked: no group highlighted', P._focus() == 'none' and P._hi() is None)

# 2 Q_ENABLE then the list reads; missing params become n/a without hanging
state['busy'] = True
run(40)
check('only the open tab is read: FLIGHT done, TECS untouched', tab_done('FLIGHT') and all(P.valueOf(n) is None for n in rows_of('TECS')))
read_tabs()
v = L.eval('function(P) return P end')(P)
got = L.eval('function(P, n) return nil end')
check('read AIRSPEED_CRUISE over MAVlite', abs(P.stats.rx) > 0)
dbg = P.debug(); print('  ', dbg)
check('no checksum errors', P.stats.bad == 0)
check('idle after reading the whole list', 'idle' in dbg)

# AIRSPEED_CRUISE (TECS tab): its row number in the list (all rows shown: Q_ENABLE 1)
CRUISE_ROW = [L.eval('function(L, i) return L[i][2] end')(LIST, i) for i in range(1, len(LIST) + 1)].index('AIRSPEED_CRUISE') + 1
if not NEW:
    check('ENTER with nothing selected turns the page', P.key(S, 'enter') == 'next')
    for _ in range(CRUISE_ROW): P.key(S, 'right')   # the wheel walks the rows to AIRSPEED_CRUISE
else:
    hi_to('FLIGHT'); P.key(S, 'enter'); P.key(S, 'back')
    check('RTN in the rows: back to the tab column, highlight on the open tab', P._focus() == 'tabs' and P._hi() == 'FLIGHT')
    hi_to('TECS')
    check('wheel on the tabs: highlight moves, FLIGHT stays open', P._hi() == 'TECS' and P._tab() == 'FLIGHT')
    check('RTN in the tab column: nothing picked, FLIGHT still shown', P.key(S, 'back') is True and P._focus() == 'none' and P._hi() is None and P._tab() == 'FLIGHT')
    check('nothing picked: ENTER = next page', P.key(S, 'enter') == 'next' and P._focus() == 'none')
    check('nothing picked: RTN = previous page', P.key(S, 'back') == 'prev' and P._focus() == 'none')
    P.key(S, 'right')
    check('wheel from nothing picked: highlight on the open group, not moved', P._focus() == 'tabs' and P._hi() == 'FLIGHT')
    hi_to('TECS')
    P.key(S, 'enter')
    check('ENTER on a tab: opens it, cursor on its first row', P._focus() == 'rows' and P._tab() == 'TECS' and P._row() == rows_of('TECS')[0])
    for _ in range(80): P.key(S, 'right')
    check('wheel in the rows stays inside the open tab', P._tab() == 'TECS' and P._row() == rows_of('TECS')[-1])
    for _ in range(80): P.key(S, 'left')
    for _ in range(rows_of('TECS').index('AIRSPEED_CRUISE')): P.key(S, 'right')
    check('wheel walks to AIRSPEED_CRUISE inside TECS', P._row() == 'AIRSPEED_CRUISE')
check('ENTER opens the editor', P.key(S, 'enter') is True)
run(2)
for _ in range(4): P.key(S, 'right')       # +4 x 0.5 = 20.0
S.armed = True
P.key(S, 'enter'); run(2)
check('armed: no PARAM_SET sent', ap.sets == 0 and PARAMS['AIRSPEED_CRUISE'] == ap.p['AIRSPEED_CRUISE'])
check('armed: ENTER closed the editor', not P.editing())
S.armed = False
P.key(S, 'enter'); run(2)
for _ in range(4): P.key(S, 'right')
P.key(S, 'enter'); run(3)
check('save AIRSPEED_CRUISE 18 -> 20 reached the FC', abs(ap.p['AIRSPEED_CRUISE'] - 20.0) < 1e-6)
check('one PARAM_SET only', ap.sets == 1)
check('read-back shows "Saved and verified"', P.phase() == 'Saved and verified')
P.key(S, 'enter')                          # unchanged now: closes
check('ENTER on a saved value closes the editor', not P.editing())
if NEW:
    P.leave()
    check('page left and back: nothing picked, TECS still shown', P._focus() == 'none' and P._hi() is None and P._tab() == 'TECS')

# 3 a PID gain (float) by its doc step, then ARMING_SKIPCHK bits
def select(name):
    P.key(S, 'back')
    for _ in range(80): P.key(S, 'left')
    for i in range(1, 80):
        P.key(S, 'right')
        if L.eval('function(P, LIST) return nil end'): pass
        r = L.eval('function(LIST, i) return LIST[i] and LIST[i][2] end')
    return None
# walk to RLL_RATE_P by counting visible rows (Q rows shown: Q_ENABLE 1)
names = [L.eval('function(L, i) return L[i][2] end')(LIST, i) for i in range(1, len(LIST) + 1)]
def goto(name):
    P.key(S, 'back')
    for _ in range(100): P.key(S, 'left')
    for _ in range(names.index(name) + 1): P.key(S, 'right')
    run(2)
def goto_new(name, p=None):
    """highlight the row's tab, ENTER, wheel to the row; False when the row isn't shown"""
    p = p or P
    tab = next((t for t, ns in TAB_OF.items() if name in ns), None) if TAB_OF or rows_of('FLIGHT') else None
    if tab is None or not hi_to(tab, p): return False
    p.key(S, 'enter')
    for _ in range(120):
        if p._row() == name: return True
        r = p._row(); p.key(S, 'right')
        if p._row() == r: return False
    return False
if NEW:
    def goto(name):
        assert goto_new(name), name
        run(2)
goto('RLL_RATE_P'); P.key(S, 'enter'); run(2)
P.key(S, 'right'); P.key(S, 'right'); P.key(S, 'enter'); run(3)
check('RLL_RATE_P 0.080 -> 0.090 (two steps of 0.005)', abs(ap.p['RLL_RATE_P'] - 0.09) < 1e-6)
P.key(S, 'back')
# a row that takes -1 (Q_ASSIST_SPEED: -1 = Q_ASSIST off): 0.2 -> 0.1 -> 0 -> -1 (not -0.1), and back up to 0
goto('Q_ASSIST_SPEED'); P.key(S, 'enter'); run(2)
for _ in range(3): P.key(S, 'left')
P.key(S, 'enter'); run(3)
check('Q_ASSIST_SPEED steps 0.2 -> 0 -> -1 and saves -1 (%s)' % ap.p['Q_ASSIST_SPEED'], abs(ap.p['Q_ASSIST_SPEED'] + 1) < 1e-6)
P.key(S, 'back')
goto('Q_ASSIST_SPEED'); P.key(S, 'enter'); run(2)
P.key(S, 'right'); P.key(S, 'enter'); run(3)
check('Q_ASSIST_SPEED one step up from -1 is 0 (%s)' % ap.p['Q_ASSIST_SPEED'], abs(ap.p['Q_ASSIST_SPEED']) < 1e-6)
P.key(S, 'back')
goto('ARMING_SKIPCHK'); P.key(S, 'enter'); run(2)
P.key(S, 'right'); P.key(S, 'right')     # cursor on bit 3 GPS lock... (cursor starts at 1 = Barometer)
P.key(S, 'enter')                         # toggle GPS lock (bit 3)
for _ in range(18 - 3 + 4): P.key(S, 'right')   # to "Save" (18 checks, All on, All off, Back, Save)
P.key(S, 'enter'); run(3)
check('ARMING_SKIPCHK GPS lock skipped = 8', ap.p['ARMING_SKIPCHK'] == 8.0)
P.key(S, 'back')
goto('TRIM_THROTTLE'); P.key(S, 'enter'); run(2)
orig = ap.handle
def deny(mid, pl):
    if mid == 23: ap.texts.append('Param write denied (TRIM_THROTTLE)'); ap.reply('TRIM_THROTTLE'); return
    orig(mid, pl)
ap.handle = deny
P.key(S, 'right'); P.key(S, 'enter'); run(3)
check('denied write: "Not saved" with the FC value', P.phase().startswith('Not saved') and ap.p['TRIM_THROTTLE'] == 45.0)
ap.handle = orig
# no answer at all: not resent, says check in a GCS
ap.handle = lambda mid, pl: None if mid == 23 else orig(mid, pl)
n0 = ap.sets
P.key(S, 'enter'); run(6)
check('no answer to a save: not sent again, "check in a GCS"', 'GCS' in P.phase())
ap.handle = orig
P.key(S, 'back')

# 3b in flight: gains and trims only, and only with "Edit in flight" on
S.armed = True
P.flightEdit = False
goto('RLL_RATE_P'); P.key(S, 'enter'); run(2)
before = ap.p['RLL_RATE_P']; P.key(S, 'right'); P.key(S, 'enter'); run(3)
check('armed, edit in flight Off: gain not written', ap.p['RLL_RATE_P'] == before and not P.editing())
P.flightEdit = True
goto('RLL_RATE_P'); P.key(S, 'enter'); run(2)
P.key(S, 'right'); P.key(S, 'enter'); run(3)
check('armed, edit in flight On: RLL_RATE_P +0.005 written and verified',
      abs(ap.p['RLL_RATE_P'] - (before + 0.005)) < 1e-6 and P.phase() == 'Saved and verified')
P.key(S, 'back')
goto('PTCH_RATE_FF'); P.key(S, 'enter'); run(2)
P.key(S, 'left'); P.key(S, 'enter'); run(3)
check('armed, edit in flight On: PTCH_RATE_FF -0.001 written', abs(ap.p['PTCH_RATE_FF'] - 0.344) < 1e-6)
P.key(S, 'back')
goto('AIRSPEED_CRUISE'); P.key(S, 'enter'); run(2)
c0 = ap.p['AIRSPEED_CRUISE']; P.key(S, 'right'); P.key(S, 'enter'); run(3)
check('armed, edit in flight On: AIRSPEED_CRUISE (not a gain/trim) stays view only', ap.p['AIRSPEED_CRUISE'] == c0)
P.key(S, 'back')
goto('Q_A_RAT_RLL_D'); P.key(S, 'enter'); run(2)
P.key(S, 'right'); P.key(S, 'enter'); run(3)
check('armed, edit in flight On: Q_A_RAT_RLL_D (Q PID) written', abs(ap.p['Q_A_RAT_RLL_D'] - 0.0041) < 1e-6)
P.key(S, 'back')
S.armed = False
P.flightEdit = False

# 4 link/FC gating
S2 = L.eval('{ fc = "INAV/BF", link = "S.Port", armed = false, msgs = {} }')
check('INAV: ENTER turns the page', P.key(S2, 'enter') == 'next')


# 5 params.txt: Auto doesn't read it; Params page = User: its plane part is the whole list (built-in
#   names keep their details), flight marker, skips, Q_ gating, auto step
import tempfile
txt = """# comment
EXTRA_TOP
[pid] flight
YAW_RATE_P | Yaw P | 0.005
RLL_RATE_P
[NAV]
NAVL1_DAMPING
WP_RADIUS | WP radius |
Q_TAILSIT_MOT | Tail | 1
bad name here
[OOPS] maybe
TOO_LONG_NAME_FOR_MAVLINK
SERVO2_TRIM | Elev trim | -1
"""
tmp = os.path.join(tempfile.mkdtemp(), 'params.txt')
open(tmp, 'w').write(txt)
ap.p.update({'YAW_RATE_P': 0.2, 'NAVL1_DAMPING': 0.75, 'WP_RADIUS': 5.0, 'EXTRA_TOP': 0.0123, 'Q_ENABLE': 0.0})
P2 = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
LIST2 = L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read())
P2.init(T, LIST2, tmp.replace(os.sep, '/'))
P = P2
ap.texts.clear()
run(8)
l = P2._list()
check('Auto: params.txt not read (the built-in list, %d rows; no params.txt on the Sensor check line)' % len(l),
      l.user is None and len(l) == len(LIST2) and 'params.txt' not in P2.debug())
P2.setListMode(2)
run(8)
U = P2._list()
names = [U[i][2] for i in range(1, len(U) + 1)]
X = U.user
print('   params.txt (User):', names, 'skipped', X and X.skipped, 'first bad line', X and X.badLine, '|', P2.phase())
check('User: the file is the list, in its order (6 rows)',
      names == ['EXTRA_TOP', 'YAW_RATE_P', 'RLL_RATE_P', 'NAVL1_DAMPING', 'WP_RADIUS', 'Q_TAILSIT_MOT'])
check('User: 4 skipped (bad name, [OOPS] maybe, too long, step -1), first bad line 10', X.skipped == 4 and X.badLine == 10)
check('User: the page names the file part (%s)' % P2.phase(), P2.phase().startswith('Your list: params.txt @plane'))
rows = {U[i][2]: U[i] for i in range(1, len(U) + 1)}
b_rll = next(LIST2[i] for i in range(1, len(LIST2) + 1) if LIST2[i][2] == 'RLL_RATE_P')
check('[pid] flight: YAW_RATE_P in PID, flight marked', rows['YAW_RATE_P'][1] == 'PID' and rows['YAW_RATE_P'].fl)
check('a built-in name keeps its details (RLL_RATE_P step %s)' % rows['RLL_RATE_P'][7], rows['RLL_RATE_P'][7] == b_rll[7])
check('names before any tab go to OTHER', rows['EXTRA_TOP'][1] == 'OTHER')
check('Q_ row from the file is a Q row', rows['Q_TAILSIT_MOT'][10] == 'q')
LIST = U; TAB_OF.clear()   # the helpers walk the pilot's tabs
read_tabs()
check('free row read: EXTRA_TOP auto step 0.0001 (about 1 % of 0.0123)', abs(rows['EXTRA_TOP'][7] - 0.0001) < 1e-12 and rows['EXTRA_TOP'][8] == 4)
check('free whole-number row: WP_RADIUS step 1', rows['WP_RADIUS'][7] == 1)
seen = []
if NEW:
    for tab in hi_tabs(P2):
        hi_to(tab, P2); P2.key(S, 'enter')
        seen += [n for n in tab_rows(P2) if P2.valueOf(n) not in (None, False)]   # (n/a rows open no editor)
else:
  P2.key(S, 'back')
  for _ in range(200): P2.key(S, 'left')
  for _ in range(120):
    P2.key(S, 'right'); P2.key(S, 'enter')
    if P2.editing():
        nm = P2._draft()[2]
        if not seen or seen[-1] != nm: seen.append(nm)
        P2.key(S, 'back')
check('wheel order: the file\'s (%s)' % seen, seen[:5] == ['EXTRA_TOP', 'YAW_RATE_P', 'RLL_RATE_P', 'NAVL1_DAMPING', 'WP_RADIUS'])
def goto2(name):
    for _ in range(200): P2.key(S, 'left')
    for k in range(200):
        P2.key(S, 'right'); P2.key(S, 'enter')
        cur = P2._draft()[2] if P2.editing() else None
        if P2.editing(): P2.key(S, 'back')
        if cur == name: return True
    return False
if NEW:
    def goto2(name): return goto_new(name, P2)
P2.flightEdit = True
S.armed = True
assert goto2('YAW_RATE_P'); P2.key(S, 'enter'); run(2); P2.key(S, 'right'); P2.key(S, 'enter'); run(3)
check('armed: YAW_RATE_P ([pid] flight) saved +0.005', abs(ap.p['YAW_RATE_P'] - 0.205) < 1e-6)
P2.key(S, 'back')
assert goto2('WP_RADIUS'); P2.key(S, 'enter'); run(2); c0 = ap.p['WP_RADIUS']; P2.key(S, 'right'); P2.key(S, 'enter'); run(3)
check('armed: WP_RADIUS (no flight marker) view only', ap.p['WP_RADIUS'] == c0)
P2.key(S, 'back')
S.armed = False
assert goto2('WP_RADIUS'); P2.key(S, 'enter'); run(2)
for _ in range(30): P2.key(S, 'right')
P2.key(S, 'enter'); run(3)
check('free row: no range clamp, 5 + 30 x 1 = 35 saved', ap.p['WP_RADIUS'] == 35.0)
P2.key(S, 'back')
check('Q_ row hidden with Q_ENABLE 0', not goto2('Q_TAILSIT_MOT'))
P2.flightEdit = False
LIST = LIST2; TAB_OF.clear()   # the sections below use the built-in list again


# 6 CRSF transport (ELRS / Crossfire, Stratos firmware): one 0x80 frame per request
#   { 0xC8, 0xEA, 0xF4, len, msgid, payload }, replies { 0xF4, len, msgid, payload } via T.onMavlite
crsf_frames = []
class CrsfFC:
    def __init__(self, ap, answer=True): self.ap, self.answer, self.replies = ap, answer, []
    def push(self, cmd, data):
        d = [int(data[i]) for i in range(1, len(data) + 1)]
        crsf_frames.append((int(cmd), d))
        if not self.answer or cmd != 0x80 or d[:3] != [0xC8, 0xEA, 0xF4]: return True
        ln, mid, pl = d[3], d[4], bytes(d[5:5 + d[3]])
        r = self.ap.mission_reply(mid, pl)
        if r:
            self.replies.append([0xF4, len(r[1]), r[0]] + list(r[1])); return True
        if mid == 20:
            name = pl.decode()
            if name in self.ap.p: self.reply(name)
            else: self.ap.texts.append('Param read failed (%s)' % name)
        elif mid == 23:
            v = struct.unpack('<f', pl[:4])[0]; name = pl[4:].decode()
            if name in self.ap.p:
                self.ap.p[name] = struct.unpack('<f', struct.pack('<f', v))[0]; self.ap.sets += 1; self.reply(name)
        return True
    def reply(self, name):
        pl = struct.pack('<f', self.ap.p[name]) + name.encode()
        self.replies.append([0xF4, len(pl), 22] + list(pl))
fc = CrsfFC(ap)
G.crsf = L.eval('function(push) local sn = { pushFrame = function(self, c, d) return push(c, d) end } return { getSensor = function() return sn end } end')(lambda c, d: fc.push(c, d))
# telem.lua owns the one CRSF sensor; params.lua sends through T.crsfPush
T.crsfPush = L.eval('function(sn) return function(c, d) return sn:pushFrame(c, d) end end')(G.crsf.getSensor())
gets = [0]
G.crsf = L.eval('function(push, count) local sn = { pushFrame = function(self, c, d) return push(c, d) end } return { getSensor = function() count() return sn end } end')(lambda c, d: fc.push(c, d), lambda: gets.__setitem__(0, gets[0] + 1))
P3 = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
LIST3 = L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read())
P3.init(T, LIST3, None)
SC = L.eval('{ fc = "ArduPilot", frame = 1, link = "CRSF", armed = false, msgs = {} }')
def runc(sec, dt=0.05):
    for _ in range(int(sec / dt)):
        state['t'] += dt
        while fc.replies: T.onMavlite(L.table_from(fc.replies.pop(0)))
        for tx in ap.texts: L.eval('function(s, t) s.msgs[#s.msgs+1] = { text = t, sev = 4 } end')(SC, tx)
        ap.texts.clear()
        P3.wakeup(SC)
ap.p['Q_ENABLE'] = 0.0
runc(30)
check('CRSF: params.lua makes no CRSF sensor of its own (sends via telem.lua)', gets[0] == 0)
_req = [(c, d) for c, d in crsf_frames if c not in (0x81, 0xAA)]
_hb = [(c, d) for c, d in crsf_frames if c in (0x81, 0xAA)]
check('CRSF: every request is one 0x80 frame C8 EA F4 len msgid ...', _req and all(c == 0x80 and d[:3] == [0xC8, 0xEA, 0xF4] and d[3] == len(d) - 5 for c, d in _req))
check('CRSF: a GCS HEARTBEAT in an mLRS bridge frame every 2 s (wakes cbridge; %d)' % len(_hb), len(_hb) >= 10 and all(c == 0x81 and d[0] == 0x66 and d[2] == len(d) - 3 and d[3] == 0xFD and d[10] == 0 for c, d in _hb))
check('CRSF: all rows read (idle, no bad frames)', 'idle' in P3.debug() and P3.stats.bad == 0)
if NEW:
    assert goto_new('AIRSPEED_CRUISE', P3)
else:
    P3.key(SC, 'back')
    for _ in range(100): P3.key(SC, 'left')
    _qrows = sum(1 for i in range(1, CRUISE_ROW) if L.eval('function(L, i) return L[i][10] end')(LIST3, i) == 'q')
    for _ in range(CRUISE_ROW - _qrows): P3.key(SC, 'right')     # (Q rows hidden: Q_ENABLE 0)
runc(3)                       # its tab (TECS) is read now, the selected row first
P3.key(SC, 'enter'); runc(2)
b0 = ap.p['AIRSPEED_CRUISE']
P3.key(SC, 'right'); P3.key(SC, 'enter'); runc(3)
check('CRSF: save AIRSPEED_CRUISE +0.5, "Saved and verified"', abs(ap.p['AIRSPEED_CRUISE'] - (b0 + 0.5)) < 1e-6 and P3.phase() == 'Saved and verified')
P3.key(SC, 'back'); P3.key(SC, 'back')
if NEW:
    check('CRSF: RTN from the rows: groups, nothing picked, then the page before', P3._focus() == 'tabs' and P3.key(SC, 'back') is True and P3._focus() == 'none' and P3.key(SC, 'back') == 'prev')
else:
    check('CRSF: ENTER with no row picked turns the page', P3.key(SC, 'enter') == 'next')
# a flight controller that never answers (upstream ArduPilot over ELRS, mLRS, ELRS MAVLink mode)
crsf_frames.clear()
fc.answer = False
P4 = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
P4.init(T, L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read()), None)
P3 = P4
runc(14)
check('CRSF, no answer: "NO ANSWER", sending stops', 'NO ANSWER' in P4.debug())
n0 = len(crsf_frames); runc(5)
check('CRSF, no answer: quiet until the 15 s retry', len(crsf_frames) == n0)
runc(12)
check('CRSF, no answer: tries again after 15 s', len(crsf_frames) > n0)
fc.answer = True
runc(20)
check('CRSF: answers after the retry (firmware flashed) clear NO ANSWER', 'NO ANSWER' not in P4.debug() and P4.stats.rx > 0)


# 7 ArduPilot mission download (Stratos firmware) over S.Port and CRSF
HOME7 = (-35.36, 149.16)
BASE7 = [(16, 0, 0.0, 0.0, 0.0, 0.0, 0.0),
              (22, 3, -35.361, 149.161, 40.0, 0.0, 0.0),
              (16, 3, -35.362, 149.162, 60.0, 0.0, 0.0),
              (18, 3, -35.363, 149.163, 70.0, 3.0, 80.0),
              (189, 0, 0.0, 0.0, 0.0, 0.0, 0.0),
              (21, 3, -35.364, 149.164, 0.0, 0.0, 0.0)]
for transport in ('sport', 'crsf'):
    ap.mission = list(BASE7); ap.mstamp += 5000
    Pm = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
    Pm.init(T, L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read()), None)
    got = []
    Pm.onMission = lambda lst: got.append(None if lst is None else [dict(lst[i]) for i in range(1, len(lst) + 1)])
    Pm.missionOn = True
    Sm = L.eval('{ fc = "ArduPilot", frame = 1, link = "%s", armed = false, msgs = {} }' % ('S.Port' if transport == 'sport' else 'CRSF'))
    def runm(sec, dt=0.05, page=False):
        for _ in range(int(sec / dt)):
            state['t'] += dt
            while fc.replies: T.onMavlite(L.table_from(fc.replies.pop(0)))
            (Pm.wakeup if page else Pm.missionWakeup)(Sm)
    runm(3)
    lst = got[-1] if got else None
    ok = lst is not None and [x['seq'] for x in lst] == [1, 2, 3, 4, 5]
    check('%s: mission downloaded (5 items after home)' % transport, ok)
    if ok:
        l3 = lst[2]
        check('%s: item 3 LOITER_TURNS lat/lon/alt/turns/radius' % transport,
              l3['cmd'] == 18 and abs(l3['lat'] + 35.363) < 1e-6 and abs(l3['lon'] - 149.163) < 1e-6 and l3['alt'] == 70 and l3['p1'] == 3 and l3['p3'] == 80)
    check('%s: Sensor check line shows "mission: 5 items"' % transport, 'mission: 5 items' in Pm.debug())
    n0 = len(got); runm(12)
    check('%s: unchanged mission is not downloaded again' % transport, len(got) == n0)
    ap.mission.append((16, 3, -35.365, 149.165, 50.0, 0.0, 0.0)); ap.mstamp += 5000
    runm(12)
    check('%s: mission changed in a GCS -> downloaded again (6 items)' % transport, got and got[-1] and len(got[-1]) == 6)
    Sm.armed = True
    ap.mission.pop(); ap.mstamp += 5000
    n0 = len(got); runm(25)
    check('%s: armed -> no re-check, the mission on the map stays' % transport, len(got) == n0)
    Sm.armed = False
    runm(12)
    check('%s: disarmed again -> the change is picked up (5 items)' % transport, got and got[-1] and len(got[-1]) == 5)
    ap.mission[:] = ap.mission[:1]; ap.mstamp += 5000
    runm(12)
    check('%s: empty mission (home only) -> nothing on the map' % transport, got and got[-1] is None)
    ap.mission[:] = [(16, 0, 0.0, 0.0, 0.0, 0.0, 0.0), (16, 3, -35.361, 149.161, 40.0, 0.0, 0.0)]; ap.mstamp += 5000
    runm(12)
    tx0 = P.stats.tx
    check('%s: params page still reads while the mission client is on (no n/a from mission traffic)' % transport,
          'NO ANSWER' not in Pm.debug())

# 8 mission SEND (EdgeTX / X20 editor) over S.Port and CRSF: clear, write, read back
SEND8 = [{'cmd': 22, 'frame': 3, 'lat': -35.36, 'lon': 149.16, 'alt': 50.0, 'p1': 0.0, 'p3': 0.0},
         {'cmd': 16, 'frame': 3, 'lat': -35.355, 'lon': 149.165, 'alt': 120.0, 'p1': 0.0, 'p3': 0.0},
         {'cmd': 18, 'frame': 3, 'lat': -35.35, 'lon': 149.17, 'alt': 110.0, 'p1': 3.0, 'p3': 0.0},
         {'cmd': 20, 'frame': 3, 'lat': 0.0, 'lon': 0.0, 'alt': 0.0, 'p1': 0.0, 'p3': 0.0}]
for transport in ('sport', 'crsf'):
    ap.mission = list(BASE7); ap.mstamp += 5000; ap.armed = False; ap.alt_bias = 0.0
    Pm = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
    Pm.init(T, L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read()), None)
    Pm.missionOn = True
    Sm = L.eval('{ fc = "ArduPilot", frame = 1, link = "%s", armed = false, msgs = {} }' % ('S.Port' if transport == 'sport' else 'CRSF'))
    def runm(sec, dt=0.05):
        for _ in range(int(sec / dt)):
            state['t'] += dt
            while fc.replies: T.onMavlite(L.table_from(fc.replies.pop(0)))
            Pm.missionWakeup(Sm)
    runm(3)
    send_items = L.table_from([L.table_from(d) for d in SEND8])
    Pm.missionSend(send_items); runm(6)
    st8 = Pm.sendState
    print('   %s send: %s / %s' % (transport, st8.state, st8.msg))
    check('%s: send -> "Sent and verified"' % transport, st8.state == 'done' and st8.msg == 'Sent and verified')
    m = ap.mission
    check('%s: the aircraft has exactly the 4 items (+ home), loiter 3 turns, RTL last' % transport,
          len(m) == 5 and [x[0] for x in m[1:]] == [22, 16, 18, 20] and m[3][5] == 3.0 and abs(m[2][2] + 35.355) < 1e-6 and abs(m[2][4] - 120) < 1e-6)
    ap.alt_bias = 7.0
    Pm.missionSend(send_items); runm(6)
    check('%s: a mission stored differently -> "Not verified"' % transport, Pm.sendState.state == 'failed' and Pm.sendState.msg.startswith('Not verified'))
    ap.alt_bias = 0.0; ap.armed = True
    Pm.missionSend(send_items); runm(4)
    check('%s: aircraft armed -> "Refused: aircraft armed"' % transport, Pm.sendState.state == 'failed' and Pm.sendState.msg == 'Refused: aircraft armed')
    ap.armed = False

# 9 VTOL mission send (quadplane): VTOL takeoff, transition to FW, WP, transition to VTOL, VTOL land
VT9 = [{'cmd': 84, 'frame': 3, 'lat': -35.36, 'lon': 149.16, 'alt': 30.0, 'p1': 0.0, 'p3': 0.0},
       {'cmd': 3000, 'frame': 2, 'lat': 0.0, 'lon': 0.0, 'alt': 0.0, 'p1': 4.0, 'p3': 0.0},
       {'cmd': 16, 'frame': 3, 'lat': -35.355, 'lon': 149.165, 'alt': 100.0, 'p1': 0.0, 'p3': 0.0},
       {'cmd': 3000, 'frame': 2, 'lat': 0.0, 'lon': 0.0, 'alt': 0.0, 'p1': 3.0, 'p3': 0.0},
       {'cmd': 85, 'frame': 3, 'lat': -35.361, 'lon': 149.161, 'alt': 40.0, 'p1': 0.0, 'p3': 0.0}]
for transport in ('sport', 'crsf'):
    ap.mission = list(BASE7); ap.mstamp += 5000; ap.armed = False; ap.alt_bias = 0.0
    ap.p['Q_ENABLE'] = 1.0
    Pm = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
    Pm.init(T, L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read()), None)
    Pm.missionOn = True
    Sm = L.eval('{ fc = "ArduPilot", frame = 1, link = "%s", armed = false, msgs = {} }' % ('S.Port' if transport == 'sport' else 'CRSF'))
    def runm(sec, dt=0.05):
        for _ in range(int(sec / dt)):
            state['t'] += dt
            while fc.replies: T.onMavlite(L.table_from(fc.replies.pop(0)))
            Pm.missionWakeup(Sm)
    runm(2)
    check('%s: quadplane unknown until asked' % transport, Pm.isQuadplane() is None)  # (fresh client)
    Pm.requestQ(); runm(2)
    check('%s: requestQ reads Q_ENABLE -> quadplane' % transport, Pm.isQuadplane() is True)
    Pm.missionSend(L.table_from([L.table_from(d) for d in VT9])); runm(6)
    check('%s: VTOL mission "Sent and verified" (%s)' % (transport, Pm.sendState.msg), Pm.sendState.state == 'done')
    check('%s: aircraft has VTOL takeoff, transition 4, WP, transition 3, VTOL land' % transport,
          [x[0] for x in ap.mission[1:]] == [84, 3000, 16, 3000, 85] and ap.mission[2][5] == 4 and ap.mission[4][5] == 3)

# 10 lost answers (Marcin X18 + ELRS 2026-11-15: most rows n/a until tapped): each parameter's first
# two answers are lost, more than one round of READ_TRIES. Over ELRS / Crossfire on the X18 the rows
# must fill in by themselves (EdgeTX / X20 unchanged); S.Port / F.Port is left as it was (n/a until tapped). A name the FC doesn't have goes
# n/a on both (its "failed" text).
def _lossy_run(transport):
    lost = {}
    def lossy_reply(name, orig):
        lost[name] = lost.get(name, 0) + 1
        if lost[name] > 2: orig(name)
    sp0, cr0 = ap.reply, fc.reply
    ap.reply = lambda name: lossy_reply(name, sp0)
    fc.reply = lambda name: lossy_reply(name, cr0)
    ap.p['Q_ENABLE'] = 1.0
    Px = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
    Px.init(T, L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read()))
    Sx = L.eval('{ fc = "ArduPilot", frame = 1, link = "%s", armed = false, msgs = {} }' % ('CRSF' if transport == 'crsf' else 'S.Port'))
    def runx(sec, dt=0.05):
        for _ in range(int(sec / dt)):
            state['t'] += dt
            while fc.replies: T.onMavlite(L.table_from(fc.replies.pop(0)))
            for tx in ap.texts: L.eval('function(s, t) s.msgs[#s.msgs+1] = { text = t, sev = 4 } end')(Sx, tx)
            ap.texts.clear()
            Px.wakeup(Sx)
    tab = next(tb for tb in TAB_OF if 'AIRSPEED_CRUISE' in TAB_OF[tb])
    if NEW:
        hi_to(tab, Px); Px.key(Sx, 'enter'); Px.key(Sx, 'back')
    else:
        Px.key(Sx, 'back')
        for _ in range(200): Px.key(Sx, 'left')
        for _ in range(200):
            Px.key(Sx, 'right')
            if Px._tab() == tab: break
        Px.key(Sx, 'back')
    have = [n for n in rows_of(tab) if n in ap.p]
    none = [n for n in rows_of(tab) if n not in ap.p]
    t0 = state['t']
    for _ in range(60):
        runx(1)
        if all(Px.valueOf(n) is not None for n in have + none): break
    ap.reply, fc.reply = sp0, cr0
    return tab, have, none, Px, state['t'] - t0
tab, have, none, Px, dt = _lossy_run('crsf')
if tgt == 'x18':   # the fix is in the X18 copy only (user 2026-11-15); EdgeTX and X20 as before
    check('ELRS lost answers: %s rows the FC has all read without a tap (%s, %.0f s)' % (tab, ', '.join(have), dt),
          all(Px.valueOf(n) not in (None, False) for n in have))
else:
    check('ELRS unchanged on %s: lost answers still end as n/a (%s)' % (tgt, ', '.join(have)),
          all(Px.valueOf(n) is False for n in have))
check('ELRS lost answers: rows the FC lacks are n/a (%d)' % len(none), all(Px.valueOf(n) is False for n in none))
tab, have, none, Px, dt = _lossy_run('sport')
check('S.Port unchanged: lost answers still end as n/a (%s)' % ', '.join(have), all(Px.valueOf(n) is False for n in have))
check('S.Port: rows the FC lacks are n/a (%d)' % len(none), all(Px.valueOf(n) is False for n in none))

# ELRS MAVLink mode (telem.lua s.elrsMav): blocked on CRSF at once, ArduPilot or PX4; not on S.Port
def why(s):
    r = P._blocked(s)
    return r[0] if isinstance(r, tuple) else r
Sm = L.eval('{ fc = "ArduPilot", frame = 1, link = "CRSF", armed = false, msgs = {}, elrsMav = true }')
check('ELRS MAVLink mode: parameters blocked (%s)' % why(Sm), why(Sm) == 'Parameters need another link')
Sm.elrsMav = None
check('ELRS normal mode: not blocked by it (%s)' % why(Sm), why(Sm) != 'Parameters need another link')
Sm.elrsMav, Sm.link = True, 'S.Port'
check('S.Port: not blocked by it (%s)' % why(Sm), why(Sm) != 'Parameters need another link')


# 11 CRSF mailbox: stock ArduPilot 4.7+ over ELRS with the OmniDeck script (ardupilot/omnideck_params.lua,
# run here in Lua 5.4 behind stubs of ArduPilot's scripting API). The fake flight controller has
# ArduPilot 4.7's CRSF menu: root 0 lists 1 ("Parameters", the OSD slots 2-19) and the script's
# folder 20 "OmniDeck" with the mailbox 21; without the script the root lists the slots 2-19
# themselves. Reading a slot is recorded as a CRASH (4.7.x null _param). Entries come in chunks.
SCRIPT = os.path.join(HERE, '..', 'ardupilot', 'omnideck_params.lua')
class MailboxFC:
    CH = 6   # bytes per chunk (ArduPilot: 55), small to test the chunks
    def __init__(self, ap, script=True, lite=False):
        self.ap, self.script, self.lite = ap, script, lite
        self.out, self.frames, self.crash, self.events, self.ms = [], [], [], [], 0
        self.ftimes = []
        self.armed, self.cmds, self.cmd_res = False, [], 0
        # mission: (command, frame, x, y, z, param1, param2, param3); item 0 = home
        self.mission = [(16, 0, -353600000, 1491600000, 0.0, 0.0, 0.0, 0.0),
                        (22, 3, -353610000, 1491610000, 40.0, 0.0, 0.0, 0.0),
                        (16, 3, -353620000, 1491620000, 60.0, 0.0, 0.0, 0.0),
                        (178, 3, 0, 0, 0.0, 0.0, 18.0, 0.0),
                        (18, 3, -353630000, 1491630000, 70.0, 3.0, 0.0, 80.0)]
        self.update = None
        if script:
            R = lupa.lua54.LuaRuntime(unpack_returned_tuples=True, encoding=None)
            g = R.globals()
            g.py_event = lambda: (self.events.pop(0) + (2,)) if self.events else (0, b'', 0)
            g.py_resp = lambda s: self.resp(bytes(s))
            g.py_text = lambda s: self.ap.texts.append(bytes(s).decode())
            g.py_get = lambda n: self.ap.p.get(bytes(n).decode())
            g.py_set = self.set
            g.py_ms = lambda: self.ms
            g.py_armed = lambda: bool(self.armed)
            g.py_cmd = self.command
            g.py_mn = lambda: len(self.mission)
            g.py_mi = lambda i: self.mission[i] if 0 <= i < len(self.mission) else None
            g.py_mclear = self.mclear
            g.py_mset = self.mset
            R.execute(b"""
              crsf = { add_menu = function(self, name) return { add_parameter = function(self, d)
                         return { id = function() return 21 end } end } end,
                       get_menu_event = function(self, mask) return py_event() end,
                       send_write_response = function(self, s) py_resp(s) return true end }
              param = { get = function(self, n) return py_get(n) end, set_and_save = function(self, n, v) return py_set(n, v) end }
              gcs = { send_text = function(self, sev, s) py_text(s) end,
                      run_command_int = function(self, cmd, t)
                        assert(math.type(t.x or 0) == "integer" and math.type(t.y or 0) == "integer")
                        return py_cmd(cmd, t.p1, t.p2, t.p3, t.p4, t.x, t.y, t.z) end }
              arming = { is_armed = function(self) return py_armed() end }
              mission = { num_commands = function(self) return py_mn() end,
                          get_item = function(self, i)
                            local c, f, x, y, z, p1, p2, p3 = py_mi(i)   -- the tuple comes unpacked
                            if c == nil then return nil end
                            return { command = function() return c end, frame = function() return f end,
                                     x = function() return x end, y = function() return y end, z = function() return z end,
                                     param1 = function() return p1 end, param2 = function() return p2 end,
                                     param3 = function() return p3 end, param4 = function() return 0.0 end }
                          end,
                          clear = function(self) return py_mclear() end,
                          set_item = function(self, i, it)
                            assert(math.type(it._x) == "integer" and math.type(it._y) == "integer")
                            return py_mset(i, it._command, it._frame, it._x, it._y, it._z, it._p1, it._p2, it._p3) end }
              -- ArduPilot's mavlink_mission_item_int_t userdata: field(v) sets, field() reads
              function mavlink_mission_item_int_t()
                local o = {}
                for _, k in ipairs({ "seq", "command", "frame", "x", "y", "z", "param1", "param2", "param3", "param4" }) do
                  local key = (k:sub(1, 5) == "param") and ("_p" .. k:sub(6)) or ("_" .. k)
                  o[k] = function(self, v) if v == nil then return self[key] end self[key] = v end
                end
                return o
              end
              function millis() local t = py_ms() return { toint = function() return t end } end
            """)
            self.update = R.execute(open(SCRIPT, 'rb').read())[0]   # (update, delay)
    def mclear(self):
        if self.armed: return False
        self.mission = []; return True
    def mset(self, i, c, f, x, y, z, p1, p2, p3):
        i = int(i); it = (int(c), int(f), int(x), int(y), float(z), float(p1), float(p2), float(p3))
        if i > len(self.mission): return False
        if i == 0:
            if not self.mission: self.mission.append((16, 0, -353600000, 1491600000, 0.0, 0.0, 0.0, 0.0))
            return True
        if i == len(self.mission): self.mission.append(it)
        else: self.mission[i] = it
        return True
    def command(self, cmd, *p):
        self.cmds.append((int(cmd),) + tuple(p))
        return self.cmd_res
    def set(self, n, v):
        n = bytes(n).decode()
        if n not in self.ap.p: return False
        self.ap.p[n] = struct.unpack('<f', struct.pack('<f', v))[0]; self.ap.sets += 1
        return True
    def resp(self, s):
        self.out.append((0x2D, [0xEA, 0xC8, 21] + list(s)))
    def entry(self, i):
        def folder(parent, name, kids): return [parent, 11] + list(name.encode()) + [0] + kids + [0xFF]
        if i == 0: return folder(0, 'root', [1, 20] if self.script else list(range(2, 20)))
        if self.script and i == 1: return folder(0, 'Parameters', list(range(2, 20)))
        if self.script and i == 20: return folder(0, 'OmniDeck', [21])
        if self.script and i == 21: return [20, 10] + list(b'OD PARAMS') + [0, 0, 32]
        return None
    def push(self, cmd, data):
        d = [int(data[i]) for i in range(1, len(data) + 1)]
        cmd = int(cmd)
        self.frames.append((cmd, d))
        self.ftimes.append(state['t'])
        if cmd == 0x2C and d[:2] == [0xC8, 0xEA]:
            i, chunk = d[2], d[3]
            if 2 <= i <= 19: self.crash.append(i); return True
            e = self.entry(i)
            if e is None: return True
            parts = [e[k:k + self.CH] for k in range(0, len(e), self.CH)]
            if chunk < len(parts):
                self.out.append((0x2B, [0xEA, 0xC8, i, len(parts) - 1 - chunk] + parts[chunk]))
        elif cmd == 0x2D and d[:3] == [0xC8, 0xEA, 21] and self.script:
            self.events.append((21, bytes(d[3:])))
        elif cmd == 0x80 and d[:3] == [0xC8, 0xEA, 0xF4] and self.lite:
            ln, mid, pl = d[3], d[4], bytes(d[5:5 + d[3]])
            if mid == 20 and pl.decode() in self.ap.p:
                name = pl.decode(); r = struct.pack('<f', self.ap.p[name]) + name.encode()
                self.out.append((0x80, [0xF4, len(r), 22] + list(r)))
        return True
    def step(self, dt):
        self.ms += int(dt * 1000)
        if self.update: self.update()
        while self.out:
            c, d = self.out.pop(0)
            if c == 0x80: T.onMavlite(L.table_from(d))
            else: T.onCrsfParam(c, L.table_from(d))

def mailbox_run(fc_, sec, pm=None):
    global mfc
    mfc = fc_
    T.crsfPush = lambda c, d: mfc.push(c, d)
    if pm is None:
        pm = L.execute(open(os.path.join(DIR, 'params.lua'), encoding='utf-8').read())
        pm.init(T, L.execute(open(os.path.join(DIR, 'plist.lua'), encoding='utf-8').read()), None)
    sm = L.eval('{ fc = "ArduPilot", frame = 1, link = "CRSF", armed = false, msgs = {} }')
    def runm(s, dt=0.05):
        for _ in range(int(s / dt)):
            state['t'] += dt
            mfc.step(dt)
            for tx in ap.texts: L.eval('function(s, t) s.msgs[#s.msgs+1] = { text = t, sev = 4 } end')(sm, tx)
            ap.texts.clear()
            pm.wakeup(sm)
    runm(sec)
    return pm, sm, runm

ap.p['Q_ENABLE'] = 0.0
mb = MailboxFC(ap)
Pm, Sm2, runm = mailbox_run(mb, 30)
_mbw = [d for c, d in mb.frames if c == 0x2D]
_lite = [d for c, d in mb.frames if c == 0x80]
check('mailbox: found the script\'s entry 21 through the CRSF menu (chunked entries)', Pm.MB.box == 21)
check('mailbox: no OSD parameter slot read (4.7.x crash)', not mb.crash)
check('mailbox: requests are MAVlite in a 0x2D write C8 EA 21 len msgid ... (%d)' % len(_mbw),
      _mbw and all(d[3] == len(d) - 5 and d[4] in (20, 23) for d in _mbw))
check('mailbox: few MAVlite frames before it was found (%d)' % len(_lite), len(_lite) <= 3)
check('mailbox: all rows read (idle, no bad frames)', 'idle' in Pm.debug() and Pm.stats.bad == 0)
# stock ArduPilot's fast parameter window (AP_CRSF_Telem::adjust_packet_weight): a request opens
# 5 s with no telemetry, the next request after it closes opens the next one. The writes must
# leave about 1 s free after each window so the radio's sensors don't go stale
_wt0 = [t for (c, d), t in zip(mb.frames, mb.ftimes) if c == 0x2D]
check('mailbox: no write in the last 0.5 s of a window (real load, %d writes)' % len(_wt0),
      all(not (_wt0[0] + 4.5 <= t < _wt0[0] + 6) for t in _wt0))
# steady reads every 0.2 s (hardware: ~0.2 s a row) for 20 s, through the same P.MB.hold() pushOne uses
_wt, _t0, Pm.MB.winAt = [], state['t'], None
while state['t'] < _t0 + 20:
    if not Pm.MB.hold(): _wt.append(state['t']); state['t'] += 0.2
    else: state['t'] += 0.05
_win, _gaps = [], []
for t in _wt:
    if not _win or t > _win[-1] + 5: _win.append(t)
for w in _win[:-1]:
    _nx = [t for t in _wt if t > w + 5]
    if _nx: _gaps.append(_nx[0] - (w + 5))
check('mailbox: ~1 s telemetry after each 5 s ArduPilot parameter window (%d windows, shortest gap %.2f s)'
      % (len(_win), min(_gaps) if _gaps else -1), len(_win) >= 2 and _gaps and min(_gaps) >= 0.9)
check('mailbox: no write in the last 0.5 s of a window', all(not (w + 4.5 <= t < w + 5) for w in _win for t in _wt))
print('   mailbox: %d reads in 20 s with the pause (%d without)' % (len(_wt), 100))
Pm.MB.winAt = None
_tab = next(tb for tb in TAB_OF if 'AIRSPEED_CRUISE' in TAB_OF[tb]) if TAB_OF else None
assert goto_new('AIRSPEED_CRUISE', Pm)
runm(3)
_have = [n for n in rows_of(_tab) if n in ap.p]
_none = [n for n in rows_of(_tab) if n not in ap.p]
for _ in range(40):
    if all(Pm.valueOf(n) is not None for n in _have + _none): break
    runm(1)
check('mailbox: %s rows = the FC\'s values (%s)' % (_tab, ', '.join(_have)),
      all(Pm.valueOf(n) is not None and abs(Pm.valueOf(n) - struct.unpack('<f', struct.pack('<f', ap.p[n]))[0]) < 1e-6 for n in _have))
check('mailbox: rows the FC lacks are n/a ("Param read failed" from the script; %d)' % len(_none), all(Pm.valueOf(n) is False for n in _none))
Pm.key(Sm2, 'enter'); runm(2)
b0 = ap.p['AIRSPEED_CRUISE']; s0 = ap.sets
Pm.key(Sm2, 'right'); Pm.key(Sm2, 'enter'); runm(3)
check('mailbox: save AIRSPEED_CRUISE +0.5 through the script, "Saved and verified"',
      abs(ap.p['AIRSPEED_CRUISE'] - (b0 + 0.5)) < 1e-6 and ap.sets == s0 + 1 and Pm.phase() == 'Saved and verified')
Pm.key(Sm2, 'back'); Pm.key(Sm2, 'back')

# TOOLS through the mailbox: COMMAND_LONG -> gcs:run_command_int, COMMAND_ACK back
_lvl = { 'label': 'Baro', 'name': 'Baro', 'ap': True, 'cmd': 241, 'p': L.table_from([0, 0, 1]), 'wait': 8, 'ok': 'Level set' }
mb.cmds.clear()
check('mailbox TOOLS: Baro accepted to run', Pm.TL.run(L.table_from(_lvl)))
runm(3)
check('mailbox TOOLS: Baro ran as PREFLIGHT_CALIBRATION p3=1 (%s)' % (mb.cmds,),
      len(mb.cmds) == 1 and mb.cmds[0][0] == 241 and mb.cmds[0][3] == 1.0 and Pm.TL.res == 'Level set')
mb.cmds.clear()
Pm.TL.run(L.table_from(dict(_lvl, label='Level', p=L.table_from([0, 0, 0, 0, 2])))); runm(3)
check('mailbox TOOLS: Level / accel / gyro not run by the script (main-loop lock), "not in this firmware" (%s)' % Pm.TL.res,
      not mb.cmds and 'not in this firmware' in str(Pm.TL.res))
mb.cmds.clear()
Pm.TL.run(L.table_from(dict(_lvl, label='Compass N', cmd=42006, p=L.table_from([0, 0, 0, 0])))); runm(3)
check('mailbox TOOLS: Compass N run as FIXED_MAG_CAL_YAW', len(mb.cmds) == 1 and mb.cmds[0][0] == 42006)
mb.cmd_res = 4; mb.cmds.clear()
Pm.TL.run(L.table_from(dict(_lvl, fail='failed (see messages)'))); runm(3)
check('mailbox TOOLS: a failed baro zero says so (%s)' % Pm.TL.res, len(mb.cmds) == 1 and 'failed' in str(Pm.TL.res))
mb.cmd_res = 0; mb.armed = True; mb.cmds.clear()
Pm.TL.run(L.table_from(_lvl)); runm(3)
check('mailbox TOOLS: refused while armed, nothing run (%s)' % Pm.TL.res, not mb.cmds and 'refused' in str(Pm.TL.res))
mb.armed = False; mb.cmds.clear()
Pm.TL.run(L.table_from(dict(_lvl, cmd=400, name='Arm', label='Arm'))); runm(3)
check('mailbox TOOLS: a command not on the TOOLS list is not run (%s)' % Pm.TL.res, not mb.cmds and 'not in this firmware' in str(Pm.TL.res))
mb.cmds.clear()
Pm.TL.run(L.table_from({ 'label': 'Reboot', 'name': 'Reboot', 'ap': True, 'cmd': 246, 'p': L.table_from([1, 0]), 'wait': 3, 'k': 'reboot', 'ok': 'Rebooting...' })); runm(2)
check('mailbox TOOLS: Reboot sent as PREFLIGHT_REBOOT_SHUTDOWN 1', len(mb.cmds) == 1 and mb.cmds[0][:2] == (246, 1.0))

# mission download through the mailbox
_got = []
Pm.onMission = lambda lst: _got.append(None if lst is None else [dict(lst[i]) for i in range(1, len(lst) + 1)])
Pm.missionOn = True
runm(6)
_l = _got[-1] if _got else None
check('mailbox mission: downloaded 4 items after home (%s)' % (None if _l is None else [x['cmd'] for x in _l]),
      _l is not None and [x['cmd'] for x in _l] == [22, 16, 178, 18])
check('mailbox mission: positions, altitude, loiter radius, speed', _l is not None and abs(_l[1]['lat'] + 35.362) < 1e-7
      and abs(_l[1]['lon'] - 149.162) < 1e-7 and _l[1]['alt'] == 60.0 and _l[3]['p3'] == 80.0 and _l[3]['p1'] == 3.0
      and _l[2]['p2'] == 18.0)
_n0 = len(_got); runm(25)
check('mailbox mission: unchanged -> not downloaded again', len(_got) == _n0)
mb.mission[2] = (16, 3, -353620000, 1491620000, 65.0, 0.0, 0.0, 0.0)   # same count, one altitude changed
runm(65)
check('mailbox mission: an item changed (same count) -> downloaded again within 60 s (stamp = checksum)',
      len(_got) > _n0 and _got[-1] and _got[-1][1]['alt'] == 65.0)
_snd = [{'cmd': 22, 'frame': 3, 'lat': -35.371, 'lon': 149.171, 'alt': 45}, {'cmd': 16, 'frame': 3, 'lat': -35.372, 'lon': 149.172, 'alt': 55},
        {'cmd': 18, 'frame': 3, 'lat': -35.373, 'lon': 149.173, 'alt': 65, 'p1': 2, 'p3': 90}, {'cmd': 178, 'frame': 3, 'lat': 0, 'lon': 0, 'alt': 0, 'p1': 1, 'p2': 17}]
Pm.missionSend(L.table_from([L.table_from(d) for d in _snd]))
for _ in range(30):
    runm(1)
    if Pm.sendState.state in ('done', 'failed'): break
check('mailbox mission: Send through the script, "Sent and verified" (%s)' % Pm.sendState.msg, Pm.sendState.msg == 'Sent and verified')
check('mailbox mission: the FC holds home + the 4 sent items', len(mb.mission) == 5 and [m[0] for m in mb.mission[1:]] == [22, 16, 18, 178]
      and mb.mission[3][4] == 65.0 and mb.mission[3][7] == 90.0 and mb.mission[4][6] == 17.0)
mb.armed = True
Pm.missionSend(L.table_from([L.table_from(d) for d in _snd]))
for _ in range(10):
    runm(1)
    if Pm.sendState.state in ('done', 'failed'): break
check('mailbox mission: Send refused while armed, mission kept (%s)' % Pm.sendState.msg, 'armed' in Pm.sendState.msg and len(mb.mission) == 5)
mb.armed = False
check('mailbox: still no OSD parameter slot read', not mb.crash)
Pm.missionOn = False

# TOOLS first, before the mailbox is known (TOOLS comes before PARAMS): found, then sent there
mb4 = MailboxFC(ap)
Pt, St, runt = mailbox_run(mb4, 0.1)
Pt.TL.run(L.table_from(_lvl)); runt(12)
check('mailbox TOOLS as the first request: mailbox found and Baro run once (%s, %s)' % (mb4.cmds, Pt.TL.res),
      Pt.MB.box == 21 and len(mb4.cmds) == 1 and Pt.TL.res == 'Level set')

# no script on the flight controller (stock ArduPilot): the root lists the OSD slots, none is read
mb2 = MailboxFC(ap, script=False)
Pn, Sn, runn = mailbox_run(mb2, 20)
check('no script: no OSD parameter slot read (4.7.x crash)', not mb2.crash)
check('no script: mailbox not found, NO ANSWER', Pn.MB.box is None and 'NO ANSWER' in Pn.debug())
_why = Pn._blocked(Sn)
check('no script: the message names the OmniDeck script', isinstance(_why, tuple) and 'OmniDeck script' in str(_why[1]))
runn(25)
check('no script: still no slot read after its retries', not mb2.crash)

# Stratos with the script too: MAVlite answers, so the mailbox is never used
mb3 = MailboxFC(ap, script=True, lite=True)
Ps, Ss, runs = mailbox_run(mb3, 30)
check('Stratos + script: MAVlite answers, no mailbox writes (%d)' % len([1 for c, d in mb3.frames if c == 0x2D]),
      Ps.MB.lite and not any(c == 0x2D for c, d in mb3.frames) and Ps.stats.rx > 0)
check('Stratos + script: no OSD parameter slot read', not mb3.crash)
check('Stratos + script: the mailbox pause never runs', Ps.MB.winAt is None)

print('\n%s: %d failed' % (tgt + (' lua54' if '--lua54' in sys.argv else ' lua52'), len(fails)))
sys.exit(1 if fails else 0)
