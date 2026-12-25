"""Who sends the MAVLink (telem.lua RT.hb, 1.0.1h): HEARTBEATs over the mLRS bridge, as mLRS passes
them in 0x82 (0x66, seq, size, bytes) and 0xAA (chunk, size, bytes) frames, MAVLink 1 and 2, split
across frames and mixed with other messages. Betaflight (generic, no custom-mode bit) gets its own
mode names, INAV (generic + custom-mode bit) stays on ArduPilot names, ArduPilot (3) clears it.
Used by sim.py and sim_edgetx.py: check(L, T, where)."""
from pymavlink.dialects.v20 import common as m2
from pymavlink.dialects.v10 import common as m1


def _packets(v2, sys_=1, comp=1):
    mod = m2 if v2 else m1
    mav = mod.MAVLink(None, srcSystem=sys_, srcComponent=comp)
    if not v2:
        mav.WIRE_PROTOCOL_VERSION = '1.0'
    return mod, mav


def _hb(v2, autopilot, base, custom, comp=1, mavtype=1):
    mod, mav = _packets(v2, 1, comp)
    return list(mod.MAVLink_heartbeat_message(mavtype, autopilot, base, custom, 3, 3).pack(mav))


def _att(v2):
    mod, mav = _packets(v2)
    return list(mod.MAVLink_attitude_message(1000, 0.1, 0.2, 0.3, 0, 0, 0).pack(mav))


def _feed(L, T, raw, aa=False, size=57):
    for i in range(0, len(raw), size):
        ch = raw[i:i + size]
        if aa:
            T.envFrame(0xAA, L.table_from([0, len(ch)] + ch))
        else:
            T.envFrame(0x82, L.table_from([0x66, 0, len(ch)] + ch))


def check(L, T, where):
    s = T.s
    mode0 = s.mode
    # (base_mode: 64 manual input, 16 stabilize, 1 custom mode, 128 armed)
    cases = [
        # Betaflight 2026.6, MAVLink 1, Acro (stabilize clear), after an ATTITUDE, frames of 20 bytes
        (False, _att(False) + _hb(False, 0, 64, 0), False, 20, 'Betaflight', 'ACRO'),
        # Betaflight 2026.6 Horizon (2), MAVLink 2, an mLRS radio HEARTBEAT (component 68) first, 0xAA frames
        (True, _hb(True, 8, 0, 0, comp=68) + _att(True) + _hb(True, 0, 64 | 16 | 128, 2), True, 58, 'Betaflight', 'HORIZON'),
        # Betaflight 4.5 / 2025.12 Angle or Horizon (custom 0, stabilize set)
        (True, _hb(True, 0, 64 | 16, 0), False, 7, 'Betaflight', 'ANGLE'),
        # Betaflight 2026.6 GPS Rescue (6)
        (False, _hb(False, 0, 64 | 16, 6), False, 57, 'Betaflight', 'RESCUE'),
        # INAV, autopilot generic (its default): custom-mode bit set -> ArduPilot mode numbers stay
        (True, _att(True) + _hb(True, 0, 1 | 64 | 16, 5), False, 57, 'INAV', None),
        # ArduPilot: not a generic autopilot any more
        (True, _hb(True, 3, 1 | 64, 0), False, 57, None, None),
    ]
    # the reader itself (telem.lua's local RT). Clean start: after an MSP session over the same bridge it can
    # still be skipping a "packet" (a 0xFD / 0xFE among the MSP bytes), and each case sends one HEARTBEAT only
    RT = L.eval('''function(T) for i = 1, 60 do local n, v = debug.getupvalue(T.envFrame, i)
        if n == nil then return nil end if n == "RT" then return v end end end''')(T)
    RT.hn, RT.hskip = 0, 0
    for v2, raw, aa, size, fc, mode in cases:
        _feed(L, T, raw, aa, size)
        assert s.mavFc == fc, ('HEARTBEAT autopilot', where, fc, s.mavFc)
        if mode:
            assert s.mode == mode, ('Betaflight mode name', where, mode, s.mode)
    # 1.1.1s: INAV / Betaflight over mspX, then an aircraft over MAVLink on the same radio: the MSP bytes left a
    # long skip behind. One HEARTBEAT a second with other messages between: known within 3 of them
    s.mavFc, RT.hbAt = None, None
    _feed(L, T, [0x24, 0x58, 0x3E, 0, 0x07, 0x10, 0xFD, 0xFF, 1, 2, 3, 4, 5, 6, 7, 0xFE, 0xFF])
    n = 0
    while n < 4 and s.mavFc != 'Betaflight':
        n += 1
        _feed(L, T, _hb(True, 0, 64 | 16, 1))
        for _ in range(6): _feed(L, T, _att(True))
    assert n <= 3, ('HEARTBEAT known after MSP traffic', where, n, s.mavFc)
    s.mavFc, RT.hn, RT.hskip = None, 0, 0
    s.mode = mode0
    print('MAVLink sender (%s): Betaflight MAVLink 1 / 2 (Acro, Horizon, old Angle, Rescue), INAV, ArduPilot '
          'from the bridge HEARTBEAT OK' % where)
