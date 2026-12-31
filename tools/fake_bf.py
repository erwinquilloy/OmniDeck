"""A Betaflight flight controller for the PARAMS page tests (sim_edgetx.py / sim.py, link "MSP").

Answers MSPv2 over the radio link like fake_inav_settings.FakeInav (same chunking, CRSF and S.Port),
with Betaflight's fixed-layout blocks instead of named settings. Modelled on msp.c of Betaflight
4.5.5 (MSP API 1.46) and 2025.12.5 (API 1.47); 2026.6.2 (1.48) and 2026.12.2 (1.49) keep the layouts:
  MSP_PID 112 / SET 202        15 bytes; SET reads all 15 with no length check
  MSP_PID_ADVANCED 94 / SET 95  SET: 17 bytes, then each later group only if enough bytes remain
  MSP_RC_TUNING 111 / SET 204   SET needs 10; roll rate / expo also moves pitch if they were equal
  MSP_FILTER_CONFIG 92 / SET 93 SET: 5 bytes (the first = gyro LPF1 low byte), then guarded groups
  MSP_STATUS_EX 150             armed = flight mode flags bit 0, PID profile at 10, rate profile at 14
  MSP_EEPROM_WRITE 250          refused while armed
  MSP_DATAFLASH_SUMMARY 70      flags u8 (1 ready, 2 supported), sectors, size, used u32 (BfFlash)
  MSP_DATAFLASH_ERASE 72        answered at once; used = 0 from the start, ready only when the chip is through
A SET shorter than Betaflight reads without a check is answered with an error here (on a real FC it
would read past the request), so a client bug shows up as a failed save.
"""
import time

from fake_inav_settings import FakeInav

PID, ADV, RC, FIL = 112, 94, 111, 92
SIM = 140   # MSP_SIMPLIFIED_TUNING / SET 141: 53 bytes, SET takes the whole block and applies it
SET = {202: PID, 95: ADV, 204: RC, 93: FIL}
# SET groups after the unconditional part: (start offset, length), each applied only if the bytes
# remaining are at least its length (msp.c "if (sbufBytesRemaining(src) >= N)")
GROUPS = {
    ADV: (17, [(17, 2), (19, 4), (23, 2), (25, 14), (39, 7), (46, 1), (47, 3), (50, 7), (57, 4)]),
    RC: (10, [(10, 1), (11, 1), (12, 1), (13, 1), (14, 2), (16, 6), (22, 1), (23, 1)]),
    FIL: (5, [(5, 8), (13, 4), (17, 1), (18, 10), (28, 9), (37, 8), (45, 2), (47, 2)]),
}


def put(b, o, v, n):
    for i in range(n): b[o + i] = (v >> (8 * i)) & 0xFF


def get(b, o, n): return sum(b[o + i] << (8 * i) for i in range(n))


class BfFlash:
    """the blackbox flash chip (flashfs.c, blackbox_io.c; the same on 4.5.2 / 2025.12.5 / 2026.6.2 / 2026.12.2)"""
    MB = 1048576

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.chip = True            # False = no flash chip (SD card board): all zeros
        self.device = 'flash'       # blackbox_device: anything else = an erase does nothing
        self.size, self.used = 16 * self.MB, int(3.2 * self.MB)
        self.erase_s = 40           # W25Q128: 40 s typical
        self.until = None
        self.erases = 0             # erase commands taken
        self.lose = None            # 'answer' / 'request': the next erase loses its answer / never arrives
        self.stale = None           # the next summary answer (a late copy of an older one)
        self.mute = False           # the summary is not answered

    def ready(self): return self.until is None or self.clock() >= self.until

    def erase(self):
        """a second erase while the chip is busy: Betaflight's main loop waits for the first one"""
        self.erases += 1
        if self.device != 'flash': return
        assert self.ready(), 'a second erase during an erase: Betaflight would freeze'
        self.used, self.until = 0, self.clock() + self.erase_s

    def summary(self):
        if self.stale is not None:
            out, self.stale = self.stale, None
            return out
        if not self.chip: return [0] * 13
        w = lambda v: list(int(v).to_bytes(4, 'little'))
        return [2 | (1 if self.ready() else 0)] + w(self.size // 65536) + w(self.size) + w(self.used)


class FakeBF(FakeInav):
    def __init__(self, api=46, bridge=False, nofeat=False):
        super().__init__(bridge=bridge)
        self.api = api
        self.nofeat = nofeat    # a build without USE_DYN_NOTCH_FILTER / USE_RPM_FILTER: zeros, writes ignored
        self.pid_prof, self.rate_prof = 0, 0
        self.sets = []          # (cmd, payload length) of every SET taken
        # one set of blocks per PID profile / rate profile (the FC answers for the active one)
        self.prof = [self._profile(i) for i in range(4)]
        self.rates = [self._rates(i) for i in range(4)]
        self.fil_global = None
        self.fil = [self._filters(i) for i in range(4)]
        self.tools = []         # (cmd, payload) of every TOOLS command taken
        self.trim = [0, 0]      # acc trim pitch, roll (MSP_ACC_TRIM 240 / MSP_SET_ACC_TRIM 239)
        from fake_cal import BfCal
        self.cal = BfCal()      # CALIBRATING arming disable flag (TOOLS page); the sim sets cal.clock
        self.sensors = 0x2F     # acc, baro, compass (bit 2), GPS, gyro
        self.feat = 1 << 7      # MSP_FEATURE_CONFIG: the GPS switched on
        self.flash = BfFlash()  # blackbox chip (TOOLS page); the sim sets flash.clock

    def _profile(self, i):
        p = [0] * 15
        for ax, (P, I, D) in enumerate(((45, 80, 40), (47, 84, 46), (45, 80, 0))):
            p[ax * 3:ax * 3 + 3] = [P + i, I, D]
        a = [0] * 61                                          # the same 61 bytes on 4.5 / 2025.12 / 2026.6
        for o, v in ((32, 120), (34, 125), (36, 120)): put(a, o, v, 2)
        a[39:43] = [30, 34, 0, 37]
        a[17], a[30], a[46], a[47], a[49] = 60, 5, 15, 100, 30   # angle limit, throttle boost, relax cutoff, motor limit, dyn idle
        put(a, 21, 80, 2)                                     # anti gravity
        a[51:55] = [25, 15, 100, 7]                           # FF smoothing, boost, max rate limit, jitter
        a[57], a[58] = 0, 65; put(a, 59, 1350, 2)             # TPA mode PD, rate 65 %, breakpoint 1350
        # sliders: RPY, all 1.00; D-term and gyro filter sliders ON at 1.00 (as Betaflight's defaults)
        s = [2, 100, 100, 100, 100, 100, 100, 100, 100] + [0] * 8 + [1, 100] + [0] * 16 + [1, 100] + [0] * 16
        return {PID: p, ADV: a, SIM: s, 'base': list(p)}

    def _rates(self, i):
        r = [0] * (24 if self.api >= 47 else 23)
        r[0], r[1], r[2], r[3], r[4] = 7, 0, 67, 67, 67      # ACTUAL: centre 70 deg/s, max 670
        r[6], r[7] = 50, 0
        r[10], r[11], r[12], r[13] = 0, 7, 7, 0
        r[22] = 3 if i == 0 else 0                           # rates_type: profile 1 ACTUAL, others BETAFLIGHT
        return r

    def _filters(self, i):
        f = [0] * 49
        put(f, 20, 250, 2); f[0] = 250 & 0xFF                # gyro LPF1 static (also the low byte at 0)
        put(f, 22, 500, 2)                                   # gyro LPF2
        put(f, 26, 150, 2)                                   # D-term LPF2
        for o, v in ((29, 250), (31, 500), (33, 75), (35, 150), (39, 300), (41, 100), (45, 600)): put(f, o, v, 2)
        f[43], f[44], f[48] = 3, 100, 3
        if self.api >= 48:   # 2026.6 (API 1.48): RPM fade range u16, RPM Q u16, 3 harmonic weights
            f += [50, 0, 0xF4, 0x01, 100, 100, 100]
        if self.nofeat:
            for o in (37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 48): f[o] = 0
        return f

    def block(self, cmd):
        if cmd in (PID, ADV, SIM): return self.prof[self.pid_prof][cmd]
        if cmd == RC: return self.rates[self.rate_prof]
        return self.fil[self.pid_prof]

    def value(self, cmd, off, n=1): return get(self.block(cmd), off, n)

    def reply(self, cmd, p):
        if cmd == 2: return [ord(c) for c in 'BTFL'], False
        if cmd == 1: return [0, 1, self.api], False
        if cmd == 3:
            if self.api >= 49: return [26, 12, 2] + [9] + [ord(c) for c in '2026.12.2'], False
            if self.api >= 48: return [26, 6, 2] + [8] + [ord(c) for c in '2026.6.2'], False
            return ([25, 12, 5] + [9] + [ord(c) for c in '2025.12.5']) if self.api >= 47 else [4, 5, 5], False
        if cmd == 36: return list(self.feat.to_bytes(4, 'little')), False
        if cmd == 101:   # MSP_STATUS: cycle time, i2c errors, sensors, modes, PID profile, load, gyro cycle, flags
            return [125, 0, 0, 0, self.sensors & 0xFF, self.sensors >> 8, 1 if self.armed else 0, 0, 0, 0, self.pid_prof,
                    30, 0, 0, 0, 0, 30, 0, 0, 0, 0, 0], False
        if cmd == 150:
            out = [0, 0, 0, 0, 0, 0] + [1 if self.armed else 0, 0, 0, 0] + [self.pid_prof, 0, 0, 4, self.rate_prof]
            # sensors u16 at 4; no extra flight mode bytes, 30 arming disable flags, CALIBRATING = bit 12
            out[4:6] = [self.sensors & 0xFF, self.sensors >> 8]
            out = out + [0, 30] + list(((1 << 12) if self.cal.calibrating() else 0).to_bytes(4, 'little')) + [0]
            return (out + [3, 0]) if self.api >= 48 else out, False   # 2026.6: battery profile count / index
        if cmd == 250:
            if self.armed: return [], True
            self.stores += 1
            return [], False
        if cmd in (PID, ADV, RC, FIL, SIM): return list(self.block(cmd)), False
        if cmd == 141:
            # MSP_SET_SIMPLIFIED_TUNING reads all 53 bytes with no length check, then
            # applySimplifiedTuning: here roll / pitch P = base x master x P&I (the real formula is longer)
            if len(p) < 53: return [], True
            pr = self.prof[self.pid_prof]
            pr[SIM][:] = p[:53]
            if p[0] > 0:
                for ax in (0, 1):
                    pr[PID][ax * 3] = round(pr['base'][ax * 3] * p[1] * p[5] / 10000)
            self.sets.append((cmd, len(p)))
            return [], False
        # TOOLS page: calibrations refused while armed; MSP_SELECT_SETTING bit 7 = rate profile, a PID
        # profile change is ignored while armed (no error), out of range -> 0; nothing here saves
        if cmd in (205, 206, 68, 210, 239):
            self.tools.append((cmd, list(p)))
        if cmd in (205, 206):
            if not self.armed: (self.cal.acc_tap if cmd == 205 else self.cal.mag_start)()
            return [], self.armed
        if cmd == 68: return [0], False
        if cmd == 70: return (None if self.flash.mute else self.flash.summary()), False
        if cmd == 72:
            lose, self.flash.lose = self.flash.lose, None
            if lose == 'request': return None, False
            self.flash.erase()
            return (None if lose == 'answer' else []), False
        if cmd == 210:
            v = p[0]
            if v & 0x80:
                v &= 0x7F
                self.rate_prof = v if v < 4 else 0
            elif not self.armed:
                self.pid_prof = v if v < 4 else 0
            return [], False
        if cmd == 240:
            return [self.trim[0] & 0xFF, (self.trim[0] >> 8) & 0xFF, self.trim[1] & 0xFF, (self.trim[1] >> 8) & 0xFF], False
        if cmd == 239:
            s16 = lambda o: (p[o] | (p[o + 1] << 8)) - (0x10000 if p[o + 1] & 0x80 else 0)
            self.trim = [s16(0), s16(2)]
            return [], False
        if cmd in SET:
            get_cmd = SET[cmd]
            b = self.block(get_cmd)
            if get_cmd == PID:
                if len(p) < 15: return [], True
                b[0:15] = p[0:15]
                self.sets.append((cmd, len(p)))
                return [], False
            first, groups = GROUPS[get_cmd]
            if len(p) < first: return [], True
            if get_cmd == RC:
                # roll rc rate / expo: pitch follows when it was equal (msp.c MSP_SET_RC_TUNING)
                if b[12] == b[0]: b[12] = p[0]
                if b[13] == b[1]: b[13] = p[1]
                b[0:10] = p[0:10]
            elif get_cmd == FIL:
                b[0:5] = p[0:5]
                put(b, 20, p[0], 2)                          # the first byte sets gyro LPF1 (u8)
                keep = list(b) if self.nofeat else None
            else:
                b[0:first] = p[0:first]
            pos = first
            for start, n in groups:
                if start >= len(b): break
                if len(p) - pos >= n:
                    b[start:start + n] = p[pos:pos + n]
                    pos += n
            if get_cmd == FIL and self.nofeat:
                for o in (37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 48): b[o] = 0   # not compiled in: discarded
            self.sets.append((cmd, len(p)))
            return [], False
        return [], True


def run_erase(ttap, twait, pt, fl, leap, log=print, tag='', shot=None):
    """the blackbox erase on the TOOLS page; ttap(name), twait(cond, what[, n]) from the sim, fl = FakeBF.flash,
    leap(s) = that long without the page (no wakeup)"""
    TL, MB = pt.TL, BfFlash.MB
    res = lambda: TL.res or ''
    def settle(s=5):   # the page reads the chip every 4 s
        t = fl.clock()
        twait(lambda: fl.clock() - t >= s, 'time passes', 3000)
    def reset(used=3.2, **kw):
        fl.chip, fl.device, fl.erase_s, fl.until, fl.used, fl.lose = True, 'flash', 40, None, int(used * MB), None
        for k, v in kw.items(): setattr(fl, k, v)
        settle()
        return fl.erases
    def start(used='3.2'):
        ttap('Erase blackbox')
        assert res() == 'Tap Erase log again to delete all logs (%s MB)' % used, res()
        ttap('Erase blackbox')
    # asks first; one tap alone erases nothing
    n = reset()
    ttap('Erase blackbox'); settle()
    assert fl.erases == n and fl.used > 0, 'one tap erases nothing'
    if shot: shot('ask')
    # a normal erase: not "erased" before the chip is through, although used = 0 at once
    n, t0 = reset(), None
    start()
    twait(lambda: res().startswith('Erasing the blackbox: '), 'erase running', 600)
    t0 = fl.clock()
    assert fl.used == 0 and not fl.ready()
    twait(lambda: fl.clock() - t0 > 12, 'erase for a while', 3000)
    assert res().startswith('Erasing the blackbox: ') and TL.resCol == 'warn', res()
    if shot: shot('run')
    ttap('Erase blackbox'); ttap('Erase blackbox')
    assert fl.erases == n + 1, 'no second erase while the first one runs'
    twait(lambda: res().startswith('Blackbox erased'), 'erased', 3000)
    assert fl.ready() and res() == 'Blackbox erased (16.0 MB free)' and TL.resCol == 'ok', res()
    assert fl.erases == n + 1, fl.erases
    if shot: shot('done')
    # another button right after the erase, then Erase again: never a second erase
    n = reset(); start()
    twait(lambda: res().startswith('Erasing the blackbox'), 'erase taken', 600)
    ttap('Acc calibration')
    t0 = fl.clock()
    while fl.clock() - t0 < 12:
        ttap('Erase blackbox'); ttap('Erase blackbox'); settle(0.5)   # (a refused tap takes no time in sim.py)
    assert fl.erases == n + 1, 'no second erase after another button'
    twait(lambda: fl.ready(), 'chip through', 3000)
    # the slowest chip (W25Q128: 200 s)
    n = reset(erase_s=200); start('3.2')
    twait(lambda: res().startswith('Blackbox erased'), 'slow chip erased', 9000)
    assert fl.ready() and fl.erases == n + 1
    # away from the page for longer than the "no answer" time, the erase finishes meanwhile
    n = reset(erase_s=80); start()
    twait(lambda: res().startswith('Erasing the blackbox: '), 'erase running', 600)
    seen = []
    leap(90)
    twait(lambda: seen.append(res()) or res().startswith('Blackbox erased'), 'erased while away', 900)
    assert not any('no answer' in x for x in seen) and fl.erases == n + 1, seen
    # Betaflight silent for good after the erase was taken
    n = reset(); start()
    twait(lambda: res().startswith('Erasing the blackbox: '), 'erase running', 600)
    fl.mute = True
    twait(lambda: res() == 'Blackbox: no answer from Betaflight, check it in the Configurator' and TL.resCol == 'bad', 'no answer at all', 3000)
    fl.mute = False
    # the answer lost: sent once all the same, and the result comes from the chip
    n = reset(lose='answer'); start()
    twait(lambda: res().startswith('Erasing the blackbox: '), 'answer lost: erase seen running', 900)
    twait(lambda: res() == 'Blackbox erased (16.0 MB free)', 'answer lost: erased', 3000)
    assert fl.erases == n + 1, ('answer lost: sent once', fl.erases - n)
    # the request lost: says so, nothing erased
    n = reset(lose='request'); start()
    twait(lambda: res() == 'Not erased: no answer from Betaflight, try again' and TL.resCol == 'bad', 'request lost', 900)
    assert fl.erases == n and fl.used > 0
    # ... with an empty chip "used = 0" proves nothing
    n = reset(used=0, lose='request'); start('0.0')
    twait(lambda: res() == 'Not erased: no answer from Betaflight, try again', 'request lost, empty chip', 900)
    # a late copy of a read from before the erase is not the result
    n = reset(); old = fl.summary(); start(); fl.stale = old
    twait(lambda: fl.stale is None, 'late copy read', 600)
    twait(lambda: res().startswith('Blackbox erased') or res().startswith('Not erased'), 'result', 3000)
    assert res() == 'Blackbox erased (16.0 MB free)' and fl.ready(), res()
    # blackbox set to another device: Betaflight answers and erases nothing
    n = reset(device='serial'); start()
    twait(lambda: res().startswith('Not erased'), 'other device', 900)
    assert res() == "Not erased: Betaflight's blackbox isn't set to the flash chip" and fl.used > 0, res()
    # no chip: not even asked
    n = reset(chip=False)
    ttap('Erase blackbox')
    assert res().startswith('No blackbox flash chip found') and fl.erases == n, res()
    if shot: shot('nochip')
    reset()
    log('TOOLS Betaflight blackbox erase %s: asks, progress, 200 s chip, away from the page, silent, lost answer / request, late copy, other device, no chip OK' % tag)
