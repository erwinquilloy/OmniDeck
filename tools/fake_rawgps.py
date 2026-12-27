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

    def ask(ver, lk, variant, vers, text, want, secs=8, before=6):
        f = new(ver, lk, 655); f.variant, f.vers = variant, vers
        page(1, 3); go(text, 0.0, before)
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

    def latepage():
        # Betaflight 2026.6 over mLRS, page opened late: mLRS sends the frame type alone (0x5007 id 1) with every 4th
        # heartbeat, 2 s apart, which was read as ELRS MAVLink mode: never asked (user + MomoBrut, 2026-12-27)
        import simtelem, sys
        clock = sys.modules['__main__'].sim_time
        for gap in (2.0, 4.0):
            last = [-10.0]
            def due():
                if clock[0] - last[0] < gap: return False
                last[0] = clock[0]; return True
            simtelem.MLRS_BF[0] = due
            try: ask(9, 'mav', 'BTFL', (26, 6, 2), 'OK', 'Betaflight 2026.6.2', 15, before=20)
            finally: simtelem.MLRS_BF[0] = None
        print('Sensor check: Betaflight 2026.6.2 over mLRS, page opened 20 s after the start OK')

    def heading():
        # Betaflight over CRSF: the heading is Yaw (compass), not the GPS course; INAV and PX4 keep the course
        import sys
        m = sys.modules['__main__']; st, keep = m.st, m.st['yaw']
        def course(v):
            d, k = (m.LINK_OVR, 'Hdg') if hasattr(m, 'LINK_OVR') else (m.native_vals, 'GPS heading')
            if v is None: d.pop(k, None)
            else: d[k] = v
        def turn(text, sats, want=None, secs=1.0):
            for y in (90.0, 271.0, 12.0):
                st['yaw'] = y; go(text, 0.0, secs, sats); w = y if want is None else want
                assert S().yaw is not None and abs(S().yaw - w) < 1.1, ('heading', text, sats, 'yaw', y, 'shown', S().yaw, 'want', w)
        def fresh(ver, text, sats=14):   # its values are on the radio before OmniDeck's first look, as after a real model change
            new(ver, 'none', 655, True); go(text, 0.0, 0.4, sats); new(ver, 'none', 655, True)
        def row(): return [r for r in list(T.sensorCheck().values()) if hasattr(r, 'key') and r.key == 'hdg'][0]
        try:
            page(1, 3); course(0.0)
            for wait, sats in (('WAIT*', 0), ('STAB*', 0), ('ANGL*', 0), ('ANGL!', 0), ('ANGL?', 3), ('ANGL*', 14)):
                fresh(9, wait, sats); go(wait, 0.0, 2, sats)
                turn(wait, sats); turn('ANGL', sats); turn('ACRO', sats); turn(wait, sats)
                assert 'Yaw' in str(row().query), ('sensor check', row().query)
            # the Yaw sensor deleted: telem.lua keeps one it has found for 5 s (SRC_REFRESH_S), then takes the GPS course
            st['noyaw'] = True; new(9, 'none', 655, True); course(123.0); go('ANGL*', 0.0, 6); turn('ANGL*', 14, 123.0); st['noyaw'] = False
            course(45.0)
            for ver, a, b in ((8, 'OK', 'ANGL'), (9, 'WAIT', 'CRUZ'), (9, 'Position', 'Position')):
                fresh(ver, a); go(a, 0.0, 2); turn(a, 14, 45.0); turn(b, 14, 45.0)
                assert 'Yaw' not in str(row().query), ('sensor check', a, row().query)
            fresh(9, 'ANGL'); turn('ANGL', 14, 45.0)          # radio started in flight: as before until the disarm
            go('ANGL*', 0.0, 2); turn('ANGL*', 14); turn('ANGL', 14)
        finally: course(None); st['yaw'] = keep; st.pop('noyaw', None)
        print('Heading: Betaflight over CRSF by Yaw, with and without a GPS fix; without Yaw, INAV and PX4 as before OK')

    def ap_sport():
        f, n = ask(9, 'sport', '', (4, 6, 3), 'OK', 'ArduPilot'); assert not f.log, ('ArduPilot over S.Port was asked', f.log)
        print('Sensor check: ArduPilot over S.Port: the name, nothing sent OK')

    # --- flight mode text STAB (user, 2026-12-27): Betaflight 4.5 and older call angle mode so, ArduPilot its Stabilize.
    # ANGL (and its sound) only after the flight controller has said "Betaflight 4.x"
    import os, sys
    main = sys.modules['__main__']
    words = ('acro', 'angle', 'horizon', 'stabilize', 'stab', 'airmode')

    def show(text, secs, pg=1):
        """the names shown one after the other, what the voice says (or asks for: there is no stab.wav), the frames sent"""
        f, seen = show.f, []; n = len(f.log); page(pg, 3); del main.played[:]
        for i in range(round(secs / 0.2)):
            go(text, 0.0, 0.2); m = S().mode
            if i > 1 and (not seen or m != seen[-1]): seen.append(m)      # (EdgeTX reads the text 5 times a second)
        said = [w for w in (os.path.basename(str(x)).replace('.wav', '') for x in main.played) if w in words]
        return seen, said, [c for _, c in f.log[n:]]

    def fc(variant, vers, lk='crsf', delay=0.3):
        f = show.f = new(9, lk, 655); f.variant, f.vers, f.delay = variant, vers, delay
        push, f.asks = f.push, []                                          # asks: the mode OmniDeck had at each version question
        def rec(cmd, data, t):
            if cmd == 0x7A: f.asks.append(S().mode)
            return push(cmd, data, t)
        f.push = rec
        return f

    def late(f, n):
        """the questions since the n-th: one at most, and only while the text read last was still STAB (it is read 5 times a second)"""
        return len(f.asks) - n <= 1 and set(f.asks[n:]) <= {'STAB'}

    def stab_bf():
        for v in ((4, 3, 2), (4, 4, 3), (4, 5, 0), (4, 5, 3)):
            fc('BTFL', v); a = show('STAB*', 6)                            # no GPS, angle mode from the start
            assert a[0] == ['STAB', 'ANGL'] and a[1].count('angle') == 1 and a[2] == [0x7A] * 2, ('asked once, then ANGL', v, a)
            b, c, d = show('STAB', 4), show('ACRO', 3), show('STAB', 3)
            assert b == (['ANGL'], [], []) and c == (['ACRO'], ['acro'], []) and d == (['ANGL'], ['angle'], []), ('armed', v, b, c, d)
        fc('BTFL', (4, 5, 3)); a = show('WAIT*', 5); b = show('STAB', 3)   # GPS on: known before the arm
        assert a[0] == ['WAIT'] and a[2] == [0x7A] * 2 and b == (['ANGL'], ['angle'], []), ('GPS on', a, b)
        fc('BTFL', (4, 5, 3), delay=2.5); a = show('STAB*', 12); assert a[0] == ['STAB', 'ANGL'], ('slow telemetry', a)
        for pg in (6, 7):                                                  # PARAMS / TOOLS use MSP themselves: not asked there
            fc('BTFL', (4, 5, 3)); show('ACRO*', 1); show('STAB*', 3, pg)
            assert S().mode == 'STAB' and T.fwRx is None, ('page', pg, S().mode)
        a = show('STAB*', 4); assert a[0][-1] == 'ANGL', ('page left', a)
        print('STAB: Betaflight 4.3.2 / 4.4.3 / 4.5.0 / 4.5.3 say their version, then ANGL and "angle" OK')

    def stab_others():
        # whatever an ArduCopter or ArduPlane without passthrough sends, it keeps its STAB: it answers no such question
        for text in ('STAB', 'STAB*'):
            fc('', (4, 6, 3), 'none'); a = show(text, 45)
            assert a[0] == ['STAB'] and 'angle' not in a[1] and 4 <= len(a[2]) <= 6, ('ArduPilot without passthrough', text, a)
        f = fc('', (4, 6, 3), 'none'); k = 0
        for m in ('ACRO ALTH AROT ARTL ATRM ATUN AUTO AVOI BRAK CIRC CRSH CRUS DETE DOCK DRIF FBWA FBWB FHLD FLIP FOLL GNGP GUID HOLD INIT L2QL LAND LOIT MANU '
                  'PHLD POSH QACO QATN QHOV QLND QLOT QRTL QSTB RTL. SMPL SPRT SRTL STER STRK SURF SYSI THML THRW TKOF TRAN TRTL VELO ZIGZ').split():
            for mark in ('*', ''):
                n = len(f.asks); go(m.replace('.', ' ') + mark, 0.0, 0.6); assert S().mode == m.replace('.', ' '), ('ArduPilot', m, S().mode)
                assert late(f, n), ('asked at', m, f.asks[n:]); go('STAB' + mark, 0.0, 0.6); assert S().mode == 'STAB', ('after', m, S().mode); k += 1
        # a Betaflight, then an ArduCopter on the same model: the version is forgotten with the lost telemetry
        f = fc('BTFL', (4, 5, 3)); assert show('STAB*', 5)[0][-1] == 'ANGL'
        S().lastRx = S().lastRx - 10; f.link = 'none'; a = show('STAB*', 10); assert a[0] == ['STAB'], ('Betaflight, then ArduCopter', a)
        # ArduPilot's MSP says "ARDU" (AP_MSP, on its own serial port only): even if that came through, STAB stays
        fc('ARDU', (4, 6, 3)); a = show('STAB*', 6); assert a[0] == ['STAB'] and S().fw == 'ARD 4.6.3', ('an answer from ArduPilot', a, S().fw)
        # the last text of the flight before is read once more, then an INAV is there: the question is off again
        for x in ('OK', 'WAIT', 'ACRO', 'Position'):
            f = fc('INAV', (8, 0, 1), 'none'); go('STAB', 0.0, 0.6); a = show(x, 8)
            assert a[0][-1] == x and len(a[2]) <= 1 and T.fwRx is None, ('STAB of the flight before, then', x, a)
        # Betaflight 2025.12 and later have ANGL; INAV, PX4: never asked
        fc('BTFL', (25, 12, 5)); a = show('STAB*', 6); assert a[0] == ['STAB'], ('only 4.5 and older', a)
        for who, texts in (('BTFL', ('ACRO!', 'ACRO*', 'ANGL*', 'ANGL', 'HOR', 'AIR', 'RTH', '!FS!')), ('INAV', ('WAIT', 'OK', '!ERR', 'ANGL', 'ACRO', 'AIR', 'HOR', 'MANU', 'RTH')),
                           ('PX4 ', ('Stabilized', 'Position', 'Acro'))):
            f = fc(who, (9, 1, 0))
            for x in texts:
                n = len(f.asks); a = show(x, 1.6); want = 'FAILSAFE' if x == '!FS!' else x if x == '!ERR' else x.rstrip('*!?')
                assert a[0] == [want] and late(f, n), (who, x, a, f.asks[n:])
        print('STAB: ArduPilot keeps it after each of %d mode texts and is not asked at any other mode; INAV, PX4, Betaflight 2025.12+ as before OK' % k)

    def stab_ap():
        """an ArduPilot's text comes alone until its passthrough starts, over mLRS with the "*": STAB, then STABILIZE. A PX4 over
        mLRS sends STAB too, always as mode 0: STABILIZE until its text names a PX4 mode, then Stabilized (px4FromText)"""
        st, etx, feed = main.st, hasattr(main, 'sensor_list'), main.feed
        keep, stat = dict(st), getattr(main, 'CRSF_STAT', [0]); stat0, stat[0] = stat[0], True
        def alone(txt):
            if not etx: st['cfm'] = txt; return lambda pkts: feed([])
            if 'FM' not in main.sensor_list: main.sensor_list.append('FM')
            return lambda: main.native.update({'FM': txt, 'RQly': 96, '1RSS': -72})
        for who, frame, mode in (('copter', 2, 0), ('plane', 1, 2)):
            for txt in ('STAB*', 'STAB'):
                for wait in (0.6, 2, 9):
                    main.feed = alone(txt); fc('', (4, 6, 3), 'none'); st['frame'], st['mode'] = frame, mode
                    go(txt, 0.0, 1); T.resetModel()                        # (what the flight before left is read first)
                    if etx: main.feed()
                    a = show(txt, wait); main.feed = feed; b = show(txt, 4)
                    seen, said = a[0] + [m for m in b[0] if m not in a[0]], a[1] + b[1]
                    assert set(seen) <= {'STAB', 'STABILIZE'} and seen[-1] == 'STABILIZE' and 'angle' not in said and said.count('stabilize') <= 1, (who, txt, wait, a, b)
        def text(txt):                                                     # the text beside the passthrough
            if etx: main.native['FM'] = txt
            else: st['cfm'] = txt
        main.feed = alone('STAB*'); fc('', (4, 6, 3), 'none'); st['frame'], st['mode'] = 2, 0
        go('STAB*', 0.0, 1); T.resetModel()
        if etx: main.feed()
        a = show('STAB*', 2); main.feed = feed; text('POSI*'); b = show('POSI*', 5); text('STAB*'); c = show('STAB*', 3); text('STAB'); d = show('STAB', 3)
        assert a[0] == ['STAB'] and b[0][-1] == 'Position' and c[0] == d[0] == ['Stabilized'] and S().px4 and 0x7A not in c[2] + d[2], ('PX4 over mLRS', a, b, c, d)
        assert 'angle' not in a[1] + b[1] + c[1] + d[1], ('PX4 over mLRS, voice', a, b, c, d)
        stat[0] = stat0; st.clear(); st.update(keep)
        if etx: main.native.pop('FM', None); main.sensor_list.remove('FM')
        print('STAB: ArduCopter / ArduPlane until the passthrough starts: STAB, then STABILIZE, said once; PX4 over mLRS: Stabilized OK')
    return {'crsf': [msp_crsf, msp_bf, stab_bf, stab_others, heading], 'sport': [msp_sport], 'ap': [ap, ap_bf, latepage, stab_ap], 'apsport': [ap_sport]}[link] + [longest]


def run(new, go, S, T, more=(), msl=True):
    """All of them, or with OD_MSLTEST=2/4 the second of four parts (parts run side by side)."""
    import os
    c = (cases(new, go, S, T) if msl else []) + list(more)
    if os.environ.get('OD_MSLTEST', '')[:4] in ('stab', 'late', 'head'): c = [f for f in c if f.__name__.startswith(os.environ['OD_MSLTEST'])]   # (only the texts STAB)
    k, n = (int(x) for x in (os.environ.get('OD_MSLTEST', '1') + '/1').split('/')[:2]) if '/' in os.environ.get('OD_MSLTEST', '') else (1, 1)
    for f in c[k - 1::n]: f()
    print('MSL tests, part %d of %d: %d of %d checks OK' % (k, n, len(c[k - 1::n]), len(c)))
