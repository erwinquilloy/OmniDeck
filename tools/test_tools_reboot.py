"""
TOOLS page, ArduPilot Reboot button, with a flight controller that really restarts: its telemetry
stops for 8 s and no answer ever comes (AP_Frsky_MAVliteMsgHandler reboots at once). Found on a
TX16S MK3 over ELRS, 2026-12-24: the page stayed at "Reboot: sending..." and never went to the main
page, because the telemetry counted as lost (3 s) before the wait for the answer was over (4 s).

  python tools/test_tools_reboot.py [edgetx|x20|x18] [--dir <folder with params.lua + tools.lua>]
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lupa
from fake_mavlite import FakeAP
HERE = os.path.dirname(os.path.abspath(__file__))
TGT = {'edgetx': 'targets/edgetx/WIDGETS/OmniDeck', 'x20': 'targets/ethos/x20', 'x18': 'targets/ethos/x18'}
tgt = next((a for a in sys.argv[1:] if a in TGT), 'edgetx')
DIR = sys.argv[sys.argv.index('--dir') + 1] if '--dir' in sys.argv else os.path.join(HERE, '..', TGT[tgt])
src = lambda n: open(os.path.join(DIR, n), encoding='utf-8').read()
BOX = 21
fails = []
def check(what, cond):
    print(('PASS ' if cond else 'FAIL ') + what)
    if not cond: fails.append(what)

class Rig:
    """one radio + one flight controller. kind: S.Port, CRSF (Stratos: MAVlite), script (stock +
    the OmniDeck script's mailbox), stock (neither)"""
    def __init__(self, kind, down_s=8.0):
        self.kind, self.down_s, self.t, self.off, self.pause = kind, down_s, 0.0, -100.0, -100.0
        self.ap = FakeAP({'Q_ENABLE': 0.0}); self.ap.cmds, self.ap.reboots = [], 0
        self.rep, self.wpage, self.home_at = [], 7, None
        self.L = L = (lupa.lua54 if tgt != 'edgetx' else lupa.lua52).LuaRuntime(unpack_returned_tuples=True)
        G = L.globals(); G.os.clock = lambda: self.t
        for k in ('RIGHT', 'CENTERED'): G[k] = 0
        sens = L.eval('function(push, pop) return { pushFrame = function(self, t) return push(t) end, popFrame = function(self) return pop() end } end')(self.spush, self.spop)
        G.sport = L.eval('function(sn) return { getSensor = function(arg) return sn end } end')(sens)
        self.T = L.eval('''function() local T = {}
          T.split32 = function(v) if v < 0 then v = v + 4294967296 end return v % 65536, math.floor(v / 65536) end
          return T end''')()
        self.T.alive = self.alive
        if kind != 'S.Port': self.T.crsfPush = self.cpush
        self.S = L.eval('{ fc = "ArduPilot", frame = 1, armed = false, msgs = {}, lastRx = 0, lastPt = 0 }')
        self.S.link = 'S.Port' if kind == 'S.Port' else 'CRSF'
        self.P = L.execute(src('params.lua')); self.M = L.execute(src('tools.lua'))
        self.P.init(self.T, L.execute(src('plist.lua')), None)
    def alive(self):       # telem.lua T.alive
        if self.S.mbAt and self.t - self.S.mbAt < 6.5: return True
        return self.t - self.S.lastRx < 3
    up = property(lambda self: self.t - self.off >= self.down_s)
    def cmd(self, pl):     # COMMAND_LONG -> answer or None
        n = self.ap.reboots; r = self.ap.command_long(pl)
        if self.ap.reboots > n: self.off = self.t
        return r
    # S.Port
    def spush(self, t):
        if self.up:
            n = self.ap.reboots; self.ap.uplink(int(t['appId']), int(t['value']))
            if self.ap.reboots > n: self.off = self.t; self.ap.down.clear()
        return True
    def spop(self):
        if not self.ap.down: return None
        a, v = self.ap.down.pop(0)
        if tgt != 'edgetx' and v >= 2**31: v -= 2**32
        return self.L.eval('function(a, v) return { primId = function() return 0x32 end, appId = function() return a end, value = function() return v end } end')(a, v)
    # CRSF
    def cpush(self, c, data):
        c, d = int(c), [int(data[i]) for i in range(1, len(data) + 1)]
        if not self.up: return True
        if self.kind == 'CRSF' and c == 0x80 and d[2] == 0xF4 and d[4] == 76:
            r = self.cmd(d[5:5 + d[3]])
            if r is not None: self.rep.append((self.t + 0.3, 'lite', [0xF4, 3, 77, d[5], d[6], r]))
        if self.kind in ('script', 'stock') and c in (0x2C, 0x2D):
            if self.t - self.pause >= 5: self.pause = self.t      # stock: no telemetry for 5 s
            nm = lambda s: list(s.encode()) + [0]
            if c == 0x2C:
                b = { 0: [0, 11] + nm('ROOT') + ([1, 20] if self.kind == 'script' else [2, 3]) + [0xFF],
                      20: [0, 11] + nm('OmniDeck') + [BOX, 0xFF], BOX: [20, 10] + nm('OD PARAMS') + [0, 32] }.get(d[2])
                if b: self.rep.append((self.t + 0.3, 0x2B, [0xEA, 0xC8, d[2], 0] + b))
            elif d[2] == BOX and d[4] == 76:
                r = self.cmd(d[5:5 + d[3]])
                if r is not None: self.rep.append((self.t + 0.3, 0x2D, [0xEA, 0xC8, BOX, 3, 77, d[5], d[6], r]))
        return True
    def run(self, sec, page=True, dt=0.05):
        for _ in range(int(round(sec / dt))):
            self.t += dt
            if self.up and self.t - self.pause >= 5: self.S.lastRx = self.S.lastPt = self.t
            if not self.up: self.rep.clear()
            for r in [r for r in self.rep if r[0] <= self.t]:
                self.rep.remove(r)
                if r[1] == 'lite': self.T.onMavlite(self.L.table_from(r[2]))
                else: self.S.mbAt = self.t; self.T.onCrsfParam(r[1], self.L.table_from(r[2]))
            if page and self.wpage == 7 and self.M.wakeup(self.P, self.S) == 'home': self.wpage, self.home_at = 1, self.t
    def reboot(self):      # the button: the wheel to Reboot, ENTER, ENTER again to confirm
        while self.M._cur(): self.M.key(self.P, self.S, 'back')
        for _ in range(6): self.M.key(self.P, self.S, 'right')    # Level Accel Gyro Baro Compass Reboot
        self.M.key(self.P, self.S, 'enter'); assert 'again to confirm' in self.res(), self.res()
        self.M.key(self.P, self.S, 'enter'); self.at = self.t
    res = lambda self: self.P.TL.res or ''

for kind in ('CRSF', 'S.Port', 'script'):
    r = Rig(kind); r.run(2)
    if kind == 'script': r.P.TL.run(r.L.table_from({'label': 'Baro', 'cmd': 241, 'p': r.L.table_from([0, 0, 1]), 'wait': 8, 'ok': 'ok'})); r.run(12)
    r.reboot(); r.run(20)
    took = r.home_at - r.at if r.home_at else None
    check('%s: rebooted once, main page %s after the press (result %r)' % (kind, '%.1f s' % took if took else 'NEVER', r.res()),
          r.ap.reboots == 1 and r.home_at is not None and r.res() == '')
    if kind != 'script': check('%s: within 2 s' % kind, took is not None and took <= 2)
    r.wpage = 7; r.run(5)
    check('%s: back on TOOLS later: no old text, stays there (%r)' % (kind, r.res()), r.res() == '' and r.wpage == 7)

# left the page right after the press: no old text, and not thrown back to the main page on return
r = Rig('CRSF'); r.run(2); r.reboot(); r.run(0.2); r.run(15, page=False); r.run(12)
check('CRSF: page left right after the press, back 15 s later: no old text, stays on TOOLS (%r)' % r.res(), r.res() == '' and r.wpage == 7 and r.ap.reboots == 1)
# the script not found yet when Reboot is the first thing pressed: found, then rebooted
r = Rig('script'); r.run(2); r.reboot(); r.run(25)
check('script, Reboot pressed first: rebooted %d time(s), main page %s' % (r.ap.reboots, r.home_at), r.ap.reboots == 1 and r.home_at is not None)
# stock ArduPilot without the script: nothing can reach it, so it must not say it rebooted
r = Rig('stock'); r.run(2); r.reboot(); r.run(25)
check('stock without the script: not taken for a reboot (page %d, %r)' % (r.wpage, r.res()), r.wpage == 7 and 'no answer' in r.res())
# refused by the flight controller (armed there, the radio doesn't know yet): said on the page
r = Rig('CRSF'); r.run(2); r.ap.armed = True; r.reboot(); r.run(20)
check('CRSF: refused: stays on TOOLS and says so (%r)' % r.res(), r.wpage == 7 and r.ap.reboots == 0 and 'failed' in r.res())
# another command waiting when the telemetry goes: it gets a result
r = Rig('CRSF'); r.run(2); r.P.TL.run(r.L.table_from({'label': 'Gyro', 'cmd': 241, 'p': r.L.table_from([1]), 'wait': 8, 'ok': 'ok'}))
r.off = r.t; r.run(20)
check('CRSF: Gyro waiting when the telemetry is lost: gets a result (%r)' % r.res(), 'no answer' in r.res())
print('\n%s: %d failed' % (tgt, len(fails)))
sys.exit(1 if fails else 0)
