"""Betaflight without a barometer and a GPS: altitude and VSpd hidden, and only then (telem.lua MS.none, fcver.lua).
Run by sim.py (Ethos) and sim_edgetx.py (EdgeTX) with --native; x: what each of them has to offer
  x.link(alt, vs, sats)  the values the radio gets from now on (sats None: no GPS frames)
  x.text(kind)           'BF' or 'INAV' mode texts;  x.arm(on);  x.step(seconds);  x.lose(seconds)
  x.answer(cmd, data)    a CRSF frame for the radio; x.push: set here, called with each frame the radio sends
  x.reset()              another radio link: what was learnt about the old one is forgotten
  x.s()                  OmniDeck's state;  x.page(name) 'main' / 'check' / 'params', x.on(name): still there;  x.look(name)  draws every layout and page"""
from fake_bf import FakeBF
BARO, MAG, GPS, RANGE, NONE, FEAT = 2, 4, 8, 16, 0x21, 1 << 7   # (NONE: acc and gyro)

class Craft:
    def __init__(self, x, sensors=NONE, feat=0, way='crsf', wrong=None):
        self.x, self.way, self.wrong, self.req = x, way, wrong, []
        self.fc = FakeBF(api=48); self.fc.sensors, self.fc.feat = sensors, feat
        x.push = self.push
    def push(self, cmd, d):
        if cmd == 0x7A and d[:2] == [0xC8, 0xEA]:
            c = d[4]; self.req.append(c)
            if self.way != 'crsf': return
            out, err = self.fc.reply(c, [])
            if self.wrong == 'error' and c > 3: out, err = [], True
            if self.wrong == 'short' and c > 3: out = out[:3]
            if self.wrong == 'other' and c > 3: c = 150
            self.x.answer(0x7B, [0xEA, 0xC8, (0xB0 if err else 0x30) | (d[2] & 15), len(out), c] + out)
        elif cmd == 0x81 and d[0] == 0x66 and self.way == 'bridge' and d[3:6] == [36, 88, 60]:
            c = d[7]; self.req.append(c); out, _ = self.fc.reply(c, [])
            f = [36, 88, 62, 0, c, 0, len(out), 0] + out + [0]
            self.x.answer(0x82, [0x66, 0, len(f)] + f)
    def sens(self): return [c for c in self.req if c in (101, 36)]

def run(x, log=print):
    done = []
    def seen(): return x.s().alt, x.s().vspd
    def hidden(what): assert seen() == (None, None), (what, 'not hidden', seen())
    def shown(what, alt=0.0): assert seen()[0] is not None and abs(seen()[0] - alt) < 0.06 and seen()[1] is not None, (what, 'not shown', seen())
    def new(alt=0.0, vs=0.0, sats=None, armed=False, **k):   # another craft: the link is gone for a while
        x.push = lambda *a: None
        x.page('main'); x.lose(9); c = Craft(x, **k); x.text('BF'); x.arm(armed); x.link(alt, vs, sats); return c
    # the only one that is hidden: no barometer, no GPS, no rangefinder, the GPS feature off
    x.reset()   # (a run over the mLRS bridge: the first craft here is on ELRS)
    c = new(); x.step(4); hidden('neither, disarmed'); assert c.sens() == [101, 36], ('asked', c.sens())
    x.arm(True); x.step(20); hidden('neither, armed'); x.look('noalt')
    x.arm(False); x.step(3); x.page('main'); x.step(12); hidden('neither, landed'); assert c.sens() == [101, 36], ('asked again', c.sens()); done.append('neither: hidden')
    # the telemetry lost for 5 s in flight: still hidden; found disarmed: asked again
    x.arm(True); x.step(3); x.lose(5); x.step(3); hidden('link back, still armed'); assert len(c.sens()) == 2
    x.arm(False); x.step(5); hidden('link back, landed'); assert c.sens() == [101, 36] * 2, ('asked after the link was back', c.sens()); done.append('link lost in flight')
    # a height after all: shown at once, for as long as it is there
    x.link(0.3, 0.0, None); x.step(1); shown('a height', 0.3); done.append('a height appears: shown')
    for what, k in (('barometer', dict(sensors=NONE | BARO)), ('GPS', dict(sensors=NONE | GPS, feat=FEAT)), ('GPS switched on, module silent', dict(feat=FEAT)),
                    ('barometer and GPS', dict(sensors=NONE | BARO | GPS, feat=FEAT)), ('rangefinder', dict(sensors=NONE | RANGE)), ('no answer', dict(way='none')),
                    ('an error for an answer', dict(wrong='error')), ('answers cut short', dict(wrong='short')), ('answers to something else', dict(wrong='other'))):
        c = new(**k); x.step(5); shown(what + ', disarmed, all values 0'); assert 101 in c.sens(), (what, 'not asked')
        x.arm(True); x.step(5); shown(what + ', armed'); n = len(c.sens()); x.step(10); shown(what); assert len(c.sens()) == n, (what, 'asked while armed')
        done.append(what)
    c = new(sats=0, sensors=NONE | BARO | GPS, feat=FEAT); x.step(5); shown('GPS without a satellite'); assert c.sens() == [101], c.sens()
    c = new(alt=0.4, sensors=NONE | BARO); x.step(20); shown('a barometer that moves', 0.4); assert not c.sens(), ('asked for nothing', c.sens())
    c = new(sats=9, sensors=NONE | GPS, feat=FEAT); x.step(20); assert not c.sens() and seen()[0] is not None, ('GPS with satellites', c.sens(), seen()); done.append('height or satellites there: not asked')
    c = new(sensors=NONE | BARO); x.text('INAV'); x.step(20); shown('INAV'); assert not c.sens(), ('INAV asked', c.sens()); done.append('INAV: not asked')
    # the radio switched on in flight: shown until the landing
    c = new(armed=True); x.step(20); shown('radio on in flight'); assert not c.sens(), c.sens()
    x.arm(False); x.step(4); hidden('radio on in flight, landed'); done.append('radio switched on in flight')
    # one craft after the other
    c = new(sensors=NONE | BARO); x.step(4); shown('a craft with a barometer after one without')
    c = new(); x.step(4); hidden('one without after one with a barometer'); done.append('craft changed')
    c = new(armed=True); x.step(3); x.page('params'); x.arm(False); x.step(8);   # (armed: not asked before the page is open)
    assert x.on('params') and not c.sens(), ('asked beside the PARAMS page', x.on('params'), c.sens())
    x.page('check'); x.step(12); assert str(x.s().fw) == 'Betaflight 2026.6.2', ('the version', x.s().fw)
    hidden('Sensor check page'); done.append('PARAMS page: not asked; Sensor check: version and sensors')
    c = new(way='bridge'); x.reset(); x.step(12); hidden('over the mLRS bridge'); done.append('mLRS bridge')
    x.page('main'); x.lose(9)
    log('altitude and VSpd hidden without barometer and GPS, else shown, %d cases (%s) OK' % (len(done), '; '.join(done)))
