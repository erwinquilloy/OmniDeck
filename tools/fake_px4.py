"""A pymavlink 'PX4' for the mLRS bridge tests (test_px4bridge.py): HEARTBEAT autopilot 12, and
PARAM_REQUEST_READ / PARAM_SET as PX4 1.17's mavlink_parameters.cpp answers them:
  - PARAM_VALUE carries param_type INT32 (6) or REAL32 (9); an INT32's 4 bytes sit as they are in
    the float field (MAV_PROTOCOL_CAPABILITY_PARAM_ENCODE_BYTEWISE)
  - a PARAM_SET whose param_type isn't the parameter's is refused (no change, no PARAM_VALUE)
  - an unknown name gets no PARAM_VALUE
Names, types and defaults come from PX4's parameter reference (tools/px4ref/), the same file the
default lists are made from."""
import os
import re
import struct

from fake_mavap import FakeAP

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, 'px4ref', 'parameter_reference_v1.17.0.md')


def px4_params(path=REF):
    """name -> (6 INT32 | 9 REAL32, default value)"""
    txt = open(path, encoding='utf-8').read()
    out = {}
    for m in re.finditer(r'^### (\w+) \(`(\w+)`\)[^\n]*\n(.*?)(?=^### |^## |\Z)', txt, re.S | re.M):
        name, typ, body = m.group(1), m.group(2), m.group(3)
        if typ not in ('INT32', 'FLOAT'):
            continue
        row = re.search(r'^\| (?:&check;|&nbsp;)\s*\|([^\n]*)$', body, re.M)
        d = row.group(1).split('|')[3].strip() if row else ''
        b = re.match(r'^(?:Disabled|Enabled) \((\d)\)$', d)
        if b:
            d = b.group(1)
        try:
            v = float(d)
        except ValueError:
            v = 0.0
        out[name] = (6, int(v)) if typ == 'INT32' else (9, v)
    return out


def i2f(v):
    """an int32 as PX4 puts it into PARAM_VALUE.param_value (its bytes, read as a float)"""
    return struct.unpack('<f', struct.pack('<i', v))[0]


def f2i(f):
    return struct.unpack('<i', struct.pack('<f', f))[0]


class FakePX4(FakeAP):
    def __init__(self, mav_type=2):
        super().__init__()
        self.mav_type = mav_type
        self.px = px4_params()          # name -> (type, value)
        self.refused = []               # PARAM_SETs refused for a wrong type: (name, type sent)
        self.set_log = []               # accepted: (name, type, value)
        self.reads_before_hb = 0
        self.hb_from = 0.0              # no HEARTBEAT before this time (test: the page waits for it)
        self.t = 0.0

    def val(self, name):
        return self.px[name][1]

    def _value(self, name):
        ty, v = self.px[name]
        f = i2f(v) if ty == 6 else v
        return self.mv.param_value_encode(name.encode(), f, ty, len(self.px), 0)

    def handle(self, m):
        t = m.get_type()
        if t == 'PARAM_REQUEST_READ':
            assert m.target_system == 1 and m.target_component == 1 and m.param_index == -1
            if self.t < self.hb_from:
                self.reads_before_hb += 1
            if m.param_id in self.px:
                self.emit(self._value(m.param_id))
        elif t == 'PARAM_SET':
            if m.param_id not in self.px:
                return
            ty, _ = self.px[m.param_id]
            if m.param_type != ty:      # mavlink_parameters.cpp: type must match, else refused
                self.refused.append((m.param_id, m.param_type))
                return
            v = f2i(m.param_value) if ty == 6 else m.param_value
            self.px[m.param_id] = (ty, v)
            self.sets += 1
            self.set_log.append((m.param_id, ty, v))
            self.emit(self._value(m.param_id))
        else:
            super().handle(m)

    def tick(self, t):
        self.t = t
        if t - getattr(self, 'last_hb', -10.0) >= 1.0 and t >= self.hb_from:   # 1 Hz, whatever the tick rate
            self.last_hb = t
            # autopilot 12 = PX4, base mode custom (1), PX4 main mode POSCTL in custom_mode byte 2
            self.emit(self.mv.heartbeat_encode(self.mav_type, 12, 1, 3 << 16, 4), lossy=False)
        self.emit(self.mv.attitude_encode(int(t * 1000), 0.1, 0.2, 0.3, 0, 0, 0), lossy=False)
        self.emit(self.mv.vfr_hud_encode(0.0, 3.0, 90, 40, 12.0, 0.2), lossy=False)
