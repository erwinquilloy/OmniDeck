#!/usr/bin/env python3
"""PX4 voice call-outs (audio.lua): PX4's modes get their own clips (PX4's HOLD is "hold", INAV's is
still "position hold"), READY stays silent, PX4's status texts map to their clips, and every clip
audio.lua can ask for is in tools/phrases.psv (so in every pack voicepack.py builds).

    python tools/test_voice_px4.py [edgetx|x20|x18]
"""
import os
import re
import sys

import lupa

HERE = os.path.dirname(os.path.abspath(__file__))
TGT = {'edgetx': 'targets/edgetx/WIDGETS/OmniDeck', 'x20': 'targets/ethos/x20', 'x18': 'targets/ethos/x18'}
tgt = next((a for a in sys.argv[1:] if a in TGT), 'edgetx')
DIR = os.path.join(HERE, '..', TGT[tgt])
L = (lupa.lua52 if tgt == 'edgetx' else lupa.lua54).LuaRuntime(unpack_returned_tuples=True)

fails = []
def check(what, cond):
    print(('PASS ' if cond else 'FAIL ') + what)
    if not cond: fails.append(what)

played = []
G = L.globals()
G.system = L.table_from({'playFile': lambda p: played.append(p)})
G.OD_ROOT = '/R/'
A = L.execute(open(os.path.join(DIR, 'audio.lua'), encoding='utf-8').read())
A.setVoice('Aria')
A.setBeep(0)
t = [0.0]
S = L.eval('{ armed = false, mode = "MANUAL", msgs = {}, msgTotal = 0, fix = 3 }')

def run(sec):
    for _ in range(int(sec / 0.1)):
        t[0] += 0.1
        A.update(S, True, t[0])

def clips():
    out = [p.split('/')[-1][:-4] for p in played if p.startswith('/R/audio/Aria/')]
    played.clear()
    return out

def mode(m, px4):
    S.px4 = px4
    S.mode = m
    run(2)
    return clips()

run(3); clips()                       # the welcome
c = mode('Mission', True); check('PX4 MISSION -> mission (%s)' % c, c == ['mission'])
c = mode('Hold', True); check('PX4 Hold -> hold (%s)' % c, c == ['hold'])
c = mode('Position Slow', True); check('PX4 Position Slow -> positionslow (%s)' % c, c == ['positionslow'])
c = mode('Return', True); check('PX4 Return -> return (%s)' % c, c == ['return'])
c = mode('Ready', True); check('PX4 Ready: silent (%s)' % c, c == [])
c = mode('Stabilized', True); check('PX4 Stabilized -> stabilized (%s)' % c, c == ['stabilized'])
c = mode('Manual', True); check('PX4 Manual -> manual (%s)' % c, c == ['manual'])
# PX4 over ELRS / Crossfire: its own CRSF names
c = mode('Auto', True); check('PX4 CRSF Auto -> auto (%s)' % c, c == ['auto'])
c = mode('Unknown', True); check('PX4 CRSF Unknown: silent (%s)' % c, c == [])
c = mode('Terminate', True); check('PX4 CRSF Terminate -> termination (%s)' % c, c == ['termination'])
c = mode('Manual Parking', True); check('PX4 CRSF Manual Parking -> parking (%s)' % c, c == ['parking'])
c = mode('Altitude Cruise', True); check('PX4 CRSF Altitude Cruise -> altcruise (%s)' % c, c == ['altcruise'])
c = mode('HOLD', None); check('INAV HOLD still -> poshold (%s)' % c, c == ['poshold'])
c = mode('RTL', None); check('ArduPilot RTL still -> rtl (%s)' % c, c == ['rtl'])
S.fc = 'ArduPilot'
c = mode('HOLD', None); check('ArduPilot (rover) HOLD -> hold, not position hold (%s)' % c, c == ['hold'])
S.fc = None
# 1.1.0c: modes that had no clip before
c = mode('LAUNCH', None); check('INAV LAUNCH -> launch (%s)' % c, c == ['launch'])
c = mode('AUTOPILOT', None); check('Betaflight AUTOPILOT -> autopilot (%s)' % c, c == ['autopilot'])
c = mode('RESCUE', None); check('Betaflight RESCUE -> rescue (%s)' % c, c == ['rescue'])
c = mode('DOCK', None); check('Rover DOCK -> dock (%s)' % c, c == ['dock'])
c = mode('STEERING', None); check('Rover STEERING -> steering (%s)' % c, c == ['steering'])

def msg(text, sev=2):
    n = len(S.msgs) + 1
    # as telem.lua's pushMsg since 1.0.1 (message grouping): each line carries its seq and count,
    # and audio.lua follows msgSeq
    S.msgSeq = (S.msgSeq or 0) + 1
    S.msgs[n] = L.table_from({'text': text, 'sev': sev, 'seq': S.msgSeq, 'n': 1})
    S.msgTotal = (S.msgTotal or 0) + 1
    run(2)
    return clips()

for text, want in [('Takeoff detected\t', 'takeoffdet'), ('Landing detected\t', 'landdetect'),
                   ('Failsafe activated\t', 'failsafe'), ('Low battery\t', 'lowbat'),
                   ('Critical battery\t', 'critbat'), ('Emergency battery level\t', 'emergbat'),
                   ('Dangerously low battery! Shutting system down in 60 seconds\t', 'batshutdown'),
                   ('Connection to ground station lost\t', 'gcslost'), ('GCS connection regained\t', 'gcsok'),
                   ('Arming denied: throttle above center\t', 'armdenied'),
                   ('Preflight Fail: Battery unhealthy', 'prefltfail'),
                   ('Pilot took over using sticks\t', 'pilotover'),
                   ('Landing at current position\t', 'landhere'),
                   ('Mission start denied! No valid mission\t', 'nomission'),
                   ('No valid mission available, loitering\t', 'nomission'),
                   ('Mission finished, loitering\t', '6634944'),
                   ('Switching to Orbit is currently not available\t', '6908206'),
                   ('Terrain collision risk, descent is stopped\t', 'terrainstop'),
                   ('Executing Mission\t', None),
                   # 1.1.0c: ArduPilot 4.7 warnings
                   ('Potential VTOL Thrust Loss (2)', 'thrustloss'), ('Potential Thrust Loss (3)', 'thrustloss'),
                   ('VTOL motor 2 (SERVO3) no RPM: VTOL aborted', 'vtolabort'), ('VTOL motor 2 (SERVO3) no RPM', None),
                   ('Crash detected', 'crash'), ('Crash: Disarming: AngErr=40>30, Accel=0.2<0.3', 'crash'),
                   ('Battery 1 is critical 18.10V used 8200 mAh', 'critbat'),
                   ('Battery 1 is low 18.50V used 7000 mAh', None),
                   ('Vibration compensation ON', 'vibecomp'), ('Vibration compensation OFF', None),
                   ('Land complete', 'landcomplete'),
                   ('Max Alt fence breached', 'fencebreach'), ('Circle and Polygon fences breached', 'fencebreach'),
                   ('Fence breach cleared', 'fenceok'), ('Polygon fence active', None),
                   ('Circle fence cleared margin breach', None)]:
    c = msg(text)
    check('"%s" -> %s (%s)' % (text.strip(), want, c), c == ([want] if want else []))

# telem.lua: every PX4 mode text mLRS sends (px4_protocol.h) shows as QGroundControl names it
QGC = {'MANU': 'Manual', 'ALTH': 'Altitude', 'POSI': 'Position', 'ORBT': 'Orbit', 'SLOW': 'Position Slow',
       'RDY': 'Ready', 'TKOF': 'Takeoff', 'LOIT': 'Hold', 'MISS': 'Mission', 'RTL': 'Return', 'LAND': 'Land',
       'FOLL': 'Follow Me', 'PLND': 'Precision Land', 'VTKO': 'VTOL Takeoff', 'GUID': 'Guided Course',
       'ACRO': 'Acro', 'OFFB': 'Offboard', 'STAB': 'Stabilized', 'RATT': 'Rattitude', 'SIMP': 'Simple',
       'TERM': 'Termination', 'CRUS': 'Altitude Cruise', 'DESC': 'Descend', 'PARK': 'Parking'}
tsrc = open(os.path.join(DIR, 'telem.lua'), encoding='utf-8').read()
tbl = tsrc[tsrc.index('local PX4_MODES'):tsrc.index('local PX4_LATCH_S')]
got = dict(re.findall(r'(\w+) = "([^"]+)"', tbl))
check('PX4 mode names = the QGroundControl names (%d texts; differ: %s)' % (len(QGC), {k: got.get(k) for k in QGC if got.get(k) != QGC[k]}),
      all(got.get(k) == v for k, v in QGC.items()))
asrc = open(os.path.join(DIR, 'audio.lua'), encoding='utf-8').read()
px = asrc[asrc.index('local PX4_FILES'):asrc.index('-- status text')]
keys = set(re.findall(r'\["([^"]+)"\] =', px)) | set(re.findall(r'\b([A-Z][a-z]+) =', px))
check('every PX4 mode name has a voice entry (missing: %s)' % sorted(set(QGC.values()) - keys), set(QGC.values()) <= keys)

# every clip audio.lua can name is in the phrase lists (the packs)
ph = {l.split('|')[0] for l in open(os.path.join(HERE, 'phrases.psv'), encoding='utf8') if l.strip() and not l.startswith('#')}
it = {l.split('|')[0] for l in open(os.path.join(HERE, 'phrases_it.psv'), encoding='utf8') if l.strip() and not l.startswith('#')}
src = open(os.path.join(DIR, 'audio.lua'), encoding='utf-8').read()
named = set(re.findall(r'"([a-z0-9]+)"', src[src.index('local MODE_FILES'):src.index('local voice')]))
named |= set(re.findall(r'say\("([a-z0-9]+)"[,)]', src)) | set(re.findall(r'"(bat\d+)"', src))
named -= {'a', 'r'}
missing = sorted(n for n in named if n not in ph)
check('every clip audio.lua names is in phrases.psv (%d; missing %s)' % (len(named), missing), not missing)
check('phrases_it.psv has the same names (%d)' % len(it), it == ph)
check('every clip name fits EdgeTX (12 characters: 45-character sound paths)', all(len(n) <= 12 for n in ph))

print('\n%s voice px4: %d failed' % (tgt, len(fails)))
sys.exit(1 if fails else 0)
