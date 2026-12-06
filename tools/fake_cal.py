"""Calibration progress of INAV and Betaflight, for the TOOLS page tests (sim.py, sim_edgetx.py).

INAV 9.1 (sensors/acceleration.c, sensors/compass.c, fc/fc_msp.c):
  MSP_ACC_CALIBRATION 205   takes the side facing up now (getPrimaryAxisIndex, None = tilted: ignored);
                            once calibrated only "level" (index 0) is taken, and it starts all 6 again;
                            a side is sampled for 500 ms (kept only if still); a side already taken
                            is not taken again; all 6 -> calculated and saved, or (failure) all cleared
  MSP_MAG_CALIBRATION 206   mag zero = 0 at once, the new zero after mag_calibration_time (30 s), saved
  MSP_CALIBRATION_DATA 14   position flags u8 (0x3F when calibrated; bit of index i = BITMAP[i]),
                            acc zero 3 x s16, acc gain 3 x s16, mag zero 3 x s16, opflow u16, mag gain 3 x s16
Betaflight 4.5.5 / 2025.12.5 / 2026.6.2 (fc/core.c isCalibrating, sensors/compass.c):
  ARMING_DISABLED_CALIBRATING (bit 12 of the MSP_STATUS_EX arming disable flags) while the acc
  calibration runs (~0.4 s) or the mag calibration: it waits up to 15 s for movement, then 30 s;
  no movement -> it stops after the 15 s and saves nothing. No compass -> the flag never sets.
"""
import struct
import time

BITMAP = [0, 1, 3, 5, 2, 4]   # position index -> flag bit (accGetCalibrationAxisFlags)
SIDE = {'level': 0, 'upside down': 1, 'nose up': 2, 'nose down': 3, 'right down': 4, 'left down': 5}


class InavCal:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.side = 0              # position index facing up now; None = tilted
        self.still = True
        self.calibrated = True
        self.pos = [False] * 6
        self.acc_zero = [12, -7, 30]
        self.mag_zero = [101, -55, 230]
        self.mag_time = 30
        self.mag_end = None
        self.sample = None         # (index, end time)
        self.fail_next = False     # the next full set fails (sensorCalibrationSolve...)
        self.saves = 0
        self.stale = None          # the next calibration-data answer (a late copy of an older one)

    def _tick(self):
        now = self.clock()
        if self.sample and now >= self.sample[1]:
            i, self.sample = self.sample[0], None
            if self.still and not self.pos[i]:
                self.pos[i] = True
                if all(self.pos):
                    if self.fail_next:
                        self.pos, self.fail_next = [False] * 6, False
                    else:
                        self.calibrated, self.acc_zero = True, [5, -3, 17]
                        self.saves += 1
        if self.mag_end is not None and now >= self.mag_end:
            self.mag_end, self.mag_zero = None, [88, -41, 199]
            self.saves += 1

    def acc_tap(self):
        self._tick()
        i = self.side
        if i is None or (self.calibrated and i != 0): return
        if i == 0: self.pos, self.calibrated = [False] * 6, False
        self.sample = (i, self.clock() + 0.5)

    def mag_start(self):
        self._tick()
        self.mag_zero, self.mag_end = [0, 0, 0], self.clock() + self.mag_time

    def flags(self):
        if self.calibrated: return 0x3F
        return sum(1 << BITMAP[i] for i in range(6) if self.pos[i])

    def reply14(self):
        self._tick()
        if self.stale is not None:
            out, self.stale = self.stale, None
            return out
        out = [self.flags()]
        for v in self.acc_zero + [4096] * 3 + self.mag_zero: out += list(struct.pack('<h', v))
        return out + [0, 0] + list(struct.pack('<hhh', 1024, 1024, 1024))


class BfCal:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.until = None
        self.move_after = 2        # s after the start the pilot moves the model; None = never
        self.mag = True            # a compass is there

    def acc_tap(self): self.until = self.clock() + 0.4

    def mag_start(self):
        if not self.mag: return
        self.until = self.clock() + (15 if self.move_after is None else self.move_after + 30)

    def calibrating(self): return self.until is not None and self.clock() < self.until


def run_inav(ttap, twait, pt, cal, set_sensors, log=print, tag='', shot=None):
    """the INAV calibration flow on the TOOLS page; ttap(name), twait(cond, what[, n]) from the sim"""
    TL = pt.TL
    res = lambda: TL.res or ''
    def acc(side, want, col='ok'):
        cal.side = SIDE[side] if side else None
        ttap('Acc calibration')
        twait(lambda: res().startswith(want) and TL.resCol == col, 'acc %s -> %r' % (side, want), 600)
    def settle(s=5):   # the page reads the flags every 4 s between taps (the state before the next tap)
        t = cal.clock()
        twait(lambda: cal.clock() - t >= s, 'time passes', 3000)
    cal.calibrated, cal.pos = True, [False] * 6
    settle()
    acc('nose up', 'Not taken: INAV is calibrated', 'warn')
    cal.stale = cal.reply14()   # over mLRS: the first read after the tap is a late copy (still calibrated)
    acc('level', 'Acc 1/6 done. Next: upside down, nose up, nose down, left down, right down')
    acc('level', 'Acc 1/6: nothing new taken', 'warn')
    acc('upside down', 'Acc 2/6 done. Next: nose up')
    acc('nose up', 'Acc 3/6 done. Next: nose down, left down, right down')
    if shot: shot('acc3')
    acc('nose down', 'Acc 4/6 done')
    acc('left down', 'Acc 5/6 done. Next: right down')
    acc('right down', 'Acc calibrated and saved (6 of 6 sides)')
    assert cal.calibrated and cal.saves >= 1
    cal.fail_next = True
    for i, sd in enumerate(['level', 'upside down', 'nose up', 'nose down', 'left down']):
        acc(sd, 'Acc %d/6 done' % (i + 1))
    acc('right down', 'Acc calibration failed: start again with the model level', 'bad')
    cal.still = False
    acc('level', 'Acc 0/6: nothing new taken', 'warn')
    cal.still, cal.side = True, 0
    log('TOOLS INAV acc progress %s: not taken when calibrated, 6 sides named, nothing-new, saved, failure OK' % tag)
    ttap('Mag calibration')
    twait(lambda: res().startswith('Mag: keep turning the model on every axis'), 'mag running', 600)
    if shot: shot('magrun')
    twait(lambda: res() == 'Mag calibrated and saved (offsets 88 -41 199)' and TL.resCol == 'ok', 'mag saved', 3000)
    set_sensors(0x0B)   # acc, baro, GPS: no compass
    twait(lambda: pt.inav.sens == 0x0B, 'sensors read', 600)
    n = cal.saves
    ttap('Mag calibration')
    assert res() == 'No compass found on the flight controller' and cal.mag_end is None, res()
    set_sensors(0x0F)
    twait(lambda: pt.inav.sens == 0x0F, 'sensors read', 600)
    log('TOOLS INAV mag progress %s: running, offsets saved, no compass OK' % tag)


def run_bf(ttap, twait, pt, cal, set_sensors, log=print, tag='', shot=None):
    """the Betaflight calibration flow on the TOOLS page"""
    TL = pt.TL
    res = lambda: TL.res or ''
    ttap('Acc calibration')
    twait(lambda: res() == 'Acc calibrated and saved' and TL.resCol == 'ok', 'bf acc done', 600)
    cal.move_after = 3
    ttap('Mag calibration')
    twait(lambda: res().startswith('Mag: turn the model on every axis'), 'bf mag running', 600)
    if shot: shot('bfmagrun')
    twait(lambda: res() == 'Mag calibrated and saved' and TL.resCol == 'ok', 'bf mag saved', 3000)
    cal.move_after = None
    ttap('Mag calibration')
    twait(lambda: res() == 'Mag: no movement within 15 s, nothing saved. Try again' and TL.resCol == 'bad', 'bf mag no movement', 3000)
    if shot: shot('bfmagfail')
    set_sensors(0x21)   # acc + gyro: no compass
    twait(lambda: pt.inav.sens == 0x21, 'bf sensors read', 600)
    ttap('Mag calibration')
    assert res() == 'No compass found on the flight controller', res()
    set_sensors(0x25)
    twait(lambda: pt.inav.sens == 0x25, 'bf sensors read', 600)
    cal.move_after = 2
    log('TOOLS Betaflight calibration progress %s: acc saved, mag saved, no movement, no compass OK' % tag)
