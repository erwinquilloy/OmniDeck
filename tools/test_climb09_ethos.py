"""Ethos: the climb rate byte of the CRSF altitude frame (0x09), which the radio reads together with the frame's checksum
(telem.lua MS.climb, X20 and X18). A quad standing still showed +1.8 on an X20S (2026-12-31).
  python tools/test_climb09_ethos.py [x20 | x18]"""
import math, os, random, sys
from lupa import lua54
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
fails = 0
SEED0 = int(os.environ.get('SEED0', 0))   # other flights
def check(ok, what):
    global fails
    print(('  ok   ' if ok else '  FAIL ') + what); fails += 0 if ok else 1
def crc(bs):
    c = 0
    for x in bs:
        c ^= x
        for _ in range(8): c = ((c << 1) ^ 0xD5) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c
assert crc(b'123456789') == 0xBC
def packed(vs):   # calcVerticalSpeedPacked (Betaflight), get_vertical_speed_packed (ArduPilot)
    return max(-127, min(127, round(math.log(abs(vs) + 1) / 0.026))) * (-1 if vs < 0 else 1)
def frame09(alt, vs):   # what Ethos makes of the frame: (Altitude, VSpeed)
    d = round(alt * 10) + 10000
    if d >= 0x8000: d = round(alt) | 0x8000
    b = packed(vs) & 0xFF; raw = b << 8 | crc([9, d >> 8, d & 255, b])
    return ((d - 10000) / 10 if d < 0x8000 else d & 0x7FFF), (raw - 65536 if raw > 32767 else raw) / 100
class Radio:
    def __init__(self, which, armed=True, inav=None):
        src = open(os.path.join(ROOT, 'targets', 'ethos', which, 'telem.lua'), encoding='utf-8').read()
        i = src.index('function MS.sum09'); j = src.index('\nend\n', src.index('function MS.climb(kind')) + 5
        L = self.L = lua54.LuaRuntime(); self.s = L.table_from({'armed': armed}); L.globals().ARM_ = self.s; L.globals().INAV_ = inav; self.t = 0.0; self.v = self.a = None
        L.globals().T_ = lambda: self.t; L.globals().S_ = lambda k: self.v if k == 'vspd' else self.a
        self.climb = L.execute('local MS, now, s = { inav = INAV_ }, T_, ARM_\nlocal function srcVal(k) return S_(k) end\nlocal function toMS(v) return v end\nlocal toM = toMS\n' + src[i:j] + 'return MS.climb')
    def read(self, dt=0.05, kind='crsf'):
        self.t += dt; r = self.climb(kind); return r[0] if isinstance(r, tuple) else r
for which in sys.argv[1:] or ('x20', 'x18'):
    print(which)
    r = Radio(which, False); r.a, r.v = frame09(0, 0)
    check(r.v == 1.79 and all(abs(r.read()) < 0.001 for _ in range(600)), 'no barometer, no GPS, disarmed: the radio says %.2f, shown 0' % r.v)
    r = Radio(which, None); r.a, r.v = frame09(0, 0); n = [abs(r.read()) < 0.001 for _ in range(600)].index(True)
    check(n * 0.05 < 3.2 and all(abs(r.read()) < 0.001 for _ in range(600)), 'the same, armed or not known: 0 after %.1f s' % (n * 0.05))
    for before in (0, 5, 300):   # after another craft's flight (values read right), altitude and climb change together; then armed
        r = Radio(which, True)
        for k in range(before): r.a, r.v = 100 + k / 10, 2 + k % 40 / 100; r.read()
        r.s['armed'] = False; r.a, r.v = frame09(0, 0); e1 = [abs(r.read()) for _ in range(120)]
        r.s['armed'] = True; e2 = [abs(r.read()) for _ in range(600)]
        check(max(e1[4:] + e2) < 0.001, 'after %d values of another craft: 0 disarmed and armed' % before)
    for armed in (False, None, True):   # the altitude sensor comes 1 s after the climb's
        r = Radio(which, armed); al, r.v = frame09(0, 0); [r.read() for _ in range(20)]; r.a = al; e = [abs(r.read()) for _ in range(600)]
        check(max(e[70:]) < 0.001, 'the altitude 1 s late, armed %s: 0' % armed)
    r = Radio(which, False); worst = 0
    for d in range(-9999, 22768, 7):   # every kind of height, climb 0
        r.a, r.v = frame09(d / 10, 0); worst = max(worst, abs(r.read()))
    r.a, r.v = frame09(2600, 0); worst = max(worst, abs(r.read()))
    check(worst < 0.001, 'any altitude from -1000 to 2600 m, climb 0: shown 0')
    r = Radio(which, False); worst = 0
    for vs in [x / 10 for x in range(-250, 251)]:
        r.a, r.v = frame09(random.Random(vs).uniform(0, 400), vs); worst = max(worst, abs(r.read() - vs) / (1 + abs(vs)))
    check(worst < 0.0135, 'climb -25 to +25 m/s: the real one comes out, %.1f %% off at most (the byte\'s own steps)' % (100 * worst))
    # both frames in turn, in flight, with the altitude read just before and just after its frame
    rnd = random.Random(3); r = Radio(which); alt, vs, worst, late, raw, off = 5.0, 0.0, 0, 0, 0, 0
    for k in range(12000):
        vs = max(-6, min(6, vs + rnd.gauss(0, 0.15))); alt = max(0, alt + vs * 0.1)
        if k % 2: r.v = round(vs, 2)
        else:
            a, r.v = frame09(alt, vs)
            if k % 4: r.a = a
        raw = max(raw, abs(r.v - vs)); e = r.read(0.05); r.a = r.a if k % 2 else a; e2 = r.read(0.05)
        if k > 20: worst = max(worst, abs(e2 - vs)); late = max(late, abs(e - vs)); off += abs(e2 - vs) > 0.3
    check(worst < 1.3 and late < 1.5 and off < 12000 * 0.005, 'in flight, 20 min, both frames: %d of 12000 values more than 0.3 m/s off, %.1f at most, %.1f when the climb comes before its altitude (the radio itself up to %.0f m/s off)' % (off, worst, late, raw))
    r = Radio(which); r.a, r.v = frame09(10, 0); r.read(); r.v = 5.0   # a sudden real climb, 0x07 only
    t0 = r.t
    while r.read() != 5.0 and r.t < t0 + 2: pass
    check(r.t - t0 <= 0.11, 'a sudden real climb of 5 m/s shows after %.2f s' % (r.t - t0))
    # a radio that reads the frame right (a later Ethos): nothing may be changed
    rnd = random.Random(5); r = Radio(which); alt, vs, bad, big = 5.0, 0.0, 0, 0
    for k in range(40000):
        vs = max(-6, min(6, vs + rnd.gauss(0, 0.15))); alt = max(0, alt + vs * 0.1); r.v = round(vs, 2)
        if k % 2: r.a = round(alt, 1)
        e = r.read(0.1)
        if e != r.v and k > 15: bad += 1; big = max(big, abs(e - r.v))
    check(bad == 0, 'a radio that reads it right, 66 min in flight: %d of 40000 values changed, by %.2f m/s at most' % (bad, big))
    # a climb of any size that stops, both frames in turn: back to 0 at once and never stuck, also with a still altitude after it
    worst, off, num, stuck = 0, 0, 0, 0
    for k in range(400):
        vs = 0.1 * (k % 60 + 1) * (-1 if k % 2 else 1); r = Radio(which); alt = 30.0 + k / 10
        for j in range(40):
            v = vs if j < 20 else 0.0; alt += v * 0.2
            if j % 2: r.v = round(v, 2)
            else: r.a, r.v = frame09(alt, v)
            for _ in range(4): e = r.read(0.05)
            if j > 7 and j not in (20, 21): worst = max(worst, abs(e - v)); off += abs(e - v) > 0.12; num += 1
            if j > 25: stuck = max(stuck, abs(e))
    check(off <= num * 0.005 and stuck < 0.01, 'a climb or sink of 0.1 to 6 m/s that stops, 400 times: %d of %d values off (a right one that looks like a wrong one by chance), by %.2f m/s at most; level again: %.2f' % (off, num, worst, stuck))
    # what flies with what: the frames each one sends, on a radio that misreads 0x09 and on one that reads it right
    #   barometer (with or without GPS): 0x07 and 0x09 with the height; GPS only: 0x07 and 0x09 with height 0.0 always;
    #   INAV: 0x07, and a 0x09 without a climb; neither: 0x09 with 0 and 0
    for name, sends in (('barometer, with or without GPS', 'baro'), ('GPS only', 'gps'), ('INAV', 'inav'), ('neither', 'none')):
        for wrong in (True, False):
            off = num = 0; worst = was = 0.0; bigs = [0]; ground = 0.0
            for seed in range(SEED0, SEED0 + 60):
                rnd = random.Random(seed); r = Radio(which, False, sends == 'inav'); alt, vs, T, n, sent = 0.0, 0.0, 0.0, seed % 2, 0.0
                every = (0.1, 0.2, 0.5, 1.0)[seed % 4]; goal = 0.0; nx = 0.0; hist = []; gone = rnd.uniform(20, 60)   # (no telemetry for 6 s: the values stand)
                while T < 72:
                    T += 0.05; r.s['armed'] = T > 12
                    if sends != 'none' and T > 15:           # (before: on the ground, disarmed 12 s, then armed)
                        if rnd.random() < 0.02: goal = rnd.choice((0, 0, 1, 2, 3, 5, 8, -1, -2, -3, -6)) + rnd.gauss(0, 0.1) if alt > 5 else rnd.choice((0, 2, 4))
                        vs += max(-0.4, min(0.4, goal - vs)); alt += vs * 0.05
                        if abs(vs) < 0.1: vs = 0.0     # (Betaflight's dead band)
                    if T >= nx and not gone < T < gone + 6:
                        nx += every; n += 1; h = 0.0 if sends in ('gps', 'none') else alt
                        if n % 2 and sends != 'none': r.v = round(vs, 2); sent = vs
                        elif sends == 'inav': r.a = round(h, 1)
                        elif wrong: r.a, r.v = frame09(h, vs); sent = vs
                        else: r.a = round(h, 1); r.v = round((math.exp(abs(packed(vs)) * 0.026) - 1) * (-1 if vs < 0 else 1), 2); sent = vs
                    if r.v is None: continue
                    e = r.read(0.05)
                    if T <= 15: ground = max(ground, abs(e)); continue
                    num += 1
                    hist = (hist + [sent])[-2:]              # (a jump of over 1 m/s may wait for the next read)
                    d = min(abs(e - x) / (1 + abs(x)) for x in hist)
                    off += d > 0.03; big = getattr(r, 'big', 0) + (min(abs(e - x) for x in hist) > 1.05); r.big = big; bigs[0] += min(abs(e - x) for x in hist) > 1.05; worst = max(worst, min(abs(e - x) for x in hist)); was = max(was, abs(r.v - sent))
            check(off <= num * 0.004 if wrong and sends in ('baro', 'gps') else off == 0 and ground < 0.001,   # (nothing at all may change where the radio is right)
                  '%-31s %s: %d of %d reads off, %d by more than 1 m/s, %.2f at most (the radio itself: %.1f); on the ground %.2f' % (name, 'radio misreads 0x09' if wrong else 'radio reads it right', off, num, bigs[0], worst, was, ground))
    r = Radio(which); r.a, r.v = 0.0, 1.79
    check(r.read(kind='sport') == 1.79, 'S.Port / F.Port: not touched')
    r.v = None; check(r.read() is None, 'no sensor: none')
    r = Radio(which, False); r.a, r.v = 0.0, 1.8; check(abs(r.read()) < 0.001, 'a sensor with one decimal, 1.8 for 1.79: shown 0')
print('ALL PASS' if not fails else 'FAILED: %d' % fails); sys.exit(1 if fails else 0)
