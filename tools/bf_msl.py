"""Betaflight over MAVLink (mLRS mavlinkX): Alt and M as over ELRS / Crossfire (user, 2026-12-25). Disarmed: Alt 0, M =
the GPS altitude. Armed: Alt = the height above the arming point, M = the ground there + Alt. The same flights with the
same expectations run over both links: OD_MSLTEST=bf1 ... bf7 over MAVLink, with --native bf1 ... bf3 over CRSF.

2026.6 and later set the height to 0 at the arm and the disarm; up to 2025.12 it is the sea level while disarmed (over
CRSF: the GPS altitude sensor becomes the height at the arm). The arm flag comes about once a second, so before or after
the height has changed over. Shared by sim_edgetx.py and sim.py (Ethos).

sim: T (telem.lua's table), st (the aircraft), native, dt, now(), step(dt), clear() (queued frames), sensor(which,
value): the radio's GPS altitude ('gps') or height ('alt') sensor, None = there is none"""
import math

def at_arm(sim, part=None, gap=0.6):
    """no false sink or climb when Betaflight's altitude switches between sea level and height: at the first fix, the arm and
    the disarm (up to 4.5 over CRSF, up to 2025.12 over mLRS; found 2026-12-26 on a 27 m field, -17 for 2 s). bf26 ... bf29:
    the switch 0.6 s (gap) before / after the armed state x fields up to 27 m / above; bf30 ... bf33: 2.5 s, as with slow
    telemetry or a lost packet; None (the regular run): one flight"""
    import sys
    no, T, st, dt = sys.modules['__main__'].NO_VSPD, sim.T, sim.st, sim.dt; pos, was, bad = (st['lat'], st['lon']), no[0], []
    keep = dict(st)
    def fly(ground, first, sensor):
        T.resetModel(); sim.clear(); T.MS.k = None; f = type('F', (), dict(h=0.0, on=False, fix=False))(); st['armed'] = False; seen = []
        def run(what, secs, climb=0.0):
            v = []
            for i in range(round(secs / dt)):
                f.h += climb * dt; own = f.h if f.on else ground + f.h if f.fix else 0
                st['sats'], st['fix'] = (14, 3) if f.fix else (0, 1); st['lat'], st['lon'] = pos if f.fix else (0.0, 0.0)
                if sim.native:
                    sim.sensor('gps', int(max(own, 0) + 1e-6)); st['fm'] = 'STAB' if st['armed'] else 'WAIT*'; no[0], st['vs'], st['nobaro'], st['alt'] = False, 0, False, 0
                else:
                    st['alt'], st['altmsl'], st['vs'], T.s.mavFc = own, ground + f.h if f.fix else 0, 0, 'Betaflight'
                    sim.sensor('alt', round(own, 1) if sensor else None)
                sim.step(dt); v.append(T.s.vspd or 0)
            seen.append((what, round(min(v), 1), round(max(v), 1)))
            q = v[len(v) // 2:]; m = sum(q) / len(q)
            if climb and abs(m - climb) > 0.7: bad.append((ground, first, sensor, what, 'climb', climb, 'shown', round(m, 1)))
            # (landed, the sea level a moment before the disarmed text, fields under 15 m: a climb until it is read, under 1 s)
            low = ground < 15 and first == 'alt'
            if low and what == 'disarm, flag': v = v[int(0.3 / dt + 0.5):]
            if not climb and what != 'stopped' and not (low and what == 'disarm, alt') and max(abs(x) for x in v) > 1: bad.append((ground, first, sensor, what, 'false', seen[-1][1:]))
        def turn(on):
            for w in (('flag', 'alt') if first == 'flag' else ('alt', 'flag')):
                if w == 'flag': st['armed'] = on
                else: f.on = on
                run('%s, %s' % ('arm' if on else 'disarm', w), gap)
        run('no fix', 5); f.fix = True; run('first fix', 5); turn(True); run('armed', 4)
        run('climb', 6, 3.0); run('stopped', 4); run('sink', 6, -3.0); run('stopped', 4); turn(False); run('disarmed', 4); turn(True); run('armed again', 4)
        if part is not None: print('  ', ground, 'm,', first, 'first,', 'sensor' if sensor else 'no sensor', seen)
    for ground in ((27,) if part is None else (3, 8, 27) if part < 2 else (39, 45, 655)):
        for sensor in ((False, True) if part is not None and not sim.native else (False,)): fly(ground, ('flag', 'alt')[(part or 0) % 2], sensor)
    st.clear(); st.update(keep); no[0] = was; sim.sensor('gps', None); sim.sensor('alt', None); sim.clear(); T.resetModel()
    for b in bad: print('   WRONG', *b)
    assert not bad, ('false vario', len(bad), bad[:4])
    print('Betaflight: no false sink or climb at the first fix, the arm and the disarm OK')


def slow(sim):
    """bf34, --native: Betaflight 4.5 over ELRS at telemetry ratios from 1:8 to 1:128: a round of the telemetry takes 0.6 to 5.6 s.
    The receiver sends one frame at a time in turn: GPS (4 packets of 11), battery (3), attitude (2), flight mode (2), each
    with what was true when its sending began. So the altitude comes 0.36 of a round after the armed text or 0.64 before.
    Alt, M, V and the summary's MAX ALT stay right through the arm and the disarm (2026-12-26: Alt 655, MAX ALT 655)"""
    import sys
    no, T, st, dt = sys.modules['__main__'].NO_VSPD, sim.T, sim.st, sim.dt; pos, was, keep, bad = (st['lat'], st['lon']), no[0], dict(st), []
    quick = dt < 0.15; late = 0.3 if quick else 0   # (EdgeTX: 20 s a flight; it reads the sensors 5 times a second, so it shows a change later)
    for C in (1.3, 5.6) if quick else (0.6, 1.3, 2.6, 5.6):
        back = max(2.4, 1.5 * C + 1.2 if C < 1.4 else 0) + late   # the vario is back at 0: half a change late, then 0.8 s (derivedVspd)
        for g in (27, 655) if quick else (3, 8, 18, 27, 45, 655):
            for a, b in ((0.9, 0.9), (0.4, 0.4)) if quick else ((0.9, 0.9), (0.9, 0.4), (0.4, 0.9), (0.4, 0.4)):   # 0.9: the altitude first
                T.resetModel(); sim.clear(); T.MS.k = None
                on = lambda t: ARM <= t < OFF
                ARM = (math.ceil(9 / C) + a) * C; UP = ARM + 3; TOP = UP + 8; DOWN = TOP + 3; LAND = DOWN + 8; OFF = (math.ceil((LAND + 1.2 * C + 2) / C) + b) * C; END = OFF + 2 * C + 5
                height = lambda t: 0.0 if t < UP else 3 * (t - UP) if t < TOP else 24.0 if t < DOWN else max(24 - 3 * (t - DOWN), 0.0)
                ev = sorted(((k + e) * C, w, (k + s) * C) for k in range(int(END / C) + 1) for w, s, e in (('gps', 0, 4 / 11), ('fm', 9 / 11, 1)))
                gps, txt, last, hi, moved, worst, wants = g, 'WAIT*', 0.0, 0.0, 0.0, dict(alt=0, msl=0, v=0), []; sea, shown = True, -9
                for i in range(int(END / dt)):
                    t = i * dt
                    while ev and ev[0][0] <= t:
                        _, w, at = ev.pop(0)
                        if w == 'fm': txt = 'ANGL' if on(at) else 'ANGL*' if at > ARM else 'WAIT*'
                        else:
                            gps, sea = int((height(at) if on(at) else g + height(at)) + 1e-6), not on(at)
                            if on(at):
                                if gps != last: moved = t   # (a height that changed: a climb or sink is right for a moment)
                                last = gps
                    if txt == 'WAIT*': last = last if gps != g else 0
                    armed = txt[-1] != '*'
                    st['sats'], st['fix'], st['lat'], st['lon'], st['armed'], st['fm'] = 14, 3, pos[0], pos[1], armed, txt
                    sim.sensor('gps', gps); no[0], st['vs'], st['nobaro'], st['alt'] = False, 0, False, 0
                    sim.step(dt); s = T.s
                    if t < 6: continue
                    if armed and sea and t > LAND: shown = t   # (the sea level shows until the text comes; not in MAX ALT and V)
                    early = t - shown <= late
                    wants = wants[-int(0.3 / dt + 0.5):] + [last if armed else 0]
                    off = lambda v: min(abs(v - w) for w in wants)
                    if armed and not s.altSea: hi = max(hi, s.alt or 0)   # (as summary.lua)
                    if not early: worst['alt'] = max(worst['alt'], off(s.alt or 0))
                    if not early and s.altMSL is not None: worst['msl'] = max(worst['msl'], off(s.altMSL - g))
                    if not (moved and t < moved + back) and not (g < 15 and t > LAND): worst['v'] = max(worst['v'], abs(s.vspd or 0))
                why = ('round', C, 's, field', g, 'm, arm', 'altitude first' if a > 0.8 else 'text first', 'disarm', 'altitude first' if b > 0.8 else 'text first', {k: round(v, 1) for k, v in worst.items()}, 'MAX ALT', round(hi, 1))
                if worst['alt'] > 1.1 or worst['msl'] > (3.1 if g < 5 else 1.1) or worst['v'] > 1 or hi > 25.1: bad.append(why); print('   WRONG', *why)
    st.clear(); st.update(keep); no[0] = was; sim.sensor('gps', None); sim.clear(); T.resetModel()
    assert not bad, ('slow telemetry', len(bad))
    print('Betaflight 4.5 over ELRS, a telemetry round of 0.6 to 5.6 s: Alt, M, V and MAX ALT right at the arm and the disarm OK')


def quick(sim):
    """bf35, --native: how fast the vario follows on Betaflight 4.5 over ELRS (whole metres, a new height every 0.6 s; "reacts slow",
    MomoBrut, 2026-12-27): 80 % of a 2 m/s climb, back near 0 after it, and how steady it is in between"""
    import sys
    no, T, st, dt = sys.modules['__main__'].NO_VSPD, sim.T, sim.st, sim.dt; pos, was, keep = (st['lat'], st['lon']), no[0], dict(st)
    up, back, off = [], [], []; N = 8
    for k in range(N):
        T.resetModel(); sim.clear(); T.MS.k = None; h, val, nx, a, b = k / N, 40, 0.6 * ((3 * k) % N) / N, None, None
        for i in range(round(22 / dt)):
            t = i * dt; climb = 2 if 9 <= t < 15 else 0; h += climb * dt; armed = t >= 5
            if t >= nx: val, nx = int(h) if armed else 40, nx + 0.6
            sim.sensor('gps', val); st.update(lat=pos[0], lon=pos[1], sats=14, armed=armed, fm='ANGL' if armed else 'WAIT*', nobaro=True, vs=0); no[0] = True
            sim.step(dt); v = T.s.vspd or 0
            if t >= 9 and a is None and v >= 1.6: a = t + dt - 9
            if t >= 15 and b is None and v < 0.3: b = t + dt - 15
            if 12 <= t < 15: off.append(abs(v - 2))
        up.append(a or 9); back.append(b or 9)
    st.clear(); st.update(keep); no[0] = was; sim.sensor('gps', None); sim.clear(); T.resetModel()
    m = lambda x: sum(x) / len(x); r = '80 %% of the climb after %.1f s, back at 0 after %.1f s, off by %.2f m/s, %.1f at most' % (m(up), m(back), m(off), max(off))
    assert m(up) <= 1.6 and m(back) <= 2.1 and m(off) <= 0.7 and max(off) <= 2.1, ('4.5 vario', r)   # (1.8 / 2.3 s before, Ethos / EdgeTX; at most: 2 m in one step, for a moment)
    print('Betaflight 4.5 over ELRS, vario: ' + r + ' OK')


def fast(sim):
    """bf37: a fast, short move shows on the vario on Betaflight up to 2025.12, over CRSF disarmed without a fix too (from 3 m in one
    update it was taken for the switch to sea level, as it still is over mLRS); no false climb at the first fix, over mLRS
    also with its altitude 0.6 s early"""
    import sys
    no, T, st, dt = sys.modules['__main__'].NO_VSPD, sim.T, sim.st, sim.dt; pos, was, keep, bad = (st['lat'], st['lon']), no[0], dict(st), []
    def go(secs, h, sats, armed, move=None):
        T.resetModel(); sim.clear(); T.MS.k = None; seen, own, nx = [], 0, 0
        for i in range(round(secs / dt)):
            t = i * dt; fix = sats(t) >= 4
            if t >= nx: own, nx = h(t), nx + 0.6
            st.update(lat=pos[0] if fix else 0.0, lon=pos[1] if fix else 0.0, sats=sats(t), fix=3 if fix else 1, armed=armed, vs=0)
            if sim.native: no[0] = True; sim.sensor('gps', int(max(own, 0) + 1e-6)); st.update(fm='STAB' if armed else 'WAIT*', nobaro=True)
            else: T.s.mavFc = 'Betaflight'; st.update(alt=own, altmsl=own if fix else 0)
            sim.step(dt)
            if t >= 7: seen.append(T.s.vspd or 0)
        return seen
    few = dt < 0.15   # (EdgeTX: fewer, the same code)
    for armed in (False, True) if sim.native else (True,):
        for up, sec in ((3, 0.4), (10, 0.8)) if few else ((3, 0.4), (6, 0.6), (10, 0.8)):
            for ph in (0,) if few else (0, 0.3):
                k = lambda t: min(1, max(0, (t - 8 - ph) / sec)) - min(1, max(0, (t - 8.5 - ph - sec) / sec))
                v = go(14, lambda t: up * k(t) + 0.05, lambda t: 0, armed)
                if max(v) < 1.5 or max(abs(x) for x in v[-3:]) > 0.3: bad.append(('armed' if armed else 'disarmed', up, sec, ph, round(max(v), 1), [round(x, 1) for x in v[-3:]]))
    for g in (27,) if few else (8, 27, 655):
        for early in (0,) if sim.native else (0, 0.6):
            for n in (4,) if few else (4, 14):
                v = go(13, lambda t: g if t >= 8.99 else 0, lambda t: n if t >= 8.99 + early else 0, False)
                long = sum(abs(x) > 0.3 for x in v) * dt
                if long > 0: bad.append(('first fix', g, 'm, early', early, 'sats', n, 'false for', round(long, 1), 's'))
    st.clear(); st.update(keep); no[0] = was; sim.sensor('gps', None); sim.clear(); T.resetModel()
    for b in bad: print('   WRONG', *b)
    assert not bad, ('fast moves', len(bad), bad[:4])
    print('Betaflight, fast moves of 3 to 10 m: on the vario, armed%s; no false climb at the first fix OK' % (' and disarmed' if sim.native else ''))


def ap_vario(sim):
    """bf38, ArduPilot over ELRS at its own timing (AP_CRSF_Telem, fast link): the climb in 0x5005 every 0.6 s, and from 4.6 on twice
    a second more in the CRSF vario frames (the VSpd sensor): short lifts show more often (MomoBrut, 2026-12-27); a sensor
    left over from another link, standing still, is never shown; back to 0 after the lift"""
    T, st, dt, keep, res = sim.T, sim.st, sim.dt, dict(sim.st), {}
    N = 6 if dt < 0.15 else 12
    for what in ('4.5', '4.6', 'old sensor'):
        T.resetModel(); sim.clear(); T.MS.k = None; hits, top, rest = 0, 0, 0
        w = lambda t: 0.0 if t < 4 else 2.0 if (t - 4) % 4.07 < 0.4 else 0.0   # 0.4 s at 2 m/s, at N moments of the 0.6 s
        fr, fs, vs, sv, best, bestrun = 0, 0.2, 0, 0, 0, []
        for i in range(round((4 + 4.07 * N) / dt)):
            t = i * dt
            if t >= fr: vs, fr = w(t), fr + 0.6
            if t >= fs: sv, fs = w(t), fs + 0.5
            st.update(armed=False, vs=vs, fix=3); sim.sensor('vspd', {'4.5': None, '4.6': sv + 0.01 * (vs > 0), 'old sensor': 3.3}[what])
            sim.step(dt); v = T.s.vspd or 0
            if t >= 4:
                k, ph = divmod(t - 4, 4.07); bestrun += [0] * (int(k) + 1 - len(bestrun)); bestrun[int(k)] = max(bestrun[int(k)], v)
                if ph > 2.2: rest = max(rest, abs(v))
        res[what] = (sum(x > 1 for x in bestrun), round(max(bestrun), 1), round(rest, 1))
    fc = T.s.fc; st.clear(); st.update(keep); sim.sensor('vspd', None); T.resetModel(); sim.clear()
    print('   %d lifts of 0.4 s, seen / highest / at rest:' % N, res)
    assert fc == 'ArduPilot' and res['4.6'][0] >= res['4.5'][0] + N // 6 and all(r[1] <= 2.1 and r[2] == 0 for r in res.values()) and res['old sensor'] == res['4.5'], ('ArduPilot vario', fc, res)
    print('ArduPilot over ELRS: the vario takes the newer of 0x5005 and the VSpd sensor OK')


def ap_no_fix(sim):
    """bf36, not --native: an ArduPilot's M only with a 3D fix. Its 0x5002 has the GPS altitude without one too, -17 m
    from a u-blox (MomoBrut, 2026-12-27)"""
    T, st, keep, got = sim.T, sim.st, dict(sim.st), []
    T.resetModel(); sim.clear()
    for fix, alt in ((0, 0), (1, -17), (2, -17), (3, 160), (1, -17), (3, 62)):
        st.update(fix=fix, altmsl=alt)
        for _ in range(round(3 / sim.dt)): sim.step(sim.dt)
        got.append(T.s.altMSL)
    fc = T.s.fc; st.clear(); st.update(keep); T.resetModel(); sim.clear()
    assert fc == 'ArduPilot' and got == [None, None, None, 160, None, 62], ('MSL without a fix', fc, got)
    print('ArduPilot: M only with a 3D fix OK')


def check(sim, part=None):
    if part == 38: return ap_vario(sim)
    if part == 37: return fast(sim)
    if part == 36: return ap_no_fix(sim)
    if part is None and not sim.native: ap_no_fix(sim)
    if part == 34: return slow(sim)
    if part == 35: return quick(sim)
    if part and part >= 30: return at_arm(sim, part - 30, 2.5)
    if part and part >= 26: return at_arm(sim, part - 26)
    if part is None: at_arm(sim)
    if part and part >= 21: return no_gps(sim, part - 21)
    if part is None and not sim.native: no_gps(sim)
    if part and part >= 17: return vario(sim, part - 17)
    if part and part >= 13: return which(sim, part - 12)
    if part is None and sim.native: vario(sim)
    # part: 1 - 6 of the full list, 7 = the rest (over CRSF 1 - 3: 27, 655, 1234 m); None (the regular run): the 655 m
    # cases with the sensor, and the rest
    T, st, dt, mav = sim.T, sim.st, sim.dt, not sim.native
    keep = {k: st.get(k, d) for k, d in (('armed', None), ('sats', 14), ('alt', 0), ('altmsl', 0), ('fix', 3), ('fm', None), ('vs', 0))}
    f, nth = type('FC', (), {})(), 0
    def done(): sim.sensor('gps', None); st.update(keep); sim.clear(); T.resetModel()
    def new(ground, old=False, galt=1.0, who='Betaflight', armed=False, noise=0.0):
        T.resetModel(); sim.clear(); T.MS.k = None                    # (as after the radio was switched on)
        f.ground, f.old, f.galt, f.who, f.h, f.zero, f.on, f.noise, f.t0 = ground, old, galt, who, 0.0, 0.0, armed, noise, sim.now()
        f.arm, f.worst, f.q = 0.0, 0.0, 1.6 if galt else 5.1 if ground < 1000 else 50.1   # the steps M comes in
        st['armed'], st['sats'], st['fix'], st['vs'] = armed, 14, 3, 0
        sim.sensor('gps', None)
    def run(secs, h=None, tol=None):
        """h: the height above the field, reached evenly; tol: how far M and Alt may be off at any moment"""
        n = round(secs / dt); h0 = f.h
        for i in range(n):
            if h is not None: f.h = h0 + (h - h0) * (i + 1) / n
            gps = f.ground + f.h + f.noise * math.sin((sim.now() - f.t0) / 7)
            st['altmsl'], st['fm'] = gps, 'ANGL' if st['armed'] else 'ANGL*'
            st['alt'] = gps if f.old and not f.on else f.h - f.zero
            if f.galt: sim.sensor('gps', int(st['alt'] if sim.native and f.old else gps) * f.galt)
            if sim.native: st['alt'] = f.h                                # (the barometer sensor: from power-up on)
            if mav: T.s.mavFc = f.who
            sim.step(dt)
            m, alt, agl = T.s.altMSL, T.s.alt, f.h - f.arm if st['armed'] else 0.0
            if tol is not None and i * dt >= 0.6:
                at = ('M', m, 'true', f.ground + f.h, 'Alt', alt, 'true', agl, 'armed', st['armed'], 'at', i, vars(f))
                assert m is not None and abs(m - f.ground - f.h) <= f.q + tol, at
                assert abs(alt - agl) <= (1.1 if f.galt else f.q) + tol and (st['armed'] or alt == 0), at
                f.worst = max(f.worst, abs(m - f.ground - f.h))
        return T.s.altMSL, T.s.alt
    def arm(on, first, tol):
        """the flag and the height change over 0.8 s apart: first = 'flag' or 'alt'"""
        if on: f.arm = f.h
        for what in (('flag', 'alt') if first == 'flag' else ('alt', 'flag')):
            if what == 'flag': st['armed'] = on
            else: f.on, f.zero = on, f.h
            run(0.8, tol=tol if mav else None)
    for old in (False, True):
        for first in ('flag', 'alt'):
            for ground in (27, 655, 1234, -4) if mav else (27, 655, 1234):
                for galt in ((1.0, 0) if mav and ground in (655, 1234) else (1.0,)):
                    nth += 1
                    if not mav: skip = part and nth % 3 + 1 != part   # (8 on: only no_fix)
                    else: skip = nth % 6 + 1 != part if part else (ground != 655 or not galt)
                    if skip: continue
                    why = ('2025.12' if old else '2026.6', first, ground, 'GPS alt sensor' if galt else 'no sensor')
                    new(ground, old, galt); st['alt'] = 0
                    m0, _ = run(8); run(1, tol=0.1)
                    run(2, 2.0, 1.1); m1, a1 = run(1)                  # lifted by hand, disarmed
                    assert a1 == 0 and (not galt or m1 - m0 == 2), ('lifted 2 m, disarmed: Alt 0, M + 2', why, m0, m1, a1)
                    run(4, tol=0.1); arm(True, first, 0.1)
                    m2, a2 = run(1.4); assert abs(a2) < 0.1 and (not galt or m2 == m1), ('armed', why, m1, m2, a2)
                    run(8, 42.0, 2.2); m3, a3 = run(1)                 # climbed to 40 m
                    assert abs(a3 - 40) < 0.1 and abs(m3 - m2 - 40) < 0.1, ('climbed 40 m, armed', why, m2, m3, a3)
                    run(8, 2.0, 2.2); run(1); arm(False, first, 0.1 if ground > 20 else 5); m4, a4 = run(2); run(1, tol=0.1)   # (about 0 m: a sea level looks like a height)
                    assert a4 == 0 and (not galt or m4 == m1), ('landed, disarmed', why, m1, m4, a4)
                    if part: print('  ', *why, 'M: %g, lifted %g, armed %g, at 40 m %g, disarmed %g; Alt: 0, 0, %g, %g, 0' % (m0, m1, m2, m3, m4, a2, a3))
    if part != 7: print('Betaflight over %s: Alt 0 and M = GPS altitude disarmed, M = ground + Alt armed OK' % ('MAVLink' if mav else 'CRSF'))
    if not mav and (part is None or part >= 8): no_fix(sim, part)
    if not mav and part is None: which(sim)
    if not mav or part and part < 7: return done()
    # GPS altitude wandering 3 m: in flight M follows the height alone, not the wander
    new(655, noise=3.0); run(20, tol=3); arm(True, 'flag', None)
    a = [run(0.5)[0] for _ in range(30)]; assert max(a) - min(a) <= 0.1, ('steady in flight', min(a), max(a))
    # carried up 30 m to the take-off point just before arming, landed 60 m higher: Betaflight's own height is 30 there
    for first in ('flag', 'alt'):
        new(655); run(6, tol=0.1); run(8, 30.0, 2); run(1); run(1, tol=0.1); arm(True, first, 0.1); run(2, tol=0.1)
        run(6, 90.0, 4.5); run(1); arm(False, first, 0.1 if first == 'flag' else None); run(3, tol=0.1)   # ('alt': M dips until the flag)
    # the vario still works by hand while disarmed (Alt stays 0)
    new(655); run(6); run(2, 4.0); assert T.s.alt == 0 and T.s.vspd > 0.8, ('vario by hand, disarmed', T.s.alt, T.s.vspd)
    # the radio switched on in flight; the 3D fix lost in flight, then on the ground
    new(655, armed=True); f.h = 50.0; run(0.8); run(2, tol=0.6); run(2, 60.0, 3); m0, _ = run(0.6)
    st['fix'] = 1; run(2, 70.0); m1, a1 = run(0.6); assert abs(m1 - m0 - 10) < 0.7 and a1 == 70, ('no fix in flight: the height still counts', m0, m1, a1)
    st['fix'] = 3; run(1); f.h = 0.0; arm(False, 'flag', None)
    st['fix'] = 1; assert run(2) == (None, 0), ('no fix on the ground: no M', T.s.altMSL, T.s.alt)
    st['fix'] = 3; run(1); run(2, tol=0.1)
    # armed without a fix: no M, the height still counts; the fix comes in the air
    new(655); st['fix'] = 1; assert run(5) == (None, 0), ('no fix, disarmed', T.s.altMSL, T.s.alt)
    arm(True, 'flag', None); run(5, 30.0); m0, a0 = run(1); assert m0 is None and abs(a0 - 30) < 0.6, ('armed without a fix', m0, a0)
    st['fix'] = 3; run(4); run(2, tol=0.6); run(4, 50.0, 4); run(1); run(2, tol=0.6)
    # the sensor set to feet; a height sensor only (no GPS altitude) must not be taken for the sea level
    new(655, galt=3.28084); run(3, tol=0.1); m0, _ = run(1); run(2, 3.0, 1); m1, _ = run(0.6); assert 2.9 <= m1 - m0 <= 3.1, ('sensor in feet', m0, m1)
    new(655, galt=0); sim.sensor('alt', 0.0); run(4, tol=0.1); sim.sensor('alt', None)
    print('Betaflight over MAVLink: GPS wander, carried up, landed higher, vario by hand, radio on in flight, no fix, sensor in feet OK')
    # ArduPilot, PX4, INAV: as sent
    for who in (None, 'INAV'):
        new(655, who=who); run(3); m0, _ = run(0.6); run(2, 3.0); m1, a1 = run(0.6)
        assert (m0, m1, a1) == (660, 660, 3) or (m0, m1, a1) == (650, 660, 3), ('as sent', who, m0, m1, a1)
    print('M and Alt on ArduPilot / INAV over MAVLink unchanged OK')
    done()

def no_fix(sim, part=None):
    """Betaflight over CRSF, armed without a 3D fix (MomoBrut, 2026-12-26: M a wrong negative number, Alt stuck at 0).
    2026.6 and later send the GPS's altitude as it is: a u-blox without a fix says -17 m, at 0, 0. Up to 2025.12 it is the
    height once armed. 4.5 sends no barometer sensor. 'none': a board without a barometer.
    (Not told apart: up to 2025.12, 5 or more satellites and a position but no fix: M is 0 or the height then)"""
    T, st, dt = sim.T, sim.st, sim.dt
    pos = st['lat'], st['lon']
    raw = lambda v: math.floor(v) if v >= 0 else math.ceil(v)
    def fly(kind, ground, sats0, zero, field=4.0):
        new, sensor = kind.startswith('2026.6'), 'none' not in kind and kind != '4.5'
        height = 'none' not in kind                                    # (4.5: its GPS altitude is the height, with a barometer on board)
        v = type('V', (), dict(h=0.0, fix=False))()
        def run(secs, h=None, alt=True, m='-', tol=1.6):
            n = round(secs / dt); h0 = v.h; tol = max(tol, 1.7 + 0.6 * abs(h - h0) / secs if h is not None else 0)   # (the sensors come 0.5 s late)
            for i in range(n):
                if h is not None: v.h = h0 + (h - h0) * (i + 1) / n
                gps = ground + v.h if v.fix else -17
                own = (v.h if height else 0) if st['armed'] else (gps if v.fix else 0)   # up to 2025.12
                sim.sensor('gps', raw(gps if new else max(own, 0)))
                st['alt'], st['nobaro'], st['fm'] = v.h + field, not sensor, ('STAB' if st['armed'] else 'WAIT*') if kind == '4.5' else 'ANGL' if st['armed'] else 'ANGL!' if not v.fix else 'ANGL*'
                st['sats'] = 14 if v.fix else sats0
                st['lat'], st['lon'] = (0.0, 0.0) if zero and not v.fix else pos
                sim.step(dt)
                if i * dt < (1 if v.fix or not zero else 2.6): continue        # (0, 0 counts after 2 s)
                at = (kind, 'ground', ground, 'sats', sats0, '0, 0' if zero else '', 'h', round(v.h, 1), 'fix', v.fix, 'armed', st['armed'], 'Alt', T.s.alt, 'M', T.s.altMSL)
                if alt is True: assert T.s.alt is not None and abs(T.s.alt - (v.h if st['armed'] else 0)) <= tol, ('height', at)
                if m is None: assert T.s.altMSL is None, ('no M without a fix', at)
                elif m == 'sea': assert T.s.altMSL is not None and abs(T.s.altMSL - ground - v.h) <= tol + 1, ('M', at)
        T.resetModel(); sim.clear(); st['armed'] = False
        run(5, m=None)
        st['armed'] = True; run(3, alt=height, m=None); run(6, 30.0, alt=height, m=None); run(2, alt=height, m=None)
        v.fix = True                                                   # the first fix, in the air
        run(5, alt=height); run(3, alt=height, m='sea' if new else None); run(5, 50.0, alt=height, m='sea' if new else None)
        if not height and new: assert abs(T.s.alt - 20) <= 1.6, ('no barometer: the height above the first fix', T.s.alt)
        v.fix = False; run(4, 60.0, alt=height, m=None); v.fix = True  # lost and back
        run(5, 0.0, alt=height); run(2, alt=height, m='sea' if new else None)
        st['armed'] = False; run(3); run(2, m='sea')
        # the next flight, with a fix; lost in flight: the height goes on, M = the ground + the height
        st['armed'] = True; run(3, m='sea'); run(6, 40.0, m='sea' if height or new else '-', alt=height or new, tol=2.2)
        if sensor:
            v.fix = False; run(4, 55.0, m='sea', tol=2.2); run(2, m='sea'); v.fix = True
        run(8, 0.0, m='sea' if height or new else '-', alt=height or new, tol=3.2); run(2)
        st['armed'] = False; run(4)
        # and one more without
        v.fix = False; run(5, m=None); st['armed'] = True; run(3, alt=height, m=None); run(4, 20.0, alt=height, m=None)
    keep = {k: st.get(k) for k in ('nobaro', 'fm')}
    kinds = ('2026.6', '2026.6 none', '2025.12', '4.5', '2025.12 none')
    cases = [(k, g, n, z) for k in (kinds[part - 8:part - 7] if part else kinds) for g, n, z in ((27, 3, True), (655, 8, True), (27, 8, k[:4] != '2026'))]
    for i, c in enumerate(cases):
        if part or i in (1, 10): fly(*c)
        if part: print('  ', *c, 'OK')
    st['lat'], st['lon'] = pos; st.update(keep); st['nobaro'] = None
    print('Betaflight over CRSF, armed without a fix: height from the barometer, no M until the fix; fix lost in flight OK')


def which(sim, part=None):
    """Betaflight over CRSF: the GPS altitude is the height once armed (up to 2025.12) or stays the sea level (2026.6 on), told
    apart on fields from 3 m up, with the armed text late, the fix lost or the GPS altitude jumping at the arm, and with quads
    of several versions on one radio model. part: 1 = 4.5, 2 = 2025.12, 3 = 2026.6, 4 = one model; None: two flights"""
    T, st, dt = sim.T, sim.st, sim.dt; pos = st['lat'], st['lon']; bad = []
    names = {45: '4.5', 25: '2025.12', 26: '2026.6'}
    def fly(name, ver, home, steps, keep=False, stale=False, late=0.0, skip=None):
        if not keep: T.resetModel(); sim.clear(); T.MS.k = None
        h = h0 = 0.0; t, was, text, turned, worst = 0.0, False, False, -9.0, (0, '')
        for k, (secs, h1, armed, fix, *drift) in enumerate(steps):
            d = drift[0] if drift else 0
            for i in range(round(secs / dt)):
                h = h0 + (h1 - h0) * min(1, (i + 1) * dt / 3); t += dt       # (reached in 3 s)
                if armed != was: was, turned = armed, t
                if t - turned >= late: text = armed
                raw = home + h + d if fix else -17
                own = h if armed else (home + d if fix else 0)
                sim.sensor('gps', int(raw if ver == 26 else max(own, 0)))
                st['alt'], st['nobaro'] = 0 if stale else h, ver == 45 and not stale
                st['armed'], st['sats'] = text, 14 if fix else 3; st['lat'], st['lon'] = pos if fix else (0.0, 0.0)
                st['fm'] = ('STAB' if text else 'WAIT*') if ver == 45 else 'ANGL' if text else 'ANGL*' if fix else 'ANGL!'
                sim.step(dt)
                if i * dt < 3.8 or k == skip: continue                       # (skip: below the arming point, sent as 0 up to 2025.12)
                a, m = T.s.alt, T.s.altMSL
                e = max(abs(a - (0 if not armed else h + d if ver == 26 else h)) if a is not None else 99 if armed else 0, abs(m - home - h - d) if m is not None else 99 if fix and armed else 0)
                if e > worst[0]: worst = e, 'Alt %s for %s, M %s for %s, step %s' % (a, h, m, home + h, (secs, h1, armed, fix))
            h0 = h1
        if worst[0] > 3.1: bad.append((name, names[ver], home, worst[1])); print('   WRONG', *bad[-1])
        elif part: print('  ', name, names[ver], home, 'OK')
    G = (4.5, 0, False, True); N = [G, (4.5, 0, True, True), (4.5, 40, True, True), (4.5, 0, True, True), (4.5, 0, False, True)]
    if part is None: fly('flight', 45, 8, N); fly('flight', 26, 655, [G, (2, 0, True, True), (4.5, 20, True, False), (4.5, 30, True, True)])
    if part in (1, 2, 3):
        ver = (45, 25, 26)[part - 1]
        for home in (3, 8, 15, 27, 655): fly('flight', ver, home, N)
        for home in (8, 655): fly('armed text late', ver, home, N, late=0.6)
        for home in (8, 27, 655): fly('fix lost 2 s after the arm', ver, home, [G, (2, 0, True, True), (4.5, 20, True, False), (4.5, 30, True, True)])
        for home in (8, 15, 27, 655): fly('down a slope at the arm, back up', ver, home, [G, (1, 0, True, True), (11, -40, True, True), (6, 20, True, True), (4.5, 0, True, True)], skip=2)
        if ver == 26:
            for home in (27, 655): fly('GPS altitude 12 m lower at the arm', ver, home, [G, (1.5, 0, True, True), (4.5, 0, True, True, -12), (4.5, 30, True, True)])
            fly('down a slope at the arm', ver, 655, [G, (1, 0, True, True), (4.5, -30, True, True), (4.5, -60, True, True), (4.5, 20, True, True)])
    if part == 4:
        F = [(4.5, 0, False, False)] + N
        for home in (8, 100):
            fly('one model, barometer sensor left over:', 45, home, F, stale=True); fly('then', 26, home, F, keep=True)
            fly('then', 25, home, F, keep=True); fly('then', 45, home, F, keep=True, stale=True)
    st['lat'], st['lon'] = pos; st['nobaro'] = None
    assert not bad, ('height or sea level at the arm', bad)
    print('Betaflight over CRSF: height or sea level told apart at the arm OK')


def vario(sim, part=None):
    """Betaflight over CRSF: up to 4.5 it sends no climb rate, so the vario comes from the altitude, also when the model still
    has the VSpd / Alt sensors of a later version (MomoBrut, 2026-12-26: 4.5.2 after 2026.6.2, AGL right, no vario). EdgeTX
    reads 0 from a sensor that gets nothing, or its last value until the radio is restarted. bf17 ... bf20 (a quarter
    each); None (the regular run): one flight"""
    import sys
    no, T, st, dt = sys.modules['__main__'].NO_VSPD, sim.T, sim.st, sim.dt
    keep = {k: st.get(k) for k in ('lat', 'lon', 'nobaro', 'fm', 'vs', 'alt', 'armed', 'sats')}; pos, was, bad = (st['lat'], st['lon']), no[0], []
    def fly(name, new, fix, vs, alt, idle='WAIT*', ground=350):
        # vs, alt: None = no such sensor, a number = left over and stuck there, 'live' = sent
        T.resetModel(); sim.clear(); T.MS.k = None; h = 0.0; got = []
        for secs, climb, armed in ((6, 0, False), (5, 0, True), (6, 3, True), (5, 0, True), (6, -2, True), (4, 0, True)):
            v = []
            for i in range(round(secs / dt)):
                h += climb * dt; own = h if armed else ground + h if fix else h
                sim.sensor('gps', int((ground + h if fix else -17) if new else max(own, 0)))
                st['armed'], st['sats'] = armed, 14 if fix else 0; st['lat'], st['lon'] = pos if fix else (0.0, 0.0)
                st['fm'] = 'ANGL' if armed and new else 'STAB' if armed else idle
                no[0], st['vs'] = vs is None, climb if vs == 'live' else vs or 0
                st['nobaro'], st['alt'] = alt is None, round(h, 1) if alt == 'live' else alt or 0
                sim.step(dt)
                if i * dt >= secs - 2.5: v.append(T.s.vspd if T.s.vspd is not None else 99)
            m = sum(v) / len(v); got.append(round(m, 1))
            if abs(m - climb) > 0.6 or max(abs(x - climb) for x in v) > 1.1: bad.append((name, 'fix' if fix else 'no fix', 'climb', climb, 'shown', round(m, 1)))
        if part is not None: print('  ', name, 'fix' if fix else 'no fix', got)
    cases = [('4.5' + n, False, f, v, a, i) for f in (False, True) for n, v, a, i in (
        (', left over VSpd + Alt', 0, 0, 'WAIT*'), (', no such sensors', None, None, 'WAIT*'), (', VSpd only', 0, None, 'WAIT*'), (', Alt only', None, 0, 'WAIT*'),
        (', radio not restarted', 0.4, 12.3, 'WAIT*'), (', radio on after the first flight', 0, 0, 'STAB*'), (', the same, VSpd only', 0, None, 'STAB*'),
        (', the same, radio not restarted', 0.4, 12.3, 'STAB*'))]
    cases += [(n, True, f, v, 'live', 'ANGL*' if f else 'ANGL!') for f in (False, True) for n, v in (('2025.12 on, both sent', 'live'), ('2025.12 on, no climb rate', None))]
    for c in cases[:1] if part is None else cases[part::4]: fly(*c)
    st.update(keep); st['nobaro'], no[0] = None, was; sim.sensor('gps', None); sim.clear(); T.resetModel()
    assert not bad, ('vario', bad)
    print('Betaflight over CRSF: vario from the altitude when none is sent, sensors left over from another version not used OK')


def no_gps(sim, part=None):
    """Betaflight over mavlinkX without a GPS module (MomoBrut, 2026-12-26: all 0 but the heading): mLRS gets no height, only
    the bridge (Tx Ser Port = cbridge) has it, in VFR_HUD. bf21, bf24: no GPS module, bf22, bf25: the module lost in
    flight, bf23: not used where it must not be; None (the regular run): one flight of bf21"""
    import struct
    from fake_rawgps import mav, x25
    T, st, dt = sim.T, sim.st, sim.dt
    keep = {k: st.get(k, d) for k, d in (('armed', None), ('sats', 14), ('alt', 0), ('altmsl', 0), ('fix', 3), ('vs', 0), ('nogps', None))}
    f = type('FC', (), {})()
    def cut(p): return p if f.v == 1 else (p.rstrip(b'\0') or b'\0')   # MAVLink 2 leaves the zeros at the end out
    def msg(i, extra, p):
        if f.v == 2: return mav(i, extra, cut(p), f.seq)
        b = [0xFE, len(p), f.seq & 255, 1, 1, i] + list(p); c = x25([extra], x25(b[1:])); return b + [c & 255, c >> 8]
    def new(v=2, who=0, bridge=True, ground=0, nogps=True, alt=None, broken=False, lie=0):
        T.resetModel(); sim.clear(); T.MS.k = None; T.bridgeAt = None
        f.v, f.who, f.bridge, f.ground, f.h, f.zero, f.seq, f.n, f.broken, f.lie = v, who, bridge, ground, 0.0, 0.0, 0, 0.0, broken, lie
        st['armed'], st['fix'], st['vs'], st['nogps'], st['sats'] = False, 3, 0, nogps, 14
        sim.sensor('gps', None if nogps else ground); sim.sensor('alt', alt)
    def run(secs, climb=0, check=True, vario=None):
        got = []
        for i in range(round(secs / dt)):
            f.h += climb * dt; own = f.h - f.zero
            if not st['nogps']: st['alt'], st['altmsl'] = own, f.ground + f.h; sim.sensor('gps', int(f.ground + f.h)); sim.sensor('alt', round(own, 1))
            f.n += dt
            if f.bridge and f.n >= 0.499:   # Betaflight sends both twice a second
                f.n, f.seq = 0.0, f.seq + 1; a = bool(st['armed'])
                hb = struct.pack('<IBBBBB', 1, 2, f.who, 80 + 128 * a, 4 if a else 3, 3)
                hud = struct.pack('<ffffhH', 0, 0, own + f.lie, 0, 123 if f.seq % 2 else 0, 30 if a else 0)
                h = msg(74, 20, hud)
                if f.broken: h[-1] ^= 64
                b = msg(0, 50, hb) + msg(30, 39, struct.pack('<Iffffff', 1, .1, .2, .3, 0, 0, 0)) + h
                for k in range(0, len(b), 57): sim.bridge([0x66, f.seq & 255, len(b[k:k + 57])] + b[k:k + 57])
            sim.step(dt)
            got.append((T.s.alt, T.s.altMSL, T.s.vspd))
            if check and i * dt >= 1.2:
                want = own if st['armed'] else 0
                assert T.s.alt is not None and abs(T.s.alt - want) <= 0.15 + abs(climb) * 0.95, ('height', T.s.alt, 'true', want, 'armed', st['armed'], vars(f))
        v = [x[2] or 0 for x in got[len(got) // 2:]]; m = sum(v) / len(v)
        if vario is not None: assert abs(m - vario) <= 0.4, ('vario', m, 'true', vario, v)
        return T.s.alt, T.s.altMSL, round(m, 1)
    def arm(on): st['armed'], f.zero = on, f.h; run(1.2, check=False)
    if part in (None, 0, 3):
        for v, alt in {None: ((2, None),), 0: ((2, None), (2, 0.0)), 3: ((2, 12.3), (1, None))}[part]:   # alt: a height sensor left over
            new(v, alt=alt); run(6, check=False); r = [run(2)]
            r.append(run(3, 1.0, vario=1.0)); r.append(run(3, -1.0, vario=-1.0)); assert T.s.alt == 0 and T.s.altMSL is None, ('disarmed: 0, no M', r)
            r.append(run(3, 1.0)); arm(True); r.append(run(2, vario=0)); r.append(run(8, 4.0, vario=4.0)); r.append(run(3, vario=0))
            assert abs(r[-1][0] - 32) < 0.15 and r[-1][1] is None, ('armed, climbed 32 m, no M', r)
            r.append(run(12, -3.0, vario=-3.0)); r.append(run(3)); assert abs(r[-1][0] + 4) < 0.15, ('4 m below the arming point', r)
            arm(False); r.append(run(3)); assert r[-1][:2] == (0, None), ('disarmed', r)
            assert '(MAVLink)' in T.sensorCheck().header, T.sensorCheck().header
            if part is not None: print('   no GPS module, MAVLink %d, sensor left over: %s' % (v, alt), r)
    if part in (1, 4):
        for ground in (655,) if part == 1 else (20,):   # (20 m: a height near the last sea level is a height all the same)
            new(ground=ground, nogps=False); run(6, check=False); assert T.s.altMSL == ground and T.s.alt == 0, (T.s.altMSL, T.s.alt)
            arm(True); run(5, 2.0, check=False); r = [run(3)]; st['nogps'] = True; run(4, check=False)
            r.append(run(3)); r.append(run(10, 2.0, vario=2.0)); r.append(run(3, vario=0)); r.append(run(5, 2.0)); r.append(run(3))
            assert all(abs(a - h) < 0.15 and abs(m - ground - h) < 0.15 for (a, m, _), h in zip((r[0], r[1], r[3], r[5]), (10, 10, 30, 40))), ('GPS module lost in flight', ground, r)
            st['nogps'] = None; run(2, check=False); r.append(run(3)); assert abs(r[-1][0] - 40) < 0.15 and abs(r[-1][1] - ground - 40) < 0.15, ('it is back', r)
            st['nogps'] = True; run(4, check=False); run(20, -2.0); arm(False); r.append(run(4)); assert r[-1][:2] == (0, None), ('landed without it', r)
            print('   GPS module lost in flight, field at %d m' % ground, r)
    if part == 2:
        new(nogps=False, ground=655, lie=500); run(6, check=False); arm(True); r = run(4, 2.0); run(2); assert abs(T.s.alt - 8) < 0.15 and abs(T.s.altMSL - 663) < 0.15, ('with a GPS module: as before', T.s.alt, T.s.altMSL)
        new(broken=True); run(8, check=False); assert T.s.alt is None and T.s.altMSL is None, ('damaged packets', T.s.alt)
        for who in (3, 12):   # ArduPilot, PX4: their VFR_HUD altitude is the sea level
            new(who=who); run(8, check=False); assert T.s.alt is None and T.s.mavFc is None, ('not Betaflight', who, T.s.alt)
        new(bridge=False); T.s.mavFc = 'Betaflight'; run(3, check=False); T.s.mavFc = 'Betaflight'; h = T.sensorCheck().header
        assert T.s.alt is None and 'Betaflight (MAVLink, no cbridge)' in h, (T.s.alt, h)
        print('   with a GPS module as before, damaged packets, ArduPilot / PX4, no cbridge OK:', h)
    st.update(keep); sim.sensor('gps', None); sim.sensor('alt', None); sim.clear(); T.resetModel(); T.bridgeAt = None
    print('Betaflight over MAVLink without a GPS module: height and vario from the mLRS bridge OK')
