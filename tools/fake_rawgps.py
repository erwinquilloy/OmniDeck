"""A flight controller answering MSP_RAW_GPS (106) and the version requests, for the MSL and firmware version tests of
sim_edgetx.py / sim.py.

INAV 7 / 8 (telemetry/msp_shared.c, the same in 7.1.2 and 8.0.1): MSP version 1 only, the request must carry
its checksum (size ^ command ^ payload), and the answer is 0x1n, size, data, checksum: no version bits, no
command. A refused request: 0x3n, 1, error, checksum. INAV 9+ and Betaflight: the request's checksum is not
looked at, answer 0x3n, size, command, data. Over mLRS (Tx Ser Port = cbridge) raw MSP in 0x81 / 0x82 frames;
CRSF MSP (0x7A) is dropped there. link: 'crsf' (ELRS, Crossfire), 'mlrs', or 'none' (nothing gets through)."""
import struct


def crc8x(c, b):
    c ^= b
    for _ in range(8): c = ((c << 1) ^ 0xD5) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


def raw(lat, lon, alt, fix=2):
    """MSP_RAW_GPS's 18 bytes; the altitude in whole metres, 16 bits (wraps below sea level)"""
    return list(struct.pack('<BBiiHHHH', fix, 14, round(lat * 1e7), round(lon * 1e7), int(alt) & 0xFFFF, 0, 0, 120))


def x25(b, c=0xFFFF):
    for x in b:
        v = x ^ (c & 0xFF); v = (v ^ (v << 4)) & 0xFF
        c = ((c >> 8) ^ (v << 8) ^ (v << 3) ^ (v >> 4)) & 0xFFFF
    return c


def mav(msgid, extra, pl, seq=0):
    """one MAVLink 2 message from the autopilot (1 / 1)"""
    b = [0xFD, len(pl), 0, 0, seq & 255, 1, 1, msgid & 255, msgid >> 8 & 255, 0] + list(pl)
    c = x25([extra], x25(b[1:]))
    return b + [c & 255, c >> 8]


class RawGps:
    """link: 'crsf' ELRS / Crossfire, 'mlrs' mLRS mspX with its bridge, 'mav' mLRS MAVLink with its bridge (ArduPilot,
    or variant BTFL: Betaflight, whose telemetry/mavlink.c answers from 2026.6 on, and 4.5 / 2025.12 read nothing),
    'sport' S.Port / F.Port, 'none' nothing gets through"""
    def __init__(self, ver, link='crsf', pos=lambda: (0, 0), alt=lambda: 0, delay=0.3):
        self.ver, self.link, self.pos, self.alt, self.delay = ver, link, pos, alt, delay
        self.fix, self.seq = 2, 0
        self.variant, self.vers, self.name = 'INAV', (ver, 0, 1), 'ArduPlane V4.6.3'
        self.asked, self.refused, self.other, self.log = 0, 0, 0, []   # asked: MSP_RAW_GPS; log: (time, frame type)
        self.out, self.hbAt, self.woken = [], -9, False   # out: (due, type, frame)
        self.noHb = False   # 'mav': its HEARTBEAT doesn't come through

    def data(self, cmd=106):
        if cmd == 2: return [ord(c) for c in self.variant]
        if cmd == 3:   # (Betaflight 2025.12 and later: the whole version as text after the three bytes, msp.c)
            text = '20%d.%d.%d' % tuple(self.vers) if self.variant == 'BTFL' and self.vers[0] >= 25 else ''
            return list(self.vers) + ([len(text)] + [ord(c) for c in text] if text else [])
        if cmd != 106: self.other += 1; return None
        self.asked += 1
        return raw(*self.pos(), self.alt(), self.fix)

    def push(self, cmd, data, t):
        self.log.append((t, cmd))
        if cmd == 0x7A and self.link == 'crsf' and data[:2] == [0xC8, 0xEA]:
            self._v1(data[2:], t, 58, lambda c: self.out.append((t + self.delay, 0x7B, [0xEA, 0xC8] + c)))
        elif cmd == 0x81 and self.link == 'mlrs' and data[0] == 0x66: self._bridge(data[3:3 + data[2]], t)
        elif cmd == 0x81 and self.link == 'mav' and data[0] == 0x66: self._mav(data[3:3 + data[2]], t)
        elif cmd == 0x28 and self.link == 'crsf' and data in ([0xC8, 0xEA], [0, 0xEA]):
            tail = [0, 4, 6, 3, 255, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]
            self.out.append((t + 0.1, 0x29, [0xEA, 0xEE] + [ord(c) for c in 'ELRS 3.5.3'] + tail))   # (the RF module answers too)
            self.out.append((t + self.delay, 0x29, [0xEA, 0xC8] + [ord(c) for c in self.name] + tail))
        return True

    def sport_push(self, phys, prim, app, val, t):
        self.log.append((t, prim))
        b = [app & 255, app >> 8 & 255] + [val >> k & 255 for k in (0, 8, 16, 24)]
        def out(c):
            c = c + [0] * (6 - len(c))
            f = (c[0] | c[1] << 8, c[2] | c[3] << 8 | c[4] << 16 | c[5] << 24)
            for _ in range(2): self.out.append((t + self.delay, 0x32, f))   # (receivers can repeat a frame)
        if self.link == 'sport' and (phys, prim) == (0x0D, 0x30): self._v1(b, t, 6, out)
        return True

    def _v1(self, b, t, per, out):
        """a version 1 request (telemetry/msp_shared.c), its answer in chunks of per bytes"""
        b = b + [0] * (8 - len(b))   # the flight controller always takes 8 bytes
        if b[0] >> 4 != 3: self.other += 1; return   # not a version 1 request
        size, cmd = b[1], b[2]
        def head(first): n = self.seq; self.seq = (self.seq + 1) & 15; return n | (16 if first else 0)
        if self.ver < 9:
            c = 0
            for x in b[1:3 + size]: c ^= x
            if c != b[3 + size]: self.refused += 1; out([head(True) | 0x20, 1, 1, cmd]); return
        d = self.data(cmd)
        if d is None: return
        c = len(d) ^ cmd
        for x in d: c ^= x
        body = ([len(d)] if self.ver < 9 else [len(d), cmd]) + d + ([c] if self.ver < 9 or per == 6 else [])
        for i in range(0, len(body), per - 1):
            r = [head(i == 0) | (0 if self.ver < 9 else 0x20)] + body[i:i + per - 1]
            out(r + [0] * (per - len(r)) if self.ver < 9 else r)

    def _bridge(self, b, t):
        c = 0
        for x in b[3:8]: c = crc8x(c, x)
        if b[:3] != [0x24, 0x58, 0x3C] or len(b) != 9 or c != b[8]: self.refused += 1; return
        d = self.data(b[4] | b[5] << 8)
        if d is None: return
        body = [0, b[4], b[5], len(d), 0] + d
        c = 0
        for x in body: c = crc8x(c, x)
        # another answer before it, so MSP_RAW_GPS's is cut between two frames (and a "$X" that is none)
        noise = [0x24, 0x58, 0x3E, 0, 8, 0, 36, 0] + [0x24, 0x58] * (18 if b[4] == 106 else 5) + [7]
        self._env(noise + [0x24, 0x58, 0x3E] + body + [c], t)

    def _env(self, b, t):
        for i in range(0, len(b), 57):
            p = b[i:i + 57]
            self.out.append((t + self.delay, 0x82, [0x66, 0, len(p)] + p))

    def _mav(self, b, t):
        self.woken = True   # (mLRS sends nothing over the bridge before the radio has)
        n = b[1]; c = x25([{0: 50, 76: 152, 20: 214}[b[7]]], x25(b[1:10 + n]))
        assert b[0] == 0xFD and len(b) == 12 + n and b[-2:] == [c & 255, c >> 8], ('MAVLink frame', b)
        if b[7] != 76: return
        p1, cmd, sysid, comp = struct.unpack('<f24xHBB', bytes(b[10:42]))
        assert (p1, cmd, sysid, comp) == (148.0, 512, 1, 1), ('COMMAND_LONG', p1, cmd, sysid, comp)
        a, m, q = self.vers
        bf = self.variant == 'BTFL'
        self.asked += 1
        if bf and a < 26: return
        pl = struct.pack('<QQIIIIHH8s8s8s18s', 0x2000 if bf else 0xF0EF, 77, a << 24 | m << 16 | q << 8 | (0 if bf else 255), 0, 0, 0 if bf else 50, 0, 0,
                         b'' if bf else b'3fc7011a', b'', b'', bytes(range(18)))
        self._env(mav(148, 178, pl), t)

    def due(self, t):
        if self.link == 'mav' and self.woken and not self.noHb and t - self.hbAt >= 1:
            # HEARTBEAT: a plane, ArduPilot; or a quad, generic autopilot, Angle: Betaflight
            self.hbAt = t; self._env(mav(0, 50, [1, 0, 0, 0, 2, 0, 80, 3, 3] if self.variant == 'BTFL' else [5, 0, 0, 0, 1, 3, 81, 4, 3]), t)
        r = [(c, f) for d, c, f in self.out if d <= t]
        self.out = [x for x in self.out if x[0] > t]
        return r


def cases(new, go, S, T):
    """The checks both simulators share, as a list of functions. new(ver, link, ground, sea): a fresh aircraft, nothing
    known about it; go(text, height, seconds, sats): time goes by; S(): telem.lua's s; T: its module table."""
    G = 655
    near = lambda a, b: a is not None and abs(a - b) <= 1.01

    def flight(ver, link):
        w = 'INAV %d %s' % (ver, link)
        f = new(ver, link, G)
        go('WAIT', 0.0, 6, 0)                             # no fix: nothing to ask for, no MSL
        assert S().altMSL is None and not f.log, (w, 'before the fix', S().altMSL, f.log)
        go('OK', 0.3, 9 if link == 'mlrs' else 3)         # the 3D fix (mLRS: CRSF is tried twice first)
        assert near(S().altMSL, G) and S().alt == 0, (w, 'on the ground', S().altMSL, S().alt, f.log, T.rawCheck())
        assert f.refused == 0 and f.other == 0, (w, 'requests as INAV takes them', f.refused, f.other)
        f.ground = G + 6; go('OK', 0.3, 11)               # the GPS altitude settles while waiting to arm
        assert near(S().altMSL, G + 6), (w, 'followed while disarmed', S().altMSL)
        n = len(f.log); assert n <= 6, (w, 'about every 10 s', f.log)
        go('ANGL', 0.0, 1); go('ANGL', 42.0, 14)
        assert near(S().altMSL, G + 48) and abs(S().alt - 42) < 0.5, (w, 'in flight', S().altMSL, S().alt)
        go('RTH', 120.0, 2)
        assert near(S().altMSL, G + 126) and abs(S().alt - 120) < 0.5, (w, 'climbed', S().altMSL, S().alt)
        assert len(f.log) == n, (w, 'nothing asked in flight', f.log)
        go('OK', 1.6, 3)                                  # landed: asked again at once
        assert near(S().altMSL, G + 7.6) and S().alt == 0 and len(f.log) > n, (w, 'landed', S().altMSL, S().alt)
        line = str(T.rawCheck()); assert 'INAV ' in line and ('bridge' if link == 'mlrs' else 'CRSF') in line, line
        print(w + ': MSL before and after the arm, AGL as before OK')

    def drift():
        # INAV's height wanders while disarmed (MomoBrut, 2026-12-23: the yellow box went negative as the wing was lifted)
        f = new(8, 'crsf', G); go('OK', 0.0, 8)
        for d in (-1, -3, -6, 4, -4):
            f.drift = d; go('OK', 0.0, 2)
            assert near(S().altMSL, G) and S().alt == 0, ('drift', d, S().altMSL, S().alt)
        go('ANGL', 0.0, 2); go('ANGL', 42.0, 3)           # armed before: INAV goes on from there
        assert near(S().altMSL, G + 42) and abs(S().alt - 42) < 0.5, ('drift, armed', S().altMSL, S().alt)
        print('MSL steady while the sensor drifts below 0 OK')

    def answers():
        f = new(8, 'crsf', -4); go('OK', 0.0, 8); assert near(S().altMSL, -4), ('below sea level', S().altMSL)
        # another craft's position, or no 3D fix: not taken
        f = new(8, 'crsf', G); f.shift = 1.0; go('OK', 0.0, 12); assert S().altMSL is None and f.asked, ('another position', S().altMSL)
        f = new(9, 'crsf', G); f.fix = 1; go('OK', 0.0, 8); assert S().altMSL is None and f.asked, ('no 3D fix', S().altMSL)
        f.fix = 2; go('OK', 0.0, 12); assert near(S().altMSL, G), ('3D fix later', S().altMSL)
        print('MSL: below sea level, other position, no 3D fix OK')

    def real():
        """what INAV's own code answered to the same request (8.0.1 and 9.1.0 built for the PC, 2026-12-23): the fake is the same"""
        for ver, vs, rows in ((8, (8, 0, 1), {106: '10 12 02 0e 9e fe eb ea cc ce e8 58 8f 02 00 00 00 00 78 00 52', 2: '12 04 49 4e 41 56 16', 3: '13 03 08 00 01 09'}),
                              (9, (9, 1, 0), {106: '30 12 6a 02 0e 9e fe eb ea cc ce e8 58 8f 02 00 00 00 00 78 00', 2: '32 04 02 49 4e 41 56', 3: '33 03 03 09 01 00'})):
            for cmd, want in rows.items():
                f = RawGps(ver, 'crsf', lambda: (-35.3632610, 149.1652300), lambda: 655.4); f.vers, f.seq = vs, int(want[1], 16)
                f.push(0x7A, [0xC8, 0xEA, 0x31, 0, cmd, cmd], 0); got = f.due(9)[0][1]; w = [int(x, 16) for x in want.split()]
                f12 = got[2:]; f12[3 + (ver > 8)] = w[3 + (ver > 8)] if cmd == 106 else f12[3 + (ver > 8)]   # (satellites: the fake has 14, as asked there)
                assert f12[:len(w)] == w, (ver, cmd, bytes(got).hex(' '), want)
        print('the fake answers byte for byte as INAV 8.0.1 and 9.1.0 did OK')

    def silent():
        # nothing gets through (mLRS without the bridge): no MSL rather than the height, and few requests
        f = new(8, 'none', G); go('OK', 0.0, 34); at = [t for t, _ in f.log]
        assert S().altMSL is None and 5 <= len(at) <= 7, ('no way through', S().altMSL, f.log)
        assert max(b - a for a, b in zip(at, at[1:])) >= 11.5, ('asked less and less often', f.log)
        f.link = 'crsf'; go('OK', 0.0, 30); assert near(S().altMSL, G), ('gets through later', S().altMSL, f.log)
        print('MSL: no way through, then one OK')

    def inflight():
        # radio started in flight: the sensor as before, then the asked altitude (INAV and Betaflight 4.5 alike)
        f = new(8, 'crsf', G); go('ANGL', 42.0, 9); assert near(S().altMSL, G + 42), ('started in flight', S().altMSL, f.log)
        go('ANGL', 60.0, 2); assert near(S().altMSL, G + 60), ('started in flight, climbed', S().altMSL)
        f = new(9, 'none', G, True); go('ANGL', 42.0, 9); assert near(S().altMSL, G + 42), ('started in flight, no answer', S().altMSL)
        print('MSL: radio started in flight OK')

    def others():
        # Betaflight: the sea level is there while disarmed; never asked
        f = new(9, 'crsf', G, True); go('ANGL*', 0.0, 14); assert near(S().altMSL, G) and S().alt == 0, ('Betaflight', S().altMSL)
        f.sea = False; go('ANGL', 0.0, 2); go('ANGL', 42.0, 4)      # 4.5: the height from the arm on
        assert near(S().altMSL, G + 42) and abs(S().alt - 42) < 1.1, ('Betaflight 4.5 armed', S().altMSL, S().alt)
        assert not f.log, ('Betaflight was asked', f.log)
        # the same model used for INAV, then Betaflight: INAV's ground is forgotten at the first disarmed text
        f = new(8, 'crsf', G); go('OK', 0.0, 7); f.sea, f.ground = True, 300; go('ANGL*', 0.0, 3)
        assert near(S().altMSL, 300), ('INAV, then Betaflight', S().altMSL)
        # PX4 sends the sea level: not asked
        f = new(9, 'crsf', G, True); go('Position', 42.0, 9); assert near(S().altMSL, G + 42) and not f.log, ('PX4', S().altMSL, f.log)
        print('MSL: Betaflight and PX4 as before, never asked OK')

    fl = lambda v, l: lambda: flight(v, l)
    return [fl(8, 'crsf'), fl(9, 'crsf'), fl(7, 'crsf'), fl(10, 'crsf'), fl(8, 'mlrs'), drift, answers, silent, inflight, others, real]


def versions(new, go, S, T, page, link, shot=lambda name: []):
    """The firmware version on the Sensor check page (fcver.lua). page(n, layout): opens a page; link: 'crsf' or 'sport'
    (INAV / Betaflight sensors), 'ap' or 'apsport' (ArduPilot passthrough over CRSF or S.Port). shot(name): saves the page"""
    head = lambda: str(T.sensorCheck().header)

    def ask(ver, lk, variant, vers, text, want, secs=8):
        f = new(ver, lk, 655); f.variant, f.vers = variant, vers
        page(1, 3); go(text, 0.0, 6)
        assert not [c for _, c in f.log if c in (0x7A, 0x28, 0x30)], ('asked with the page closed', want, f.log)
        n = len(f.log); page(5, 5); go(text, 0.0, secs)
        assert 'fc ' + want + '  ' in head(), (want, lk, head(), f.log[n:])
        fits(shot('fw_%s_%s' % (lk, want.replace(' ', '_').replace('/', '_'))), want)
        return f, n

    def fits(texts, want):
        """the line with the firmware version, and the INAV line below it, stay on the screen (they go on in the next row)"""
        rows = [x for x in texts if not x[0].startswith(('upd ', 'gap ', 'Lua ms', 'S.Port rd', 'GPS '))]
        assert not texts or want in ' '.join(x[0] for x in rows), ('the version is not all drawn', want, rows[:4])
        wide = [x for x in rows if x[1] > x[2]]
        assert not wide, ('wider than the screen', wide)

    def longest():
        """the longest name ArduPilot can send (32 characters are read) and the longest INAV line"""
        ask(9, 'none', 'INAV', (9, 1, 0), 'OK', 'INAV/BF' if link in ('crsf', 'sport') else 'ArduPilot', 4)
        M, s = T.MS, S()
        s.fw = 'ArduPlane V4.6.3-custom-build-01'; assert len(s.fw) == 32
        keep = M.raw, M.gnd, M.path, M.asked, M.answers
        if link == 'crsf': M.raw, M.gnd, M.path, M.asked, M.answers = -1234, -1234, 'bridge', 9999, 9999
        fits(shot('fw_longest_' + link), s.fw)
        M.raw, M.gnd, M.path, M.asked, M.answers = keep; s.fw = None
        print('Sensor check: the longest version and MSL lines fit the screen OK')

    def msp_crsf():
        for a in ((8, 'crsf', 'INAV', (8, 0, 1), 'OK', 'INAV 8.0.1'), (9, 'crsf', 'INAV', (9, 1, 0), 'OK', 'INAV 9.1.0'),
                  (8, 'mlrs', 'INAV', (8, 0, 1), 'OK', 'INAV 8.0.1', 14)):
            f, n = ask(*a)
            assert S().altMSL is not None and abs(S().altMSL - 655) < 1.1, ('the MSL beside it', a, S().altMSL, f.log)
            k = len(f.log); go('OK', 0.0, 5); assert len(f.log) - k <= 1, ('asked again although known', f.log[k:])
        print('Sensor check: INAV 8.0.1 / 9.1.0 over CRSF, INAV 8.0.1 over the mLRS bridge, MSL beside it OK')

    def msp_bf():
        ask(9, 'crsf', 'BTFL', (4, 5, 2), 'ANGL*', 'Betaflight 4.5.2'); ask(9, 'crsf', 'BTFL', (25, 12, 5), 'ANGL*', 'Betaflight 2025.12.5')
        ask(9, 'crsf', 'BTFL', (26, 6, 0), 'ANGL*', 'Betaflight 2026.6.0'); ask(9, 'mlrs', 'BTFL', (25, 12, 5), 'ANGL*', 'Betaflight 2025.12.5', 14)
        f, n = ask(9, 'none', 'INAV', (9, 1, 0), 'OK', 'INAV/BF', 20); assert len(f.log) - n <= 12, ('no answer: few requests', f.log)
        f, n = ask(9, 'crsf', 'INAV', (9, 1, 0), 'Position', 'INAV/BF'); assert len(f.log) == n, ('PX4 was asked', f.log)
        print('Sensor check: Betaflight 4.5.2 / 2025.12.5 / 2026.6.0, 2025.12.5 over the mLRS bridge, no answer, PX4 OK')

    def msp_sport():
        for a in ((8, 'sport', 'INAV', (8, 0, 1), 'OK', 'INAV 8.0.1'), (9, 'sport', 'INAV', (9, 1, 0), 'OK', 'INAV 9.1.0'),
                  (9, 'sport', 'BTFL', (4, 5, 2), 'OK', 'Betaflight 4.5.2'), (9, 'sport', 'BTFL', (25, 12, 5), 'OK', 'Betaflight 2025.12.5')): ask(*a)
        print('Sensor check: INAV 8.0.1 / 9.1.0 and Betaflight 4.5.2 / 2025.12.5 over S.Port OK')

    def ap():
        f, n = ask(9, 'crsf', '', (4, 6, 3), 'OK', 'ArduPlane V4.6.3'); assert [c for _, c in f.log[n:] if c != 0x81] == [0x28], ('one ping', f.log[n:])
        ask(9, 'none', '', (4, 6, 3), 'OK', 'ArduPilot', 14)                 # (nothing answers: the wake-ups of the bridge are used up ...)
        f, n = ask(9, 'mav', '', (4, 6, 3), 'OK', 'ArduPilot 4.6.3', 12)      # (... and another model starts again)
        k = len(f.log); go('OK', 0.0, 6); assert not [c for _, c in f.log[k:] if c == 0x28], ('asked again although known', f.log[k:])
        print('Sensor check: ArduPilot over ELRS (device ping), over the mLRS bridge, no answer OK')

    def ap_bf():
        # Betaflight over mLRS MAVLink / mavlinkX (MomoBrut, 2026-12-24: no version): 2026.6 and later answer the request
        for v, w in (((26, 6, 0), '2026.6.0'), ((26, 12, 2), '2026.12.2')):
            f, n = ask(9, 'mav', 'BTFL', v, 'OK', 'Betaflight ' + w, 12)
            assert S().mavFc == 'Betaflight' and f.asked == 1, ('Betaflight over MAVLink', w, S().mavFc, f.asked, f.log[n:])
            assert not [c for _, c in f.log[n:] if c != 0x81], ('only the bridge', w, f.log[n:])
        for v in ((25, 12, 5), (4, 5, 2)):   # these read no MAVLink: the name only, few requests
            f, n = ask(9, 'mav', 'BTFL', v, 'OK', 'Betaflight (MAVLink)', 20)
            assert 1 <= f.asked <= 8 and S().fw is None, ('older Betaflight', v, f.asked, S().fw)
        # the answer comes before Betaflight is known: still its name, not "ArduPilot 26.6.0-dev"
        f = new(9, 'mav', 655); f.variant, f.vers, f.noHb = 'BTFL', (26, 6, 0), True
        page(5, 5); go('OK', 0.0, 14); assert f.asked and S().fw == 'Betaflight 2026.6.0', ('before its HEARTBEAT', f.asked, S().fw, f.log)
        f.noHb = False; go('OK', 0.0, 5); assert 'fc Betaflight 2026.6.0  ' in head(), head()
        print('Sensor check: Betaflight 2026.6.0 / 2026.12.2 over mLRS MAVLink, older ones the name only OK')

    def ap_sport():
        f, n = ask(9, 'sport', '', (4, 6, 3), 'OK', 'ArduPilot'); assert not f.log, ('ArduPilot over S.Port was asked', f.log)
        print('Sensor check: ArduPilot over S.Port: the name, nothing sent OK')
    return {'crsf': [msp_crsf, msp_bf], 'sport': [msp_sport], 'ap': [ap, ap_bf], 'apsport': [ap_sport]}[link] + [longest]


def run(new, go, S, T, more=(), msl=True):
    """All of them, or with OD_MSLTEST=2/4 the second of four parts (parts run side by side)."""
    import os
    c = (cases(new, go, S, T) if msl else []) + list(more)
    k, n = (int(x) for x in (os.environ.get('OD_MSLTEST', '1') + '/1').split('/')[:2]) if '/' in os.environ.get('OD_MSLTEST', '') else (1, 1)
    for f in c[k - 1::n]: f()
    print('MSL tests, part %d of %d: %d of %d checks OK' % (k, n, len(c[k - 1::n]), len(c)))
