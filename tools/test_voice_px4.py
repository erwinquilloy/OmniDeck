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
c = mode('MISSION', True); check('PX4 MISSION -> mission (%s)' % c, c == ['mission'])
c = mode('HOLD', True); check('PX4 HOLD -> hold (%s)' % c, c == ['hold'])
c = mode('POSITION SLOW', True); check('PX4 POSITION SLOW -> positionslow (%s)' % c, c == ['positionslow'])
c = mode('RETURN', True); check('PX4 RETURN -> return (%s)' % c, c == ['return'])
c = mode('READY', True); check('PX4 READY: silent (%s)' % c, c == [])
c = mode('STABILIZED', True); check('PX4 STABILIZED -> stabilized (%s)' % c, c == ['stabilized'])
c = mode('MANUAL', True); check('PX4 MANUAL -> manual (%s)' % c, c == ['manual'])
c = mode('HOLD', None); check('INAV HOLD still -> poshold (%s)' % c, c == ['poshold'])
c = mode('RTL', None); check('ArduPilot RTL still -> rtl (%s)' % c, c == ['rtl'])

def msg(text, sev=2):
    n = len(S.msgs) + 1
    S.msgs[n] = L.table_from({'text': text, 'sev': sev})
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
                   ('Executing Mission\t', None)]:
    c = msg(text)
    check('"%s" -> %s (%s)' % (text.strip(), want, c), c == ([want] if want else []))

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
