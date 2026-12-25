"""Betaflight over MAVLink (mLRS mavlinkX): Alt and M as over ELRS / Crossfire (user, 2026-12-25). Disarmed: Alt 0, M =
the GPS altitude. Armed: Alt = the height above the arming point, M = the ground there + Alt. The same flights with the
same expectations run over both links: OD_MSLTEST=bf1 ... bf7 over MAVLink, with --native bf1 ... bf3 over CRSF.

2026.6 and later set the height to 0 at the arm and the disarm; up to 2025.12 it is the sea level while disarmed (over
CRSF: the GPS altitude sensor becomes the height at the arm). The arm flag comes about once a second, so before or after
the height has changed over. Shared by sim_edgetx.py and sim.py (Ethos).

sim: T (telem.lua's table), st (the aircraft), native, dt, now(), step(dt), clear() (queued frames), sensor(which,
value): the radio's GPS altitude ('gps') or height ('alt') sensor, None = there is none"""
import math

def check(sim, part=None):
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
                    if not mav: skip = part and nth % 3 + 1 != part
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
