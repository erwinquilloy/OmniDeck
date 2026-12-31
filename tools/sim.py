"""
Off-radio test harness for the OmniDeck Ethos widget.

Runs targets/ethos/main.lua (which loads x18/ or x20/ by screen width) in Lua 5.4 (lupa) against a stubbed Ethos API,
feeds ArduPilot passthrough packets encoded exactly like
AP_Frsky_SPort_Passthrough.cpp (as CRSF 0x80/0xF2 frames or S.Port frames),
checks the decoded state and renders each page to PNG.

  python tools/sim.py [outdir] [--sport] [--res 800x480]
"""
import fake_rawgps
import math, os, sys
from lupa import lua54
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', 'targets', 'ethos')   # the loader picks x18/ or x20/ by screen width
args = [a for a in sys.argv[1:] if not a.startswith('--')]
OUT = os.path.abspath(args[0]) if args else os.path.join(HERE, 'out')
SPORT = '--sport' in sys.argv
NATIVE = '--native' in sys.argv
TILES = '--tiles' in sys.argv
INAV = '--inav' in sys.argv
# --slowmsp: every MSP reply reaches the radio 1.3 s late, past the client's 1 s timeout, so the
# repeated request is answered twice (TBS Crossfire, TX16S, 2026-11-05: 6 WPs showed as 1 and 4)
MSP_DELAY = 1.3 if '--slowmsp' in sys.argv else 0.0
if INAV: NATIVE = True
RES = '800x480'
for i, a in enumerate(sys.argv):
    if a == '--res':
        RES = sys.argv[i + 1]
W, H = map(int, RES.split('x'))
os.makedirs(OUT, exist_ok=True)

# ------------------------------------------------------------------ AP encoders
from simtelem import prep_number, latlng, dist_brg, project, packets, text_chunks, R

# ------------------------------------------------------------------ Ethos stubs
# FONT_XXL (last, so the others keep their ids): an estimate, one step past XL as the others go
FONT_PX = {'FONT_XXS': 10, 'FONT_XS': 12, 'FONT_S': 15, 'FONT_STD': 18, 'FONT_L': 24, 'FONT_XL': 32, 'FONT_XXL': 44}
if W <= 480:
    FONT_PX = {'FONT_XXS': 9, 'FONT_XS': 11, 'FONT_S': 13, 'FONT_STD': 15, 'FONT_L': 20, 'FONT_XL': 28, 'FONT_XXL': 38}
fonts = {k: ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf' if k != 'FONT_XXS' else 'C:/Windows/Fonts/arial.ttf', v)
         for k, v in FONT_PX.items()}

class Canvas:
    def __init__(self):
        self.img = Image.new('RGB', (W, H), (255, 0, 255))
        self.d = ImageDraw.Draw(self.img)
        self.col = (255, 255, 255)
        self.font = fonts['FONT_STD']
        self.clip = (0, 0, W, H)
        self.ops = 0
    def _clipped(self, fn):
        # draw on a layer, paste through the clip mask
        layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        fn(ImageDraw.Draw(layer))
        x, y, w, h = self.clip
        mask = Image.new('L', (W, H), 0)
        ImageDraw.Draw(mask).rectangle([x, y, x + w - 1, y + h - 1], fill=255)
        alpha = Image.composite(layer.getchannel('A'), Image.new('L', (W, H), 0), mask)
        self.img.paste(layer.convert('RGB'), (0, 0), alpha)
        self.ops += 1

cv = Canvas()
L = lua54.LuaRuntime(unpack_returned_tuples=True)
G = L.globals()
sim_time = [0.0]
L.execute('os.clock = function() return _SIMT() end')
G._SIMT = lambda: sim_time[0]

def rgb(r, g, b): return (int(r) << 16) | (int(g) << 8) | int(b)
def unrgb(c):
    c = int(c); return ((c >> 16) & 255, (c >> 8) & 255, c & 255)

def font_of(f): return fonts.get(FONTS_BY_ID.get(int(f)), fonts['FONT_STD'])
FONTS_BY_ID = {}
consts = {'LEFT': 0, 'CENTERED': 1, 'RIGHT': 2, 'EVT_TOUCH': 100, 'EVT_KEY': 101, 'TOUCH_END': 2,
          'TOUCH_START': 1, 'TOUCH_MOVE': 3, 'KEY_ENTER_BREAK': 32, 'KEY_ROTARY_LEFT': 4100, 'KEY_ROTARY_RIGHT': 4101,
          'KEY_RTN_BREAK': 33,
          'OPTION_LATITUDE': 1, 'OPTION_LONGITUDE': 2, 'CATEGORY_SYSTEM': 400, 'MAIN_VOLTAGE': 401,
          'CATEGORY_TELEMETRY_SENSOR': 500, 'CATEGORY_SYSTEM_EVENT': 600, 'TELEMETRY_ACTIVE': 601}
for i, k in enumerate(FONT_PX): consts[k] = 200 + i; FONTS_BY_ID[200 + i] = k
for i, k in enumerate(['UNIT_KILOMETER_PER_HOUR', 'UNIT_KNOT', 'UNIT_MILE_PER_HOUR', 'UNIT_FOOT_PER_SECOND',
                       'UNIT_CENTIMETER_PER_SECOND', 'UNIT_METER_PER_MINUTE', 'UNIT_FOOT_PER_MINUTE', 'UNIT_FOOT',
                       'UNIT_CENTIMETER', 'UNIT_KILOMETER', 'UNIT_RADIAN']):
    consts[k] = 300 + i
for k, v in consts.items(): G[k] = v

def set_color(c): cv.col = unrgb(c)
def set_font(f): cv.font = font_of(f)
def text_size(t):
    b = cv.font.getbbox(str(t))
    return b[2] - b[0], cv.font.size + 2
drawn = []        # (text or 'rect', colour, x), cleared by the checks that read it
texts_xy = []     # (text, x, y) of every text drawn, cleared by the checks that read it
texts_box = []    # (text, x1, y1, x2, y2) after alignment, cleared by the checks that read it
# OD_FONTLOG=file: every text drawn with its font's digit height and size (EdgeTX / Ethos sizing compare)
FONTLOG = set() if os.environ.get('OD_FONTLOG') else None
if FONTLOG is not None:
    import atexit
    atexit.register(lambda: open(os.environ['OD_FONTLOG'], 'w', encoding='utf-8').write(''.join('%s\t%d\t%d\n' % e for e in sorted(FONTLOG))))
def draw_text(x, y, t, flags=0):
    t = str(t); tw, _ = text_size(t)
    if FONTLOG is not None:
        _b = cv.font.getbbox('0'); FONTLOG.add((t, _b[3] - _b[1], cv.font.size))
    drawn.append((t, cv.col, x))
    texts_xy.append((t, x, y))
    flags = int(flags or 0)
    if flags == 1: x = x - tw / 2
    elif flags == 2: x = x - tw
    texts_box.append((t, x, y, x + tw, y + cv.font.size + 2))
    col, font = cv.col, cv.font
    cv._clipped(lambda d: d.text((x, y), t, fill=col + (255,), font=font))
fills = []        # (colour, x, width) of filled rectangles
def frect(x, y, w, h):
    col = cv.col
    drawn.append(('rect', col, x))
    if w > 0: fills.append((col, x, w))
    if w <= 0 or h <= 0: return
    cv._clipped(lambda d: d.rectangle([x, y, x + w - 1, y + h - 1], fill=col + (255,)))
def rect(x, y, w, h):
    col = cv.col
    cv._clipped(lambda d: d.rectangle([x, y, x + w - 1, y + h - 1], outline=col + (255,)))
def line(x1, y1, x2, y2):
    col = cv.col
    cv._clipped(lambda d: d.line([x1, y1, x2, y2], fill=col + (255,)))
tris = []         # (colour, (x1, y1, x2, y2, x3, y3))
def tri(x1, y1, x2, y2, x3, y3):
    col = cv.col
    tris.append((col, (x1, y1, x2, y2, x3, y3)))
    cv._clipped(lambda d: d.polygon([(x1, y1), (x2, y2), (x3, y3)], fill=col + (255,)))
def circle(x, y, r):
    col = cv.col
    cv._clipped(lambda d: d.ellipse([x - r, y - r, x + r, y + r], outline=col + (255,)))
def fcircle(x, y, r):
    col = cv.col
    cv._clipped(lambda d: d.ellipse([x - r, y - r, x + r, y + r], fill=col + (255,)))
def clipping(x, y, w, h): cv.clip = (x, y, w, h)

SD = os.path.join(OUT, 'sd')
bitmaps = {}
def sd_path(p): return os.path.join(SD, *[x for x in str(p).split('/') if x])
def load_bitmap(p):
    fp = sd_path(p)
    # Ethos (b14ckyy's ETHOS-API-QUIRKS, simulator 1.6.4-26.1.2): a missing file is no error and no nil,
    # but a handle of width 0 that draws nothing
    if not os.path.isfile(fp):
        stats['loads'] += 1
        return L.table_from({'_id': None, 'width': lambda self=None: 0, 'height': lambda self=None: 0})
    img = Image.open(fp).convert('RGB')
    bitmaps[id(img)] = img
    stats['loads'] += 1
    return L.table_from({'_id': id(img), 'width': lambda self=None: img.width, 'height': lambda self=None: img.height})
def draw_bitmap(x, y, bmp, w=None, h=None):
    if bmp['_id'] is None: return             # a missing file's handle draws nothing
    img = bitmaps[bmp['_id']]
    if w is not None and h is not None:   # Ethos scales the picture to w x h
        img = img.resize((int(w), int(h)))
    def f(d, img=img, x=x, y=y):
        d._image.paste(img.convert('RGBA'), (int(x), int(y)))
    cv._clipped(f)
    stats['draws'] += 1
stats = {'loads': 0, 'draws': 0}
def list_files(p):
    fp = sd_path(p)
    if not os.path.isdir(fp): return L.table_from([])
    return L.table_from(sorted(os.listdir(fp)))
# Ethos reads pixel coordinates with luaL_checkinteger: 3.0 is fine, 3.5 / NaN / inf raise
# "number has no integer representation" and the rest of paint() is skipped.
def strict(name, fn):
    def f(*a):
        for v in a:
            if isinstance(v, float) and not (math.isfinite(v) and v == int(v)):
                raise Exception('%s: number has no integer representation (%r)' % (name, v))
        return fn(*a)
    return f
frect, rect, line, tri, circle, fcircle, clipping, draw_bitmap = [strict(n, fn) for n, fn in (
    ('drawFilledRectangle', frect), ('drawRectangle', rect), ('drawLine', line), ('drawFilledTriangle', tri),
    ('drawCircle', circle), ('drawFilledCircle', fcircle), ('setClipping', clipping), ('drawBitmap', draw_bitmap))]
lcd = L.table_from({'loadBitmap': load_bitmap, 'drawBitmap': draw_bitmap,
    'RGB': rgb, 'color': set_color, 'font': set_font, 'getTextSize': text_size, 'drawText': draw_text,
    'drawFilledRectangle': frect, 'drawRectangle': rect, 'drawLine': line, 'drawFilledTriangle': tri,
    'drawCircle': circle, 'drawFilledCircle': fcircle, 'setClipping': clipping,
    'getWindowSize': lambda: (W, H), 'invalidate': lambda: None, 'isVisible': lambda: True,
})
G.lcd = lcd

# telemetry queues
crsf_q, sport_q = [], []
msp_tel_q = []            # the same answers for telem.lua's reader: every crsf.getSensor() object gets every frame
class _MspQ(list):
    def append(self, x):
        list.append(self, x)
        if not SPORT: msp_tel_q.append(x)
msp_reply_q = _MspQ()     # chunks waiting for the radio (CRSF: data lists, S.Port: (appId, value))
msp_log = {'req': [], 'crc_bad': 0, 'dropped': 0}
INAV_WPS = []
def inav_reply(cmd, payload):
    if cmd == 2: return [ord(c) for c in 'INAV']
    if cmd == 20: return [0, 120, 1, len(INAV_WPS)]
    if cmd == 118:
        i = payload[0]
        if not 1 <= i <= len(INAV_WPS): return None
        a, la, lo, alt, p1, fl = INAV_WPS[i - 1]
        b = [i, a]
        for v in (int(round(la * 1e7)), int(round(lo * 1e7)), int(alt * 100)):
            b += list((v & 0xFFFFFFFF).to_bytes(4, 'little'))
        for v in (p1, 0, 0): b += list((v & 0xFFFF).to_bytes(2, 'little'))
        return b + [fl]
    if cmd == 121: return [3, 5, 1, 2, 0, 0, 0]
    if cmd == 106: return fake_rawgps.raw(st['lat'], st['lon'], 655)   # MSP_RAW_GPS (the LRS layout's MSL)
    return None
# INAV 9 settings over MSPv2 (MSP2_COMMON_SETTING_INFO / _SETTING / _SET_SETTING, MSP_EEPROM_WRITE),
# as fc_msp.c answers them. type: 0 u8, 1 i8, 2 u16, 3 i16, 4 u32, 5 float; section 0x10 = control
# profile (a value per profile), 0x20 = mixer profile; look = lookup names (mode 0x40).
# OD_INAV_VER=8: an INAV before 9.0, whose telemetry MSP answers a v2 request with an error.
# OD_INAV_VER=9.0: INAV 9.0.x, whose MSP-over-telemetry replies leave out everything written with
# sbufWriteDataSafe (the setting's name, lookup names and value; fixed in 9.1.0). OD_INAV_BUG=1: that
# bug behind a 9.1 version number (the radio must show n/a, never a 0 made up from a short reply)
_iv = (os.environ.get('OD_INAV_VER', '9.1') + '.0').split('.')
INAV_VER = [int(_iv[0]), int(_iv[1]), 0]
# (over the mLRS bridge the requests reach INAV on a UART: neither limit applies, 1.1.1s)
INAV_UART = os.environ.get('OD_MLRS_BRIDGE') == '1'
INAV_SAFE_BUG = (INAV_VER[:2] == [9, 0] and not INAV_UART) or os.environ.get('OD_INAV_BUG') == '1'
INAV_PROF = {'ctl': 0, 'mix': 0}          # active control / mixer profile
INAV_ARMED = [False]
INAV_STORES = [0]
INAV_BAT = [0]            # active battery profile (TOOLS page)
INAV_TOOLS = []           # (cmd, payload) of every TOOLS command taken
from fake_cal import InavCal, run_inav as _cal_inav, run_bf as _cal_bf
INAV_CAL = InavCal(lambda: sim_time[0])   # calibration progress (MSP_CALIBRATION_DATA 14)
INAV_SENS = [0x0F]        # packSensorStatus: acc, baro, compass (bit 2), GPS
def _s(t, mn, mx, v, sec=0, look=None): return {'t': t, 'min': mn, 'max': mx, 'v': v, 'sec': sec, 'look': look}
INAV_SET = {
    'max_angle_inclination_rll': _s(3, 100, 900, 450), 'max_angle_inclination_pit': _s(3, 100, 900, 350),
    'fw_level_pitch_trim': _s(5, -10, 10, 1.5), 'roll_rate': _s(0, 4, 180, 18, 0x10 * 0), 'pitch_rate': _s(0, 4, 180, 9),
    'yaw_rate': _s(0, 1, 180, 6), 'fw_turn_assist_pitch_gain': _s(5, 0, 2, 1.0),
    'nav_fw_launch_thr': _s(2, 1000, 2000, 1700), 'nav_fw_launch_idle_thr': _s(2, 1000, 2000, 1000),
    'nav_fw_launch_accel': _s(2, 1350, 20000, 1863), 'nav_fw_launch_climb_angle': _s(0, 5, 45, 18),
    'nav_fw_launch_motor_delay': _s(2, 0, 5000, 500), 'nav_fw_launch_max_altitude': _s(2, 0, 60000, 0),
    'nav_fw_launch_max_angle': _s(0, 5, 180, 45),
    'nav_fw_cruise_thr': _s(2, 1000, 2000, 1400), 'nav_fw_min_thr': _s(2, 1000, 2000, 1200),
    'nav_fw_max_thr': _s(2, 1000, 2000, 1700), 'nav_fw_pitch2thr': _s(0, 0, 100, 10),
    'nav_fw_climb_angle': _s(0, 5, 80, 20), 'nav_fw_dive_angle': _s(0, 5, 80, 15), 'nav_fw_bank_angle': _s(0, 5, 80, 35),
    'nav_fw_cruise_speed': _s(2, 0, 65535, 1500), 'nav_fw_allow_manual_thr_increase': _s(0, 0, 1, 0, look=['OFF', 'ON']),
    'nav_rth_altitude': _s(2, 0, 65000, 5000), 'nav_rth_alt_mode': _s(0, 0, 4, 4, look=['CURRENT', 'EXTRA', 'FIXED', 'MAX', 'AT_LEAST']),
    'nav_rth_home_altitude': _s(2, 0, 65000, 0), 'nav_rth_climb_first': _s(0, 0, 2, 1, look=['OFF', 'ON', 'ON_FW_SPIRAL']),
    'nav_fw_loiter_radius': _s(4, 0, 30000, 7500),
    'nav_fw_land_approach_length': _s(4, 100, 100000, 35000), 'nav_fw_land_glide_alt': _s(2, 100, 5000, 200),
    'nav_fw_land_flare_alt': _s(2, 0, 10000, 150), 'nav_fw_land_glide_pitch': _s(1, -15, 45, 0),
    'nav_fw_land_flare_pitch': _s(1, -15, 45, 8),
    'nav_wp_radius': _s(2, 10, 10000, 100), 'nav_auto_speed': _s(2, 10, 2000, 500), 'nav_max_auto_speed': _s(2, 10, 2000, 1000),
    'nav_extra_arming_safety': _s(0, 0, 1, 1, look=['ON', 'ALLOW_BYPASS']),
    'tpa_rate': _s(0, 0, 200, [0, 20], 0x10), 'tpa_breakpoint': _s(2, 1000, 2000, [1500, 1500], 0x10),
    'fw_tpa_time_constant': _s(2, 0, 5000, [2000, 2000], 0x10),
    'nav_mc_hover_thr': _s(2, 1000, 2000, 1300), 'nav_land_maxalt_vspd': _s(2, 100, 2000, 200),
    'nav_land_minalt_vspd': _s(2, 50, 500, 50),
    'mixer_control_profile_linking': _s(0, 0, 1, 1, look=['OFF', 'ON']),   # a VTOL
    'platform_type': _s(0, 0, 5, [1, 0], 0x20, look=['MULTIROTOR', 'AIRPLANE', 'HELICOPTER', 'TRICOPTER', 'ROVER', 'BOAT']),
}
for _ax, _fw, _mc in (('roll', (5, 7, 0, 50), (40, 30, 23)), ('pitch', (5, 7, 0, 50), (40, 30, 23)), ('yaw', (6, 10, None, 60), (85, 45, None))):
    for _k, _v in zip(('p', 'i', 'd', 'ff'), _fw):
        if _v is not None: INAV_SET['fw_%s_%s' % (_k, _ax)] = _s(2, 0, 255, [_v, _v + 100], 0x10)   # profile 2 differs
    for _k, _v in zip(('p', 'i', 'd'), _mc):
        if _v is not None: INAV_SET['mc_%s_%s' % (_k, _ax)] = _s(2, 0, 255, [_v + 100, _v], 0x10)   # hover tune = profile 2
def _sval(s):
    v = s['v']
    if isinstance(v, list): v = v[INAV_PROF['mix' if s['sec'] == 0x20 else 'ctl']]
    return v
def _enc(t, v):
    import struct
    return list(struct.pack({0: '<B', 1: '<b', 2: '<H', 3: '<h', 4: '<I', 5: '<f'}[t], v))
def _dec(t, b):
    import struct
    fmt = {0: '<B', 1: '<b', 2: '<H', 3: '<h', 4: '<I', 5: '<f'}[t]
    n = struct.calcsize(fmt)
    return struct.unpack(fmt, bytes(b[:n]))[0] if len(b) >= n else None
def _zname(p):
    if 0 not in p: return None, []
    i = p.index(0)
    return bytes(p[:i]).decode(), p[i + 1:]
msp_log['set'] = []
def inav_reply2(cmd, p):
    """(payload, error) for an MSPv2 request"""
    if cmd == 2: return [ord(c) for c in 'INAV'], False
    if cmd == 3: return INAV_VER, False
    if cmd == 0x2000:   # MSP2_INAV_STATUS: armingFlags u32 at bytes 10-13 (ARMED = bit 2), 8 box bytes, mixer profile
        # byte 9: battery profile << 4 | control profile
        return [0] * 4 + [INAV_SENS[0] & 0xFF, INAV_SENS[0] >> 8, 0, 0] + [(INAV_BAT[0] << 4) | INAV_PROF['ctl']] + list((4 if INAV_ARMED[0] else 0).to_bytes(4, 'little')) + [0] * 8 + [INAV_PROF['mix']], False
    # TOOLS page: MSP_ACC_CALIBRATION 205 / MSP_MAG_CALIBRATION 206 / MSP_REBOOT 68 / MSP_SELECT_SETTING 210 /
    # MSP2_INAV_SELECT_BATTERY_PROFILE 0x2018, all refused while armed (fc_msp.c); profile changes write the EEPROM
    if cmd in (205, 206, 68, 210, 0x2018):
        INAV_TOOLS.append((cmd, list(p)))
        if INAV_ARMED[0]: return [], True
        if cmd == 210: INAV_PROF['ctl'] = p[0]; INAV_STORES[0] += 1
        if cmd == 0x2018: INAV_BAT[0] = p[0]; INAV_STORES[0] += 1
        if cmd == 205: INAV_CAL.acc_tap()
        if cmd == 206: INAV_CAL.mag_start()
        return [], False
    if cmd == 14: return INAV_CAL.reply14(), False   # MSP_CALIBRATION_DATA
    if cmd == 250:
        if INAV_ARMED[0]: return [2], True
        INAV_STORES[0] += 1
        return [], False
    if cmd in (0x1003, 0x1004, 0x1007):
        name, rest = _zname(p)
        s = INAV_SET.get(name)
        if s is None: return [2], True
        if cmd == 0x1003: return ([] if INAV_SAFE_BUG else _enc(s['t'], _sval(s))), False
        if cmd == 0x1004:
            v = _dec(s['t'], rest)
            if v is None or v < s['min'] or v > s['max']: return [2], True
            if isinstance(s['v'], list): s['v'][INAV_PROF['mix' if s['sec'] == 0x20 else 'ctl']] = v
            else: s['v'] = v
            msp_log['set'].append((name, v))
            return [], False
        out = ([] if INAV_SAFE_BUG else list(name.encode()) + [0]) + [0, 0, s['t'], s['sec'], 0x40 if s['look'] else 0]   # name\0, pgn, type, section, mode
        out += list((s['min'] & 0xFFFFFFFF).to_bytes(4, 'little')) + list((s['max'] & 0xFFFFFFFF).to_bytes(4, 'little'))
        out += [7, 0]
        out += [INAV_PROF['ctl'], 3] if s['sec'] == 0x10 else ([INAV_PROF['mix'], 2] if s['sec'] == 0x20 else [0, 0])
        if INAV_SAFE_BUG: return out, False
        for nm in (s['look'] or []): out += list(nm.encode()) + [0]
        return out + _enc(s['t'], _sval(s)), False
    return None, False
# OD_FC=BF45 / BF2025 / BF2026 / BF2612 (2026.12) / BFOLD / BFNEW (too new): a Betaflight (tools/fake_bf.py) answers the MSP instead of the INAV fake
_BF = os.environ.get('OD_FC', '') if os.environ.get('OD_FC', '').startswith('BF') else ''
if _BF:
    from fake_bf import FakeBF
    _FBF = FakeBF(api={'BF45': 46, 'BF2025': 47, 'BF2026': 48, 'BF2612': 49, 'BFNEW': 50, 'BFOLD': 45}[_BF])
    _FBF.cal.clock = _FBF.flash.clock = lambda: sim_time[0]
    inav_reply2 = lambda cmd, p: _FBF.reply(cmd, p)
def fc_receive2(b, transport):
    """a complete MSPv2 request: flags, cmd lo, cmd hi, size lo, size hi, payload"""
    cmd, size = b[1] | (b[2] << 8), b[3] | (b[4] << 8)
    if len(b) < 5 + size: return False
    msp_log['req'].append(cmd)
    if INAV_VER[0] < 9:
        # INAV 7 / 8 (msp_shared.c, the same file in 7.0.0, 7.1.2 and 8.0.1) refuse version 2 in a form of their
        # own: error bit 0x20 (0x80 only since 9.0), no version bits and no command byte: size 1, error 0
        # (TELEMETRY_MSP_VER_MISMATCH), checksum 1, zeros to the end of the frame. Until 2026-12-23 this fake
        # sent a 9.x error instead, so OmniDeck taking no notice of the real one was never seen (X20S + F.Port)
        c = [0x10 | 0x20 | reply_seq[0], 1, 0, 1]
        reply_seq[0] = (reply_seq[0] + 1) & 0x0F
        if transport == 'sport':
            c += [0] * (6 - len(c))
            item = (c[0] | (c[1] << 8), c[2] | (c[3] << 8) | (c[4] << 16) | (c[5] << 24))
            for _ in range(2): msp_reply_q.append((sim_time[0] + MSP_DELAY, item))   # receivers can repeat a frame
        else: msp_reply_q.append((sim_time[0] + MSP_DELAY, [0xEA, 0xC8] + c + [0] * (58 - len(c))))
        return True
    out, err = inav_reply2(cmd, b[5:5 + size])
    if out is None: return True
    body = [0, cmd & 0xFF, cmd >> 8, len(out) & 0xFF, len(out) >> 8] + out
    per = 5 if transport == 'sport' else 57
    for i in range(0, len(body), per):
        c = [0x40 | (0x10 if i == 0 else 0) | (0x80 if err else 0) | reply_seq[0]] + body[i:i + per]
        reply_seq[0] = (reply_seq[0] + 1) & 0x0F
        if transport == 'sport':
            c += [0] * (6 - len(c))
            item = (c[0] | (c[1] << 8), c[2] | (c[3] << 8) | (c[4] << 16) | (c[5] << 24))
            msp_reply_q.append((sim_time[0] + MSP_DELAY, item))
            if i == 0: msp_reply_q.append((sim_time[0] + MSP_DELAY, item))   # receivers can repeat a frame
        else:
            msp_reply_q.append((sim_time[0] + MSP_DELAY, [0xEA, 0xC8] + c))
    return True
rx_req = {'buf': None}
reply_seq = [0]
drop_once = {'done': False}
def fc_receive(chunk, transport):
    st = chunk[0]
    if st & 0x10:
        rx_req['buf'] = list(chunk[1:])
        rx_req['v2'] = (st >> 5) & 3 == 2
    elif rx_req['buf'] is not None:
        rx_req['buf'] += list(chunk[1:])
    b = rx_req['buf']
    if b is None or len(b) < 2: return
    if rx_req.get('v2'):
        if len(b) >= 5 and fc_receive2(b, transport): rx_req['buf'] = None
        return
    size, cmd = b[0], b[1]
    need = 2 + size + (1 if transport == 'sport' else 0)
    if len(b) < need: return
    payload = b[2:2 + size]
    if transport == 'sport':
        crc = 0
        for x in b[:2 + size]: crc ^= x
        if crc != b[2 + size]: msp_log['crc_bad'] += 1
    rx_req['buf'] = None
    msp_log['req'].append(cmd)
    out = inav_reply(cmd, payload)
    if out is None: return
    if cmd == 118 and payload[0] == 2 and not drop_once['done']:
        drop_once['done'] = True; msp_log['dropped'] += 1; return     # lose one reply: client must retry
    body = [len(out), cmd] + out
    if transport == 'sport':
        crc = 0
        for x in body: crc ^= x
        body.append(crc)
    per = 5 if transport == 'sport' else 57
    first = True
    for i in range(0, len(body), per):
        c = [0x20 | (0x10 if first else 0) | reply_seq[0]] + body[i:i + per]
        reply_seq[0] = (reply_seq[0] + 1) & 0x0F
        first = False
        if transport == 'sport':
            c += [0] * (6 - len(c))
            item = (c[0] | (c[1] << 8), c[2] | (c[3] << 8) | (c[4] << 16) | (c[5] << 24))
            msp_reply_q.append((sim_time[0] + MSP_DELAY, item))
            if i == 0: msp_reply_q.append((sim_time[0] + MSP_DELAY, item))      # receivers can repeat a frame
        else:
            msp_reply_q.append((sim_time[0] + MSP_DELAY, [0xEA, 0xC8] + c))
# OD_MLRS_BRIDGE=1: mLRS (mspX) with Tx Ser Port = cbridge and the MSP-over-cbridge Tx firmware:
# the module drops CRSF MSP (0x7A) and passes raw MSP ($X< / $X>) in bridge frames: mLRS "mb"
# envelopes 0x81 / 0x82 (0x66, seq, size, up to 57 bytes) or 0xAA (chunk, size, up to 58), answered
# in the type the radio last sent (mb before any), as mLRS CommonTx/crsf_interface_tx.h does.
MLRS_BRIDGE = os.environ.get('OD_MLRS_BRIDGE') == '1'
INAV_SILENT = os.environ.get('OD_INAV_SILENT') == '1'   # stock mLRS: the radio's MSP never reaches INAV
bridge_q, bridge_rx = [], {'buf': [], 'mb': True, 'types': set()}
def _crc8x(c, b):
    c ^= b
    for _ in range(8): c = ((c << 1) ^ 0xD5) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c
def bridge_receive(raw_bytes):
    b = bridge_rx['buf']
    b += raw_bytes
    while True:
        while b and b[0] != 0x24: b.pop(0)
        if len(b) < 8: return
        if b[1] != 0x58 or b[2] != 0x3C: b.pop(0); continue
        size = b[6] | (b[7] << 8)
        if len(b) < 9 + size: return
        frame = b[3:8 + size]; crc = b[8 + size]
        del b[:9 + size]
        c = 0
        for x in frame: c = _crc8x(c, x)
        if c != crc: msp_log['crc_bad'] += 1; continue
        cmd = frame[1] | (frame[2] << 8)
        msp_log['req'].append(cmd)
        out, err = inav_reply2(cmd, frame[5:])
        if out is None: continue
        body = [0, cmd & 0xFF, cmd >> 8, len(out) & 0xFF, len(out) >> 8] + out
        c = 0
        for x in body: c = _crc8x(c, x)
        f = [0x24, 0x58, 0x21 if err else 0x3E] + body + [c]
        mb = bridge_rx['mb']
        for i in range(0, len(f), 57 if mb else 58):
            ch = f[i:i + (57 if mb else 58)]
            bridge_q.append((sim_time[0] + MSP_DELAY, (0x82, [0x66, 0, len(ch)] + ch) if mb else (0xAA, [0, len(ch)] + ch)))
def crsf_push(cmd, data):
    data = [data[i] for i in range(1, len(data) + 1)]
    if INAV_SILENT: return True
    if MLRS_BRIDGE:
        if cmd == 0x81 and len(data) >= 3 and data[0] == 0x66:
            bridge_rx['mb'] = True; bridge_rx['types'].add(cmd); bridge_receive(data[3:3 + data[2]])
        elif cmd == 0xAA and len(data) >= 2:
            bridge_rx['mb'] = False; bridge_rx['types'].add(cmd); bridge_receive(data[2:2 + data[1]])
        return True
    if cmd == 0x7A and data[:2] == [0xC8, 0xEA]: fc_receive(data[2:], 'crsf')
    return True
def pop_bridge():
    if not bridge_q or bridge_q[0][0] > sim_time[0]: return None
    c, d = bridge_q.pop(0)[1]
    return c, L.table_from(d)
def sport_push(t):
    a, v = int(t['appId']), int(t['value'])
    fc_receive([a & 0xFF, a >> 8, v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF], 'sport')
    return True
def pop_msp_crsf():
    if SPORT or not msp_reply_q or msp_reply_q[0][0] > sim_time[0]: return None
    return L.table_from(msp_reply_q.pop(0)[1])
def pop_msp_tel():
    if not msp_tel_q or msp_tel_q[0][0] > sim_time[0]: return None
    return L.table_from(msp_tel_q.pop(0)[1])
def pop_msp_sport():
    if not SPORT or not msp_reply_q or msp_reply_q[0][0] > sim_time[0]: return None
    return L.table_from(list(msp_reply_q.pop(0)[1]))
G._CRSFPUSH, G._SPORTPUSH, G._POPMSPCRSF, G._POPMSPSPORT = crsf_push, sport_push, pop_msp_crsf, pop_msp_sport
G._POPBRIDGE, G._POPMSPTEL, G._POPDEV = pop_bridge, pop_msp_tel, lambda: None   # (_POPDEV: CRSF device names)
L.execute('''
function _mkcrsf(q)
  return { getSensor = function() return {
      pushFrame = function(self, cmd, data) return _CRSFPUSH(cmd, data) end,
      popFrame = function(self, lo, hi)
        if lo == 0x82 or lo == 0xAA then   -- mLRS bridge (OD_MLRS_BRIDGE=1), else none
          local c, f = _POPBRIDGE(); if c == nil then return nil end
          local t = {} for i = 1, #f do t[i] = f[i] end
          return c, t
        end
        if lo == 0x7B then
          local f = _POPMSPCRSF(); if f == nil then return nil end
          local t = {} for i = 1, #f do t[i] = f[i] end
          return 0x7B, t
        end
        if lo == 0x29 then
          local f = _POPMSPTEL()
          if f ~= nil then
            local t = {} for i = 1, #f do t[i] = f[i] end
            return 0x7B, t
          end
          f = _POPDEV()
          if f ~= nil then
            local t = {} for i = 1, #f do t[i] = f[i] end
            return 0x29, t
          end
        end
        local f = _POPCRSF(); if f == nil then return nil end
        local t = {} for i = 1, #f do t[i] = f[i] end
        return 0x80, t end } end }
end
function _mksport()
  return { getSensor = function(arg)
      if arg and arg.module == 1 then return nil end
      if arg and arg.primId == 0x32 then
        return { pushFrame = function(self, t) return _SPORTPUSH(t) end,
          popFrame = function(self)
            local f = _POPMSPSPORT(); if f == nil then return nil end
            return { primId = function() return 0x32 end, appId = function() return f[1] end, value = function() return f[2] end }
          end }
      end
      return { popFrame = function(self)
        local f = _POPSPORT(); if f == nil then return nil end
        return { primId = function() return 0x10 end, appId = function() return f[1] end, value = function() return f[2] end }
      end } end }
end
''')
def pop_crsf():
    if not crsf_q: return None
    return L.table_from(crsf_q.pop(0))
def pop_sport():
    if not sport_q: return None
    return L.table_from(sport_q.pop(0))
G._POPCRSF, G._POPSPORT = pop_crsf, pop_sport
G.crsf = L.eval('_mkcrsf')(None)
G.sport = L.eval('_mksport')()
native_vals = {}
SPORT_APPIDS = {0x0100: 'Altitude', 0x0830: 'GPS speed', 0x0840: 'Yaw', 0x0480: 'GPS satellites',
                0x0210: 'Rx Batt', 0xF101: 'RSSI', 0xF010: 'VFR', 0x0A00: 'Airspeed'}
LINK_SENSORS = ('Rx Quality', 'Rx RSSI1', 'Flight mode', 'Rx SNR', 'Tx Power')
# ArduPilot over CRSF also has the standard GPS and battery sensors (50 Hz test sets this)
AP_EXTRA = [False]    # CRSF; these exist whatever the flight stack is
CRSF_STAT = [False]   # passthrough over CRSF: the link statistics sensor is there too, as on a radio
TX_VOLTS = [8.1]
# OD_R9=1 (with --native --sport): INAV over an R9 on Ethos. Ethos hasn't discovered INAV's mode,
# roll, pitch and satellites sensors until the widget creates them (model.createSensor), and
# the model still has a CRSF link sensor from an earlier TBS session, reading 0.
R9 = bool(os.environ.get('OD_R9')) and NATIVE and SPORT
R9_CREATED = set()
R9_NEEDS = {0x0470, 0x0440, 0x0430, 0x0480}
class SimSensor:
    pass
CREATE_FAILS = [int(os.environ.get('OD_CREATEFAIL', '0'))]   # the first N createSensor calls fail (retry test)
def create_sensor(opts):
    if CREATE_FAILS[0] > 0:
        CREATE_FAILS[0] -= 1
        raise RuntimeError('createSensor failed (sim)')
    rec = {}
    def setter(field):
        def f(self_, v=None):
            rec[field] = v
            if field == 'appId': R9_CREATED.add(int(v))
        return f
    return L.table_from({k: setter(k) for k in ('name', 'unit', 'decimals', 'protocolDecimals', 'physId', 'band',
                                                  'minimum', 'maximum', 'appId', 'subId')})
# RF modules: internal off, external on (switched off in the module-off test)
MODULE_ON = {0: False, 1: True}
def get_module(i):
    i = int(i)
    return L.table_from({'enable': lambda self=None: MODULE_ON.get(i, False)})
SIM_MODEL = 'R9 INAV' if R9 else 'Talon Pro'
G.model = L.table_from({'getModule': get_module, 'name': lambda *a: SIM_MODEL})
if R9:
    G.model = L.table_from({'getModule': get_module, 'createSensor': create_sensor, 'name': lambda *a: SIM_MODEL})
    G.SENSOR_TYPE_DIY, G.UNIT_DEGREE, G.UNIT_RAW = 1, 20, 0
# the model's discovered sensors, in the order Ethos lists them (Model > Telemetry)
NAMEBUG = bool(os.environ.get('OD_NAMEBUG'))    # by name, getSource hands back the GPS (X18 + TBS)
def telem_members():
    if SPORT: return ['GPS'] if 'GPS1' in native_vals else []
    names = [k for k in native_vals if not k.startswith('GPS') or k in ('GPS alt', 'GPS speed', 'GPS satellites', 'GPS Satellites')]
    if not NATIVE: names = [k for k in names if k in LINK_SENSORS]
    if 'GPS1' in native_vals: names.insert(0, 'GPS')
    return names
def mksrc(key):
    return L.eval("""function(k, unit) return { value = function(self) return _NV(k) end, unit = function(self) return unit end,
        name = function(self) return k end, stringValue = function(self) return tostring(_NV(k)) end } end""")(key, native_units.get(key))
STICK = [-1024]   # the radio's throttle stick, -1024..1024 (Ethos source "Throttle")
_stick_src = L.eval('function(get) return { value = function(self) return get() end, unit = function() return nil end, name = function() return "Throttle" end } end')(lambda: STICK[0])
def get_source(q):
    if isinstance(q, str) and q == 'Throttle': return _stick_src
    if not isinstance(q, str) and 'category' in q and int(q['category']) == 500 and 'member' in q:   # telemetry sensor by member
        names = telem_members(); m = int(q['member'])
        if m >= len(names): return None
        nm = names[m]
        if nm == 'GPS':
            opt = q['options'] if 'options' in q else None
            if opt is None: return L.eval('function() return { value = function() return _NV("GPS1") + _NV("GPS2") end, unit = function() return nil end, name = function() return "GPS" end } end')()
            nm = 'GPS' + str(opt)
        if nm not in native_vals: return None
        return mksrc(nm) if nm[:3] != 'GPS' or nm[3:] not in ('1', '2') else L.eval(
            'function(k) return { value = function() return _NV(k) end, unit = function() return nil end, name = function() return "GPS" end } end')(nm)
    if NAMEBUG and NATIVE and isinstance(q, str) and 'GPS1' in native_vals:
        return L.eval('function() return { value = function() return _NV("GPS1") + _NV("GPS2") end, unit = function() return nil end, name = function() return "GPS" end } end')()
    if not isinstance(q, str) and 'category' in q and int(q['category']) == 600:   # Ethos's telemetry-active flag
        return L.eval('function() return { state = function() return _TLMON() end, value = function() return _TLMON() and 1 or 0 end, name = function() return "Telemetry active" end } end')()
    if not isinstance(q, str) and 'category' in q and int(q['category']) == 400:   # the radio's own battery
        return L.eval('function() return { value = function() return _TXV() end, unit = function() return nil end, name = function() return "Main voltage" end } end')()
    if CRSF_STAT[0] and not isinstance(q, str) and 'crsfId' in q and int(q['crsfId']) == 0x14: return mksrc('Rx Quality')
    if not NATIVE:
        if isinstance(q, str):
            if SPORT or (q not in LINK_SENSORS and not (AP_EXTRA[0] and q in native_vals)): return None
        elif not (SPORT and 'appId' in q and int(q['appId']) in (0xF101, 0xF010)) \
                and not (not SPORT and 'name' in q and q['name'] == 'GPS' and 'GPS1' in native_vals):
            # (ArduPilot over CRSF: the native GPS frame does exist; a test sets GPS1/GPS2 for it)
            return None
    if not isinstance(q, str) and 'crsfId' in q:      # CRSF link statistics only exist on CRSF
        if int(q['crsfId']) != 0x14: return None
        if R9: return L.eval('function() return { value = function() return 0 end, unit = function() return nil end, name = function() return "Rx Quality" end } end')()
        return None if SPORT else L.eval('function() return { value = function() return 96 end, unit = function() return nil end, name = function() return "Rx Quality" end } end')()
    if SPORT and isinstance(q, str): return None
    if SPORT and not isinstance(q, str) and 'appId' in q:
        aid = int(q['appId'])
        # OD_DEADROLL=1 (with OD_R9): the model also holds a 'Roll' 0x0730 with no data (a receiver gyro
        # sensor); the first query to reach it used to be taken, and the real roll was never created
        if R9 and os.environ.get('OD_DEADROLL') == '1' and aid == 0x0730 and (not 'subId' in q or int(q['subId']) == 0):
            return L.eval('function() return { value = function() return nil end, unit = function() return 20 end, name = function() return "Roll" end } end')()
        # OD_DEADPITCH=1: the same for pitch (0x0730 sub-ID 1)
        if R9 and os.environ.get('OD_DEADPITCH') == '1' and aid == 0x0730 and 'subId' in q and int(q['subId']) == 1:
            return L.eval('function() return { value = function() return nil end, unit = function() return 20 end, name = function() return "Pitch" end } end')()
        if R9 and aid in R9_NEEDS and aid not in R9_CREATED: return None
        if R9 and aid == 0x0440: return L.eval('function() return { value = function() return _NV("Roll") end, unit = function() return 20 end, name = function() return "Roll" end } end')()
        if R9 and aid == 0x0430: return L.eval('function() return { value = function() return _NV("Pitch") end, unit = function() return 20 end, name = function() return "Pitch" end } end')()
        if aid == 0x0470:   # INAV mode digits: E=4 armed, D=1 angle
            return L.eval('function() return { value = function() return _NV("SportMode") end, unit = function() return nil end, name = function() return "Tmp1" end } end')()
        key = SPORT_APPIDS.get(aid)
        if key is None: return None
    elif isinstance(q, str): key = q
    else:
        nm = q['name'] if 'name' in q else None
        key = nm + str(q['options']) if nm == 'GPS' else None
    if key not in native_vals: return None
    return L.eval("""function(k, unit) return { value = function(self) return _NV(k) end, unit = function(self) return unit end,
        name = function(self) return k end, physId = function(self) return 0x1B end, band = function(self) return 0 end } end""")(key, native_units.get(key))
native_units = {}
G._NV = lambda k: native_vals.get(k)
G._TXV = lambda: TX_VOLTS[0]
TLM_ON = [True]
G._TLMON = lambda: TLM_ON[0]
G.system = L.table_from({'getSource': get_source, 'registerWidget': None, 'playFile': lambda f: played.append(os.path.basename(f)[:-4]), 'playNumber': lambda n, *a: played.append('#%s' % n), 'listFiles': list_files,
    # the radio's screen, as Ethos reports it (the loader in targets/ethos/main.lua reads lcdWidth)
    'getVersion': lambda: L.table_from({'lcdWidth': int(RES.split('x')[0]), 'lcdHeight': int(RES.split('x')[1]), 'board': 'X18' if int(RES.split('x')[0]) <= 480 else 'X20S'})})
# SD-card paths ("/scripts/...", "/bitmaps/...") open inside the fake card
G._SDROOT = SD.replace(chr(92), '/')
L.execute('local o = io.open; io.open = function(p, m) if p:sub(1, 1) == "/" then p = _SDROOT .. p end return o(p, m) end')
# Ethos widget storage is positional: keys are ignored, values come back in write order.
# A nil write is assumed to store nothing (the worst case: every later value shifts).
slots, wr_log, rd = [], [], [0]
def st_write(k, v):
    wr_log.append((str(k), v))
    if v is not None: slots.append(v)
def st_read(k):
    i = rd[0]; rd[0] += 1
    return slots[i] if i < len(slots) else None
store = {}
played = []
os.makedirs(os.path.join(SD, 'scripts', 'omnideck', 'audio', 'Aria'), exist_ok=True)
# logs/ comes empty in the package (test43 flight logs, one file per flight)
LOGD = os.path.join(SD, 'scripts', 'omnideck', 'logs')
_sh_ = __import__('shutil'); _sh_.rmtree(LOGD, ignore_errors=True); os.makedirs(LOGD)
# the main page logos (X18-size screens, test41), as the install zip puts them on the card
import shutil as _sh
_LOGOS = os.path.join(SRC, 'logos')
if os.path.isdir(_LOGOS):
    _sh.copytree(_LOGOS, os.path.join(SD, 'scripts', 'omnideck', 'logos'), dirs_exist_ok=True)
G.storage = L.table_from({'read': st_read, 'write': st_write})
def do_write():
    del slots[:]; del wr_log[:]
    wt['write'](widget)
def do_read(w=None):
    rd[0] = 0
    wt['read'](w if w is not None else widget)
def saved(key): return dict(wr_log).get(key)
registered = {}
def register(t): registered['w'] = t
G.system.registerWidget = register

feed_n = [0]
NO_VSPD = [False]   # True: a model without a vertical-speed sensor (Betaflight over ELRS)
MIS09 = [None]      # what the radio makes of the CRSF altitude frame (see frame09)
BF_TEXT = [False]   # Betaflight's mode text while disarmed (ANGL*), not INAV's (OK)
def feed(pkts):
    # a live link always moves a little: RSSI wobbles by 1 dB, as on a real radio
    feed_n[0] += 1
    TLM_ON[0] = os.environ.get('OD_TLM_NEVER') != '1'   # frames arriving: Ethos says telemetry is active (OD_TLM_NEVER=1: Ethos 26 + mLRS, the flag never rises)
    wob = feed_n[0] % 2
    native_vals.update({'Rx Quality': 96, 'Rx RSSI1': -72 - wob, 'RSSI': 88 - wob, 'VFR': 98})
    if not SPORT: native_vals.update({'Rx SNR': 9, 'Tx Power': 250})   # CRSF extras (LR blocks)
    if not NATIVE and not SPORT:
        native_vals['Flight mode'] = st.get('cfm') or ('FBWA' + ('' if st['armed'] else '*'))   # ArduPilot's own CRSF mode text
    if NATIVE:
        native_vals.update({'GPS1': st['lat'], 'GPS2': st['lon'], 'Altitude': st['alt'], 'VSpeed': st['vs'],
            'GPS speed': st['gs'] * 3.6, 'Yaw': st['yaw'], 'GPS satellites': st['sats'], 'Roll': st['roll'],
            'Pitch': -st['pitch'], 'Rx Batt': st['volt'], 'Rx Current': st['curr'], 'Rx Cons': st['mah'],
            'Flight mode': st.get('fm') or ('ANGL' if st['armed'] else 'ANGL*' if BF_TEXT[0] else 'OK'), 'SportMode': st.get('sm') or (14 if st['armed'] else 1)})
        native_units['GPS speed'] = consts['UNIT_KILOMETER_PER_HOUR']
        if NO_VSPD[0]: native_vals.pop('VSpeed', None)
        if st.get('noyaw'): native_vals.pop('Yaw', None)
        if st.get('nobaro'): native_vals.pop('Altitude', None)
        if MIS09[0]: MIS09[0]()
        if st.get('pitot'):
            native_vals['Airspeed'] = st['as'] * 3.6
            native_units['Airspeed'] = consts['UNIT_KILOMETER_PER_HOUR']
        if SPORT:
            # INAV/BF over S.Port send their position as raw FrSky GPS frames, app ID 0x0800,
            # the same ID as ArduPilot passthrough: the radio's S.Port reader sees them too
            sport_q.append([0x0800, latlng(st['lat'], False)])
            sport_q.append([0x0800, latlng(st['lon'], True)])
        return
    if SPORT:
        for a, v in pkts: sport_q.append([a, v])
    else:
        # ArduPilot packs up to 9 packets into one 0xF2 frame
        for i in range(0, len(pkts), 6):
            grp = pkts[i:i + 6]
            data = [0xF2, len(grp)]
            for a, v in grp:
                data += [a & 0xFF, a >> 8, v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF]
            crsf_q.append(data)

# ------------------------------------------------------------------ run
# Ethos's file:read() rejects "a" / "*a" ("bad argument #1 to 'read' (invalid format)",
# X18 tester 2026-11-03): the sim's files do the same
L.execute(r"""
local rawopen = io.open
io.open = function(p, m)
  local f, e = rawopen(p, m)
  if not f then return f, e end
  return setmetatable({}, { __index = function(_, k)
    if k == "read" then
      return function(_, fmt, ...)
        if fmt == "a" or fmt == "*a" then error("bad argument #1 to 'read' (invalid format)", 2) end
        return f:read(fmt, ...)
      end
    end
    local v = f[k]
    if type(v) == "function" then return function(_, ...) return v(f, ...) end end
    return v
  end })
end
""")
os.chdir(SRC)
mod = L.execute(open('main.lua', encoding='utf8').read())
mod['init']()
wt = registered['w']
widget = wt['create']()
do_read()
if NATIVE: widget.batCap = 5000           # INAV and Betaflight send no capacity
# OD_PANEL=n: the main page's top-right panel setting (test42: 0 minimap, 1 home arrow, 2 radar,
# 3 OmniDeck logo, 4 logo file)
if os.environ.get('OD_PANEL'): widget.topPanel = int(os.environ['OD_PANEL'])
if os.environ.get('OD_LOGO'): widget.logoFile = os.environ['OD_LOGO']   # e.g. stratos_title.png
# OD_LAYOUT=n: the main page layout (5 LRS, the default; 1 OG; 3 Neo; 2 Blitz)
if os.environ.get('OD_LAYOUT'): widget.layout = int(os.environ['OD_LAYOUT'])
LAYOUT = int(os.environ.get('OD_LAYOUT', '5'))   # what the widget shows (the default: LRS, from 1.1.1)
assert widget.layout == LAYOUT, 'main page layout %s, want %s' % (widget.layout, LAYOUT)
LR2 = LAYOUT == 5  # LR2: HUD value boxes, two text columns, colour bars
LR = LAYOUT in (4, 5)   # LR: its own blocks (LQ RSSI RSNR TX PWR / HOME BATT REMAIN CURRENT), OG's HUD + panel

HOME = (43.49323, 142.88785)
if os.environ.get('OD_HOME'): HOME = tuple(float(v) for v in os.environ['OD_HOME'].split(','))
st = dict(lat=HOME[0], lon=HOME[1], hlat=HOME[0], hlon=HOME[1], mode=5, armed=True, thr=55, sats=14, hdop=0.8,
          altmsl=160, volt=15.8, curr=12.3, mah=0, alt=0, vs=0, **{'as': 17.0}, gs=18.5, yaw=0, roll=0, pitch=0,
          wdir=270, wspd=4.2, wpn=0, wpd=0, wpb=0)

PAINT = [False]
# OD_COUNT=1: count the Lua instructions of every wakeup() / paint() / event() (what Ethos's
# per-call "Max instructions count reached" limit counts) and print the worst per page at exit
COUNT = os.environ.get('OD_COUNT') == '1'
CNT = {}
DIST = {}
WORST = {}
if COUNT:
    # OD_PROF_ALL=1: per-line profile of every call (sampled every 25), worst call per page printed at exit
    _cnt = L.execute('''PROF = {} PROF_ON = os.getenv("OD_PROF_ALL") == "1"
    return function(f, ...)
        local n = 0
        CALL = {}
        if PROF_ON then
          debug.sethook(function()
            n = n + 25
            local i = debug.getinfo(2, "Sl")
            if i then local k = i.short_src:match("[^/]+$") .. ":" .. i.currentline PROF[k] = (PROF[k] or 0) + 25 CALL[k] = (CALL[k] or 0) + 25 end
          end, "", 25)
        else
          debug.sethook(function() n = n + 1 end, "", 1)
        end
        local ok, e = pcall(f, ...)
        debug.sethook()
        if not ok then error(e, 0) end
        return n end''')
    def _counted(name, f):
        def g(*a):
            n = _cnt(f, *a)
            DIST.setdefault('%s p%s' % (name, widget.page), []).append(n)
            k0 = '%s p%s' % (name, widget.page)
            if n > WORST.get(k0, (0, None))[0]:
                c = L.eval('CALL')
                WORST[k0] = (n, sorted(((str(k), int(v)) for k, v in c.items()), key=lambda kv: -kv[1])[:25])
            if name == 'paint': MEM[0] = max(MEM[0], float(L.eval('collectgarbage("count")')))
            k = '%s p%s' % (name, widget.page)
            CNT[k] = max(CNT.get(k, 0), n)
        return g
    import atexit
    atexit.register(lambda: print('INSTRUCTIONS worst per call:', sorted(CNT.items(), key=lambda kv: -kv[1])))
    atexit.register(lambda: print('INSTRUCTIONS median per call:', sorted(((k, sorted(v)[len(v) // 2]) for k, v in DIST.items()), key=lambda kv: -kv[1])))
    if os.environ.get('OD_PROF_ALL') == '1':
        atexit.register(lambda: [print('WORST', k, n, top[:8]) for k, (n, top) in sorted(WORST.items(), key=lambda kv: -kv[1][0])[:3]])
    _mem = L.eval('function() collectgarbage("collect") return collectgarbage("count") end')
    MEM = [0.0]
    atexit.register(lambda: print('LUA MEMORY KB now %.0f, peak seen %.0f' % (_mem(), MEM[0])))
if COUNT:
    wt['event0'], wt['wakeup0'], wt['paint0'] = wt['event'], wt['wakeup'], wt['paint']
    for _k in ('wakeup', 'paint', 'event'):
        wt[_k] = _counted(_k, wt[_k])
def step(dt=0.2):
    global cv
    sim_time[0] += dt
    feed(packets(st))
    for _ in range(4):
        wt['wakeup'](widget)
        if PAINT[0]:
            cv = Canvas(); wt['paint'](widget)   # the radio paints between wakeups

# ------------------------------------------------------------------ fake SD: tiles + mission
WPS = [project(HOME[0], HOME[1], 700, 40), project(HOME[0], HOME[1], 1900, 55), project(HOME[0], HOME[1], 1600, 95)]
def merc_px(lat, lon, z):
    size = (2 ** z) * 100
    sl = math.sin(math.radians(lat))
    return (lon + 180) / 360 * size, (0.5 - math.log((1 + sl) / (1 - sl)) / (4 * math.pi)) * size
if TILES:
    import shutil, random
    shutil.rmtree(SD, ignore_errors=True)
    fnt = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 11)
    n = 0
    for z in range(14, 18):
        la0, lo0 = project(HOME[0], HOME[1], 4000, 225)
        la1, lo1 = project(HOME[0], HOME[1], 4000, 45)
        xa, ya = merc_px(la1, lo0, z); xb, yb = merc_px(la0, lo1, z)
        hx, hy = merc_px(HOME[0], HOME[1], z)
        wpx = [merc_px(a, b, z) for a, b in WPS]
        for tx in range(int(xa // 100), int(xb // 100) + 1):
            for ty in range(int(ya // 100), int(yb // 100) + 1):
                if os.environ.get('OD_TILESRC'):
                    # OD_TILESRC=<Mission Planner GoogleHybridMap cache>: real imagery for docs shots
                    # (cache is z/row/column, 256 px); a gap is cut from a lower zoom. No tile: skipped
                    img = None
                    for up in range(0, 5):
                        f = os.path.join(os.environ['OD_TILESRC'], str(z - up), str(ty >> up), '%d.jpg' % (tx >> up))
                        if os.path.exists(f):
                            side = 256 / (1 << up)
                            left, top = (tx % (1 << up)) * side, (ty % (1 << up)) * side
                            img = Image.open(f).convert('RGB').crop((int(left), int(top), int(left + side), int(top + side))).resize((100, 100), Image.LANCZOS)
                            break
                    if img is None: continue
                    path = os.path.join(SD, 'bitmaps', 'ethosmaps', 'maps', 'GOOGLE', 'Satellite', str(z), str(tx))
                    os.makedirs(path, exist_ok=True)
                    img.save(os.path.join(path, '%d.jpg' % ty), quality=88)
                    n += 1
                    continue
                rnd = random.Random(z * 1000003 + tx * 7919 + ty)
                img = Image.new('RGB', (100, 100), (60 + rnd.randint(0, 25), 85 + rnd.randint(0, 25), 50 + rnd.randint(0, 20)))
                d = ImageDraw.Draw(img)
                d.rectangle([0, 0, 99, 99], outline=(30, 45, 25))
                d.text((3, 2), '%d/%d/%d' % (z, tx, ty), fill=(200, 220, 190), font=fnt)
                # crosses exactly where home and the waypoints are, to check alignment
                for (px, py), col in [((hx, hy), (255, 0, 0))] + [(p, (255, 255, 0)) for p in wpx]:
                    lx, ly = px - tx * 100, py - ty * 100
                    if -12 < lx < 112 and -12 < ly < 112:
                        d.line([lx - 10, ly, lx + 10, ly], fill=col, width=2); d.line([lx, ly - 10, lx, ly + 10], fill=col, width=2)
                path = os.path.join(SD, 'bitmaps', 'ethosmaps', 'maps', 'GOOGLE', 'Satellite', str(z), str(tx))
                os.makedirs(path, exist_ok=True)
                img.save(os.path.join(path, '%d.jpg' % ty), quality=85)
                n += 1
    md = os.path.join(SD, 'scripts', 'omnideck', 'missions'); os.makedirs(md, exist_ok=True)
    with open(os.path.join(md, 'test.waypoints'), 'w') as f:
        T_ = chr(9); NL = chr(10)
        f.write('QGC WPL 110' + NL)
        f.write(T_.join(['0', '1', '0', '16', '0', '0', '0', '0', '%.7f' % HOME[0], '%.7f' % HOME[1], '160', '1']) + NL)
        for i, (a, b) in enumerate(WPS):
            f.write(T_.join([str(i + 1), '0', '3', '16', '0', '0', '0', '0', '%.7f' % a, '%.7f' % b, '120', '1']) + NL)
        la, lo = project(HOME[0], HOME[1], 150, 200)
        f.write(T_.join(['4', '0', '3', '21', '0', '0', '0', '0', '%.7f' % la, '%.7f' % lo, '0', '1']) + NL)
    print('fake SD: %d tiles' % n)

if INAV:
    INAV_WPS = [(1, *project(HOME[0], HOME[1], 600, 30), 80, 0, 0), (1, *project(HOME[0], HOME[1], 1500, 50), 100, 0, 0),
                (3, *project(HOME[0], HOME[1], 1800, 80), 100, 30, 0), (1, *project(HOME[0], HOME[1], 900, 120), 90, 0, 0),
                (8, *project(HOME[0], HOME[1], 100, 200), 0, 0, 0xA5)]
    widget.inavWp = 1          # INAV mission download is Off by default since the 0.3 series
st['armed'] = False
for _ in range(10): step(0.5)
st['armed'] = True
# fly a path: out to the NE, a wide turn, then back towards home
lat, lon = HOME
yaw = 45.0
for i in range(900):
    t = i * 0.5
    if 300 < i < 520: yaw = (yaw + 1.1) % 360
    lat, lon = project(lat, lon, 18.5 * 0.5, yaw)
    wi = min(2, i // 300)
    wd, wb = dist_brg(lat, lon, WPS[wi][0], WPS[wi][1])
    st.update(wpn=wi + 1, wpd=round(wd), wpb=wb)
    st.update(lat=lat, lon=lon, yaw=yaw, alt=min(120, i * 0.8), roll=25 if 300 < i < 520 else 0,
              pitch=4, vs=1.6 if i < 150 else 0, mah=i * 3.2, thr=55)
    step(0.5)

st.update(roll=28, pitch=6.4, vs=2.3)
# start-up: the ready clip plays first and once (as Yaapu's does), not tied to telemetry
for _ in range(6):
    sim_time[0] += 0.2
    wt['wakeup'](widget)
assert played[:1] == ['omniready'] and played.count('omniready') == 1, 'ready clip first, once: %s' % played
for _ in range(3): step(0.2)
for chunk in ([] if NATIVE else text_chunks("Mission: 3 WP", 6) + text_chunks("Low battery! Check RTL", 4)):
    sport_q.append([0x5000, chunk]) if SPORT else crsf_q.append([0xF0, 0x00, 0x50, chunk & 0xFF, (chunk >> 8) & 0xFF, (chunk >> 16) & 0xFF, chunk >> 24])
step(0.2)

getS = L.execute('''
return function()
  local p = package.loaded
  for i = 1, 200 do
    local n, v = debug.getupvalue(_W.wakeup0 or _W.wakeup, i)
    if n == nil then break end
    if n == "T" then return v.s end
  end
end''')
G._W = wt
S = getS()
def msl_test():
    """INAV over CRSF: the MSL is asked for (tools/fake_rawgps.py, the checks shared with sim_edgetx.py)"""
    T = L.eval("function() for i = 1, 200 do local n, v = debug.getupvalue(_W.wakeup0 or _W.wakeup, i) if n == nil then return nil end if n == 'T' then return v end end end")()
    keep = (widget.page, widget.layout, st['armed'], st.get('fm'), st['sats'], G._CRSFPUSH, G._POPMSPTEL, G._POPBRIDGE)
    keep2 = (widget.checkPage, widget.sumAuto, G._SPORTPUSH, G._POPMSPSPORT, G._POPDEV)
    widget.checkPage, widget.sumAuto = 1, 0
    q, cur = {0x7B: [], 0x82: [], 0x29: [], 0x32: []}, [None]
    G._POPMSPTEL = lambda: L.table_from(q[0x7B].pop(0)) if q[0x7B] else None
    G._POPDEV = lambda: L.table_from(q[0x29].pop(0)) if q[0x29] else None
    G._POPMSPSPORT = lambda: L.table_from(list(q[0x32].pop(0))) if q[0x32] else None
    G._POPBRIDGE = lambda: (0x82, L.table_from(q[0x82].pop(0))) if q[0x82] else None
    def new(ver, link, ground, sea=False):
        f = cur[0] = fake_rawgps.RawGps(ver, link, lambda: (st['lat'] + f.shift, st['lon']), lambda: f.ground + f.h)
        f.shift, f.drift, f.ground, f.h, f.sea = 0.0, 0.0, ground, 0.0, sea or ver >= 10   # sea: the sensor is the sea level
        T.resetModel(); T.bridgeAt = None; [x.clear() for x in q.values()]   # (no mLRS bridge heard just now)
        G._CRSFPUSH = lambda cmd, data: f.push(int(cmd), [int(data[k]) for k in range(1, len(data) + 1)], sim_time[0])
        G._SPORTPUSH = lambda t: f.sport_push(int(t['physId']), int(t['primId']), int(t['appId']), int(t['value']), sim_time[0])
        return f
    def go(fm, h, secs, sats=14):
        st['fm'], st['sats'], st['armed'] = fm, sats, fm not in ('OK', 'WAIT', '!ERR') and fm[-1] not in '*!?'
        for _ in range(round(secs / 0.2)):
            f = cur[0]; f.h = h
            if NATIVE: native_vals['GPS alt'] = h + f.drift + (f.ground if f.sea else 0)
            for c, d in f.due(sim_time[0]): q[c].append(d)
            step()
    def pages():
        kp = widget.paramsPage, widget.toolsPage, widget.sumAuto
        widget.paramsPage = widget.toolsPage = 1; widget.sumAuto = 0   # (no summary opening after the flights before)
        for pg, ly in ((6, 5), (7, 5), (1, 3)):
            f = new(8, 'crsf', 655); widget.layout = 3; go('OK', 0.0, 6)   # (INAV seen: the pages are there)
            widget.page, widget.layout = pg, ly
            go('OK', 0.0, 8)
            assert widget.page == pg and f.asked == 0, ('asked on page / layout', pg, ly, widget.page, f.log)
        widget.page, widget.layout = 1, 5
        widget.paramsPage, widget.toolsPage, widget.sumAuto = kp
        print('MSL: not asked on PARAMS / TOOLS or with another layout OK')
    widget.page, widget.layout = 1, 5
    def page(n, ly): widget.page, widget.layout = n, ly
    lk = ('sport' if SPORT else 'crsf') if NATIVE else ('apsport' if SPORT else 'ap')
    def shot(name):
        global cv
        cv = Canvas(); drawn.clear(); texts_xy.clear(); wt['paint'](widget); cv.img.convert('RGB').save(os.path.join(OUT, name + '_%dx%d.png' % cv.img.size))
        fnt = fonts['FONT_S' if H >= 400 else 'FONT_XS']
        return [(tt, x + fnt.getlength(tt), W) for tt, x, y in texts_xy]
    vs = fake_rawgps.versions(new, go, lambda: S, T, page, lk, shot)
    fake_rawgps.run(new, go, lambda: S, T, ([pages] if lk == 'crsf' else []) + vs, msl=lk == 'crsf')
    widget.page, widget.layout, st['armed'], st['fm'], st['sats'], G._CRSFPUSH, G._POPMSPTEL, G._POPBRIDGE = keep
    G._SPORTPUSH, G._POPMSPSPORT, G._POPDEV = keep2[2:]
    native_vals.pop('GPS alt', None); msp_tel_q.clear(); T.resetModel()
    a = st['armed']   # armed once at the field, so what follows has its home again
    for x in (False, True, a):
        st['armed'] = x
        for _ in range(20): step()
    widget.page = 4; step(); wt['paint'](widget)   # the last flight's summary is seen, else it opens over the next check
    widget.checkPage, widget.sumAuto = keep2[:2]; widget.page = keep[0]
def bfmav_msl_test(part=None):
    """Betaflight over mLRS mavlinkX: the MSL moves with the height (tools/bf_msl.py, shared with sim_edgetx.py)"""
    import bf_msl
    T = L.eval("function() for i = 1, 200 do local n, v = debug.getupvalue(_W.wakeup0 or _W.wakeup, i) if n == nil then return nil end if n == 'T' then return v end end end")()
    keep = (widget.page, widget.layout, widget.sumAuto, AP_EXTRA[0], PAINT[0])
    old = {k: native_vals.get(k) for k in ('GPS alt', 'Altitude')}
    widget.page, widget.layout, widget.sumAuto, AP_EXTRA[0], PAINT[0] = 1, 5, 0, True, False
    def sensor(which, v):
        k = {'gps': 'GPS alt', 'alt': 'Altitude', 'vspd': 'VSpeed'}[which]
        if v is None: native_vals.pop(k, None)
        else: native_vals[k] = v
    bq, popb = [], G._POPBRIDGE   # (frames of the mLRS bridge)
    G._POPBRIDGE = lambda: (0x82, L.table_from(bq.pop(0))) if bq else None
    bf_msl.check(type('Sim', (), dict(T=T, st=st, native=NATIVE, dt=0.2, now=lambda s: sim_time[0], step=lambda s, dt: step(dt),
                                      clear=lambda s: bq.clear(), sensor=lambda s, k, v: sensor(k, v), bridge=lambda s, d: bq.append(d)))(), part)
    G._POPBRIDGE = popb
    for k, v in old.items(): sensor({'GPS alt': 'gps', 'Altitude': 'alt'}[k], v)
    widget.page, widget.layout, widget.sumAuto, AP_EXTRA[0], PAINT[0] = keep
    for _ in range(40): step()
if os.environ.get('OD_MSLTEST', '')[:2] == 'bf': bfmav_msl_test(int(os.environ['OD_MSLTEST'][2:])); sys.exit(0)   # bf1 ... bf12
if os.environ.get('OD_MSLTEST'): msl_test(); sys.exit(0)   # (only this: the MSL and the firmware version)
if R9:
    assert R9_CREATED == R9_NEEDS, 'R9: the missing INAV sensors are created %s' % sorted(hex(a) for a in R9_CREATED)
    print('R9: created', sorted(hex(a) for a in R9_CREATED))
    if os.environ.get('OD_DEADROLL') == '1':
        assert S.roll is not None and abs(S.roll - native_vals.get('Roll', 0)) < 0.5 and native_vals.get('Roll') not in (None, 0), \
            ('roll must come from the created 0x0440, not the dead 0x0730', S.roll, native_vals.get('Roll'))
        print('R9 dead roll sensor: real roll found OK', S.roll)
    if os.environ.get('OD_DEADPITCH') == '1':
        # INAV's pitch is sent with the opposite sign (native_vals 'Pitch' = -pitch), so the screen value is the truth
        assert S.pitch is not None and st['pitch'] != 0 and abs(S.pitch - st['pitch']) < 0.5, \
            ('pitch must come from the created 0x0430, not the dead 0x0730/1', S.pitch, st['pitch'])
        print('R9 dead pitch sensor: real pitch found OK', S.pitch)
    if os.environ.get('OD_CREATEFAIL'):
        print('R9 createSensor failures retried OK')
d, brg = dist_brg(st['lat'], st['lon'], HOME[0], HOME[1])
print('state: fc=%s link=%s mode=%s armed=%s' % (S.fc, S.link, S.mode, S.armed))
print('  lat %.6f lon %.6f (truth %.6f %.6f)' % (S.lat, S.lon, st['lat'], st['lon']))
print('  home %.6f %.6f (truth %.6f %.6f) err %.1f m' % (S.homeLat, S.homeLon, HOME[0], HOME[1],
      dist_brg(S.homeLat, S.homeLon, HOME[0], HOME[1])[0]))
print('  homeDist %s (truth %.0f) homeBrg %s (truth %.0f)' % (S.homeDist, d, S.homeBrg, brg))
print('  alt %s vspd %s gspd %s aspd %s yaw %.1f (truth %.1f) roll %.1f pitch %.1f' % (S.alt, S.vspd, S.gspd, S.aspd, S.yaw, st['yaw'], S.roll, S.pitch))
print('  volt %s curr %s mah %s cap %s thr %s sats %s fix %s hdop %s altMSL %s' % (S.volt, S.curr, S.mah, S.cap, S.thr, S.sats, S.fix, S.hdop, S.altMSL))
print('  wind %s@%s  wp %s %s m brg %s' % (S.windSpd, S.windDir, S.wpNum, S.wpDist, S.wpBrg))
msgs = [(S.msgs[i].text, S.msgs[i].sev) for i in range(1, len(S.msgs) + 1)]
print('  msgs', msgs)
print('  zoom level', widget.level)

_PX4_SHOT = []
if NATIVE and not SPORT and not INAV:
    # PX4 over ELRS / Crossfire (tester 2026-12-07): PX4's own CRSF mode names, no disarmed mark
    # -> PX4, arming unknown (never ARMED), modes as sent; an INAV / BF text ends it
    for _fm, _want in (('Position', 'Position'), ('Auto', 'Auto'), ('(unknown)', 'Unknown'), ('Manual', 'Manual')):
        st['fm'] = _fm
        for _ in range(6): step()
        assert S.px4 and S.px4crsf and S.mode == _want and S.armed is None, ('PX4 CRSF', _fm, S.mode, S.armed, S.px4)
    _PX4_SHOT.append(True)
    st['fm'] = None
    for _ in range(6): step()
    assert not S.px4 and not S.px4crsf and S.armed is True and S.mode == 'ANGL', ('INAV text ends PX4', S.mode, S.armed, S.px4)
    print('PX4 over ELRS CRSF: own mode names, arming unknown OK')

def render(name, page, **kw):
    global cv
    for k, v in kw.items(): widget[k] = v
    widget.page = page
    cv = Canvas()
    wt['paint'](widget)
    path = os.path.join(OUT, name)
    cv.img.save(path)
    print('wrote', path, 'ops', cv.ops)

tag = ('native' if NATIVE else ('sport' if SPORT else 'crsf')) + '_' + RES
if _PX4_SHOT:
    st['fm'] = 'Auto'
    for _ in range(6): step()
    render('px4_crsf_main_%s.png' % RES, 1)
    st['fm'] = None
    for _ in range(6): step()
if INAV:
    getU = L.execute('''return function(W, name) for i = 1, 300 do local n, v = debug.getupvalue(W.wakeup0 or W.wakeup, i)
        if n == nil then break end if n == name then return v end end end''')
    MSPC = getU(wt, 'MSPC'); MIm = getU(wt, 'MI')
    print('  msp state', MSPC.state(), 'variant', MSPC.variant(), 'count', MSPC.count(), 'active', MSPC.active())
    print('  requests', msp_log['req'][:12], '... total', len(msp_log['req']), 'crc_bad', msp_log['crc_bad'], 'dropped', msp_log['dropped'])
    wl = MSPC.waypoints()
    assert len(wl) == len(INAV_WPS), len(wl)
    for k in range(1, len(wl) + 1):
        w_ = wl[k]; t = INAV_WPS[k - 1]
        e = dist_brg(w_.lat, w_.lon, t[1], t[2])[0]
        assert e < 0.05 and w_.action == t[0] and abs(w_.alt - t[3]) < 0.01 and w_.p1 == t[4], (k, e)
    cur, kind = MIm.current()
    print('  mission source', kind, 'points', len(cur), 'labels', [cur[k].label for k in range(1, len(cur) + 1)])
    assert kind == 'inav' and MSPC.active() == 2
    tag = 'inav_' + ('sport' if SPORT else 'crsf') + '_' + RES
    render('map_%s.png' % tag, 2)
    # a mission uploaded after the download (TX16S + Crossfire, 2026-11-05: 2 of 5 WPs shown):
    # armed, nothing is re-checked; disarmed, the count is re-checked every 10 s and the
    # changed mission downloaded again
    five = list(INAV_WPS)
    INAV_WPS[:] = five[:2] + [(8, *project(HOME[0], HOME[1], 300, 250), 0, 0, 0xA5)]
    for _ in range(30): step(0.5)            # 15 s armed
    assert len(MSPC.waypoints()) == 5, 'armed: the mission is not re-checked (%d)' % len(MSPC.waypoints())
    st['armed'] = False
    for _ in range(60): step(0.5)            # 30 s disarmed (a re-check every 10 s, then the download)
    cur, kind = MIm.current()
    assert len(MSPC.waypoints()) == 3 and kind == 'inav' and len(cur) == 3, \
        'disarmed: changed mission downloaded again (%d)' % len(MSPC.waypoints())
    INAV_WPS[:] = five
    for _ in range(60): step(0.5)
    assert len(MSPC.waypoints()) == 5, 'back to 5 WPs (%d)' % len(MSPC.waypoints())
    print('  ' + str(MSPC.debug()))
    assert 'FC count 5' in str(MSPC.debug()) and 'got 5' in str(MSPC.debug()) and 'last flag A5' in str(MSPC.debug())
    print('INAV checks OK')
    sys.exit(0)
if TILES:
    getMI = L.execute('''return function(W) for i = 1, 200 do local n, v = debug.getupvalue(W.wakeup0 or W.wakeup, i)
        if n == nil then break end if n == "MI" then return v end end end''')
    MIm = getMI(wt)
    cur, kind = MIm.current(); print("  mission source", kind)
    for k in range(1, (len(cur) if cur is not None else 0) + 1):   # ArduPilot learns WPs; INAV/BF sensors don't send them
        e = cur[k]; t = WPS[int(e.num) - 1]
        print('  learned WP%d err %.1f m' % (e.num, dist_brg(e.lat, e.lon, t[0], t[1])[0]))
    PAINT[0] = True
    widget.tileSet = 'GOOGLE Satellite'
    do_write(); do_read()
    stats['loads'] = 0
    for _ in range(40): step(0.2)      # let the queue fill the view
    tag = ('tiles_native_' if NATIVE else 'tiles_') + RES
    print('  tile zoom', widget.tz, 'loads', stats['loads'])
    # test43: the map page asks for a bigger window than the minimap; the loader fills it (and
    # its ring of one tile) within a few wakeups - the render shows the result, not the first frame
    getTL = L.execute('''return function(W) for i = 1, 300 do local n, v = debug.getupvalue(W.wakeup0 or W.wakeup, i)
        if n == nil then break end if n == "TL" then return v end end end''')
    TLm = getTL(wt)
    widget.page = 2
    for _ in range(3): step(0.2)
    assert TLm.pending() == 0 and TLm.cached() >= 20, 'map window loaded in 3 steps: pending %s cached %s' % (TLm.pending(), TLm.cached())
    print('  map page window: %d tiles cached after 3 steps' % TLm.cached())
    render('map_learned_%s.png' % tag, 2)
    widget.missionFile = 'test.waypoints'
    do_write(); do_read()
    for _ in range(40): step(0.2)
    render('main_%s.png' % tag, 1)
    for _ in range(40): step(0.2)
    widget.page = 2
    for _ in range(3): step(0.2)
    render('map_%s.png' % tag, 2)
    for _ in range(3): wt['event'](widget, consts['EVT_KEY'], consts['KEY_ROTARY_RIGHT'], 0, 0)
    widget.page = 2
    for _ in range(40): step(0.2)
    render('map_zoomed_%s.png' % tag, 2)
    print('  manual zoom ->', widget.tz, 'view', widget.zoomMode)
    # zoom swap, as Yaapu (Ethos tiles.lua): the first paint after a zoom loads and draws the whole
    # screen of the new zoom, with "ZOOM n" over it
    tz1 = widget.tz
    wt['event'](widget, consts['EVT_KEY'], consts['KEY_ROTARY_LEFT'], 0, 0)
    assert widget.tz == tz1 - 1, 'zoom out: %s -> %s' % (tz1, widget.tz)
    render('map_zoomswap_%s.png' % tag, 2)
    assert not TLm.swapping() and TLm.zoomMsg() == widget.tz, 'whole screen loaded in the zoom paint, ZOOM text up'
    print('  zoom swap %d -> %d: whole map in the first paint' % (tz1, widget.tz))
    # 1.1.0h: home-centred tile map tests the map's rectangle per axis (east-west against half its
    # width), zooms out before the aircraft leaves it, and back in once well inside the closer zoom
    getMAP = L.execute('''return function(W) for i = 1, 300 do local n, v = debug.getupvalue(W.wakeup0 or W.wakeup, i)
        if n == nil then break end if n == "MAP" then return v end end end''')
    MAPm = getMAP(wt)
    widget.zoomMode = 1; widget.page = 2
    st['armed'] = False; st['lat'], st['lon'] = HOME
    for _ in range(10): step(0.2)
    st['armed'] = True
    for _ in range(5): step(0.2)
    widget.page = 2                     # arming brings the main page back (from the summary)
    for _ in range(2): step(0.2)
    zmax = widget.tz
    def fly(brg, dists, dt):
        # where the aircraft sits on the full map, as a fraction of half its width / height:
        # from the tile zoom in use and the map size the last full-map draw saved (X18's map.lua
        # keeps no view record; tiles are always north up, centred on home)
        seen = []
        coslat = math.cos(math.radians(HOME[0]))
        for dd in dists:
            st['lat'], st['lon'] = project(HOME[0], HOME[1], dd, brg)
            step(dt)
            mpp = TLm.mpp(HOME[0], widget.tz)
            fx = (S.lon - HOME[1]) * 111320 * coslat / mpp / (MAPm.lastHalfW + 8)
            fy = (S.lat - HOME[0]) * 111320 / mpp / (MAPm.lastHalfH + 8)
            if os.environ.get('OD_ZDBG'):
                print('    %4d m tz %s fx %.2f fy %.2f hw %s hh %s' % (dd, widget.tz, fx, fy, MAPm.lastHalfW, MAPm.lastHalfH))
            # the sim's tiles stop at z14: past that zoom's reach the aircraft may leave the map
            assert widget.tz == 14 or (abs(fx) <= 1 and abs(fy) <= 1), 'aircraft on the map (brg %d, %d m, z%s): %.2f %.2f' % (brg, dd, widget.tz, fx, fy)
            seen.append((dd, widget.tz, fx, fy))
        return seen
    east = fly(90, range(0, 3001, 20), 0.25)
    i1 = next(i for i, e in enumerate(east) if e[1] < zmax)
    print('  east: zoomed out at %d m with the aircraft at %.2f of half-width (z%d -> z%d)' % (east[i1][0], east[i1 - 1][2], zmax, east[i1][1]))
    hw, hh = MAPm.lastHalfW, MAPm.lastHalfH
    assert east[i1 - 1][2] > 0.75, 'east: out only near the edge (%.2f)' % east[i1 - 1][2]
    if hw > hh * 1.2:
        # wide screen: before 1.1.0h this zoomed out at 0.85 of half the HEIGHT, sideways
        assert east[i1 - 1][2] * (hw + 8) > 0.85 * hh * 1.2, 'east uses the width'
    out = widget.tz
    back = fly(90, range(3000, -1, -20), 0.5)
    zs = [b[1] for b in back]
    assert zs == sorted(zs) and zs[-1] > out, 'flying back zooms in %s' % zs[::10]
    ins = [(back[i][0], back[i - 1][2]) for i in range(1, len(back)) if back[i][1] > back[i - 1][1]]
    print('  east back: zoomed in at', ', '.join('%d m (from %.2f)' % x for x in ins))
    for _ in range(20): step(0.5)
    assert widget.tz >= zmax - 1, 'zoomed in at home (z%s)' % widget.tz
    st['armed'] = False
    for _ in range(5): step(0.2)
    st['armed'] = True
    for _ in range(5): step(0.2)
    widget.page = 2
    for _ in range(2): step(0.2)
    north = fly(0, range(0, 3001, 20), 0.25)
    i2 = next(i for i, e in enumerate(north) if e[1] < zmax)
    print('  north: zoomed out at %d m with the aircraft at %.2f of half-height' % (north[i2][0], north[i2 - 1][3]))
    assert north[i2 - 1][3] > 0.75, 'north: out only near the edge'
    assert max(abs(e[3]) for e in north if e[1] > 14) <= 1.0, 'never off the top'
    render('map_homeview_%s.png' % tag, 2)
    st['armed'] = False; st['lat'], st['lon'] = HOME
    for _ in range(5): step(0.2)
    widget.zoomMode = 0
    print('home-centred tile view OK')
    # fixed view (zoomMode 2, as Yaapu): the map stands still while the aircraft crosses it, then
    # moves in one step to a new centre ahead of it; that paint loads and draws the whole screen
    widget.zoomMode = 2; widget.page = 2; widget.tz = 14
    st['armed'] = True
    for _ in range(5): step(0.2)
    widget.page = 2
    for _ in range(3): step(0.2)
    coslat = math.cos(math.radians(HOME[0]))
    jumps, last, worst = 0, None, 0.0
    for dd in range(0, 20001, 50):    # east, 50 m per 0.25 s: the sim's tiles stop at z14, where the X20 map is ~7 km across
        st['lat'], st['lon'] = project(HOME[0], HOME[1], dd, 90)
        step(0.25)
        fc = MAPm.fixedState()
        assert fc is not None, 'fixed view has a centre'
        if last is not None and (fc.lat, fc.lon) != last:
            jumps += 1
            assert not TLm.swapping(), 'fixed view: the new screen of tiles loaded in the re-centre paint'
        last = (fc.lat, fc.lon)
        mpp = TLm.mpp(fc.lat, widget.tz)
        fx = (S.lon - fc.lon) * 111320 * coslat / mpp / (MAPm.lastHalfW + 8)
        fy = (S.lat - fc.lat) * 111320 / mpp / (MAPm.lastHalfH + 8)
        worst = max(worst, abs(fx), abs(fy))
    assert jumps >= 2 and worst <= 1.0, 'fixed view: %d re-centres, aircraft at most %.2f of half the map' % (jumps, worst)
    print('  fixed view: %d re-centres over 20 km at z%d, aircraft at most %.2f of half the map from the centre' % (jumps, widget.tz, worst))
    render('map_fixed_%s.png' % tag, 2)
    st['armed'] = False; st['lat'], st['lon'] = HOME
    for _ in range(5): step(0.2)
    widget.zoomMode = 0
    print('fixed tile view OK')
    sys.exit(0)
render('main_%s.png' % tag, 1)
render('map_north_%s.png' % tag, 2)
render('map_heading_%s.png' % tag, 2, orient=1)
# --shots: the main and map screenshots only (docs, layout checks)
if '--shots' in sys.argv:
    sys.exit(0)
MSGS = [("ArduPlane V4.7.1 (ArduCustom)", 6), ("EKF3 IMU0 is using GPS", 6), ("Throttle armed", 5),
        ("Mode FBWA", 6), ("Takeoff complete", 6), ("Mode AUTO", 6), ("Mission: 1 Takeoff", 6),
        ("Mission: 2 WP", 6), ("Reached waypoint #2 dist 18m", 6), ("Mission: 3 WP", 6),
        ("Low battery! Check RTL", 4), ("Battery 1 is low 14.0V used 4100 mAh", 2), ("Mode RTL", 6)]
if not NATIVE:
    for text, sev in MSGS:
        for chunk in text_chunks(text, sev):
            sport_q.append([0x5000, chunk]) if SPORT else crsf_q.append([0xF0, 0x00, 0x50, chunk & 0xFF, (chunk >> 8) & 0xFF, (chunk >> 16) & 0xFF, chunk >> 24])
        step(7)
# more history so the list overflows the screen
if not NATIVE:
    for k in range(25):
        for chunk in text_chunks("PreArm check %d OK" % k if k % 5 else "GPS glitch %d" % k, 6 if k % 5 else 3):
            sport_q.append([0x5000, chunk]) if SPORT else crsf_q.append([0xF0, 0x00, 0x50, chunk & 0xFF, (chunk >> 8) & 0xFF, (chunk >> 16) & 0xFF, chunk >> 24])
        step(1)
render('msgs_%s.png' % tag, 3, orient=0)
if not NATIVE:
    E, TE = consts['EVT_KEY'], consts['EVT_TOUCH']
    mx = widget.msgMax
    assert mx > 0, 'list should overflow'
    for _ in range(5): wt['event'](widget, E, consts['KEY_ROTARY_LEFT'], 0, 0)
    render('msgs_scrolled_%s.png' % tag, 3)
    assert widget.msgScroll == 5, widget.msgScroll
    first_new = widget.msgScroll
    # a new message while scrolled back must not move the view
    for chunk in text_chunks("Mode LOITER", 6):
        sport_q.append([0x5000, chunk]) if SPORT else crsf_q.append([0xF0, 0x00, 0x50, chunk & 0xFF, (chunk >> 8) & 0xFF, (chunk >> 16) & 0xFF, chunk >> 24])
    step(1); render('_t.png', 3)
    assert widget.msgScroll == 6, widget.msgScroll
    # drag up by 3 rows -> 3 newer
    rh = widget.msgRowH
    wt['event'](widget, TE, consts['TOUCH_START'], 300, 300)
    wt['event'](widget, TE, consts['TOUCH_MOVE'], 300, 300 - 3 * rh)
    wt['event'](widget, TE, consts['TOUCH_END'], 300, 300 - 3 * rh)
    assert widget.msgScroll == 3 and widget.page == 3, (widget.msgScroll, widget.page)
    render('_t.png', 3)
    b = widget.msgLatestBtn
    wt['event'](widget, TE, consts['TOUCH_START'], b.x + 4, b.y + 4)
    wt['event'](widget, TE, consts['TOUCH_END'], b.x + 4, b.y + 4)
    assert widget.msgScroll == 0 and widget.page == 3, 'latest button'
    for _ in range(500): wt['event'](widget, E, consts['KEY_ROTARY_LEFT'], 0, 0)
    assert widget.msgScroll == mx + 1 or widget.msgScroll == widget.msgMax, 'clamped'
    os.remove(os.path.join(OUT, '_t.png'))
    print('scroll checks OK, max scroll', widget.msgMax)
    widget.msgScroll = 0

# ------------------------------------------------------------------ input + zoom checks
render('_tmp.png', 2)
b = widget.btns
lvl0 = widget.level
wt['event'](widget, consts['EVT_TOUCH'], consts['TOUCH_END'], b.plus.x + 5, b.plus.y + 5)
assert widget.level == lvl0 - 1, 'plus button'
wt['event'](widget, consts['EVT_TOUCH'], consts['TOUCH_END'], b.minus.x + 5, b.minus.y + 5)
assert widget.level == lvl0, 'minus button'
# test43: no PLANE / HOME view button (the "Map view" setting stays); + and - square, >= 48 px
assert widget.zoomMode == 0 and b.auto is None, 'aircraft-centred by default, no view button'
assert b.plus.w == b.plus.h and b.plus.w >= 48 and b.minus.w == b.plus.w, 'big square zoom buttons %s' % b.plus.w
assert b.minus.y > b.plus.y + b.plus.h, 'minus under plus'
# near misses (tester, X18 2026-11-11): a quarter of the button around it, the gap split in the middle,
# the press point counts; a tap away from the buttons still turns the page
def tapxy(x0, y0, x1=None, y1=None):
    wt['event'](widget, consts['EVT_TOUCH'], consts['TOUCH_START'], x0, y0)
    wt['event'](widget, consts['EVT_TOUCH'], consts['TOUCH_END'], x0 if x1 is None else x1, y0 if y1 is None else y1)
pad = b.plus.w // 4
gap_mid = (b.plus.y + b.plus.h + b.minus.y) / 2
cxb = b.plus.x + b.plus.w // 2
for (tx, ty, d, what) in ((cxb, b.plus.y - pad + 2, -1, 'above +'), (b.plus.x - pad + 2, b.plus.y + 5, -1, 'left of +'),
                          (cxb, gap_mid - 1, -1, 'gap, upper half'), (cxb, gap_mid + 1, 1, 'gap, lower half'),
                          (cxb, b.minus.y + b.minus.h + pad - 2, 1, 'below -')):
    widget.level = 5
    tapxy(tx, ty)
    assert widget.page == 2 and widget.level == 5 + d, 'near miss %s: page %s level %s' % (what, widget.page, widget.level)
widget.level = 5
tapxy(cxb, b.plus.y + 5, b.plus.x - pad - 8, b.plus.y + 5)        # pressed on +, lifted off to the left
assert widget.page == 2 and widget.level == 4, 'press on +, lift outside: %s %s' % (widget.page, widget.level)
widget.level = lvl0
wt['event'](widget, consts['EVT_KEY'], consts['KEY_ROTARY_RIGHT'], 0, 0)
assert widget.level == lvl0 - 1, 'rotary'
# test42 page cycle: main, map, messages for ArduPilot only (INAV/BF send none); the flight stats
# and sensor check pages only when switched on (both off by default)
ENTER = lambda: wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
assert widget.msgPage == 0 and widget.statsPage == 0 and widget.checkPage == 0, 'page settings default'
wt['event'](widget, consts['EVT_TOUCH'], consts['TOUCH_START'], 200, 200)
wt['event'](widget, consts['EVT_TOUCH'], consts['TOUCH_END'], 200, 200)
assert widget.page == (1 if NATIVE else 3), 'tap changes page (messages for ArduPilot only): %s' % widget.page
if not NATIVE:
    ENTER()
    assert widget.page == 1, 'stats and sensor check are off by default: %s' % widget.page
widget.checkPage = 1; widget.page = 2
ENTER()
if not NATIVE:
    assert widget.page == 3, 'messages before the sensor check'
    ENTER()
assert widget.page == 5, 'sensor check page switched on: %s' % widget.page
cv = Canvas(); drawn.clear(); wt['paint'](widget); cv.img.save(os.path.join(OUT, 'check_%s.png' % tag))
assert any('SENSOR CHECK' in t for t, c, x in drawn), 'sensor check page draws'
# rows that don't fit scroll: wheel right = further down, drag up = further down; zoom untouched
mx, rh, lv0, tz0 = widget.chkMax, widget.chkRowH, widget.level, widget.tz
for _ in range(50): wt['event'](widget, consts['EVT_KEY'], consts['KEY_ROTARY_RIGHT'], 0, 0)
assert widget.chkScroll == mx, ('wheel to the end', widget.chkScroll, mx)
drawn.clear(); wt['paint'](widget)
assert any(t == 'rssi' for t, c, x in drawn), 'last sensor row visible at the end of the list'
if mx > 0:
    cv = Canvas(); drawn.clear(); wt['paint'](widget); cv.img.save(os.path.join(OUT, 'check_scrolled_%s.png' % tag))
    TE = consts['EVT_TOUCH']
    wt['event'](widget, TE, consts['TOUCH_START'], 300, 100)
    wt['event'](widget, TE, consts['TOUCH_MOVE'], 300, 100 + 2 * rh)
    wt['event'](widget, TE, consts['TOUCH_END'], 300, 100 + 2 * rh)
    assert widget.chkScroll == max(0, mx - 2) and widget.page == 5, ('drag down shows earlier rows', widget.chkScroll, widget.page)
for _ in range(50): wt['event'](widget, consts['EVT_KEY'], consts['KEY_ROTARY_LEFT'], 0, 0)
assert widget.chkScroll == 0, 'wheel back to the top'
assert widget.level == lv0 and widget.tz == tz0, 'wheel on the sensor check page does not zoom the map'
print('sensor check scroll OK (rows hidden at the top: %d)' % mx)
ENTER()
assert widget.page == 1, 'enter wraps to page 1'
widget.msgPage = 1 if NATIVE else 2; widget.page = 2      # messages forced On (INAV) / Off (ArduPilot)
ENTER()
assert widget.page == (3 if NATIVE else 5), 'messages page setting On/Off: %s' % widget.page
widget.msgPage, widget.checkPage, widget.page = 0, 0, 1
os.remove(os.path.join(OUT, '_tmp.png'))
MAPmod = L.execute(open(os.path.join('x18' if W <= 480 else 'x20', 'map.lua'), encoding='utf8').read())   # the copy the loader picked
print('input checks OK')


# ------------------------------------------------------------------ flight summary
getV = L.execute('''return function(W, name) for i = 1, 300 do local n, v = debug.getupvalue(W.wakeup0 or W.wakeup, i)
    if n == nil then break end if n == name then return v end end end''')
FS = getV(wt, 'FS')
# ui.lua's prevPage (an upvalue of event): the page RTN goes to (test harness)
_prevF = L.execute('''return function(W, w) local f = W.event0 or W.event
  for i = 1, 300 do local n, v = debug.getupvalue(f, i) if n == nil then break end
    if n == "prevPage" then return v(w) end end error("no prevPage upvalue") end''')
def UIm_prev(w): _prevF(wt, w)
wt_alive = getV(wt, 'T').alive
assert FS.last() is None, 'no summary before the first disarm'
widget.page = 2
peak_mah = S.mah

st['armed'] = False                       # one bad frame must not end the flight
step(0.2); step(0.2)
st['armed'] = True
for _ in range(8): step(0.2)
assert widget.page == 2 and FS.last() is None, 'disarm flicker ended the flight'

st['armed'] = False
for _ in range(10): step(0.2)
assert widget.page == 4, 'disarm opens the summary, page %s' % widget.page
# test43: the flight is also added to flights.txt (one entry per summary)
# test43: the flight is saved as logs/<model>-<YYYY-MM-DD>-<HHMMSS>.txt, a file per flight
import re as _re
def log_entries(): return len(os.listdir(LOGD))
_logs = sorted(os.listdir(LOGD))
assert len(_logs) == 1 and _re.match(_re.escape(SIM_MODEL) + r'-\d{4}-\d\d-\d\d-\d{6}\.txt$', _logs[0]), 'log file name %s' % _logs
last_entry = open(os.path.join(LOGD, _logs[0]), encoding='utf8').read()
assert ('Model          ' + SIM_MODEL) in last_entry and 'Flight time' in last_entry and 'Last position' in last_entry, 'flight log %s' % last_entry
log_n = log_entries()
f = FS.last()
print('summary: time %.0f dist %.0f home %s alt %s gspd %s as %s used %s volt %s curr %s lq %s rssi %s lost %s' % (
    f.time, f.dist, f.maxHome, f.maxAlt, f.maxGspd, f.maxAspd, f.used, f.minVolt, f.maxCurr, f.minLq, f.minRssi, f.lost))
if SPORT:
    # both Ethos copies (test40 change; X20 since test41b, X18 since test42): LQ = VFR (0xF010),
    # RSSI as the FC's own F.Port % (INAV/BF 0-100, ArduPilot 0-50 so x2, max 100)
    want = (100,) if S.fc == 'ArduPilot' else (87, 88)
    assert S.rssi in want and S.lq == 98, 'S.Port: LQ from VFR, RSSI %% (%s %s %s)' % (S.rssi, S.lq, S.fc)
elif not INAV:
    assert S.lq == 96 and S.rssi in (-72, -73), 'CRSF has LQ and RSSI (%s %s)' % (S.lq, S.rssi)
assert f.time > 100 and f.dist > 3000 and abs(f.maxAlt - 120) < 1 and f.lost == 0, 'summary values'
render('summary_%s.png' % tag, 4)
first_time = f.time
# the summary's values: as large as the main page's readings, all twelve inside their boxes, the
# longest ones too (MomoBrut 2026-12-29: 16 px on the TX15 beside the main page's 24)
def _sum_fit(what):
    global cv
    cv = Canvas(); texts_box.clear(); widget.page = 4; wt['paint'](widget)
    barH = int(H * 0.09 + 0.5); size = FONT_PX['FONT_XL' if H >= 400 else 'FONT_L']
    tw, th = (W - 6) / 3, (H - barH - 3 - 9) / 4
    vals = [b for b in texts_box if b[2] > barH and abs(b[4] - b[2] - size - 2) < 0.5]
    assert len(vals) == 12, 'summary, %s: %d values in the main page size: %s' % (what, len(vals), [b[0] for b in vals])
    for t_, x1, y1, x2, y2 in vals:
        c, r = int((x1 + x2) / 2 // (tw + 3)), int((y1 - barH - 3) // (th + 3))
        assert x1 >= c * (tw + 3) + 2 and x2 <= c * (tw + 3) + tw - 2, 'summary, %s: %s wider than its box' % (what, t_)
        assert y1 + size <= barH + 3 + r * (th + 3) + th, 'summary, %s: %s below its box' % (what, t_)
    return [b[0] for b in vals]
_sum_fit('this flight')
_long = dict(time=6157, dist=118420, maxHome=45310, maxAlt=3763, maxGspd=51.3, maxAspd=49.5, used=21500, minVolt=44.6, maxCurr=132.5, lost=3723)
_was = {k: f[k] for k in _long}
for k, v in _long.items(): f[k] = v
_t = _sum_fit('longest values')
assert '1:42:37' in _t and '118.42km' in _t and '21500mAh' in _t and '1:02:03' in _t, _t
cv.img.save(os.path.join(OUT, 'summary_long_%s.png' % tag))
for k, v in _was.items(): f[k] = v
print('summary: values in the main page size, inside their boxes, longest too OK')

wt['event'](widget, consts['EVT_KEY'], consts['KEY_ROTARY_LEFT'], 0, 0)
assert widget.page == 4, 'rotary stays on the summary'
wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
assert widget.page == 1, 'enter leaves the summary (sensor check off by default: back to page 1)'
widget.page = 3 if not NATIVE else 2
wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
assert widget.page == 1, 'the summary is not in the cycle with "Flight stats page" Off: %s' % widget.page
widget.statsPage = 1                       # test42: switched on, it joins the cycle after a flight
widget.page = 3 if not NATIVE else 2
wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
assert widget.page == 4, 'summary joins the cycle with "Flight stats page" On'
widget.statsPage = 0

# RTN turns the page back, ENTER on (Marcin, X18 2026-12-12)
widget.page = 2
wt['event'](widget, consts['EVT_KEY'], consts['KEY_RTN_BREAK'], 0, 0)
assert widget.page == 1, 'RTN from the map: main page, not %s' % widget.page
wt['event'](widget, consts['EVT_KEY'], consts['KEY_RTN_BREAK'], 0, 0)
last = widget.page
assert last != 1, 'RTN from the main page: the last page of the cycle'
wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
assert widget.page == 1, 'ENTER from the last page (%s): main page, not %s' % (last, widget.page)
print('RTN previous page OK (main <- map, main -> %s)' % last)

st['armed'] = True                        # arming closes it, back to the main page
for _ in range(5): step(0.2)
assert widget.page == 1, 're-arm closes the summary to main, page %s' % widget.page
for _ in range(15): step(0.2)             # 3 s on the bench: too short to count
st['armed'] = False
for _ in range(10): step(0.2)
assert widget.page == 1 and FS.last().time == first_time, 'short arm shows nothing'
assert log_entries() == log_n, 'short arm adds no log file'

st['armed'] = True                        # link lost mid-flight, then found disarmed
for _ in range(100): step(0.2)
# aircraft off: no frames, and the radio's sensors keep their last values except link quality/RSSI
TLM_ON[0] = False   # Ethos keeps LQ/RSSI as they were (X18 tester); only its flag drops
for _ in range(50):                       # 10 s with no frames; wakeups keep running
    sim_time[0] += 0.2
    for _ in range(4): wt['wakeup'](widget)
assert not wt_alive(), 'telemetry lost must show as lost'
sim_time[0] = math.floor(sim_time[0]) + 1.1          # the 'on' half of the 2 Hz flash
widget.page = 2
cv = Canvas(); wt['paint'](widget)
assert cv.img.getpixel((2, H // 2)) == (255, 70, 70), 'red edge while lost %s' % (cv.img.getpixel((2, H // 2)),)
assert 'NO TELEMETRY' in [t for t, c, x in drawn], 'top bar says NO TELEMETRY'
assert S.lat is not None and '%.6f' % S.lat in [t for t, c, x in drawn] and '%.6f' % S.lon in [t for t, c, x in drawn], 'last coordinates stay on screen while lost'
cv.img.save(os.path.join(OUT, 'lost_%s.png' % tag))
assert widget.page == 2, 'link loss must not end the flight'
assert NATIVE or S.aspd is not None, 'a lost link must not blank the speed tape'
st['armed'] = False
for _ in range(10): step(0.2)
assert widget.page == 4, 'disarm after link loss'
f = FS.last()
print('after link loss: time %.1f lost %.1f' % (f.time, f.lost))
assert 8 < f.lost < 16 and 18 < f.time < 22, 'link loss accounting'   # from Ethos's flag: up to 3 s earlier than the frame timeout
# the radio's module switched off: nothing arrives and every sensor, link quality included,
# keeps its last value. The module setting says the link is off.
for _ in range(10): step(0.2)
assert wt_alive(), 'link back'
MODULE_ON[1] = False
for _ in range(50):
    sim_time[0] += 0.2
    for _ in range(4): wt['wakeup'](widget)
assert not wt_alive(), 'module off (frozen sensors) shows as lost'
MODULE_ON[1] = True
for _ in range(10): step(0.2)
assert wt_alive(), 'link back after the module is on again'
# the widget re-created while another Ethos screen was up: an unseen summary still opens
FS.last().shown = False
other = wt['create'](); do_read(other); other.sumAuto = 1; other.page = 2
sim_time[0] += 0.2
wt['wakeup'](other)
assert other.page == 4, 'unseen summary opens in a re-created widget, page %s' % other.page
cv = Canvas(); wt['paint'](other)
assert FS.last().shown, 'drawing the summary marks it seen'
other.page = 1; wt['wakeup'](other)
assert other.page == 1, 'a seen summary does not come back'
widget.page = 1
st['armed'] = True
for _ in range(100): step(0.2)
widget.sumAuto = 0
st['armed'] = False
for _ in range(10): step(0.2)
assert widget.page == 1, 'setting off keeps the page'
widget.sumAuto = 1
# flight time: ArduPilot counts only while its flying flag is set (Yaapu); INAV/BF from arming
st['flying'] = False
st['armed'] = True
for _ in range(60): step(0.2)            # 12 s armed on the ground
g = FS.live()
assert NATIVE or (g.fly == 0 and g.flyFrom is None), 'AP: no flight time while armed on the ground'
st['flying'] = True
for _ in range(100): step(0.2)           # 20 s flying
st['flying'] = False
for _ in range(25): step(0.2)            # 5 s landed, still armed
st['armed'] = False
for _ in range(10): step(0.2)
f = FS.last()
print('flight time: %.1f s (%s)' % (f.time, 'armed' if NATIVE else 'flying'))
if NATIVE:
    assert 35 < f.time < 39, 'INAV/BF: time from arming %.1f' % f.time
else:
    assert 19 < f.time < 21, 'AP: only the flying part counts %.1f' % f.time
del st['flying']
print('summary checks OK')

# ------------------------------------------------------------------ main page tiles
GS_COL, OK_COL, WARN_COL, BAD_COL = (90, 235, 140), (35, 140, 60), (190, 130, 10), (190, 40, 40)
def main_drawn():
    global cv
    widget.page = 1
    cv = Canvas(); drawn.clear(); fills.clear(); tris.clear(); wt['paint'](widget)
    return list(drawn)
def fill(col):
    w = [fw for c, x, fw in fills if c == col and x > W * 0.56]
    assert LAYOUT == 5 or len(w) <= 1, 'battery fill is one bar, got %s' % w   # LR2: BATT and CAP bars
    return w[0] if w else 0

keep = dict(mah=st['mah'], curr=st['curr'], armed=st['armed'])
st['armed'] = False                       # battery call-outs only run armed; don't disturb those checks
if NATIVE: widget.batCap = 5000
step(0.2); step(0.2)
assert S.cap == 5000, 'capacity %s' % S.cap
# the fake S.Port sensors have no current or mAh, so there the gauge can only show --
full = None
for mah, left, col in ((0, 1, OK_COL), (500, 0.9, OK_COL), (2500, 0.5, OK_COL), (3750, 0.25, WARN_COL), (4400, 0.12, BAD_COL), (6000, 0, OK_COL)):
    st['mah'] = mah
    step(0.2); step(0.2)
    ops = main_drawn()
    if full is None: full = fill(col)
    # Blitz: a vertical battery bar (this measures OG / Neo's horizontal gauge)
    assert LAYOUT in (2, 4, 5) or abs(fill(col) - full * left) <= 1, '%d mAh: fill %s of %s' % (mah, fill(col), full)
    volts = [(t, x) for t, c, x in ops if t.endswith('V') and t not in ('TX %.1fV' % TX_VOLTS[0], SIM_MODEL)
             and not t.startswith(('AVE CELL ', 'BATT'))]
    # Blitz shows the pack voltage in its battery box too (and the cell voltage on top)
    if LAYOUT == 5:
        # LRS: BATT pack voltage with the cell voltage as its note, CAP = mAh left with '% ' as the note
        _t = [t for t, c, x in ops]
        assert '15.8V' in _t and '3.95V cell' in _t, ('LRS BATT', _t)
        if NATIVE and SPORT: assert '--' in _t and 'mAh used' in _t, ('LRS CAP without a mAh sensor', _t)
        else: assert '%d' % (5000 - mah) in _t and any(t.startswith('mAh  ') for t in _t), ('LRS CAP', mah, _t)
    elif LAYOUT == 4:
        # LR: BATT 15.8 + V, REMAIN = capacity left in mAh (5000 mAh pack)
        _t = [t for t, c, x in ops]
        assert '15.8' in _t and 'V' in _t and '3.95V/c' in _t, ('LR BATT', _t)
        assert '%d' % (5000 - mah) in _t and 'mAh' in _t, ('LR REMAIN', mah, _t)
    elif LAYOUT != 2:
        assert volts and all(t == '15.8V' and x > W * 0.56 for t, x in volts), 'voltage on the gauge only %s' % volts
    else:
        assert ('15.8V', ) in [(t, ) for t, x in volts], 'Blitz pack voltage %s' % volts
    # the block's label line: the average cell (4 cells auto from 15.8 V)
    # Blitz: AVE CELL as the label, 3.95V under it
    assert LAYOUT in (4, 5) or any(t == 'AVE CELL 3.95V' for t, c, x in ops) or (LAYOUT == 2 and {'AVE CELL', '3.95V'} <= {t for t, c, x in ops}), 'battery block label %s' % [t for t, c, x in ops if 'CELL' in t or t.startswith('BATT')]
st['mah'], st['curr'] = 0, 0              # no current sensor: never a full-looking gauge
step(0.2); step(0.2)
ops = main_drawn()
assert (LR and ('15.8V' if LR2 else '15.8') in [t for t, c, x in ops]) or (fill(OK_COL) == 0 and '15.8V' in [t for t, c, x in ops]), 'no current sensor shows voltage in the gauge'
st['mah'], st['curr'] = 2500, keep['curr']
if NATIVE:
    widget.batCap = 0
    step(0.2); step(0.2)
    ops = main_drawn()
    assert S.cap is None and ((LR and ('15.8V' if LR2 else '15.8') in [t for t, c, x in ops]) or (fill(OK_COL) == 0 and '15.8V' in [t for t, c, x in ops])), 'native without a capacity shows voltage'
    widget.batCap = 5000
    step(0.2); step(0.2)

ops = main_drawn()
txt = [t for t, c, x in ops]
# test42: the tapes are labelled with the unit alone; the blocks' second row is ALT | AS / GS
# (LAYOUT == 2, Blitz: no blocks, its speeds are bars, no THR; those checks are for Neo and OG)
assert (LR2 and ('AS km/h' in txt or 'GS km/h' in txt) and 'AGL m' in txt) or ('km/h' in txt and 'm' in txt and not any(t.startswith('ALT ') or t.startswith('AS km') for t in txt)), ('unit-only tape labels', txt)
assert not any(t.startswith('GSPD') for t in txt), 'no GSPD block'
assert LR or 'ALT' in txt and '%dm' % round(S.alt) in txt, 'ALT block %s' % txt
f = FS.live()
def dist_txt(m): return '%dm' % int(m + 0.5) if m < 999.5 else '%.2fkm' % (m / 1000)
assert dist_txt(999.4) == '999m' and dist_txt(999.6) == '1.00km' and dist_txt(3293.79) == '3.29km'
NOTES = H >= 320            # the small notes are left out only on the narrowest screens
assert 'HOME' in txt and (LR2 or not NOTES or 'TOT ' + dist_txt(f.dist) in txt), 'total distance in the home block %s' % txt
assert not LR2 or ('DIST' in txt and 'TIME' in txt and 'REM' in txt and (NATIVE or ('WS' in txt and 'M' in txt)) and 'V' in txt), ('LRS blocks', txt)
assert 'TOTAL DIST' not in txt, 'TOTAL DIST block gave its place to FLIGHT TIME %s' % txt
if LR2:
    # LRS: TIME as minutes:seconds, the REM arithmetic (as tools/sim_edgetx.py), and times past 99
    # minutes (TIME 123:45, REM 104:10) inside their cells
    import re as _re
    assert any(_re.fullmatch(r'\d{2,3}:\d\d', t) for t in txt), ('LRS TIME mm:ss', txt)
    _get5 = L.execute('''return function(W) local f = W.paint
        for i = 1, 300 do local n, v = debug.getupvalue(f, i) if n == nil then break end
          if type(v) == "function" then for j = 1, 300 do local n2, v2 = debug.getupvalue(v, j)
            if n2 == nil then break end if n2 == "layout5" then return v2() end end end end end''')
    L5m = _get5(wt)
    assert L5m is not None, 'LRS module not reachable'
    def _rem(s_, f_, ft, res=20, now=None):
        return L5m.remaining(L.table_from(s_), L.table_from(f_), ft, res, now)
    assert abs(_rem({'armed': True, 'cap': 5000, 'mah': 1500, 'homeDist': 3000}, {'used': 1500, 'dist': 12000}, 600) - 850) < 1e-6
    assert abs(_rem({'armed': True, 'cap': 5000, 'mah': 1500}, {'used': 1500, 'dist': 12000}, 600) - 1000) < 1e-6
    assert _rem({'armed': True, 'cap': 5000, 'mah': 1500}, {'used': 1500}, 20) is None
    assert _rem({'armed': False, 'cap': 5000, 'mah': 1500}, {'used': 1500}, 600) is None
    assert _rem({'armed': True, 'cap': 5000, 'mah': 1500, 'link': 'S.Port', 'fc': 'INAV'}, {'used': 1500}, 600) is None
    assert abs(_rem({'armed': True, 'cap': 5000, 'mah': 1500}, {'used': 1500, 'startT': 0}, 600, 20, 720) - 1200) < 1e-6
    print('LRS REM arithmetic OK')
    _g = L5m.geo(W, H)
    _real_t, _real_live = FS.timer, FS.live
    FS.timer = L.eval('function(now) return 7425, true end')
    _s = S
    _arm, _cap, _mah = _s.armed, _s.cap, _s.mah
    _s.armed, _s.cap, _s.mah = True, 5000, 1500
    FS.live = L.eval('function() return { used = %r, dist = 0 } end' % ((5000 * 0.8 - 1500) / 6250 * 7425))
    texts_box.clear(); main_drawn()
    cv.img.save(os.path.join(OUT, 'main_lrs_longtime_%s.png' % tag))
    FS.timer, FS.live = _real_t, _real_live
    _s.armed, _s.cap, _s.mah = _arm, _cap, _mah
    for _i, _want in ((9, '123:45'), (8, '104:10'))[:1 if NATIVE and SPORT else 2]:   # (INAV / Betaflight over S.Port: no REM)
        _c = _g.cell[_i]
        _b = [b for b in texts_box if b[0] == _want]
        assert _b, ('LRS long time drawn', _want, [b[0] for b in texts_box if ':' in b[0]])
        _t, x1, y1, x2, y2 = _b[-1]
        assert x2 <= _c.right + 0.5 and x1 >= _c.right - _c.maxW - 0.5, ('LRS long time fit', _want, x1, x2, _c.right, _c.maxW)
        assert y1 >= _g.ty and y2 <= _g.bottom, ('LRS long time rows', _want, y1, y2)
    print('LRS times past 99 min fit (%s)' % W)
import re
assert LR or 'FLIGHT TIME' in txt and any(re.fullmatch(r'\d\d:\d\d', t) for t in txt), 'flight time block %s' % txt
assert 'MAX GS km/h' not in txt and 'MAX AS km/h' not in txt, 'max speeds are on the summary only %s' % txt
if S.aspd is not None:
    assert LAYOUT in (2, 4, 5) or 'AS / GS km/h' in txt and '%d / %d' % (round(S.aspd * 3.6), round(S.gspd * 3.6)) in txt, 'AS / GS block %s' % txt
else:
    assert LAYOUT in (2, 4, 5) or 'GS km/h' in txt and str(round(S.gspd * 3.6)) in txt, 'GS block %s' % txt
assert LAYOUT in (2, 4, 5) or f.maxCurr is None or not NOTES or 'MAX %.1fA' % f.maxCurr in txt, 'max current in the current block %s' % txt
assert LAYOUT in (2, 4, 5) or cv.img.getpixel((3, H // 3)) != (20, 20, 20), 'horizon shows through the speed tape'
# test42: the vario strip has no background, the horizon shows through it (top of the strip,
# away from the bar, which grows from the middle)
_bodyY = round(H * 0.09); _bodyH = H - _bodyY - round(H * 0.075)
_vy = _bodyY + max(18, math.floor(_bodyH * 0.08)) + 16 + 3
assert LAYOUT in (2, 4, 5) or cv.img.getpixel((round(W * 0.56) - 3, _vy)) != (20, 20, 20), 'horizon shows through the vario strip'
if NATIVE:
    # no airspeed: the tape's own value box is in the GS green, and no second GS box
    gs = [t for t, c, x in ops if c == GS_COL]
    assert LAYOUT in (2, 4, 5) or f.maxAspd is None and gs == [str(round(S.gspd * 3.6))], 'tape shows ground speed in green, no GS box %s' % gs
else:
    gs = [t for t, c, x in ops if c == GS_COL]
    assert LAYOUT in (2, 4, 5) or gs == [str(round(S.gspd * 3.6)), 'GS'] and float(gs[0]) != round(S.aspd * 3.6), 'GS box %s' % gs
    st['nogs'] = True
    for _ in range(30): step(0.2)
    ops = main_drawn()
    # LR2 keeps its GS and VARIO boxes (green), the GS one reading '--'
    assert S.gspd is None and S.aspd is not None and not any(c == GS_COL for t, c, x in ops), 'stale GS must go'
    st['nogs'] = False
    step(0.2); step(0.2)
    assert S.gspd is not None, 'GS comes back'

# setting "Throttle block shows" RPM (Neo / OG): RPM1 and RPM2 averaged, throttle as the note,
# the throttle bar kept; one sensor (RPM2 sent as 0) shows alone; THR mode as before
if LR2 and not NATIVE:   # LRS has no throttle / RPM block, whatever the setting
    st['rpm1'], st['rpm2'] = 8400, 8360
    widget.thrBlock = 1
    for _ in range(12): step(0.2)
    _t = [t for t, c, x in main_drawn()]
    assert 'THR' not in _t and not any('RPM' in t for t in _t), ('LRS shows no THR / RPM', _t)
    widget.thrBlock = 0
    del st['rpm1'], st['rpm2']
    # capacity setting: 0 mAh big (the % in the note), 1 the % big (the mAh in the note), 2 the mAh used
    widget.capMode = 2
    _t = [t for t, c, x in main_drawn()]
    assert 'mAh used' in _t and '%d' % round(S.mah) in _t and not any('%' in t and 'mAh' in t for t in _t), ('LRS capMode 2', _t, S.mah)
    widget.capMode = 1
    _t = [t for t, c, x in main_drawn()]
    assert any(t.endswith('%') and t[:-1].isdigit() for t in _t) and any(t.endswith(' mAh') for t in _t), ('LRS capMode 1', _t)
    widget.capMode = 0
    _t = [t for t, c, x in main_drawn()]
    assert any(t.startswith('mAh  ') for t in _t), ('LRS capMode 0', _t)
    # the position on top of the battery panel
    assert any(t.startswith(('N ', 'S ')) and '.' in t for t in _t) and any(t.startswith(('E ', 'W ')) and '.' in t for t in _t), ('LRS position', _t)
    widget.battMain = 1   # Setup "Battery block shows": average cell, the pack under it
    _t = [t for t, c, x in main_drawn()]
    assert '3.95V' in _t and '15.8V pack' in _t and '15.8V' not in _t, ('LRS average cell', _t)
    widget.battMain = 0
    print('LRS capacity setting + position + average cell OK')
if LAYOUT not in (2, 4, 5) and not NATIVE:
    st['rpm1'], st['rpm2'] = 8400, 8360
    widget.thrBlock = 1
    for _ in range(12): step(0.2)
    _t = [t for t, c, x in main_drawn()]
    assert 'RPM' in _t and '8380' in _t and 'THR' not in _t and (not NOTES or 'THR %d%%' % S.thr in _t), ('RPM block', _t)
    render('main_rpm_%s.png' % tag, 1)
    st['rpm2'] = 0
    for _ in range(12): step(0.2)
    _t = [t for t, c, x in main_drawn()]
    assert '8400' in _t, ('RPM1 alone', _t)
    widget.thrBlock = 0
    _t = [t for t, c, x in main_drawn()]
    assert 'THR' in _t and 'RPM' not in _t, ('THR mode', _t)
    del st['rpm1'], st['rpm2']
    print('RPM block OK')

if f.effSpd is None:
    assert not NOTES or LAYOUT in (2, 4, 5) or '-- Wh/km' in txt, 'no efficiency without current %s' % txt
else:
    wh = f.effAmps * f.effVolts / (f.effSpd * 3.6)
    assert 2 < wh < 4, 'efficiency %.2f Wh/km' % wh
    amps = f.effAmps * 1000 / (f.effSpd * 3.6)
    for unit, text in ((0, '%.2f Wh/km' % wh), (1, '%.2f mAh/km' % amps), (2, '%.2f Wh/mi' % (wh * 1.609344)), (3, '%.2f mAh/mi' % (amps * 1.609344))):
        widget.effUnit = unit
        _d = [t for t, c, x in main_drawn()]
        # Blitz: the unit on the EFF label, the number under it
        _num, _u = text.split(' ')
        assert not NOTES or LR or text in _d or (LAYOUT == 2 and _num in _d and 'EFF ' + _u in _d), 'efficiency unit %d: want %s' % (unit, text)
    widget.effUnit = 2
    do_write()
    assert saved('effUnit') == 2, 'efficiency unit saved'
    widget.effUnit = 0

# flight summary follows the efficiency unit, as a whole-flight average
def page_text(page):
    global cv
    widget.page = page
    cv = Canvas(); drawn.clear(); wt['paint'](widget)
    return [t for t, c, x in drawn]
lf = FS.last()
if lf.used and lf.dist > 100:
    mah_km = lf.used / (lf.dist / 1000)
    volts = lf.voltSum / lf.voltN
    assert 2 < mah_km / 1000 * volts < 200, 'average %.1f Wh/km' % (mah_km / 1000 * volts)
    for unit, label, value in ((0, 'Wh/km', '%.2f' % (mah_km / 1000 * volts)), (1, 'mAh/km', '%.2f' % mah_km),
                               (2, 'Wh/mi', '%.2f' % (mah_km / 1000 * volts * 1.609344)), (3, 'mAh/mi', '%.2f' % (mah_km * 1.609344))):
        widget.effUnit = unit
        t = page_text(4)
        assert label in t and value in t, 'summary unit %d: want %s %s in %s' % (unit, value, label, t)
    widget.effUnit = 0
    t = page_text(4)
    for want in (dist_txt(lf.dist), dist_txt(lf.maxHome), dist_txt(lf.maxAlt), '%.1f' % (lf.maxGspd * 3.6), '%.1f' % (lf.maxAspd * 3.6)):
        assert want in t, 'summary format: want %s in %s' % (want, t)
    widget.altUnit = 1
    t = page_text(4)
    assert '%dft' % int(lf.maxAlt * 3.28084 + 0.5) in t and '%.2fmi' % (lf.dist * 3.28084 / 5280) in t, 'summary in feet %s' % t
    widget.altUnit = 0
else:
    t = page_text(4)
    assert 'Wh/km' in t and 'mAh/km' not in t, 'summary label %s' % t

# ready to arm
def chips():
    t = page_text(1)
    return [x for x in t if x not in ('READY', 'NOT READY') and ('ARM' in x and x not in ('ARMED', 'DISARMED') or x.startswith('READY') or x.startswith('NOT READY') or x.startswith('WAITING'))]
if NATIVE and not SPORT:
    for raw, want in (('OK', 'READY TO ARM'), ('WAIT', 'WAITING FOR GPS'), ('!ERR', 'NOT READY TO ARM'), ('ACRO*', None),   # (1.1.1r: 4.5 or newer, not known yet)
                      ('ACRO!', 'NOT READY TO ARM'), ('ACRO?', 'READY, NO GPS RESCUE'), ('ACRO*', 'READY TO ARM'), ('ANGL*', 'READY TO ARM'),
                      ('RTL*', None), ('FBWA*', None)):   # ArduPilot's own CRSF text: "*" only means disarmed
        st['fm'] = raw
        step(0.2)
        assert chips() == ([want] if want else []), '%s -> %s' % (raw, chips())
        if raw == '!ERR': render('main_notready_%s.png' % tag, 1)
        if raw == 'OK': render('main_ready_%s.png' % tag, 1)
    st['fm'] = 'ANGL'
    step(0.2)
    assert S.armed is True and chips() == [], 'armed shows no arming status %s' % chips()
    st.pop('fm')
elif NATIVE:
    for digits, want in ((1, 'READY TO ARM'), (2, 'NOT READY TO ARM')):
        st['sm'] = digits
        step(0.2)
        assert chips() == [want], '%d -> %s' % (digits, chips())
    st.pop('sm')
else:
    st['armed'] = True
    step(0.2); step(0.2)
    assert chips() == [], 'armed shows no arming status %s' % chips()
    st['armed'] = False
    step(0.2); step(0.2)
    assert chips() == ['CHECKING ARMING'], 'wait after disarm %s' % chips()
    for _ in range(41): step(1)
    assert chips() == ['READY TO ARM'], 'no PreArm for 40 s %s' % chips()
    render('main_ready_%s.png' % tag, 1)
    for chunk in text_chunks("PreArm: Need 3D Fix", 2):
        sport_q.append([0x5000, chunk]) if SPORT else crsf_q.append([0xF0, 0x00, 0x50, chunk & 0xFF, (chunk >> 8) & 0xFF, (chunk >> 16) & 0xFF, chunk >> 24])
    step(1)
    assert chips() == ['NOT READY TO ARM'], 'PreArm message %s' % chips()
    render('main_notready_%s.png' % tag, 1)
    for _ in range(35): step(1)
    assert chips() == ['NOT READY TO ARM'], 'still inside the repeat period %s' % chips()
    for _ in range(6): step(1)
    assert chips() == ['READY TO ARM'], 'PreArm stopped %s' % chips()
    if not SPORT:
        # ArduPilot's CRSF status frame (0xF1): read whole; after it the 0x5000 copy is ignored
        n0 = S.msgTotal
        crsf_q.append([0xF1, 2] + list(b'PreArm: Compass not calibrated') + [0])
        step(1)
        assert chips() == ['NOT READY TO ARM'], 'PreArm in a CRSF status frame %s' % chips()
        assert S.msgs[len(S.msgs)].text == 'PreArm: Compass not calibrated' and S.msgs[len(S.msgs)].sev == 2
        for chunk in text_chunks('PreArm: Compass not calibrated', 2):
            crsf_q.append([0xF0, 0x00, 0x50, chunk & 0xFF, (chunk >> 8) & 0xFF, (chunk >> 16) & 0xFF, chunk >> 24])
        step(1)
        assert S.msgTotal == n0 + 1, 'no second copy from passthrough (%d new)' % (S.msgTotal - n0)
        # the same message again (TX16S + TBS showed 4 lines of each): one line with a count
        for _ in range(3): crsf_q.append([0xF1, 2] + list(b'PreArm: Compass not calibrated') + [0])
        step(1)
        last = S.msgs[len(S.msgs)]
        assert S.msgTotal == n0 + 1 and last.text == 'PreArm: Compass not calibrated (x4)', \
            'repeats fold into one line: %d new, %s' % (S.msgTotal - n0, last.text)
        for _ in range(42): step(1)
        assert chips() == ['READY TO ARM'], 'ready again %s' % chips()
    # no PreArm heard, but the GPS has no 3D fix: not ready straight away (bench report 2026-11-02)
    _sats0 = st['sats']
    st['fix'], st['sats'] = 1, 4           # a believable count without a fix (the doc screenshots)
    step(0.2); step(0.2)
    assert chips() == ['NOT READY: NO GPS FIX'], 'no fix %s' % chips()
    render('main_nofix_%s.png' % tag, 1)
    st['sats'] = _sats0
    st['fix'] = 0                          # no GPS fitted: ArduPilot doesn't need one
    step(0.2); step(0.2)
    assert chips() == ['READY TO ARM'], 'no GPS fitted %s' % chips()
    st['fix'] = 3
    step(0.2); step(0.2)
    assert chips() == ['READY TO ARM'], 'fix back %s' % chips()

# INAV with a pitot: airspeed on the tape and ground speed in the green box, as on ArduPilot
if NATIVE:
    st['pitot'] = True
    for _ in range(40): step(0.2)         # a new sensor: list re-read every 5 s, missing ones retried every 2 s
    ops = main_drawn()
    txt = [t for t, c, x in ops]
    # the AS / GS block is OG / Neo's (Blitz: an AS bar, LR: the tape only); the value on every layout
    assert abs(S.aspd - st['as']) < 0.1 and (LAYOUT in (2, 4, 5) or any(t.startswith('AS ') for t in txt)), 'native airspeed %s' % S.aspd
    assert any(c == GS_COL for t, c, x in ops) or LR2, 'ground speed box with a pitot'
    render('main_pitot_%s.png' % tag, 1)
    st['pitot'] = False
    native_vals.pop('Airspeed', None)
    S.aspd = None

# nothing on the main page or the map spills out of its box at this size
widget.page = 2
cv = Canvas(); wt['paint'](widget)
mb = widget.btns.minus
assert mb.x + mb.w <= W and mb.y + mb.h <= H, 'zoom buttons on the screen'
widget.page = 1

# no GPS fix: ArduPilot sends 0,0, which is no position; the map centres on the last good one
if not NATIVE and not TILES:
    # test43: kept in memory only (a reboot or a model switch clears it); no lastpos.txt
    posf = os.path.join(SD, 'scripts', 'omnideck', 'lastpos.txt')
    assert not os.path.isfile(posf), 'lastpos.txt is no longer written'
    la, lo = S.lat, S.lon
    keep_pos = (st['lat'], st['lon'], st.get('fix', 3))
    st['lat'], st['lon'], st['fix'] = 0.0, 0.0, 1
    _sats0, st['sats'] = st['sats'], 4
    for _ in range(6): step(0.2)
    assert S.lat is None and S.lon is None, '0,0 is no position (%s, %s)' % (S.lat, S.lon)
    widget.page = 2
    cv = Canvas(); drawn.clear(); wt['paint'](widget)
    txt = [t for t, c, x in drawn]
    assert any(x.startswith('WAITING FOR GPS FIX') for x in txt), 'fix type 1: map says WAITING FOR GPS FIX %s' % txt[-8:]
    assert 'LAST' in txt and '%.6f' % la in txt and '%.6f' % lo in txt, 'last position on the map page %s' % txt[-8:]
    cv.img.save(os.path.join(OUT, 'map_nofix_%s.png' % tag))
    assert any('4 sats' in x for x in txt), 'map shows the 4 satellites %s' % txt[-8:]
    st['sats'] = _sats0
    # a GPS without a 3D fix that sends a position anyway (Marcin, X18, 1.1.0h: the aircraft
    # jumped around the world and the radio froze): ignored, the map stays on the last good one
    st['lat'], st['lon'], st['fix'] = -33.86, 151.21, 1
    for _ in range(6): step(0.2)
    assert S.lat is None and S.lon is None, 'no 3D fix: position ignored (%s, %s)' % (S.lat, S.lon)
    cv = Canvas(); drawn.clear(); wt['paint'](widget)
    txt = [t for t, c, x in drawn]
    assert 'LAST' in txt and '%.6f' % la in txt, 'no-fix junk keeps the last position %s' % txt[-8:]
    # 3D fix, 6 satellites, the position not here yet (0,0): WAITING FOR POSITION, not NO GPS
    # (user's MK3 + ArduPilot over ELRS, 2026-12-12)
    st['lat'], st['lon'], st['fix'] = 0.0, 0.0, 3
    _sats0, st['sats'] = st['sats'], 6
    for _ in range(6): step(0.2)
    assert S.lat is None, '0,0 with a 3D fix is still no position (%s)' % S.lat
    cv = Canvas(); drawn.clear(); wt['paint'](widget)
    txt = [t for t, c, x in drawn]
    assert any(x.startswith('WAITING FOR POSITION') and '6 sats' in x for x in txt), '3D fix, no position %s' % txt[-8:]
    assert not any(x == 'NO GPS' for x in txt), 'no NO GPS with a 3D fix %s' % txt[-8:]
    cv.img.save(os.path.join(OUT, 'map_nopos_%s.png' % tag))
    st['sats'] = _sats0
    # fix type 0: no GPS detected
    st['lat'], st['lon'], st['fix'] = 0.0, 0.0, 0
    for _ in range(6): step(0.2)
    cv = Canvas(); drawn.clear(); wt['paint'](widget)
    assert 'NO GPS' in [t for t, c, x in drawn], 'fix type 0: map says NO GPS'
    st['lat'], st['lon'], st['fix'] = keep_pos
    for _ in range(6): step(0.2)
    assert S.lat is not None
    widget.page = 2
    cv = Canvas(); drawn.clear(); wt['paint'](widget)
    txt = [t for t, c, x in drawn]
    assert 'Lat ' in txt and '%.6f' % S.lat in txt and '%.6f' % S.lon in txt and 'LAST' not in txt, 'coordinates on the map page'
    cv.img.save(os.path.join(OUT, 'map_coords_%s.png' % tag))
    widget.page = 1
    print('no-fix map centre OK')

# mLRS 1.4.x packs 0x800 with the coordinate negated first: decode it to the real position
Tm = getV(wt, 'T')
def mlrs_latlng(deg, is_lon):  # (ArduPilot runs only: passthrough packets would switch an INAV run over)
    L = abs(int(round(deg * 1e7)))
    raw = ((2 ** 32 - L) // 50) * 3
    v = raw | ((1 << 30) if deg < 0 else 0) | ((1 << 31) if is_lon else 0)
    return v & 0xFFFFFFFF
if NATIVE and SPORT:
    assert S.fc == 'INAV/BF', 'INAV GPS frames (0x0800) must not switch the run to ArduPilot: %s' % S.fc
if not NATIVE:   # copter speeds: GS only (AS dropped, WIND 0 hidden until non-zero); plane unchanged
    _dp, _sv = Tm.decodePassthrough, (Tm.s.frame, Tm.s.aspd, Tm.s.gspd, Tm.s.windSpd, Tm.s.windDir, Tm.s.windSeen)
    Tm.s.frame, Tm.s.aspd, Tm.s.windSeen, Tm.s.windSpd = 2, 3.0, None, None
    _dp(0x5007, (1 << 24) | 2)
    assert Tm.s.aspd is None, ('copter: AS cleared when the frame type arrives', Tm.s.aspd)
    _dp(0x5005, (1 << 28) | (50 << 10)); assert Tm.s.aspd is None, ('copter AS dropped', Tm.s.aspd)
    _dp(0x5005, 40 << 10); assert abs(Tm.s.gspd - 4.0) < 0.01, ('copter GS kept', Tm.s.gspd)
    _dp(0x500C, 10); assert Tm.s.windSpd is None, ('copter WIND 0 hidden', Tm.s.windSpd)
    _dp(0x500C, (30 << 8) | 10); assert abs(Tm.s.windSpd - 3.0) < 0.01 and Tm.s.windDir == 30, ('copter real wind shown', Tm.s.windSpd, Tm.s.windDir)
    _dp(0x500C, 10); assert Tm.s.windSpd == 0, ('copter wind back to 0 stays shown', Tm.s.windSpd)
    Tm.s.frame, Tm.s.windSeen, Tm.s.windSpd = 1, None, None
    _dp(0x5005, (1 << 28) | (50 << 10)); assert abs(Tm.s.aspd - 5.0) < 0.01, ('plane AS kept', Tm.s.aspd)
    _dp(0x500C, 10); assert Tm.s.windSpd == 0, ('plane WIND 0 shown', Tm.s.windSpd)
    Tm.s.frame, Tm.s.aspd, Tm.s.gspd, Tm.s.windSpd, Tm.s.windDir, Tm.s.windSeen = _sv
    print('copter speeds: AS dropped, WIND 0 hidden until non-zero; plane unchanged')
for la, lo in (() if NATIVE else ((35.6764, 139.6500), (-33.86, 151.21), (51.48, -0.12), (40.7, -74.0))):
    Tm.decodePassthrough(0x0800, mlrs_latlng(la, False))
    Tm.decodePassthrough(0x0800, mlrs_latlng(lo, True))
    assert abs(S.lat - la) < 1e-5 and abs(S.lon - lo) < 1e-5, 'mLRS position %s %s -> %s %s' % (la, lo, S.lat, S.lon)
for _ in range(6): step(0.2)          # back to the simulated aircraft
print('mLRS coordinates OK')

# ELRS MAVLink mode: the TX module sends 0x5007 for the frame type only (id 1), ArduPilot cycles
# 1, 4, (5), 6. Id 1 four times in a row = ELRS MAVLink mode (params.lua blocks); any other id ends it.
if not NATIVE:
    def p5007(pid, val): Tm.decodePassthrough(0x5007, (pid << 24) | val)
    for pid in (1, 4, 6, 1, 4, 6, 1): p5007(pid, 1 if pid == 1 else 2200)
    assert not S.elrsMav, 'ArduPilot param cycle taken for ELRS MAVLink mode'
    for _ in range(2): p5007(1, 1)
    assert not S.elrsMav, 'ELRS MAVLink mode after 3 frame-type frames (needs 4)'
    p5007(1, 1)
    assert S.elrsMav, 'ELRS MAVLink mode not detected after 4 frame-type frames in a row'
    p5007(4, 2200)
    assert not S.elrsMav, 'ELRS MAVLink mode kept after an ArduPilot battery-capacity frame'
    # mLRS with PX4 (or ArduPilot with BATT_CAPACITY 0): mLRS sends id 4 only from BATT_CAPACITY, so
    # only id 1, every 4th HEARTBEAT (4 s; passthrough_protocol.h). Not ELRS MAVLink mode, which sends
    # id 1 with every HEARTBEAT (1 s): PARAMS must keep saying "PX4 parameters need mLRS cbridge".
    for _ in range(6):
        sim_time[0] += 4.0; p5007(1, 2)
    assert not S.elrsMav, 'mLRS frame type every 4 s taken for ELRS MAVLink mode'
    for _ in range(4):
        sim_time[0] += 1.0; p5007(1, 2)
    assert S.elrsMav, 'ELRS MAVLink mode at 1 Hz not detected'
    p5007(4, 2200); p5007(1, 1)
    assert not S.elrsMav
    print('ELRS MAVLink mode detection OK')

# ArduPilot over CRSF (ELRS) sends no 0x0800 in passthrough, only the native CRSF GPS frame:
# the position must follow the native sensor (X20 + ELRS, 2026-11-08: map kept the saved position).
# X20 and X18 (both copies have the fix since test42).
if not NATIVE and not SPORT:
    keep_pos = (st['lat'], st['lon'])
    def step_no800(dt=0.2):
        sim_time[0] += dt
        feed([(a, v) for a, v in packets(st) if a != 0x0800])
        native_vals.update({'GPS1': st['lat'], 'GPS2': st['lon']})
        for _ in range(4): wt['wakeup'](widget)
    for k in range(20):
        st['lat'], st['lon'] = project(keep_pos[0], keep_pos[1], 30 * (k + 1), 70)
        step_no800(0.2)
    assert S.fc == 'ArduPilot', 'still passthrough: %s' % S.fc
    assert abs(S.lat - st['lat']) < 1e-6 and abs(S.lon - st['lon']) < 1e-6, \
        'native CRSF position followed (%s, %s) vs (%s, %s)' % (S.lat, S.lon, st['lat'], st['lon'])
    native_vals.pop('GPS1', None); native_vals.pop('GPS2', None)
    st['lat'], st['lon'] = keep_pos
    for _ in range(12): step(0.2)
    assert abs(S.lat - st['lat']) < 1e-5, '0x0800 back in charge'
    print('ArduPilot CRSF native position OK')

# ArduPilot over Crossfire at 50 Hz: passthrough every 3 s, but the CRSF GPS frame every 1 s and the
# battery frame every 2 s. Between bursts ground speed, satellites, distance to home and the battery
# follow those sensors; at 150 Hz (passthrough every 0.2 s) they stay on passthrough.
if not NATIVE and not SPORT:
    S2 = Tm.s
    assert S2.homeLat is not None, 'home known before the 50 Hz test'
    AP_EXTRA[0] = True
    native_units['GPS speed'] = consts['UNIT_KILOMETER_PER_HOUR']
    def crsf_sensors(gs_kmh, sats, volt, curr, mah, lat, lon):
        native_vals.update({'GPS speed': gs_kmh, 'GPS Satellites': sats, 'Rx Batt': volt,
                            'Rx Current': curr, 'Rx Cons': mah, 'GPS1': lat, 'GPS2': lon})
    def tick(burst):
        sim_time[0] += 0.2
        feed([(a, v) for a, v in packets(st) if a != 0x0800] if burst else [])
        for _ in range(4): wt['wakeup'](widget)
    def link_msg(t):
        crsf_q.append([0xF1, 6] + list(t.encode()) + [0])
    # ELRS: ArduPilot keeps it on its fast schedule, so nothing here may change (3 s windows)
    link_msg('ELRS: Link rate 500Hz, Telemetry rate 62Hz')
    tick(True)
    crsf_sensors(72.0, 11, 15.1, 7.5, 3333, st['lat'], st['lon'])
    for _ in range(8): tick(False)
    assert S2.sats == min(st['sats'], 15), 'ELRS: no fill from CRSF sensors (sats %s)' % S2.sats
    for _ in range(9): tick(False)            # 3.4 s without passthrough
    assert not Tm.alive(), 'ELRS: lost after 3 s as before'
    for _ in range(5): tick(True)
    # TBS Crossfire at 50 Hz: ArduPilot's own message switches the slow-link handling on
    link_msg('CRSFv3: Link rate 50Hz, Telemetry rate 50Hz')
    tick(True)
    assert S2.crsfSlow == True, 'CRSFv3 50 Hz message read'
    # 150 Hz: passthrough every 0.2 s, CRSF sensors deliberately different: passthrough wins
    crsf_sensors(999.0, 3, 99.0, 99.0, 9999, st['lat'], st['lon'])
    for _ in range(10): tick(True)
    assert abs(S2.gspd - st['gs']) < 1.0 and S2.sats == min(st['sats'], 15) and abs(S2.volt - st['volt']) < 0.2,         '150 Hz: passthrough values kept (gs %s sats %s volt %s)' % (S2.gspd, S2.sats, S2.volt)
    # a 50 Hz message on a link that never pauses (an ELRS link named before the receiver answered):
    # still off - it also takes one real gap that ends with a burst
    assert not S2.crsfGap, 'no gap seen yet on a fast link'
    for _ in range(10): tick(False)           # 2 s gap ...
    tick(True)                                # ... ended by a burst: a slow link
    assert S2.crsfGap == True, 'gap seen'
    # 50 Hz: one burst, then CRSF frames only. The aircraft has moved 400 m since the burst.
    tick(True)
    lat1, lon1 = project(st['lat'], st['lon'], 400, 200)
    crsf_sensors(72.0, 11, 15.1, 7.5, 3333, lat1, lon1)
    for _ in range(3): tick(False)            # 0.6 s: passthrough still fresh enough
    assert S2.sats == min(st['sats'], 15), 'no fill within 1 s of a burst: sats %s' % S2.sats
    for _ in range(5): tick(False)            # 1.6 s after the burst
    exp_d = Tm.distBrg(lat1, lon1, S2.homeLat, S2.homeLon)[0]
    assert abs(S2.gspd - 20.0) < 0.05, '50 Hz: ground speed from CRSF GPS speed, got %s' % S2.gspd
    assert S2.sats == 11 and abs(S2.volt - 15.1) < 1e-6 and abs(S2.curr - 7.5) < 1e-6 and S2.mah == 3333,         '50 Hz: sats/battery from CRSF (%s %s %s %s)' % (S2.sats, S2.volt, S2.curr, S2.mah)
    assert abs(S2.homeDist - exp_d) < 1, '50 Hz: home distance from the CRSF position %s vs %s' % (S2.homeDist, exp_d)
    assert Tm.alive(), '50 Hz: link still alive 1.6 s after a burst'
    for _ in range(9): tick(False)            # 3.4 s: past the old 3 s window, no lost-link flash
    assert Tm.alive(), '50 Hz: still alive 3.4 s after a burst'
    crsf_sensors(90.0, 12, 15.0, 7.0, 3400, lat1, lon1)
    for _ in range(5): tick(False)            # 4.4 s: the next GPS / battery values come through
    assert abs(S2.gspd - 25.0) < 0.05 and S2.sats == 12 and S2.mah == 3400, '50 Hz: values keep moving'
    tick(True)                                # the next burst takes over again
    assert S2.sats == min(st['sats'], 15) and abs(S2.volt - st['volt']) < 0.2, 'burst: passthrough back in charge'
    link_msg('CRSFv3: Link rate 150Hz, Telemetry rate 150Hz')
    tick(True)
    assert not S2.crsfSlow, '150 Hz message: slow-link handling off'
    AP_EXTRA[0] = False
    for k in ('GPS speed', 'GPS Satellites', 'Rx Batt', 'Rx Current', 'Rx Cons', 'GPS1', 'GPS2'): native_vals.pop(k, None)
    for _ in range(12): step(0.2)
    print('ArduPilot CRSF 50 Hz fill OK')

# more than 15 satellites: passthrough has 4 bits, ArduPilot sends at most 15. S.Port: "15+";
# CRSF: the real count from the standard GPS frame's "GPS Satellites"
if not NATIVE:
    st['sats'] = 18
    for _ in range(6): step(0.2)
    assert Tm.s.sats == 15 and Tm.s.satsPlus == True, 'capped at 15: %s %s' % (Tm.s.sats, Tm.s.satsPlus)
    assert any(t.endswith(' 15+') for t, c, x in main_drawn()), 'top bar shows 15+'
    if not SPORT:
        AP_EXTRA[0] = True
        native_vals['GPS Satellites'] = 18
        for _ in range(8): step(0.2)
        assert Tm.s.sats == 18 and not Tm.s.satsPlus, 'CRSF real count: %s %s' % (Tm.s.sats, Tm.s.satsPlus)
        ops = main_drawn()
        assert any(t == '3D 18' for t, c, x in ops) and not any(t.endswith('15+') for t, c, x in ops), 'top bar shows 3D 18'
        native_vals.pop('GPS Satellites', None); AP_EXTRA[0] = False
    st['sats'] = 14
    for _ in range(20): step(0.2)
    assert Tm.s.sats == 14 and not Tm.s.satsPlus, 'back under 15: %s' % Tm.s.sats
    print('satellites above 15 OK')

# Betaflight 4.5: CRSF "GPS alt" is the GPS's sea-level altitude while disarmed and the height
# above the arming point once armed (flight/position.c). The reading at the arm edge was sea
# level, so everything after it came out a field elevation too low (X18 + BF + TBS, MAX ALT -278 m,
# 2026-11-08). Newer Betaflight sends sea level all along, which must still be subtracted.
if NATIVE and not SPORT and not INAV:
    BF_TEXT[0] = True
    FIELD = 300.0
    def gstep(v, n=1):
        for _ in range(n):
            native_vals['GPS alt'] = v
            step(0.2)
    st['armed'] = False
    gstep(FIELD, 35)                    # 7 s: "GPS alt" is found (sources are looked up again every 5 s)
    st['armed'] = True
    gstep(FIELD, 2)                     # armed in the mode text before the GPS frame jumps
    gstep(0.0, 3); gstep(25.0, 5)
    assert abs(S.alt - 25) < 1, 'BF 4.5: height above the arming point, not %s' % S.alt
    st['armed'] = False
    gstep(FIELD, 10)
    st['armed'] = True
    gstep(FIELD, 5); gstep(FIELD + 40, 5)
    assert abs(S.alt - 40) < 1, 'sea level all along: height above home, not %s' % S.alt
    st['armed'] = False
    native_vals.pop('GPS alt', None)
    for _ in range(30): step(0.2)
    BF_TEXT[0] = False
    print('Betaflight GPS altitude OK')
    if not os.environ.get('OD_NOMSL'): msl_test()   # (OD_NOMSL=1: when it runs on its own beside this)

# home-centred view: armed -> closest step; flying out only zooms out, keeping the aircraft
# inside the map; flying back does not zoom in again
if not TILES:
    MAPr = getV(wt, 'MAP')
    # aircraft-centred and zoomed in so home is off the map: a small home icon on the edge
    widget.zoomMode = 0; widget.page = 2; widget.level = 1
    st['lat'], st['lon'] = project(HOME[0], HOME[1], 600, 30)     # well away from home
    for _ in range(10): step(0.2)
    cv = Canvas(); tris.clear(); texts_xy.clear(); wt['paint'](widget)
    rx, ry, rw_, rh_ = 0, round(H * 0.09), W, H - round(H * 0.09)
    # test43: home is the HUD's white H in a framed box (with the distance) kept inside the map
    homes = [(x, y) for tt, x, y in texts_xy if tt == 'H']
    assert len(homes) == 1, 'one home H on the map %s' % homes
    hx, hy = homes[0]
    assert hx < 60 or hx > W - 60 or hy < ry + 40 or hy > H - 70, 'home H on the edge (%s, %s)' % (hx, hy)
    assert not [p for c, p in tris if c == (80, 200, 255)], 'no house icon any more'
    cv.img.save(os.path.join(OUT, 'map_homeedge_%s.png' % tag))
    widget.zoomMode = 1; widget.page = 2
    st['armed'] = False; st['lat'], st['lon'] = HOME
    for _ in range(15): step(0.2)
    st['armed'] = True
    for _ in range(5): step(0.2)
    assert widget.level == 1, 'closest step at arming (%s)' % widget.level
    levels = []
    for k in range(80):                                   # straight out to about 1.2 km
        st['lat'], st['lon'] = project(HOME[0], HOME[1], 15 * k, 60)
        step(0.25)
        levels.append(widget.level)
        if S.homeDist:
            assert S.homeDist <= MAPr.EDGE * MAPr.LEVELS[widget.level] + 30, 'aircraft kept on the map (%.0f m at %s)' % (S.homeDist, MAPr.LEVELS[widget.level])
    assert levels == sorted(levels) and levels[-1] > 1, 'flying out only zooms out %s' % levels[::10]
    render('map_homeview_%s.png' % tag, 2)
    out = widget.level
    back = []
    for k in range(80, -1, -2):                           # back home, a little slower
        st['lat'], st['lon'] = project(HOME[0], HOME[1], 15 * k, 60)
        step(0.5)
        back.append(widget.level)
        if S.homeDist:
            assert S.homeDist <= MAPr.EDGE * MAPr.LEVELS[widget.level] + 30, 'still on the map on the way back'
    assert back == sorted(back, reverse=True) and back[-1] < out, 'flying back zooms in again %s' % back[::5]
    for _ in range(20): step(0.5)                         # parked at home: back to the closest steps
    assert widget.level <= 2, 'zoomed in at home (%s)' % widget.level
    st['armed'] = False
    for _ in range(15): step(0.2)
    widget.zoomMode = 0; widget.page = 1; widget.level = 4
    print('home-centred view OK')

# tile folders are found whatever their capitals ("Google/hybrid" as well as "GOOGLE/Hybrid")
if not TILES:
    TLm = getV(wt, 'TL')
    odd = os.path.join(SD, 'bitmaps', 'ethosmaps', 'maps', 'Google', 'hybrid', '15')
    os.makedirs(os.path.join(odd, '27000'), exist_ok=True)
    sets = TLm.scan()
    found = [sets[i] for i in range(1, len(sets) + 1) if sets[i].label == 'GOOGLE Hybrid']
    assert found and found[0].dirP == 'Google' and found[0].dirT == 'hybrid' and found[0].minZ == 15, 'odd capitals'
    import shutil; shutil.rmtree(os.path.join(SD, 'bitmaps', 'ethosmaps', 'maps', 'Google'))
    print('tile folders: capitals ignored OK')

    # Yaapu's GMapCatcher tiles (1.1.2): own maps in sat_tiles (z14, z16), beside the demo Yaapu comes with, whose
    # zooms 2 to 20 only cover another place. The map starts at the closest zoom with a tile at the aircraft, not at
    # the closest one on the card; the pilot's own zoom stays, the saved one too if there is a tile
    _keep = (widget.page, widget.zoomMode, widget.tileSet, widget.tz, st['lat'], st['lon'], st['armed'])
    _ym, _png = os.path.join(SD, 'bitmaps', 'yaapu', 'maps'), __import__('io').BytesIO()
    Image.new('RGB', (100, 100), (30, 90, 40)).save(_png, 'PNG')
    def _put(*p):
        f = os.path.join(_ym, *[str(v) for v in p]); os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, 'wb') as o: o.write(_png.getvalue())
    for _z in range(2, 21): _put('GoogleSatelliteMap', _z, 1, 's_1.png')
    _mid, _home = {}, S.homeLat is not None
    _at = (S.homeLat, S.homeLon) if _home else HOME       # (INAV: the sim's home is somewhere on the way)
    for _z in (14, 16):
        _cx, _cy = _mid[_z] = [int(v // 100) for v in merc_px(_at[0], _at[1], _z)]
        for _x in range(_cx - 6, _cx + 7):
            for _y in range(_cy - 5, _cy + 6): _put('sat_tiles', 17 - _z, _x // 1024, _x % 1024, _y // 1024, 's_%d.png' % (_y % 1024))
    _rescan = L.execute('''return function(W) local f = W.wakeup0 or W.wakeup
        for i = 1, 300 do local n, v = debug.getupvalue(f, i) if n == nil then break end
          if n == "activeTileSet" then for j = 1, 30 do if debug.getupvalue(v, j) == "tileSets" then debug.setupvalue(v, j, nil) return true end end end end end''')
    def _go(n):
        for _ in range(n): step(0.2); widget.page = 2
    def _look(tz, zoom=0, n=12):       # the zoom the map ends up at, and how many of the 9 tiles around home it has
        global cv
        widget.zoomMode, widget.page, widget.tz, widget.tzSet = zoom, 2, tz, None
        _go(n)
        for _ in range(3): cv = Canvas(); wt['paint'](widget); wt['wakeup'](widget)      # paint() says which tiles it wants
        c = _mid.get(widget.tz)
        got = [TLm['get'](widget.tz, c[0] + i, c[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1)] if c else []
        return widget.tz, sum(1 for b in got if b and b['_id'])
    assert _rescan(wt); widget.tileSet = 'GOOGLE Satellite'; st['armed'] = False; st['lat'], st['lon'] = _at
    for _tz, _want in ((None, 16), (20, 16), (14, 14), (16, 16)):
        assert _look(_tz) == (_want, 9), ('starts where the tiles are', _tz, _want, _look(_tz))
    render('map_gmapcatcher_%s.png' % tag, 2)
    widget.tz = None; wt['wakeup'](widget); assert widget.tz == 20, ('the search takes more than one wakeup', widget.tz)
    wt['event'](widget, consts['EVT_KEY'], consts['KEY_ROTARY_LEFT'], 0, 0); _go(12)
    assert widget.tz == 19, ('zoomed by hand during the search: stays', widget.tz)
    if _home: assert _look(20, 1, 20) == (16, 9), ('home-centred: no closer than the tiles at home', widget.tz)
    st['lat'] = _at[0] + 1.0; assert _look(None)[0] == 20, ('no tile there: as before', widget.tz)
    st['lat'] = _at[0]; _go(12)
    assert widget.tz == 16, ('back where the tiles are: looked for again', widget.tz)
    shutil.rmtree(os.path.join(_ym, 'sat_tiles')); assert _rescan(wt) and _look(None)[0] == 20, ('other sets start as before', widget.tz)
    shutil.rmtree(os.path.join(SD, 'bitmaps', 'yaapu')); _rescan(wt); TLm['clear']()
    widget.page, widget.zoomMode, widget.tileSet, widget.tz, st['lat'], st['lon'], st['armed'] = _keep; widget.tzSet = None
    print('GMapCatcher tiles (sat_tiles): shown, the map starts at a zoom that has them OK (home known: %s)' % _home)

# home direction (test42): the top-right "Home arrow" panel - the OmniDeck mark's arrow, two
# triangles sharing the tip and the notch - and the HUD's H (only while home is within 45 degrees)
ARROW_FILL = (242, 245, 248)
def arrow_deg():
    main_drawn()
    tiles_y = round(H * 0.09) + min(W - round(W * 0.56) - 3, round((H - round(H * 0.09) - round(H * 0.075)) * 0.46))
    if LR: tiles_y = round(H * 0.09) + round((H - round(H * 0.09) - round(H * 0.075)) * (0.475 if LR2 else 0.49))   # LR / LR2: the panel's height
    pts = [p for c, p in tris if c == ARROW_FILL and max(p[1], p[3], p[5]) <= tiles_y + 1 and p[0] > W * (0.65 if LR2 else (0.53 if LR else 0.56))]
    if not pts: return None
    assert len(pts) == 2 and pts[0][:2] == pts[1][:2] and pts[0][4:6] == pts[1][2:4], 'arrow: tip and notch shared %s' % pts
    tx, ty, nx, ny = pts[0][0], pts[0][1], pts[0][4], pts[0][5]
    return math.degrees(math.atan2(tx - nx, ny - ty)) % 360
HUD_W = round(W * (0.42 if LAYOUT == 3 else (0.65 if LR2 else (0.53 if LR else 0.56))))   # Neo / LR: a narrower box, OG's tape width
HUD_TAPE = max(46, math.floor(round(W * 0.56) * 0.17))
HUD_CX = HUD_TAPE + 4 + (HUD_W - 2 * HUD_TAPE - (8 if (H - round(H * 0.09) - round(H * 0.075)) >= 240 else 6) - 8) / 2
def h_x():
    xs = [x for t, c, x in main_drawn() if t == 'H']
    return xs[0] if xs else None
keep_panel = widget.topPanel
widget.topPanel = 1
lat0 = st['lat']
st['lat'] = lat0 + 0.006                  # ~670 m north of where it stands: home ~670 m south
st['armed'] = False
step(0.2); step(0.2)
# Blitz has no top-right panel (the setting is for Neo and OG): the arrow checks are skipped
assert LAYOUT == 2 or arrow_deg() is None, 'Home arrow panel shows the logo before arming'
# arm where it stood (INAV/BF set home where they arm), then fly the 670 m north again
st['lat'] = lat0
st['armed'] = True
step(0.2); step(0.2)
st['lat'] = lat0 + 0.006
step(0.2); step(0.2)
for yaw in (0, 20, 340, 90, 200, 160):   # home is south (bearing ~180)
    st['yaw'] = yaw
    step(0.2); step(0.2)
    got = arrow_deg()
    want = (S.homeBrg - S.yaw) % 360
    assert LAYOUT == 2 or got is not None and abs((got - want + 180) % 360 - 180) < 8, 'yaw %d: arrow %s, want %.0f' % (yaw, got, want)
    rel = (want + 180) % 360 - 180
    hx = h_x()
    # test43: the strip's width is +-90 deg for the H; past 90 it parks on home's end, and it goes
    # only with home within 5 deg of the tail
    tw_h = 2 * (HUD_CX - HUD_TAPE - 4)
    if LAYOUT == 2:
        pass   # Blitz: its own HUD box (the H position is checked on Neo and OG)
    elif abs(rel) <= 174:
        assert hx is not None, 'yaw %d: H shown for home %.0f deg off the nose' % (yaw, rel)
        assert abs(rel) < 10 or (hx > HUD_CX) == (rel > 0), 'yaw %d: H on the side of home (%.0f, x %s)' % (yaw, rel, hx)
        want_x = HUD_CX + max(-90, min(90, rel)) * tw_h / 180
        assert abs(hx - want_x) <= 24, 'yaw %d: H at %s, want ~%.0f (rel %.0f)' % (yaw, hx, want_x, rel)
        if abs(rel) >= 90:
            assert abs(abs(hx - HUD_CX) - tw_h / 2) <= 24, 'yaw %d: H parked on the end' % yaw
    elif abs(rel) >= 176:
        assert hx is None, 'yaw %d: no H for home %.0f deg off the nose' % (yaw, rel)
    if yaw == 160: render('main_homearrow_%s.png' % tag, 1)   # home 20 deg right: H and the panel arrow
st['lat'] = lat0
st['yaw'] = 0
st['armed'] = False
widget.topPanel = keep_panel
step(0.2); step(0.2)
print('home arrow OK')
render('main_arrow_%s.png' % tag, 1)
tris.clear()

# transmitter battery in the top bar, between the mode and the link figures
t = page_text(1)
assert 'TX 8.1V' in t, 'TX battery %s' % t
assert SIM_MODEL in t, 'model name in the top bar %s' % t
TX_VOLTS[0] = 7.46
t = page_text(1)
assert 'TX 7.5V' in t, 'TX battery follows the radio %s' % t
TX_VOLTS[0] = 8.1
for pg in (2, 3, 4):
    assert 'TX 8.1V' in page_text(pg), 'TX battery on page %d' % pg
print('TX battery + model name OK')

store_form = {}
L.execute('''form = { addLine = function(n) return n end, addChoiceField = function() end, addSourceField = function() end,
  addStaticText = function(line, r, txt) _ST[line] = txt end,
  addNumberField = function(line, r, lo, hi, get, set)
    local e = { lo, hi, get, set } _NF[line] = e
    return { step = function(_, n) e.step = n end, suffix = function() end, decimals = function() end }
  end }''')
G._NF = L.table_from({})
G._ST = L.table_from({})
wt['configure'](widget)
import re as _re_v
_v = _re_v.search(r'local VERSION = "([^"]+)"', open(os.path.join(SRC, 'x20' if W > 480 else 'x18', 'ui.lua'), encoding='utf-8').read()).group(1)
assert G._ST['OmniDeck version'] == _v, ('settings show the version', G._ST['OmniDeck version'], _v)
print('settings: OmniDeck version', _v)
nf = G._NF['Battery mAh (INAV/BF only)']
assert nf is not None, 'capacity field'
assert nf['step'] == 50 and nf[1] == 0 and nf[2] == 50000, ('capacity: 50 mAh per tick', nf['step'])
nf[4](3300)
assert widget.batCap == 3300 and nf[3]() == 3300
do_write()
assert saved('batCap') == 3300, 'capacity saved'

# settings survive a radio restart: write, then read into a brand-new widget (positional storage)
keep_w = {k: widget[k] for k in ('linkMode', 'orient', 'zoomMode', 'spdUnit', 'altUnit', 'trail', 'startPage',
                                 'level', 'tileSet', 'missionFile', 'inavWp', 'sumAuto', 'voice', 'batCap', 'effUnit', 'beep')}
for k, v in (('orient', 1), ('spdUnit', 2), ('altUnit', 1), ('trail', 0), ('startPage', 2), ('level', 6),
             ('sumAuto', 0), ('voice', 'Michelle'), ('batCap', 2200), ('effUnit', 3), ('beep', 2), ('inavWp', 0)):
    widget[k] = v
widget.zoomSource = None
do_write()
fresh = wt['create']()
do_read(fresh)
for k, v in (('orient', 1), ('spdUnit', 2), ('altUnit', 1), ('trail', 0), ('startPage', 2), ('level', 6),
             ('sumAuto', 0), ('voice', 'Michelle'), ('batCap', 2200), ('effUnit', 3), ('beep', 2), ('inavWp', 0)):
    assert fresh[k] == v, 'after restart %s = %s, want %s' % (k, fresh[k], v)
assert fresh.page == 2 and fresh.zoomSource is None
# an older layout's data (no schema first) gives defaults, not shifted values
del slots[:]; slots.extend([1, 1, 0, 5, 2])
older = wt['create'](); do_read(older)
assert older.orient == 0 and older.spdUnit == 0 and older.batCap == 0, 'old layout -> defaults'
for k, v in keep_w.items(): widget[k] = v
do_write()
print('settings survive a restart OK')
# page switch (user 2026-11-27): default "Up previous, down next"; middle does nothing
assert fresh.pageSwMode == 2, ('page switch action default', fresh.pageSwMode)
PSW = [0]
G._PSW = lambda: PSW[0]
widget.pageSource = L.eval('{ name = function() return "SC" end, value = function() return _PSW() end }')
_sa = widget.sumAuto; widget.sumAuto = 0   # the summary opening on disarm is not the switch
widget.pageSwMode, widget.page = 2, 2
step(0.2); step(0.2)
assert widget.page == 2, ('page switch middle: page stays', widget.page)
PSW[0] = 1024; step(0.2); step(0.2)
_nx = widget.page
assert _nx != 2, 'page switch down: next page'
PSW[0] = 0; step(0.2); assert widget.page == _nx, 'back to middle: page stays'
PSW[0] = -1024; step(0.2); step(0.2)
assert widget.page == 2, ('page switch up: previous page', widget.page)
PSW[0] = 0; step(0.2); PSW[0] = -1024; step(0.2)
assert widget.page == 1, ('page switch up again: previous page', widget.page)
PSW[0] = 0; step(0.2)
# a switch that reads -100 / 0 / 100 (X20S 2026-11-27: nothing happened with a fixed +-300)
widget.swScale, widget.swLast3, widget.page = None, None, 2
step(0.2)
PSW[0] = 100; step(0.2); step(0.2)
assert widget.page != 2, ('-100..100 switch down: next page', widget.page)
PSW[0] = 0; step(0.2); PSW[0] = -100; step(0.2); step(0.2)
assert widget.page == 2, ('-100..100 switch up: previous page', widget.page)
PSW[0] = 0; step(0.2)
widget.pageSource, widget.sumAuto = None, _sa
print('page switch (up previous, down next) OK')
widget.batCap = 5000 if NATIVE else 0
st.update(keep)
step(0.2); step(0.2)
widget.page = 1
print('main page tiles OK')

# ------------------------------------------------------------------ voice call-outs
assert widget.voice == 'Aria', 'first pack found is the default, got %s' % widget.voice
def hear(n=10):
    del played[:]
    for _ in range(n): step(0.2)
    return list(played)
widget.sumAuto = 1
AUm = getV(wt, 'AU')
AUm.setBeep(0)                            # beeps have their own checks below
hear(20)                                  # let any ready-to-arm change settle first
assert hear() == [], 'quiet while nothing changes, got %s' % played
st['armed'] = True
assert 'armed' in hear(), 'armed'
if not NATIVE:
    def text(t, sev=6):
        # over CRSF ArduPilot sends each message twice: passthrough 0x5000 chunks and a 0xF1 frame
        for chunk in text_chunks(t, sev):
            sport_q.append([0x5000, chunk]) if SPORT else crsf_q.append([0xF0, 0x00, 0x50, chunk & 0xFF, (chunk >> 8) & 0xFF, (chunk >> 16) & 0xFF, chunk >> 24])
        if not SPORT:
            crsf_q.append([0xF1, sev] + list(t.encode()[:49]) + [0])
    st['mode'] = 11
    assert hear() == ['rtl'], 'mode %s' % played
    # plane mode 26 (1.1.2): COURSE HOLD on Stratos, AUTOLAND on any other ArduPilot. CRSF: ArduPilot's mode text;
    # S.Port here by the version message (asked for: the PARAMS part below)
    for _ver, _txt, _name, _clip in (('Stratos v2.3.1 (abc1234)', 'CRSH', 'COURSE HOLD', 'coursehold'), ('(abc1234)', 'ALND', 'AUTOLAND', 'autoland')):
        Tm.s.stratos = None
        if SPORT: text('ArduPlane V4.7.3 ' + _ver); hear()
        else: st['cfm'] = _txt
        st['mode'] = 26
        assert hear(15) == [_clip] and Tm.s.mode == _name, ('mode 26', _name, played, Tm.s.mode)
        if _name == 'COURSE HOLD': st['mode'] = 5; st.pop('cfm', None); hear(15)
    # Stratos v2.3.2 on: its message "Course Hold" with the mode, where the mode text is the module's own (mLRS: ALND)
    st['mode'] = 5; st.pop('cfm', None); hear(15); Tm.s.stratos = Tm.s.no26 = None
    if not SPORT: st['cfm'] = 'ALND'
    text('Course Hold'); st['mode'] = 26
    assert hear(15) == ['coursehold'] and Tm.s.mode == 'COURSE HOLD', ('message Course Hold', played, Tm.s.mode)
    assert not any(str(_m.text) == 'Course Hold' for _m in Tm.s.msgs.values()), 'not in the message list'
    Tm.s.stratos = None; st.pop('cfm', None)
    st['mode'] = 5
    assert hear() == ['flybywirea'], 'FBWA %s' % played
    st['mode'] = 11; step(0.2); st['mode'] = 5     # switch sweeping through a mode
    assert hear() == [], 'brief mode is not read out, got %s' % played
    text('Takeoff complete - FBWB')
    assert hear() == ['3843641'], 'status text %s' % played
    text('PreArm: GPS 1: Bad fix')
    assert hear() == [], 'unlisted text stays silent, got %s' % played
    # the waypoint number after the clip, in the radio's voice; every lap, also when the text is the same again
    for _t, _w in (('Reached waypoint #3 dist 90m', ['3466823', '#3']), ('Passed waypoint #12 dist 8m', ['4597275', '#12']),
                   ('Reached waypoint #3 dist 90m', ['3466823', '#3']), ('Reached command #4', ['2262475', '#4']),
                   ('Reached waypoint #5. Loiter for 10 seconds', ['3466823', '#5'])):
        text(_t)
        assert hear(20) == _w, ('waypoint number', _t, _w, played)
    del played[:]
    text('Reached waypoint #6 dist 90m'); step(0.2); text('Passed waypoint #7 dist 9m')
    for _ in range(25): step(0.2)
    assert played == ['3466823', '#6', '4597275', '#7'], ('two waypoints close together, in order', played)
    # "GPS home acquired" on the EKF's origin, on the ground (a plane without a compass gets "is using
    # GPS" only in flight, user 2026-12-24)
    text('EKF3 IMU0 origin set')
    assert hear() == [], ('origin set in flight: not said', played)
    st['armed'] = False; hear(25)
    for _t, _w in (('EKF3 IMU0 is using GPS', 0), ('AHRS: EKF3 active', 0), ('EKF3 IMU1 origin set', 0),
                   ('EKF3 IMU0 origin set', 1), ('EKF2 IMU0 origin set', 1),
                   ('EKF3 IMU0 origin set', 1)):      # the last: the flight controller restarted, its line is in the list
        text(_t)
        assert hear(20).count('4170928') == _w, ('GPS home acquired', _t, _w, played)
    _fix0, st['fix'] = st['fix'], 1; hear(25)
    text('EKF3 IMU0 origin set')
    assert '4170928' not in hear(20), ('an origin set by hand, no GPS fix: not said', played)
    st['fix'] = _fix0; hear(25)
    st['armed'] = True; hear(25)
    print('voice: waypoint numbers (also a repeated text), GPS home acquired on the EKF\'s origin, once per start, not in flight or without a fix OK')
    if not SPORT:
        # PX4 over mLRS (mLRS issue #561): 0x5001 is always mode 0 (custom_mode + 1 = 1) and mLRS
        # 1.5.01+ puts PX4's mode into the CRSF flight mode text. ArduPilot first: a mode change
        # whose text arrives before its 0x5001 must not read as PX4.
        st['mode'] = 0; st['cfm'] = 'MANU'
        hear(15)
        assert not Tm.s.px4 and Tm.s.mode == 'MANUAL', 'AP manual %s %s' % (Tm.s.px4, Tm.s.mode)
        st['cfm'] = 'FBWA'; hear(5)                    # text 1 s ahead of 0x5001
        st['mode'] = 5; hear(5)
        assert not Tm.s.px4 and Tm.s.mode == 'FBWA', 'AP mode change is not PX4: %s %s' % (Tm.s.px4, Tm.s.mode)
        st['mode'] = 0; st['cfm'] = 'POSI'
        hear(15)
        assert Tm.s.px4 and Tm.s.mode == 'Position', 'PX4 position (QGC name, every vehicle type) %s %s %s' % (Tm.s.px4, Tm.s.mode, Tm.s.frame)
        st['cfm'] = 'MISS'; hear(3)
        assert Tm.s.mode == 'Mission', 'PX4 mission %s' % Tm.s.mode
        st['cfm'] = 'RTL '; hear(3)
        assert Tm.s.mode == 'Return', 'PX4 return %s' % Tm.s.mode
        st['armed'] = False; st['cfm'] = 'LAND*'; hear(3)
        assert Tm.s.mode == 'Land' and Tm.s.armed is False, 'PX4 land disarmed %s %s' % (Tm.s.mode, Tm.s.armed)
        st['armed'] = True; st['mode'] = 5; st.pop('cfm'); hear(5)
        assert not Tm.s.px4 and Tm.s.mode == 'FBWA', 'back to ArduPilot %s %s' % (Tm.s.px4, Tm.s.mode)
        print('PX4 mode over mLRS OK')
        # stock ArduPilot copter over ELRS before its frame type (0x5007 id 1) arrived: STABILIZE sends
        # "STAB" on mode 0, also a PX4 name. It latched PX4 and PARAMS showed the PX4 page (MomoBrut,
        # 1.1.0i, 2026-12-12): no PX4 guess until the frame type is known.
        Tm.s.frame = None; st['noframe'] = True; st['mode'] = 0; st['cfm'] = 'STAB'
        hear(25)
        assert not Tm.s.px4, 'ArduPilot copter STAB before the frame type taken for PX4'
        st['noframe'] = False; st['frame'] = 2; hear(15)
        assert not Tm.s.px4, 'ArduPilot copter STAB (frame 2) taken for PX4'
        Tm.s.frame = None; st['noframe'] = True; st['cfm'] = 'POSI'
        hear(25)
        assert not Tm.s.px4, 'PX4 guessed before the frame type'
        st['noframe'] = False; hear(15)
        assert Tm.s.px4 and Tm.s.mode == 'Position', 'PX4 over mLRS once the frame type came: %s %s' % (Tm.s.px4, Tm.s.mode)
        st['frame'] = 1; st['mode'] = 5; st.pop('cfm'); hear(5)
        assert not Tm.s.px4, 'back to ArduPilot'
        print('PX4 guess waits for the frame type OK')
        hear(15)                                       # let the mode callouts finish
    # an ArduPilot's first seconds, its vehicle type (0x5007 id 1) not here yet (MomoBrut, 2026-12-28: a copter in
    # Acro was CIRCLE while it started): named by the mode text, without one no name; never another vehicle's
    if not INAV and not os.environ.get('OD_PX4'):
        def _start(num, txt, n=25):
            st['noframe'] = True; hear(5)              # (packets already queued first)
            Tm.s.frame, Tm.s.typeAt, Tm.s.mode = None, None, None
            st['mode'], st['cfm'] = num, txt; del played[:]; got = set()
            for _ in range(n): step(0.2); got.add(Tm.s.mode)
            return got - {None}, Tm.s.mode
        _T = ((1, 'ACRO*', 2, 'ACRO'), (5, 'LOIT', 2, 'LOITER'), (6, 'RTL ', 2, 'RTL'), (7, 'CIRC', 2, 'CIRCLE'),
              (0, 'STAB*', 2, 'STABILIZE'), (1, 'CIRC', 1, 'CIRCLE'), (5, 'FBWA*', 1, 'FBWA'), (7, 'CRUS', 1, 'CRUISE'),
              (0, 'MANU*', 1, 'MANUAL'), (6, 'FBWB', 1, 'FBWB'), (4, 'HOLD*', 10, 'HOLD'), (6, 'FOLL', 10, 'FOLLOW'),
              (1, 'FBWA', 2, None))                    # (a text that fits no vehicle's mode 1: no name)
        if SPORT: _T = ((1, None, 2, None), (5, None, 2, None), (6, None, 2, None), (5, None, 1, None), (4, None, 10, None))
        _REAL = { (1, 2): 'ACRO', (5, 2): 'LOITER', (6, 2): 'RTL', (5, 1): 'FBWA', (4, 10): 'HOLD' }
        for _num, _txt, _type, _want in _T:
            _g = _start(_num, _txt)
            assert _g == ({_want} - {None}, _want), ('before the vehicle type', _num, _txt, _g)
            st['noframe'] = False; st['frame'] = _type
            if _want is None and _txt: st['cfm'] = _REAL[(_num, _type)]
            hear(15)
            assert Tm.s.mode == (_want or _REAL[(_num, _type)]) and not Tm.s.px4, ('the type is here', _num, _type, Tm.s.mode)
            assert _want == 'CIRCLE' or not any('circle' in str(_p) for _p in played), played
        # no type at all: a plane's names after 45 s, as before 1.1.2
        _g = _start(1, None if SPORT else 'FBWA', 235)
        assert _g == ({'CIRCLE'}, 'CIRCLE'), ('no vehicle type for 47 s', _g)
        st['noframe'], st['frame'], st['mode'] = False, 1, 5; st.pop('cfm'); hear(25)
        assert Tm.s.mode == 'FBWA' and not Tm.s.mavFc and not Tm.s.px4, ('back to the plane', Tm.s.mode, Tm.s.mavFc, Tm.s.px4)
        print('ArduPilot starting: no other vehicle\'s mode name before its type is known OK')
    st['mah'] = 3800                               # 24 % of 5000
    assert hear() == ['bat25'], 'battery %s' % played
    st['mah'] = 3900
    assert hear() == [], 'no repeat inside a step, got %s' % played
    del played[:]
    TLM_ON[0] = False   # Ethos keeps LQ/RSSI as they were (X18 tester); only its flag drops
    for _ in range(50):                            # link lost while armed
        sim_time[0] += 0.2
        for _ in range(4): wt['wakeup'](widget)
    assert played == ['telemlost'], 'link lost %s' % played
    assert hear() == ['telemok'], 'link back %s' % played
    st['armed'] = False; st['mode'] = 11; st['thr'] = 0
    h = hear()
    assert h[0] == 'disarmed' and 'rtl' in h, 'urgent first %s' % h
if NATIVE and not SPORT:
    # every CRSF string in INAV's and Betaflight's telemetry/crsf.c
    st.pop('fm', None); st['armed'] = True
    hear()
    MODES = {'MANU': 'manual', 'RTH': 'rtl', 'LOTR': 'loiter', 'HOLD': 'poshold', 'CRUZ': 'cruise',
             'CRSH': 'coursehold', 'WP': 'waypoint', 'AH': 'althold', 'ANGL': 'angle', 'HOR': 'horizon',
             'ANGH': 'anglehold', 'TURT': 'turtle', 'GEO': 'geozone', 'LAND': 'land', 'ACRO': 'acro',
             'WRTH': 'rtl', 'PASS': 'passthrough', 'POSH': 'poshold', 'PHFL': 'posholdfail',
             'ALTH': 'althold', 'CHIR': 'chirp',
             'AIR': 'airmode'}   # acro with airmode on: shown as AIR, spoken "airmode" (test35-42 said ACRO)
    clips = {l.split('|')[0] for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'phrases.psv'), encoding='utf8') if '|' in l and l[0] != '#'}
    for m, clip in MODES.items():
        st['fm'] = m
        assert hear() == [clip], '%s -> %s' % (m, played)
        assert clip in clips, 'no phrase for ' + clip
        assert S.armed is True, m + ' reads as armed'
        if m == 'AIR': assert S.mode == 'AIR', 'AIR shown as AIR, not %s' % S.mode
        if m == 'ACRO': assert S.mode == 'ACRO', 'ACRO shown as ACRO, not %s' % S.mode
    # Betaflight disarmed: airmode on (permanent or by switch) "AIR*", airmode off "ACRO*"
    for raw, want in (('AIR*', 'AIR'), ('ACRO*', 'ACRO')):
        st['fm'] = raw
        hear()
        assert S.mode == want and S.armed is False, '%s -> %s armed %s' % (raw, S.mode, S.armed)
    st['fm'] = 'ACRO'                         # armed again for the checks below
    hear()
    st['fm'] = 'HRST'
    assert hear() == [], 'HRST silent, got %s' % played
    st['fm'] = '!FS!'
    assert hear() == ['failsafe'] and S.armed is True and S.mode == 'FAILSAFE', 'failsafe %s' % played
    st['fm'] = 'ACRO'
    hear()
    for raw, name in (('ACRO*', 'ACRO'), ('ACRO!', 'ACRO'), ('ACRO?', 'ACRO'), ('RTL*', 'RTL'), ('OK', 'OK'), ('WAIT', 'WAIT'), ('!ERR', '!ERR')):
        st['fm'] = raw
        hear()
        assert S.armed is False and S.mode == name, '%s -> %s %s' % (raw, S.armed, S.mode)
    st['fm'] = 'ANGL'
    h = hear()
    assert S.armed is True and h[:2] == ['armed', 'angle'], 'armed then mode %s' % h
    st['fm'] = 'ACRO!'
    assert hear()[0] == 'disarmed', 'BF disarm mark %s' % played
    print('CRSF mode strings OK:', len(MODES))
if NATIVE and SPORT:
    st['armed'] = True
    for digits, clip in ((1014, 'rtl'), (2014, 'waypoint'), (8014, 'coursehold'), (8214, 'cruise'),
                         (414, 'poshold'), (214, 'althold'), (44, 'manual'), (24, 'horizon'), (14, 'angle'), (4, 'acro')):
        st['sm'] = digits
        assert hear() == [clip], '%d -> %s' % (digits, played)
    st['sm'] = 1
    assert hear() == ['disarmed'], 'S.Port disarm %s' % played
    _sats0 = st['sats']
    st['sats'] = 1914; hear(20)           # fix, no home yet (INAV frskyGetGPSState)
    st['sats'] = 3914
    assert hear(20) == ['4170928'] and Tm.s.sats == 14, ('INAV home over S.Port', played, Tm.s.sats)
    st['sats'] = 3915
    assert hear(20) == [], ('said once', played)
    getV(L.table_from({'wakeup': AUm.update}), 'st').home = None    # Betaflight: home set at arming
    st['sats'] = 1914; hear(20)
    st['sats'], st['sm'] = 3914, 4
    assert '4170928' not in hear(20), ('home set at arming is not said', played)
    st['sm'] = 1; hear(20); st['sats'] = _sats0; hear(20)
    print('voice: INAV GPS home acquired over S.Port / F.Port (home flag), once, not at arming OK')
    print('S.Port mode digits OK')
# message beep: one tone per burst, by the worst severity; ready to arm spoken on change
if not NATIVE:
    hear(15)                              # let the earlier PreArm call-out play out
    AUm.setBeep(1)
    text('Mission: 1 WP', 6)
    assert hear() == ['info'], 'info beep %s' % played
    for _ in range(12): step(0.2)
    text('Low battery', 4); text('EKF variance', 2); text('Another info', 6)
    h = hear()
    assert 'crit' in h and h.count('info') == 0, 'worst of a burst beeps, info does not %s' % h
    for _ in range(12): step(0.2)
    # a repeat only raises the count on its line (grouping): it still beeps (user, TX16S MK2
    # 2026-12-06: "count just increases"); an older line comes to the bottom and beeps too
    text('Another info', 6)
    assert hear() == ['info'], 'repeat of the last line beeps %s' % played
    for _ in range(12): step(0.2)
    text('Mission: 1 WP', 6)
    assert hear() == ['info'], 'repeat of an older line beeps %s' % played
    last = S.msgs[len(S.msgs)]
    assert last.text == 'Mission: 1 WP (x2)', 'older repeat moves to the bottom %s' % last.text
    for _ in range(12): step(0.2)
    text('Takeoff complete - FBWB', 6)
    hear()
    for _ in range(12): step(0.2)
    text('Takeoff complete - FBWB', 6)
    assert hear() == ['info'], 'a repeat beeps but is not spoken again %s' % played
    for _ in range(12): step(0.2)
    AUm.setBeep(2)
    text('Mission: 2 WP', 6)
    assert hear() == [], 'warnings only: info stays quiet %s' % played
    for _ in range(12): step(0.2)
    text('Fence breach', 4)
    assert hear() == ['warn'], 'warnings only: warning beeps %s' % played
    AUm.setBeep(0)
    st['armed'] = False
    hear(5)
    for _ in range(42): step(1)
    del played[:]
    for _ in range(12): step(0.2)
    text('PreArm: Need 3D Fix', 2)
    assert 'notready' in hear(15), 'not ready spoken %s' % played
    del played[:]
    for _ in range(45): step(1)
    assert S.armReady is True and 'readytoarm' in played, 'ready spoken %s' % played
    AUm.setVoice('off'); AUm.setBeep(1)
    for _ in range(12): step(0.2)
    text('Mission: 3 WP', 6)
    assert hear() == ['info'], 'beep plays with the voice off %s' % played
    AUm.setBeep(0); AUm.setVoice('Aria')
elif not SPORT:
    st['armed'] = False
    st['fm'] = '!ERR'
    assert 'notready' in hear(15), 'INAV arming prevented %s' % played
    st['fm'] = 'OK'
    assert 'readytoarm' in hear(15), 'INAV ready %s' % played
    def _homes(*fms):                     # how often "GPS home acquired" is said over these mode texts
        n = 0
        for f in fms: st['fm'] = f; n += hear(15).count('4170928')
        return n
    _homeA = getV(L.table_from({'wakeup': AUm.update}), 'st')
    _homeA.home = None
    assert _homes('OK', '!ERR', 'OK') == 0, 'WAIT never seen: nothing said'
    assert _homes('WAIT') == 0 and _homes('!ERR') == 1, ('INAV home over CRSF: WAIT -> !ERR', played)
    assert _homes('WAIT', 'OK', 'WAIT', '!ERR') == 0, 'said once per battery'
    _homeA.home = None
    assert _homes('WAIT', 'ACRO', 'ACRO*') == 0, 'armed without home (bypass): nothing said'
    st['fm'] = 'OK'; hear(15)
    print('voice: INAV GPS home acquired over CRSF (WAIT, then OK / !ERR), once OK')
    st.pop('fm')
print('beep and ready-to-arm voice OK')
# (Blitz colours its top value, the average cell of the 4S pack)
# low voltage and low altitude ("Terrain, pull up") alarms
AUm.setBeep(0); AUm.setVoice('Aria')
st.pop('sm', None); st.pop('fm', None)   # earlier mode tests leave a forced mode behind
st['armed'] = True; st['alt'] = 120
hear(15)
widget.lowVolt = 400                     # 4.00 V per cell; the 4S pack sits at 3.95
h = hear(30)                              # 6 s: past the 5 s hold
assert 'lowvoltage' in h, 'low voltage alarm %s' % h
assert 'lowvoltage' not in hear(50), 'not again within 30 s'
ops = main_drawn()
assert any((t == '%.1fV' % st['volt'] or (LR and t == '%.1f' % st['volt']) or (LR2 and t == '%.2f / %.1fV' % (st['volt'] / 4, st['volt'])) or (LAYOUT == 2 and t == '%.2fV' % (st['volt'] / 4))) and c == (255, 190, 40) for t, c, x in ops) or (LR2 and any(c == WARN_COL for c, x, fw in fills)), 'voltage amber on the gauge (low)'
widget.critVolt = 396                    # 3.96 V: the pack is critical now too
h = hear(30)
assert 'critvolt' in h and 'lowvoltage' not in h, 'critical takes over %s' % h
ops = main_drawn()
assert any((t == '%.1fV' % st['volt'] or (LR and t == '%.1f' % st['volt']) or (LR2 and t == '%.2f / %.1fV' % (st['volt'] / 4, st['volt'])) or (LAYOUT == 2 and t == '%.2fV' % (st['volt'] / 4))) and c == (255, 70, 70) for t, c, x in ops) or (LR2 and any(c == BAD_COL for c, x, fw in fills)), 'voltage red on the gauge (critical)'
assert hear(80).count('critvolt') == 1, 'critical repeats every 15 s (once in 16 s)'
widget.lowVolt = 0; widget.critVolt = 0
hear(10)
widget.lowAlt = 50                        # metres
st['alt'] = 30; h = hear(10)
assert 'pullup' not in h, 'below from the start (take-off) does not count %s' % h
st['alt'] = 120; hear(10)
st['alt'] = 30; h = hear(10)
assert 'pullup' in h, 'terrain pull up %s' % h
cv = Canvas(); drawn.clear(); widget.page = 1; wt['paint'](widget); cv.img.save(os.path.join(OUT, 'main_pullup_%s.png' % tag))
st['alt'] = 120; h = hear(20)
assert 'pullup' not in h, 'quiet again above %s' % h
widget.lowAlt = 0
print('alarms OK')
# (1.1.1r, ported from EdgeTX) the arming box on the horizon and the voice, per flight controller and link:
# only where the flight controller tells it (ArduPilot: from its PreArm messages)
_keep_r, _pg_r = dict(st), widget.page
def _n(k, dt=0.2):
    for _ in range(k): step(dt)
def _said(k): return [x for x in hear(k) if x in ('readytoarm', 'notready')]
st['armed'] = False
if NATIVE and not SPORT:
    def _fm(txt, ready, box):
        st['fm'] = txt; _n(3)
        assert S.armReady is ready and chips() == ([box] if box else []), ('arming box', txt, S.armReady, chips())
    def _lost(sec):                                             # no frames at all: battery out
        TLM_ON[0] = False
        for _ in range(int(sec / 0.2)):
            sim_time[0] += 0.2
            for _ in range(4): wt['wakeup'](widget)
    for _new in ('AIR!', 'ACRO?', 'ANGL*'):                     # Betaflight 2025.12 and newer
        S.bfNew = None
        _fm('AIR*', None, None)                                 # not known yet which one it is
        _fm(_new, _new != 'AIR!', {'AIR!': 'NOT READY TO ARM', 'ACRO?': 'READY, NO GPS RESCUE', 'ANGL*': 'READY TO ARM'}[_new])
        _fm('AIR*', True, 'READY TO ARM')
        _fm('ACRO!', False, 'NOT READY TO ARM')
        _fm('!FS!', None, None)
        _fm('HOR*', True, 'READY TO ARM')
    _fm('ACRO!', False, 'NOT READY TO ARM'); hear(20); st['fm'] = 'AIR*'
    assert _said(20) == ['readytoarm'], ('Betaflight 2025.12: ready is spoken', played)
    _lost(12); st['fm'] = 'AIR*'; _n(3)                         # then another aircraft: Betaflight 4.5
    for _old in ('AIR*', 'ACRO*', 'HOR*', 'WAIT*', 'STAB*', '!ERR*', 'AIR*'): _fm(_old, None, None)
    assert _said(20) == [] and S.armed is False, ('Betaflight 4.5: disarmed, nothing said', S.armed, played)
    _fm('ANGL*', True, 'READY TO ARM'); _fm('STAB*', None, None); _fm('AIR*', None, None)   # an old name ends it
    _fm('OK', True, 'READY TO ARM'); _fm('!ERR', False, 'NOT READY TO ARM'); _fm('WAIT', False, 'WAITING FOR GPS')   # INAV
    print('arming box over CRSF (Ethos): INAV and Betaflight 2025.12+ shown, Betaflight 4.5 and older hidden OK')
elif NATIVE:
    for _d, _r, _b in ((1, True, 'READY TO ARM'), (2, False, 'NOT READY TO ARM'), (12, False, 'NOT READY TO ARM')):
        st['sm'] = _d; _n(5)
        assert S.armReady is _r and chips() == [_b], ('arming box, S.Port', _d, S.armReady, chips())
    print('arming box over S.Port (Ethos; INAV / Betaflight): shown OK')
else:
    def _late(): S.prearmSince = (S.prearmSince or sim_time[0]) - 41; _n(3)       # 41 s later
    def _again(): S.prearmSince = None; S.prearmAt = None; _n(3)
    st['mode'] = 5; _n(5); _again()
    assert not S.mavFc and not S.px4 and chips() == ['CHECKING ARMING'], ('ArduPilot, first 40 s', S.mavFc, S.px4, chips())
    _late(); assert S.armReady is True and chips() == ['READY TO ARM'], ('ArduPilot, no PreArm for 40 s', chips())
    text('PreArm: Gyros inconsistent', 2); _n(12)
    assert S.armReady is False and chips() == ['NOT READY TO ARM'], ('ArduPilot, PreArm', chips())
    for _who in ('Betaflight', 'INAV'):
        _again(); S.mavFc = _who; _n(3)
        assert S.armReady is None and chips() == [], ('MAVLink: no box', _who, chips())
        _late()
        assert _said(20) == [] and S.mavFc == _who and S.armReady is None and chips() == [], ('MAVLink: no box later', _who, chips(), played)
    S.mavFc = None
    if not SPORT:                                               # PX4 is known only over mLRS
        _again(); st['mode'] = 0; st['cfm'] = 'POSI*'
        for _ in range(50):                                     # the sensor is seen within 5 s, then 2 s of PX4 modes
            step(0.2)
            if S.px4: break
        assert S.px4 and S.armed is False and chips() == [], ('PX4: no box', S.px4, S.armed, chips())
        _late()
        assert _said(20) == [] and S.px4 and S.armReady is None and chips() == [], ('PX4: no box later', S.armReady, chips(), played)
        st['mode'] = 5; st.pop('cfm'); _n(5)
    _again(); _late()
    assert not S.px4 and chips() == ['READY TO ARM'], ('ArduPilot again', S.px4, chips())
    print('arming box over passthrough / MAVLink (Ethos): ArduPilot shown, INAV, Betaflight and PX4 hidden OK')
# the vario worked out from the altitude (1.1.1: "really slow", MomoBrut 2026-12-23): 20 widget updates a
# second as on a radio, altitudes a second as given; 3 m/s for 6 s, then level
def _climb(hz, put):
    h0, T, nx, up, dn, mid = 20.0, 0.0, 0.0, None, None, []
    while T < 14:
        T += 0.05
        while T >= nx:                                          # the altitude of the moment it was sent
            put(round(h0 + 3 * min(max(nx - 3, 0), 6), 1)); nx += 1.0 / hz
        step(0.05)
        v = S.vspd
        if up is None and T > 3 and v >= 2.7: up = T - 3
        if 5.5 < T < 9: mid.append(v)
        if dn is None and T > 9 and abs(v) <= 0.3: dn = T - 9
    assert up and up <= 1.7 and dn and dn <= 2.2, ('vario from the altitude: climb shown / back to 0 after', hz, up, dn)
    assert min(mid) > 2.3 and max(mid) < 3.7, ('vario from the altitude: steady in a climb', hz, min(mid), max(mid))
    assert abs(S.vspd) < 0.1, ('level', S.vspd)
    return '%d Hz: %.1f / %.1f s, %.1f - %.1f' % (hz, up, dn, min(mid), max(mid))
if NATIVE:                                                      # no vertical-speed sensor
    NO_VSPD[0] = True
    st['alt'] = 20.0; _n(40)
    _r = [_climb(hz, lambda a: st.__setitem__('alt', a)) for hz in (2, 5, 10) if [_n(20)]]
    st['alt'] += 300; _n(3)                                     # Betaflight 4.5: GPS altitude -> height at the arm
    assert abs(S.vspd) < 0.1, ('an altitude jump is no climb', S.vspd)
    st['alt'] -= 300; _n(3)
    NO_VSPD[0] = False; st['vs'] = 1.6; _n(30)
    assert SPORT or abs(S.vspd - 1.6) < 0.1, ('a vario sensor is used when there is one', S.vspd)
    print('vario from the altitude (Ethos): climb of 3 m/s shown / back to 0 after:', '; '.join(_r), 'OK')
else:                                                           # Betaflight over mLRS: climb always 0
    _out = []
    for _sens in ((True, False) if not SPORT else (False,)):    # mLRS 1.5 and later (Altitude sensor), older (none)
        for _k in ('climbSeen', 'climbCalc', 'climbAlt0', 'climbSens0', 'climbOff'): S[_k] = None
        st['alt'], st['vs'] = 20.0, 0
        native_vals.pop('Altitude', None); AP_EXTRA[0] = _sens
        if _sens: native_vals['Altitude'] = 20.0
        _n(40)
        assert S.vspd == 0, ('level, climb 0', S.vspd)
        def _put(a):
            st['alt'] = a
            if _sens: native_vals['Altitude'] = a
        _put(23.0); _n(20); _put(20.0); _n(20)                  # moved once: the altitude is used from now on
        assert S.climbCalc and abs(S.vspd) < 0.1, ('climb 0 over MAVLink: the altitude is used', S.climbCalc, S.vspd)
        _out.append(('Altitude sensor ' if _sens else 'passthrough ') + _climb(2, _put))
        st['vs'] = 1.5; _n(6)
        assert abs(S.vspd - 1.5) < 0.1 and not S.climbCalc, ('a real climb is used', S.vspd)
        st['vs'] = 0; _put(st['alt'] + 5); _n(6)
        assert S.vspd == 0, ('ArduPilot: climb 0 stays 0', S.vspd)
    native_vals.pop('Altitude', None); AP_EXTRA[0] = False
    print('climb always 0 over MAVLink (Ethos): vario from the altitude:', '; '.join(_out), 'OK')
# the climb rate byte of the CRSF altitude frame (0x09): Ethos reads the frame's checksum with it, +1.8 on a quad standing
# still (the user's X20S, Betaflight 2026.6.2 over ELRS, no barometer, no GPS, 2026-12-31). All of it: test_climb09_ethos.py
def frame09(alt, vs):
    import math as _m
    d = round(alt * 10) + 10000; b = round(_m.log(abs(vs) + 1) / 0.026) * (-1 if vs < 0 else 1) & 0xFF; c = 0
    for x in (9, d >> 8, d & 255, b):
        c ^= x
        for _ in range(8): c = ((c << 1) ^ 0xD5) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    raw = b << 8 | c
    return round(alt, 1), (raw - 65536 if raw > 32767 else raw) / 100
if not SPORT:
    assert frame09(0, 0) == (0, 1.79), frame09(0, 0)
    _k09 = dict(st); _v09 = {k: native_vals.get(k) for k in ('Altitude', 'VSpeed')}; _bad = []
    if NATIVE:
        _fm09 = st.pop('fm', None); BF_TEXT[0], st['armed'] = True, False; _n(10)   # Betaflight's mode texts, disarmed first
        def _bare():
            for k in ('GPS1', 'GPS2', 'GPS speed', 'GPS satellites'): native_vals.pop(k, None)
            native_vals['Altitude'], native_vals['VSpeed'] = frame09(0, 0)
        for st['armed'] in (False, True):
            MIS09[0] = _bare; _n(30); _seen = set()
            for _ in range(30): step(0.2); _seen.add(round(S.vspd, 2) if S.vspd is not None else None)
            assert _seen == {0.0}, ('no barometer, no GPS, standing still: VSpd', st['armed'], _seen)
        shot09 = S.vspd
        MIS09[0] = None; st.update(_k09); st.pop('fm', None); st['armed'] = True; _n(30)
    else: AP_EXTRA[0] = True
    _alt, _turn = 20.0, [0]
    for _vs in (0.0, 2.0, 5.0, -3.0, 0.0):                      # in flight: both frames, in turn, every 0.2 s
        for _j in range(40):
            _alt += _vs * 0.2; _turn[0] += 1
            _f = frame09(_alt, 0 if not NATIVE and _j >= 20 else _vs) if _turn[0] % 2 else (native_vals.get('Altitude', _alt), _vs)   # (mLRS: always 0 in 0x09)
            st['alt'], st['vs'] = round(_alt, 1), _vs
            def _put09(f=_f): native_vals['Altitude'], native_vals['VSpeed'] = f
            if NATIVE: MIS09[0] = _put09
            else: _put09()
            step(0.2)
            if _j >= 5 and abs(S.vspd - _vs) > 0.12: _bad.append((_vs, _j, S.vspd, _f))
    assert not _bad, ('climb rate with both CRSF frames, in flight', len(_bad), _bad[:4])
    MIS09[0] = None; BF_TEXT[0] = False; st.clear(); st.update(_k09); AP_EXTRA[0] = False
    for k, v in _v09.items():
        native_vals.pop(k, None)
        if v is not None: native_vals[k] = v
    _n(30)
    print('climb rate byte of the CRSF altitude frame (Ethos, %s): %sin flight right with both frames OK' % ('native' if NATIVE else 'ArduPilot, ELRS and mLRS', 'no barometer and no GPS: 0, not +1.8; ' if NATIVE else ''))
# Betaflight without a barometer and a GPS: nothing there to show (tools/noalt_test.py)
if NATIVE and not SPORT:
    import noalt_test
    _kna = (dict(st), widget.page, widget.layout, G._CRSFPUSH, G._POPMSPTEL, G._POPBRIDGE, {k: native_vals.get(k) for k in ('Altitude', 'VSpeed')})
    _qna = {0x7B: [], 0x82: []}
    G._POPMSPTEL = lambda: L.table_from(_qna[0x7B].pop(0)) if _qna[0x7B] else None
    G._POPBRIDGE = lambda: (0x82, L.table_from(_qna[0x82].pop(0))) if _qna[0x82] else None
    class _NA:
        push = lambda *a: None
        def link(self, alt, vs, sats):
            def put():
                native_vals['Altitude'], native_vals['VSpeed'] = frame09(alt, vs)   # (misread, as an X20S does)
                for k in ('GPS1', 'GPS2', 'GPS speed', 'GPS satellites'): native_vals.pop(k, None)
                if sats is not None: native_vals.update({'GPS1': HOME[0], 'GPS2': HOME[1], 'GPS speed': 0, 'GPS satellites': sats})
            MIS09[0] = put
        def text(self, k): BF_TEXT[0] = k == 'BF'; st.pop('fm', None)
        def arm(self, on): st['armed'] = on
        def step(self, t): _n(round(t / 0.2))
        def lose(self, t):
            TLM_ON[0] = False
            for _ in range(round(t / 0.2)):
                sim_time[0] += 0.2
                for _ in range(4): wt['wakeup'](widget)
        def answer(self, cmd, d): _qna[cmd].append(list(d))
        def reset(self): Tm.resetModel(); Tm.bridgeAt = None
        def s(self): return Tm.s
        PG = {'main': 1, 'check': 5, 'params': 6}
        def page(self, k): widget.page = self.PG[k]
        def on(self, k): return widget.page == self.PG[k]
        def look(self, name):
            global cv
            for lay in (5, 1, 2, 3, 4, 5):
                widget.layout, widget.page = lay, 1; _n(3); drawn.clear(); cv = Canvas(); wt['paint'](widget)
                t = [str(q[0]) for q in drawn]
                assert len(t) > 8 and '+0.0' not in t and '+1.8' not in t and '+0.0 m/s' not in t, ('layout %d' % lay, t)
                cv.img.save(os.path.join(OUT, '%s_layout%d_%s.png' % (name, lay, tag)))
            for pg in (2, 3, 4, 5): widget.page = pg; _n(3); cv = Canvas(); wt['paint'](widget)
            widget.page = 1
    _xna, _ppna = _NA(), (widget.paramsPage, widget.sumAuto)
    widget.paramsPage, widget.sumAuto = 1, 0   # (no summary opening after its flights)
    G._CRSFPUSH = lambda cmd, data: (_xna.push(int(cmd), [int(data[i]) for i in range(1, len(data) + 1)]), True)[1]
    noalt_test.run(_xna); widget.paramsPage, widget.sumAuto = _ppna
    MIS09[0] = None; BF_TEXT[0] = False
    st.clear(); st.update(_kna[0]); widget.page, widget.layout, G._CRSFPUSH, G._POPMSPTEL, G._POPBRIDGE = _kna[1:6]
    for k, v in _kna[6].items():
        native_vals.pop(k, None)
        if v is not None: native_vals[k] = v
    _n(30)
# the sensor check: the Alt sensor has its own row, the mission its own line, nothing wider than the screen
st.update(alt=20.0)
if not NATIVE and not SPORT: AP_EXTRA[0] = CRSF_STAT[0] = True; native_vals['Altitude'] = 12.3
_n(40)
_rows = {r.key: r for r in Tm.sensorCheck().values() if not isinstance(r, str)}
if NATIVE or not SPORT:
    assert _rows['baro'].name == 'Altitude' and _rows['baro'].value == '%.6g' % native_vals['Altitude'], ('sensor check: baro', _rows['baro'].name, _rows['baro'].value)
else: assert 'baro' in _rows
if not NATIVE:
    _am_r, widget.apMission = widget.apMission, 1
    _n(20); widget.page = 5
    del texts_box[:]; cv = Canvas(); wt['paint'](widget)
    _t = [b for b in texts_box if 'mission' in str(b[0]).lower() or str(b[0]).startswith(('Params:', 'Answers'))]
    assert any(str(b[0]).startswith('Params:') for b in _t) and any(str(b[0]).startswith('mission: ') for b in _t), ('sensor check: mission on its own line', _t)
    assert all(b[3] <= W for b in _t), ('sensor check: too wide', [b for b in _t if b[3] > W])
    cv.img.save(os.path.join(OUT, 'check_r_%s.png' % tag))
    widget.apMission = _am_r
    native_vals.pop('Altitude', None); AP_EXTRA[0] = CRSF_STAT[0] = False
    _n(10)
print('sensor check (Ethos): baro row, mission line OK')
st.clear(); st.update(_keep_r); widget.page = _pg_r
_n(20)
widget.voice = 'off'
vmod = getV(wt, 'AU'); vmod.setVoice('off')
st['armed'] = not st['armed']
assert hear() == [], 'voice off is silent, got %s' % played
print('voice checks OK')

# model switch: Ethos loads the widget once, so a new model must start with clean telemetry
# state (X18 tester: a BF plane showed "fc ArduPilot" left over from his ArduPilot R9 plane)
MODEL_NAME = ['Plane A']
G.model = L.table_from({'getModule': get_module, 'name': lambda *a: MODEL_NAME[0]})
def wake_only(dt=1.1):
    sim_time[0] += dt
    wt['wakeup'](widget)
wt['create']()
S_before = getS()
S_before.odMarker = 1
wt['create']()                    # another widget on the same model
assert getS().odMarker == 1, 'same model: state kept'
assert FS.last() is None, 'Talon Pro -> Plane A: the earlier flights are gone'
st['armed'] = True
for _ in range(60): step(0.2)
st['armed'] = False
for _ in range(10): step(0.2)
assert FS.last() is not None and widget.page == 4, 'a flight on Plane A before the switch'
MODEL_NAME[0] = 'Plane B'
wt['create']()                    # selecting a model re-creates its widgets
S_after = getS()
assert S_after.odMarker is None, 'new model: state cleared'
# test43: a fresh start - no last flight or flight time from the old model
assert FS.last() is None and FS.live() is None, 'new model: flight summary cleared'
# nor the old model's last position: with no fix yet the map has no LAST position
_pg = widget.page; widget.page = 2
cv = Canvas(); drawn.clear(); wt['paint'](widget)
assert 'LAST' not in [t for t, c, x in drawn], 'new model: no last position on the map'
widget.page = _pg
if True:
    # the welcome is said again after a model switch, as Yaapu does (X20 since test41b, X18 since test42)
    vmod.setVoice('Aria'); del played[:]
    for _ in range(6): wake_only(0.3)
    assert 'omniready' in played, 'welcome after a model switch, got %s' % played
    MODEL_NAME[0] = 'Plane B'; wt['create'](); del played[:]   # same model again: no welcome
    for _ in range(6): wake_only(0.3)
    assert 'omniready' not in played, 'no welcome without a switch, got %s' % played
    vmod.setVoice('off')
# the 1 s check in wakeup (Ethos re-creates the widget before model.name() changes) also clears
# the flight and leaves the summary page
st['armed'] = True
for _ in range(60): step(0.2)
st['armed'] = False
for _ in range(10): step(0.2)
assert FS.last() is not None and widget.page == 4, 'flight on Plane B'
# X18: Ethos builds the new model's widget ~2 s before model.name() changes, so the switch is
# seen by this check, not create(): the welcome must come from here too
vmod.setVoice('Aria'); del played[:]
MODEL_NAME[0] = 'Plane C'
for _ in range(3): wake_only(0.4)
assert FS.last() is None and widget.page != 4, 'wakeup model check: fresh start, page %s' % widget.page
for _ in range(6): wake_only(0.3)
assert 'omniready' in played, 'welcome after a switch seen by the wakeup check, got %s' % played
vmod.setVoice('off')
S_before.odMarker2 = 2
assert getS().odMarker2 == 2, 'the state table is reset in place (the UI holds it)'
print('model switch OK')

# THR: ArduPilot's own throttle output (0x5001); INAV / Betaflight send none, so the radio's
# throttle stick (label THR either way)
widget.page = 1
for stick, want in ((-1024, 0), (0, 50), (1024, 100), (410, 70)):
    STICK[0] = stick
    for _ in range(3): step(0.2)
    cv = Canvas(); drawn.clear(); wt['paint'](widget)
    txt = [t for t, c, x in drawn]
    S = getS()
    if NATIVE:
        assert S.thr == want and (LAYOUT == 2 or LR or 'THR' in txt) and (LAYOUT == 2 or LR or '%d%%' % want in txt), 'stick %d -> %s %s' % (stick, S.thr, txt[-12:])
    else:
        assert S.thr == st['thr'] and (LAYOUT == 2 or LR or 'THR' in txt), 'ArduPilot THR %s (sent %s)' % (S.thr, st['thr'])
print('throttle OK (%s)' % ('stick' if NATIVE else 'ArduPilot output'))

# Flight stats page (user 2026-11-10): On = always in the page cycle, in flight too (the flight in
# progress); Off = never. Either way the disarm opens the summary, and it goes back to the main page
# after SUM_SHOW_S (15 s); a stats page opened by hand stays.
def page_txt(page):
    widget.page = page
    global cv
    cv = Canvas(); drawn.clear(); wt['paint'](widget)
    return [t for t, c, x in drawn]
MODEL_NAME[0] = 'Stats Plane'
for _ in range(3): wake_only(0.4)               # a fresh model: no flight yet
widget.statsPage, widget.sumAuto = 1, 1
st['armed'] = False
for _ in range(5): step(0.2)
assert 'No flight yet' in page_txt(4), 'stats page before any flight'
widget.page = 3 if not NATIVE else 2
for _ in range(4):
    if widget.page == 4: break
    wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
assert widget.page == 4, 'On: stats page in the cycle before the first flight (page %s)' % widget.page
st['armed'] = True
for _ in range(100): step(0.2)                  # 20 s armed
txt = page_txt(4)
assert 'FLIGHT TIME (NOW)' in txt, 'in flight the stats page shows the flight in progress %s' % txt[:12]
for _ in range(100): step(0.2)                  # opened by hand: stays, also past 15 s
assert widget.page == 4, 'stats page opened by hand stays in flight (page %s)' % widget.page
for statsPage in (1, 0):
    widget.statsPage = statsPage
    widget.page = 1
    st['armed'] = True
    for _ in range(60): step(0.2)
    st['armed'] = False
    for _ in range(10): step(0.2)
    assert widget.page == 4, 'statsPage %d: disarm opens the summary' % statsPage
    assert 'FLIGHT TIME' in page_txt(4)
    for _ in range(40): step(0.2)               # 8 s more (about 10 s open): still there
    assert widget.page == 4, 'statsPage %d: summary still open before 15 s' % statsPage
    for _ in range(40): step(0.2)               # past 15 s (opened ~1 s into the disarm steps): back to main
    assert widget.page == 1, 'statsPage %d: summary closed to main after 15 s (page %s)' % (statsPage, widget.page)
# moving away first cancels the timer
st['armed'] = True
for _ in range(60): step(0.2)
st['armed'] = False
for _ in range(10): step(0.2)
assert widget.page == 4
page_txt(4)                                     # drawn (on the radio every update): seen
widget.page = 2
for _ in range(100): step(0.2)
assert widget.page == 2, 'left the summary by hand: no jump back to main'
widget.statsPage = 0
print('flight stats page OK')

# ---- PARAMS page (6): ArduPilot only, S.Port / F.Port (MAVlite to a copy of ArduPilot's code)
sys.path.insert(0, HERE)
from fake_mavlite import FakeAP

def _plist_row(name, qon, path):
    # the row number (1-based) of a parameter on the PARAMS page, from plist.lua (Q rows hidden when not qon)
    import re as _re
    n = 0
    for _l in open(path, encoding='utf-8'):
        m = _re.match(r'\s*\{ "[^"]+", "([A-Z0-9_]+)"', _l)
        if not m: continue
        if not qon and '"q" }' in _l: continue
        n += 1
        if m.group(1) == name: return n
    raise KeyError(name)
_PL = os.path.join(SRC, 'x20' if W > 480 else 'x18', 'plist.lua')
NEWNAV = True   # two-column PARAMS page on X20 and X18 (Marcin 2026-11-15)

def _plist_pos(name, qon, path):
    # (tab number, row in that tab), both 0-based, on the two-column PARAMS page (X20 / EdgeTX)
    import re as _re
    tabs, rows = [], {}
    for _l in open(path, encoding='utf-8'):
        m = _re.match(r'\s*\{ "([^"]+)", "([A-Z0-9_]+)"', _l)
        if not m: continue
        if not qon and '"q" }' in _l: continue
        if m.group(1) not in rows: tabs.append(m.group(1)); rows[m.group(1)] = []
        rows[m.group(1)].append(m.group(2))
        if m.group(2) == name: return tabs.index(m.group(1)), rows[m.group(1)].index(name)
    raise KeyError(name)
def _goto(name, qon):
    if not NEWNAV:
        for _ in range(_plist_row(name, qon, _PL)): KEY('KEY_ROTARY_RIGHT')
        return
    t, r = _plist_pos(name, qon, _PL)
    for _ in range(20): KEY('KEY_ROTARY_LEFT')
    for _ in range(t): KEY('KEY_ROTARY_RIGHT')
    KEY('KEY_ENTER_BREAK')
    for _ in range(r): KEY('KEY_ROTARY_RIGHT')
# the PARAMS module from ui.lua's upvalues (test harness)
_PRx = L.eval('''function(wt)
  local seen = {}
  local function find(f, d)
    if type(f) ~= "function" or seen[f] or d > 4 then return nil end
    seen[f] = true
    for i = 1, 300 do
      local n, v = debug.getupvalue(f, i)
      if n == nil then break end
      if n == "PR" and type(v) == "table" then return v end
      local r = find(v, d + 1) if r then return r end
    end
  end
  -- OD_COUNT wraps wakeup / paint / event in Python: the Lua originals are kept as wakeup0 ...
  for _, k in ipairs({ "wakeup0", "paint0", "event0", "wakeup", "paint", "event" }) do local r = find(wt[k], 0) if r then return r end end
end''')
_ap = FakeAP({'Q_ENABLE': 1.0, 'AIRSPEED_CRUISE': 18.0, 'AIRSPEED_MIN': 12.0, 'TRIM_THROTTLE': 45.0,
              'THR_MAX': 100.0, 'ROLL_LIMIT_DEG': 45.0, 'PTCH_LIM_MAX_DEG': 20.0, 'STAB_PITCH_DOWN': 2.0,
              'ARSPD_USE': 1.0, 'ARMING_SKIPCHK': 512.0, 'Q_A_RAT_RLL_P': 0.135}, dup=True)
def _ap_push(t):
    if int(t['primId']) == 0x30: _ap.uplink(int(t['appId']), int(t['value']))
    return True
def _ap_pop():
    for tx in _ap.texts: send_text(tx, 4) if 'send_text' in globals() else None
    _ap.texts.clear()
    if not _ap.down: return None
    return L.table_from(list(_ap.down.pop(0)))
_old = (G._SPORTPUSH, G._POPMSPSPORT)
G._SPORTPUSH, G._POPMSPSPORT = _ap_push, _ap_pop
KEY = lambda k: wt['event'](widget, consts['EVT_KEY'], consts[k], 0, 0)
# plane mode 26 over S.Port / F.Port (1.1.2): RTL_ALT_HOME asked for, no PARAMS page and no mission download. Stratos
# has it: COURSE HOLD; another ArduPilot answers with a text (not shown): AUTOLAND; nothing answers: AUTOLAND after 6 s
if SPORT and not NATIVE:
    def _pop26():
        for _t in _ap.texts: text(_t, 4)
        _ap.texts.clear()
        return L.table_from(list(_ap.down.pop(0))) if _ap.down else None
    def _run26(n):
        got = []
        for _ in range(n):
            step(0.2)
            if not got or got[-1] != Tm.s.mode: got.append(Tm.s.mode)
        return got
    _mode0, _ap_up = st['mode'], G._SPORTPUSH
    G._POPMSPSPORT = _pop26
    for _who in ('Stratos', 'stock', 'silent'):
        Tm.s.stratos = None; st['mode'] = 5; hear(60); _reads = len(_ap.down)
        assert Tm.s.mode == 'FBWA', Tm.s.mode
        if _who == 'Stratos': _ap.p['RTL_ALT_HOME'] = 100.0
        else: _ap.p.pop('RTL_ALT_HOME', None)
        if _who == 'silent': G._SPORTPUSH = lambda t: True
        st['mode'] = 26; del played[:]
        _g = _run26(40); _w = 'COURSE HOLD' if _who == 'Stratos' else 'AUTOLAND'
        assert [_m for _m in _g if _m not in (None, 'FBWA')] == [_w] and Tm.s.stratos == (_who == 'Stratos'), (_who, _g, Tm.s.stratos)
        assert not any('RTL_ALT_HOME' in str(_m.text) for _m in Tm.s.msgs.values()), 'its own question is not for the message list'
        st['mode'] = 5; hear(10); st['mode'] = 26; _n26 = _run26(10)
        assert None not in _n26, ('known the second time', _who, _n26)
    _ap.p.pop('RTL_ALT_HOME', None); G._SPORTPUSH, G._POPMSPSPORT = _ap_up, _ap_pop
    Tm.s.stratos = None; st['mode'] = _mode0; hear(60)
    print('mode 26 over S.Port: COURSE HOLD on Stratos, AUTOLAND on stock ArduPilot OK')
assert widget.paramsPage == 0, 'params page off by default'
# OD_USER_LIST=1: "Params page" = User with params_example.txt as the pilot's params.txt (its @inav /
# @plane part is the built-in list): the same rows through P.UL
_ULE = os.environ.get('OD_USER_LIST') == '1'
if _ULE:
    _sh.copy(os.path.join(SRC, 'params_example.txt'), sd_path('/scripts/omnideck/params.txt'))
_PRfind = L.eval('''function(wt)
  local seen = {}
  local function find(f, d)
    if type(f) ~= "function" or seen[f] or d > 4 then return nil end
    seen[f] = true
    for i = 1, 300 do
      local n, v = debug.getupvalue(f, i)
      if n == nil then break end
      if n == "PR" and type(v) == "table" then return v end
      local r = find(v, d + 1) if r then return r end
    end
  end
  for _, k in ipairs({ "wakeup0", "paint0", "event0", "wakeup", "paint", "event" }) do local r = find(wt[k], 0) if r then return r end end
end''')
widget.paramsPage = 2 if _ULE else 1; widget.page = 2 if NATIVE else 3
wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
if NATIVE:
    # ---- INAV PARAMS page (X20 and X18 since 1.0.0c, INAV 9.1+ over MSPv2): read, save + EEPROM,
    # VTOL profiles, old INAV, in-flight lock from INAV's own status
    G._SPORTPUSH, G._POPMSPSPORT = _old            # the INAV MSP fake, not the ArduPilot one
    assert widget.page == 6, ('params page in the cycle for INAV', widget.page)
    # params.lua as ui.lua holds it (upvalue PR of one of the widget's functions, at any depth)
    _PRg = L.eval('''function(wt)
      local seen = {}
      local function find(f, d)
        if type(f) ~= "function" or seen[f] or d > 4 then return nil end
        seen[f] = true
        for i = 1, 300 do
          local n, v = debug.getupvalue(f, i)
          if n == nil then break end
          if n == "PR" and type(v) == "table" then return v end
          local r = find(v, d + 1) if r then return r end
        end
      end
      -- OD_COUNT wraps wakeup / paint / event in Python: the Lua originals are kept as wakeup0 ...
      for _, k in ipairs({ "wakeup0", "paint0", "event0", "wakeup", "paint", "event" }) do local r = find(wt[k], 0) if r then return r end end
    end''')
    # the Sensor check line (P.debug) at every step of INAV's start-up too: 1.0.0d stopped on the
    # variant / version / status steps, which carry no name (TX16S MK3 2026-11-25)
    _pr0 = None
    for _ in range(60):
        step(0.2)
        _pr0 = _pr0 or _PRg(wt)
        if _pr0 is not None: _pr0.debug()
    PRi = _PRg(wt)
    if _ULE and not _BF:
        assert PRi._list().user is not None and len(PRi._list()) == 62 and PRi.phase().startswith('Your list: params.txt @inav'), ('INAV list from params.txt @inav', PRi.phase())
        print('User list: params.txt @inav (62 rows) shown')
    if _BF:
        # ---- Betaflight PARAMS (bfplist.lua; tools/fake_bf.py). OD_FC=BF45 / BF2025 / BF2026 / BFOLD
        if _BF in ('BFOLD', 'BFNEW'):
            assert PRi.inav.variant == 'BTFL' and PRi.inav.state == 'bfold', ('old Betaflight refused', PRi.inav.state)
            render('bfparams_%s_%s.png' % (_BF[2:].lower(), tag), 6)
            assert not _FBF.sets, 'nothing written to an unsupported Betaflight'
            print('Betaflight PARAMS (Ethos): API %s gets the "needs 4.5 or 2025.12 to 2026.12" screen OK' % PRi.inav.bfapi)
        else:
            _api = {'BF2025': 47, 'BF2026': 48, 'BF2612': 49}.get(_BF, 46)
            assert PRi.inav.variant == 'BTFL' and PRi.inav.state == 'ready', ('Betaflight detected', PRi.inav.state)
            assert PRi.inav.ver == {46: '4.5.5', 47: '2025.12.5', 48: '2026.6.2', 49: '2026.12.2'}[_api], PRi.inav.ver
            _w = 'max' if _api >= 47 else 'min'
            BF_TABS = [('SLIDERS', ['simplified_pids_mode', 'simplified_master_multiplier', 'simplified_pi_gain', 'simplified_d_gain',
                                    'simplified_feedforward_gain', 'simplified_d%s_gain' % ('_max' if _api >= 47 else 'max'), 'simplified_i_gain',
                                    'simplified_pitch_d_gain', 'simplified_pitch_pi_gain', 'simplified_gyro_filter',
                                    'simplified_gyro_filter_multiplier', 'simplified_dterm_filter', 'simplified_dterm_filter_multiplier']),
                       ('PID', ['p_roll', 'i_roll', 'd_roll', 'p_pitch', 'i_pitch', 'd_pitch', 'p_yaw', 'i_yaw', 'd_yaw']),
                       ('FF D', ['f_roll', 'f_pitch', 'f_yaw'] + ['d_%s_%s' % (_w, a) for a in ('roll', 'pitch', 'yaw')] + ['d_max_gain', 'feedforward_transition', 'feedforward_averaging', 'feedforward_smooth_factor',
                                'feedforward_jitter_factor', 'feedforward_boost', 'feedforward_max_rate_limit']),
                       ('TUNE', ['anti_gravity_gain', 'iterm_relax_cutoff', 'tpa_mode', 'tpa_rate', 'tpa_breakpoint',
                                 'throttle_boost', 'dyn_idle_min_rpm', 'motor_output_limit', 'vbat_sag_compensation',
                                 'thrust_linear', 'angle_limit']),
                       ('RATES', ['roll_rc_rate', 'roll_srate', 'roll_expo', 'pitch_rc_rate', 'pitch_srate', 'pitch_expo',
                                  'yaw_rc_rate', 'yaw_srate', 'yaw_expo', 'thr_mid', 'thr_expo',
                                  'throttle_limit_type', 'throttle_limit_percent']),
                       ('FILTERS', ['gyro_lpf1_dyn_min_hz', 'gyro_lpf1_dyn_max_hz', 'gyro_lpf2_static_hz', 'dterm_lpf1_dyn_min_hz',
                                    'dterm_lpf1_dyn_max_hz', 'dterm_lpf2_static_hz', 'dyn_notch_count', 'dyn_notch_q',
                                    'dyn_notch_min_hz', 'dyn_notch_max_hz', 'rpm_filter_harmonics', 'rpm_filter_min_hz'])]
            def _pr(): return _PRg(wt)
            def _bv(n): p = _pr(); return p.valueOf(n) if p else None
            def _bwait(n, k=150):
                for _ in range(k):
                    if _bv(n) is not None: return
                    step(0.2)
            def _bgoto(name):
                t = [i for i, (g, rs) in enumerate(BF_TABS) if name in rs][0]
                r = BF_TABS[t][1].index(name)
                KEY('KEY_RTN_BREAK'); KEY('KEY_RTN_BREAK')
                widget.page = 6
                for _ in range(20): KEY('KEY_ROTARY_LEFT')
                for _ in range(t): KEY('KEY_ROTARY_RIGHT')
                KEY('KEY_ENTER_BREAK')
                for _ in range(r): KEY('KEY_ROTARY_RIGHT')
                _bwait(name)
                for _ in range(5): step(0.2)
            def _bsave(name, steps):
                _bgoto(name)
                KEY('KEY_ENTER_BREAK')
                for _ in range(5): step(0.2)
                for _ in range(abs(steps)): KEY('KEY_ROTARY_RIGHT' if steps > 0 else 'KEY_ROTARY_LEFT')
                n0, s0 = len(_FBF.sets), _FBF.stores
                KEY('KEY_ENTER_BREAK')
                for _ in range(60): step(0.2)
                assert _pr().phase() == 'Saved, verified and stored', (name, _pr().phase())
                assert _FBF.stores == s0 + 1, (name, 'EEPROM once', _FBF.stores - s0)
                return _FBF.sets[n0:]
            from fake_bf import PID, ADV, RC, FIL, SIM, get as _get
            _bwait('simplified_master_multiplier')   # the page opens on SLIDERS
            _bgoto('p_roll')
            assert [_bv(n) for n in ('p_roll', 'i_roll', 'd_roll', 'd_yaw')] == [45, 80, 40, 0], [_bv(n) for n in ('p_roll', 'i_roll', 'd_roll')]
            render('bfparams_pid_%s.png' % tag, 6)
            s = _bsave('p_roll', 2)
            assert _FBF.value(PID, 0) == 47 and s == [(202, 15)], ('PID', _FBF.value(PID, 0), s)
            adv0 = list(_FBF.block(ADV))
            s = _bsave('f_pitch', 3)
            a = _FBF.block(ADV)
            assert _FBF.value(ADV, 34, 2) == 128 and s == [(95, 39)] and a[:34] == adv0[:34] and a[36:] == adv0[36:], ('FF', s)
            _bwait('d_%s_roll' % _w)
            assert _bv('d_%s_roll' % _w) == 30, ('D %s roll' % _w, _bv('d_%s_roll' % _w))
            s = _bsave('roll_rc_rate', 1)
            assert _bv('roll_srate') == 670 and _FBF.value(RC, 0) == 8 and _FBF.value(RC, 12) == 7 and s == [(204, 14)], ('rates', _FBF.block(RC), s)
            render('bfparams_rates_%s.png' % tag, 6)
            # 3b the rows added for 1.0.0f (TUNE tab, FF details, throttle limit): one field each, the
            # SET cut at the end of that field's group, nothing else in the block changes
            adv1, rc1 = list(_FBF.block(ADV)), list(_FBF.block(RC))
            _bwait('tpa_breakpoint')
            got = [_bv(n) for n in ('anti_gravity_gain', 'tpa_rate', 'tpa_breakpoint', 'dyn_idle_min_rpm', 'angle_limit')]
            assert got == [80, 65, 1350, 3000, 60], ('TUNE reads', got)
            _bgoto('anti_gravity_gain')
            for _ in range(10): step(0.2)
            render('bfparams_tunelist_%s.png' % tag, 6)   # the TUNE group, all read (README screen)
            s = _bsave('anti_gravity_gain', 1)
            assert _FBF.value(ADV, 21, 2) == 85 and s == [(95, 23)], ('anti gravity', _FBF.value(ADV, 21, 2), s)
            s = _bsave('tpa_breakpoint', 2)
            assert _FBF.value(ADV, 59, 2) == 1370 and s == [(95, 61)], ('TPA breakpoint', _FBF.value(ADV, 59, 2), s)
            s = _bsave('tpa_mode', 1)
            assert _FBF.value(ADV, 57) == 1 and s == [(95, 61)], ('TPA mode PD -> D', _FBF.value(ADV, 57), s)
            s = _bsave('dyn_idle_min_rpm', 1)
            assert _FBF.value(ADV, 49) == 31 and s == [(95, 50)], ('dyn idle 3000 -> 3100 rpm', _FBF.value(ADV, 49), s)
            s = _bsave('feedforward_smooth_factor', -1)
            assert _FBF.value(ADV, 51) == 24 and s == [(95, 57)], ('FF smoothing', _FBF.value(ADV, 51), s)
            a = _FBF.block(ADV)
            assert [i for i in range(len(a)) if a[i] != adv1[i]] == [21, 49, 51, 57, 59], ('only those bytes', a, adv1)
            s = _bsave('throttle_limit_type', 2)
            r = _FBF.block(RC)
            assert _FBF.value(RC, 14) == 2 and s == [(204, 16)], ('throttle limit CLIP', _FBF.value(RC, 14), s)
            assert [i for i in range(len(r)) if r[i] != rc1[i]] == [14], ('only the limit type', r, rc1)
            render('bfparams_tune_%s.png' % tag, 6)
            fil0 = list(_FBF.block(FIL))
            s = _bsave('dyn_notch_max_hz', 1)
            f = _FBF.block(FIL)
            assert _get(f, 45, 2) == 610 and s == [(93, 47)] and _get(f, 20, 2) == 250 and f[:45] == fil0[:45] and f[47:] == fil0[47:], ('filters', s)
            render('bfparams_filters_%s.png' % tag, 6)
            # SLIDERS: master multiplier 1.00 -> 1.10, the whole 53-byte block back (MSP 141), and the
            # PIDs Betaflight works out from it are read again (fake: P = base x master x P&I)
            _bwait('simplified_master_multiplier')
            assert _bv('simplified_master_multiplier') == 1.0 and _bv('simplified_pids_mode') == 2, ('sliders read', _bv('simplified_master_multiplier'))
            _bgoto('simplified_dterm_filter_multiplier'); render('bfparams_sliders_%s.png' % tag, 6)
            s = _bsave('simplified_master_multiplier', 2)
            assert _FBF.value(SIM, 1) == 110 and s == [(141, 53)], ('master slider', _FBF.value(SIM, 1), s)
            _bgoto('p_roll'); _bwait('p_roll')
            assert _bv('p_roll') == 50 and _bv('p_pitch') == 52, ('PIDs read again after the slider', _bv('p_roll'), _bv('p_pitch'))
            _FBF.armed = True; st['armed'] = False
            _bgoto('i_pitch')
            for _ in range(20): step(0.2)
            assert _pr().inav.armed is True, _pr().inav.armed
            KEY('KEY_ENTER_BREAK')
            for _ in range(5): step(0.2)
            KEY('KEY_ROTARY_RIGHT')
            assert _pr().phase() == 'Armed: view only', _pr().phase()
            n0 = len(_FBF.sets)
            KEY('KEY_ENTER_BREAK')
            for _ in range(20): step(0.2)
            assert len(_FBF.sets) == n0, 'nothing set while armed'
            KEY('KEY_RTN_BREAK')
            _FBF.armed = False
            _FBF.pid_prof = 2
            for _ in range(40): step(0.2)
            _bgoto('p_roll')
            assert _pr().inav.profile == 2 and _bv('p_roll') == 47, ('profile 3', _pr().inav.profile, _bv('p_roll'))
            assert 'PID profile 3' in _pr().inavLine(), _pr().inavLine()
            print('Betaflight %s PARAMS (Ethos): detect, PID / FF / D %s / rates / filters saved + verified + stored with only their '
                  'group sent, armed lock, profile switch re-read OK' % (_pr().inav.ver, _w))
    elif INAV_SILENT:
        for _ in range(200): step(0.2)
        render('iparams_silent_%s.png' % tag, 6)
        print('INAV silent (stock mLRS): no-answer screen rendered')
    elif INAV_VER[0] < 9 and (not INAV_UART or INAV_VER[0] < 7):
        assert PRi.inav.state == 'old', ('INAV 8: page says it needs 9.1', PRi.inav.state)
        render('iparams_old_%s.png' % tag, 6)
        assert not [c for c in msp_log['req'] if c in (0x1003, 0x1004, 0x1007)] or not INAV_UART, 'no setting asked for'
        _why, _more = PRi._blocked(getV(wt, 'T').s)
        assert _why == ('Parameters need INAV 7 or later' if INAV_UART else 'Parameters need INAV 9.1 or later on this link'), _why
        assert all(len(x) <= 60 for x in _more.split('\n')) and ('mspX' in _more) == (not INAV_UART), _more
        print('INAV %d: "%s" OK' % (INAV_VER[0], _why))
        sys.exit(0)   # (the PARAMS / TOOLS checks below need rows)
    elif INAV_VER[:2] == [9, 0] and not INAV_UART:
        assert PRi.inav.state == 'buggy', ('INAV 9.0: page says it needs 9.1', PRi.inav.state)
        render('iparams_90_%s.png' % tag, 6)
        _why, _more = PRi._blocked(getV(wt, 'T').s)
        assert _why == 'Parameters need INAV 9.1 or later on this link' and 'arrive empty' in _more, (_why, _more)
        print('INAV 9.0: "%s" (empty setting replies) OK' % _why)
        sys.exit(0)
    elif INAV_SAFE_BUG:
        for _ in range(60): step(0.2)
        assert PRi.inav.state == 'ready'
        _nv = [PRi.valueOf(n) for n in ('max_angle_inclination_rll', 'max_angle_inclination_pit', 'roll_rate')]
        assert all(v is False for v in _nv), ('short replies -> n/a, never 0', _nv)
        assert PRi.stats.bad > 0
        render('iparams_short_%s.png' % tag, 6)
        print('INAV short setting replies: n/a (bad %d), no made-up 0 OK' % PRi.stats.bad)
    else:
        assert PRi.inav.state == 'ready' and PRi.inav.ver == '%d.%d.0' % tuple(INAV_VER[:2]), ('INAV detected', PRi.inav.state, PRi.inav.ver)
        _path = PRi.debugCore()
        if not SPORT:
            assert ('MSP bridge' if MLRS_BRIDGE else 'MSP native') in _path, ('MSP path picked', _path)
            print('INAV MSP path: %s OK' % ('mLRS bridge' if MLRS_BRIDGE else 'native CRSF'))
        assert PRi.inav.plat == 'AIRPLANE', ('platform read first', PRi.inav.plat)
        _v = lambda n: PRi.valueOf(n)
        assert abs(_v('max_angle_inclination_rll') - 45) < 1e-6 and abs(_v('fw_level_pitch_trim') - 1.5) < 1e-5, 'FLIGHT read and scaled'
        assert _v('roll_rate') == 180, ('roll_rate x10 deg/s', _v('roll_rate'))
        render('iparams_%s.png' % tag, 6)
        _ip = os.path.join(SRC, 'x20', 'iplist.lua')
        def _igoto(name):
            import re as _re2
            tabs, rows = [], {}
            for _l in open(_ip, encoding='utf-8'):
                m = _re2.match(r'\s*\{ "([^"]+)", "([a-z0-9_]+)"', _l)
                if not m: continue
                if m.group(1) not in rows: tabs.append(m.group(1)); rows[m.group(1)] = []
                rows[m.group(1)].append(m.group(2))
            for t in tabs:
                if name in rows[t]: ti, ri = tabs.index(t), rows[t].index(name)
            KEY('KEY_RTN_BREAK'); KEY('KEY_RTN_BREAK')
            widget.page = 6
            for _ in range(20): KEY('KEY_ROTARY_LEFT')
            for _ in range(ti): KEY('KEY_ROTARY_RIGHT')
            KEY('KEY_ENTER_BREAK')
            for _ in range(ri): KEY('KEY_ROTARY_RIGHT')
        # NAV THR: cruise throttle 1400 + 2 wheel steps, saved, read back, stored. Steps: 10 us on
        # every radio (2026-11-28: the X18's 1 us of 2026-11-25 dropped, its big buttons now show
        # the real ten-step jump, +100)
        _want = 1420
        _igoto('nav_fw_cruise_thr')
        for _ in range(60): step(0.2)
        assert _v('nav_fw_cruise_thr') == 1400, ('cruise thr read', _v('nav_fw_cruise_thr'))
        KEY('KEY_ENTER_BREAK'); 
        for _ in range(10): step(0.2)
        KEY('KEY_ROTARY_RIGHT'); KEY('KEY_ROTARY_RIGHT')
        _st0 = INAV_STORES[0]
        KEY('KEY_ENTER_BREAK')
        for _ in range(40): step(0.2)
        assert INAV_SET['nav_fw_cruise_thr']['v'] == _want, ('INAV got %d' % _want, INAV_SET['nav_fw_cruise_thr']['v'])
        assert INAV_STORES[0] == _st0 + 1, ('EEPROM written once after the save', INAV_STORES[0] - _st0)
        assert PRi.phase() == 'Saved, verified and stored', PRi.phase()
        render('iparams_saved_%s.png' % tag, 6)
        KEY('KEY_RTN_BREAK')
        # a lookup setting: INAV's own names, saved by index
        _igoto('nav_rth_alt_mode')
        for _ in range(40): step(0.2)
        KEY('KEY_ENTER_BREAK')
        for _ in range(10): step(0.2)
        KEY('KEY_ROTARY_LEFT')
        render('iparams_lookup_%s.png' % tag, 6)
        KEY('KEY_ENTER_BREAK')
        for _ in range(40): step(0.2)
        assert INAV_SET['nav_rth_alt_mode']['v'] == 3, ('AT_LEAST -> MAX (index 3)', INAV_SET['nav_rth_alt_mode']['v'])
        KEY('KEY_RTN_BREAK')
        # VTOL, fixed-wing profile active: hover PIDs are locked; FW PIDs read profile 1
        _igoto('mc_p_roll')
        for _ in range(60): step(0.2)
        KEY('KEY_ENTER_BREAK')
        for _ in range(20): step(0.2)
        assert 'multirotor' in PRi.phase(), ('hover PID locked in plane mode', PRi.phase())
        render('iparams_mclock_%s.png' % tag, 6)
        KEY('KEY_RTN_BREAK'); KEY('KEY_RTN_BREAK')
        # the VTOL switch: mixer + control profile 2 (MULTIROTOR); the hover tune is read again
        INAV_PROF['ctl'], INAV_PROF['mix'] = 1, 1
        _igoto('mc_p_roll')
        for _ in range(80): step(0.2)
        KEY('KEY_ENTER_BREAK')
        for _ in range(40): step(0.2)
        assert PRi.inav.plat == 'MULTIROTOR' and PRi.inav.profile == 1, ('platform / profile followed the switch', PRi.inav.plat, PRi.inav.profile)
        assert _v('mc_p_roll') == 40, ('hover P from profile 2', _v('mc_p_roll'))
        # armed, "Gains and trim": a hover gain changed in flight is set now, stored after the disarm
        widget.flightEdit = 1
        INAV_ARMED[0] = True; st['armed'] = True
        _sumAuto0 = widget.sumAuto; widget.sumAuto = 0
        for _ in range(5): step(0.2)
        widget.page = 6
        _st0 = INAV_STORES[0]
        KEY('KEY_ROTARY_RIGHT')
        KEY('KEY_ENTER_BREAK')
        for _ in range(40): step(0.2)
        assert INAV_SET['mc_p_roll']['v'][1] == 41, ('in-flight set on profile 2', INAV_SET['mc_p_roll']['v'])
        assert INAV_STORES[0] == _st0 and PRi.inav.dirty, 'not stored while armed'
        render('iparams_inflight_%s.png' % tag, 6)
        KEY('KEY_RTN_BREAK'); KEY('KEY_RTN_BREAK')
        widget.page = 1                                   # off the page: still stored after the disarm
        INAV_ARMED[0] = False; st['armed'] = False
        for _ in range(60): step(0.2)
        assert INAV_STORES[0] == _st0 + 1 and not PRi.inav.dirty, ('stored after the disarm, page left', INAV_STORES[0] - _st0, PRi.inav.dirty)
        widget.flightEdit = 0
        # INAV armed while the radio's flight mode sensor reads disarmed (X20S + ELRS, 2026-11-24):
        # "Edit in flight" Off -> view only, from INAV's own status
        INAV_ARMED[0] = True; st['armed'] = False
        widget.page = 6
        for _ in range(30): step(0.2)
        PRi = _PRg(wt)                                    # the module was unloaded off the page
        assert PRi.inav.armed is True, ('INAV status read as armed', PRi.inav.armed)
        _before = INAV_SET['mc_p_roll']['v'][1]
        _igoto('mc_p_roll')
        for _ in range(60): step(0.2)
        KEY('KEY_ENTER_BREAK')
        for _ in range(20): step(0.2)
        KEY('KEY_ROTARY_RIGHT')
        assert PRi.phase() == 'Armed: view only', ('locked from INAV status', PRi.phase())
        KEY('KEY_ENTER_BREAK')
        for _ in range(20): step(0.2)
        assert INAV_SET['mc_p_roll']['v'][1] == _before, 'nothing set while INAV is armed'
        render('iparams_inavarmed_%s.png' % tag, 6)
        # "Gains and trim" On, radio still reads disarmed: set now, the refused EEPROM write waits
        widget.flightEdit = 1
        _st0 = INAV_STORES[0]
        KEY('KEY_ENTER_BREAK')
        for _ in range(20): step(0.2)
        KEY('KEY_ROTARY_RIGHT')
        KEY('KEY_ENTER_BREAK')
        for _ in range(40): step(0.2)
        assert INAV_SET['mc_p_roll']['v'][1] == _before + 1, ('in-flight set', INAV_SET['mc_p_roll']['v'])
        for _ in range(40): step(0.2)
        assert INAV_STORES[0] == _st0 and PRi.inav.dirty, ('not stored while INAV is armed', INAV_STORES[0] - _st0, PRi.inav.dirty)
        KEY('KEY_RTN_BREAK'); KEY('KEY_RTN_BREAK')
        widget.page = 1
        INAV_ARMED[0] = False
        for _ in range(60): step(0.2)
        assert INAV_STORES[0] == _st0 + 1 and not PRi.inav.dirty, ('stored once INAV says disarmed', INAV_STORES[0] - _st0, PRi.inav.dirty)
        widget.sumAuto, widget.flightEdit = _sumAuto0, 0
        print('INAV params: read/scale, save+verify+EEPROM, lookup names, VTOL profile lock + switch, in-flight set stored at disarm, INAV-status arming lock OK')
    widget.page = 1
    G._SPORTPUSH, G._POPMSPSPORT = _ap_push, _ap_pop
else:
    assert widget.page == 6, 'params page in the cycle for ArduPilot: %s' % widget.page
    _gets = [0]
    _orig_crsf = G.crsf
    G.crsf = L.eval('function(c, count) return { getSensor = function(...) count() return c.getSensor(...) end } end')(_orig_crsf, lambda: _gets.__setitem__(0, _gets[0] + 1))
    for _ in range(40): step(0.2)
    G.crsf = _orig_crsf
    if _ULE and SPORT:   # (CRSF here = an FC that doesn't answer: no list is read)
        _pu = _PRfind(wt)
        assert _pu is not None and _pu._list().user is not None and len(_pu._list()) == 77, ('plane list from params.txt @plane', _pu and _pu.phase())
        print('User list: params.txt @plane (77 rows) shown')
        _pu = None   # (no hold on the module here: the page's unload after 10 s is checked below)
    if not SPORT:
        assert _gets[0] == 0, 'params page over CRSF made %d CRSF sensor(s) of its own' % _gets[0]
        print('params page over CRSF: no second CRSF sensor (sends through telem.lua) OK')
    render('params_%s.png' % tag, 6)
    if NEWNAV:
        for _ in range(_plist_pos('TECS_CLMB_MAX', True, _PL)[0]): KEY('KEY_ROTARY_RIGHT')
        step(0.2)
        render('params_tabhi_%s.png' % tag, 6)       # TECS highlighted, FLIGHT still open
        KEY('KEY_ENTER_BREAK')
        for _ in range(30): step(0.2)
        for _ in range(20): KEY('KEY_ROTARY_RIGHT')   # stops at the last TECS row
        step(0.2)
        render('params_tecs_%s.png' % tag, 6)
        wt['event'](widget, consts['EVT_TOUCH'], consts['TOUCH_START'], W // 2, 4)   # the top bar: no button there
        wt['event'](widget, consts['EVT_TOUCH'], consts['TOUCH_END'], W // 2, 4)
        if SPORT:
            assert widget.page == 6, ('a tap off the buttons keeps the params page', widget.page)
        else:   # CRSF here = the FC doesn't answer: that screen has no buttons, a tap still turns the page
            assert widget.page == 1, ('a tap on the doesnt-answer screen turns the page', widget.page)
            widget.page = 6
        KEY('KEY_RTN_BREAK')                          # rows -> tab column
    if SPORT:
        _armed0, _sum0 = st['armed'], widget.sumAuto
        widget.sumAuto = 0     # no flight summary on the disarm below (the sim never draws it, so it keeps opening)
        st['armed'] = True; step(0.2)
        _goto('AIRSPEED_CRUISE', True)
        for _ in range(40): step(0.2)   # the selected row is read first
        wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
        for _ in range(5): step(0.2)
        for _ in range(4): KEY('KEY_ROTARY_RIGHT')
        render('params_armed_%s.png' % tag, 6)
        wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
        for _ in range(5): step(0.2)
        assert _ap.sets == 0, 'armed: nothing written'
        st['armed'] = False
        for _ in range(3): step(0.2)
        widget.page = 6        # the disarm opened the flight summary (summary on disarm)
        wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
        for _ in range(5): step(0.2)
        for _ in range(4): KEY('KEY_ROTARY_RIGHT')
        render('params_edit_%s.png' % tag, 6)
        wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
        for _ in range(10): step(0.2)
        assert abs(_ap.p['AIRSPEED_CRUISE'] - 20.0) < 1e-6, ('saved', _ap.p['AIRSPEED_CRUISE'])
        render('params_saved_%s.png' % tag, 6)
        # leaving the page with a change not saved drops it (user 2026-11-27)
        if _PRx(wt).editing(): KEY('KEY_RTN_BREAK')
        for _ in range(3): step(0.2)
        wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)   # editor again
        for _ in range(5): step(0.2)
        for _ in range(2): KEY('KEY_ROTARY_RIGHT')
        assert _PRx(wt).editing() and abs(_PRx(wt)._draft()[0] - 21.0) < 1e-6, ('draft 21', _PRx(wt)._draft()[0])
        widget.page = 1
        for _ in range(3): step(0.2)
        widget.page = 6
        for _ in range(3): step(0.2)
        assert not _PRx(wt).editing(), 'editor closed after the page was left'
        assert abs(_ap.p['AIRSPEED_CRUISE'] - 20.0) < 1e-6, ('nothing saved', _ap.p['AIRSPEED_CRUISE'])
        print('Ethos PARAMS: unsaved edit dropped on leaving the page OK')
        # (re-entered: nothing picked, so no RTN here, it would turn to the previous page; _goto's wheel picks the group)
        _goto('ARMING_SKIPCHK', True)
        for _ in range(10): step(0.2)
        wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
        for _ in range(5): step(0.2)
        render('params_skipchk_%s.png' % tag, 6)
        for _ in range(3): KEY('KEY_ROTARY_LEFT')          # cursor 1 -> Save -> Back -> All off
        KEY('KEY_ENTER_BREAK')                             # All off
        render('params_skipchk_alloff_%s.png' % tag, 6)
        for _ in range(2): KEY('KEY_ROTARY_RIGHT')         # -> Save
        KEY('KEY_ENTER_BREAK')
        for _ in range(10): step(0.2)
        assert abs(_ap.p['ARMING_SKIPCHK'] - -1.0) < 1e-6, ('All off saves -1', _ap.p['ARMING_SKIPCHK'])
        print('ARMING_SKIPCHK All off: -1 saved and verified')
        KEY('KEY_RTN_BREAK'); KEY('KEY_RTN_BREAK')
        for _ in range(60): step(0.2)                         # the rest, Q rows included (Q_ENABLE 1)
        render('params_q_%s.png' % tag, 6, )
        st['armed'], widget.sumAuto = _armed0, _sum0
        for _ in range(3): step(0.2)
        print('params page S.Port: armed view-only, read, edit, save verified OK')
    if not NATIVE: widget.page = 6   # (the re-arm above can open the flight summary first)
    _pg0 = widget.page
    # RTN steps out (groups -> nothing picked), then goes to the page before (user 2026-12-12)
    _w6 = widget.page; UIm_prev(widget); _want = widget.page; widget.page = _w6
    for _ in range(4):
        if widget.page != _w6: break
        _r = wt['event'](widget, consts['EVT_KEY'], consts['KEY_RTN_BREAK'], 0, 0)
    assert widget.page == _want and _want != _w6, ('RTN with nothing picked: the page before', _pg0, widget.page, _want)
    widget.page = 1; step(0.2)   # (the main page: TOOLS would keep the PARAMS code loaded)
    if widget.apMission != 1:
        # the PARAMS code leaves memory 10 s after the page is left, and comes back when opened
        _mem = lambda: L.eval('function() collectgarbage("collect") return collectgarbage("count") end')()
        _m_open = _mem()
        for _ in range(25): step(0.2)          # 5 s on the main page: still loaded
        _m5 = _mem()
        for _ in range(35): step(0.2)          # past 10 s: unloaded
        _m12 = _mem()
        assert _m_open - _m12 > 100, ('params unloaded after 10 s', round(_m_open), round(_m5), round(_m12))
        assert _m_open - _m5 < 50, ('params kept for 10 s', round(_m_open), round(_m5))
        widget.page = 6
        for _ in range(25): step(0.2)
        render('params_reopen_%s.png' % tag, 6)
        print('params page: freed %d KB 10 s after leaving (%d -> %d KB), reopens OK' % (_m_open - _m12, _m_open, _m12))
        widget.page = 1
# ---- ArduPilot mission download + editor: editor on the X20 family only (X18: none)
if SPORT and not NATIVE:
    _ap.mission = [(16, 0, 0.0, 0.0, 0.0, 0.0, 0.0), (22, 3, st['lat'] + 0.001, st['lon'] + 0.001, 40.0, 0.0, 0.0)]
    for _i in range(4):
        _ap.mission.append((16, 3, st['lat'] + 0.003 * (_i + 1), st['lon'] + 0.002 * (_i % 2) - 0.001, 60.0, 0.0, 0.0))
    _ap.mission.append((21, 3, st['lat'] - 0.001, st['lon'], 0.0, 0.0, 0.0))
    if os.environ.get('OD_WPFILE'):   # a QGC WPL 110 file instead (item 0 = home)
        _ap.mission = []
        for _ln in open(os.environ['OD_WPFILE'], encoding='utf-8').read().splitlines()[1:]:
            _f = _ln.split('	')
            if len(_f) >= 12:
                _ap.mission.append((int(_f[3]), int(_f[2]), float(_f[8]), float(_f[9]), float(_f[10]), float(_f[4]), float(_f[6]), float(_f[5])))
        print('  mission from', os.environ['OD_WPFILE'], len(_ap.mission), 'items')
    _ap.mstamp += 1000
    widget.apMission, widget.page, widget.sumAuto = 1, 2, 0
    for _ in range(30): step(0.2)
    render('map_apmission_%s.png' % tag, 2)
    if os.environ.get('OD_PROFILE'):
        # where the instructions go with the mission downloaded: main page, then map page,
        # flying the circle, 30 s each (sampled every 25 instructions)
        import statistics
        PAINT[0] = True
        st['armed'] = True
        for _pg in (1, 2):
            widget.page = _pg
            for _ in range(10): step(0.2)
            CNT.clear(); DIST.clear(); WORST.clear()
            L.execute('PROF = {} PROF_ON = true')
            _calls = {'paint': [], 'wakeup': []}
            _old_counted = {}
            _nsteps = int(os.environ.get('OD_PROFILE_STEPS', '60'))
            _win = []
            for _k in range(_nsteps):
                _before = {k: len(v) for k, v in DIST.items()}
                step(0.2)
                if _k % 25 == 24:   # every 5 s of flight: the worst call in that window
                    _win.append({k: max(v[-100:]) for k, v in DIST.items()})
            print('   per 5 s window (worst call):'); [print('     t=%3ds %s' % ((i + 1) * 5, w)) for i, w in enumerate(_win)]
            L.execute('PROF_ON = false')
            prof = L.eval('PROF')
            items = sorted(((str(k), int(v)) for k, v in prof.items()), key=lambda kv: -kv[1])
            tot = sum(v for _, v in items)
            print('==== page %d: worst per call %s, sampled total %d' % (_pg, {k: v for k, v in CNT.items()}, tot))
            for k, v in DIST.items():
                v2 = sorted(v); print('   %s: calls %d median %d p95 %d max %d' % (k, len(v2), v2[len(v2)//2], v2[int(len(v2)*0.95)], v2[-1]))
            for k, (n, lines) in WORST.items():
                print('   -- worst %s (%d):' % (k, n)); [print('        %6d %s' % (c, l)) for l, c in lines[:18]]
            DIST.clear(); WORST.clear()
            for k, v in items[:30]: print('   %6d %5.1f%%  %s' % (v, 100.0 * v / tot, k))
        raise SystemExit(0)
    TE = consts['EVT_TOUCH']
    def _tap(x, y):
        wt['event'](widget, TE, consts['TOUCH_START'], int(x), int(y))
        wt['event'](widget, TE, consts['TOUCH_END'], int(x), int(y))
    eb = widget.editBtn
    if W <= 480:
        assert not eb, 'X18: no EDIT button (mission editor is X20 / TX16S only)'
        assert not os.path.exists(os.path.join(SRC, 'x18', 'medit.lua')), 'X18 copy carries no editor'
        print('X18: mission download yes, editor none OK')
    else:
        assert eb, 'X20: EDIT button on the map page'
        _tap(eb.x + eb.w / 2, eb.y + eb.h / 2)
        _getE = L.execute('''return function(W) for i = 1, 300 do local n, v = debug.getupvalue(W.event0 or W.event, i)
            if n == nil then break end if n == 'ED' then return v end end end''')
        ED = _getE(wt)
        assert ED and ED.active, 'X20: EDIT opens the editor'
        cv = Canvas(); wt['paint'](widget)
        d0 = ED._draft()[0]; n0 = len(d0)
        _tap(W * 0.72, H * 0.40)
        d1, s1 = ED._draft()[0], ED._draft()[1]
        assert len(d1) == n0 + 1 and d1[s1].alt == 60, ('X20: tap adds a waypoint at 60 m', len(d1), d1[s1].alt)
        cv = Canvas(); wt['paint'](widget)
        bl = ED._boxes(); bx = {str(bl[i].k): bl[i] for i in range(1, len(bl) + 1)}
        def _btn(k): b = bx[k]; _tap(b.x + b.w / 2, b.y + b.h / 2)
        _btn('+'); assert ED._draft()[0][s1].alt == 61, ('X20: + = altitude +1 m', ED._draft()[0][s1].alt)
        _btn('-'); assert ED._draft()[0][s1].alt == 60, ('X20: - = altitude -1 m', ED._draft()[0][s1].alt)
        _btn('Type')
        assert ED._draft()[0][ED._draft()[1]].cmd == 17, 'X20: Type -> LOITER UNLIM'
        _btn('Type'); _btn('Type'); _btn('Type'); _btn('+')
        d2, s2 = ED._draft()[0], ED._draft()[1]
        assert d2[s2].cmd == 21, ('X20: Type x4 -> Land', d2[s2].cmd)
        # a point far above the map: its legs must stop at the map edge, not cross the top bar
        # (X20S 2026-11-15: route lines over DISARMED / the info line)
        _bar = int(H * 0.09)
        cv = Canvas(); wt['paint'](widget); _top0 = cv.img.crop((0, 0, W, _bar)).tobytes()
        _lat0 = d2[s2].lat; d2[s2].lat = _lat0 + 0.02
        cv = Canvas(); wt['paint'](widget); _top1 = cv.img.crop((0, 0, W, _bar)).tobytes()
        render('medit_offmap_%s.png' % tag, 2)
        d2[s2].lat = _lat0
        assert _top0 == _top1, 'X20 editor: a leg to a point off the map is drawn over the top bar'
        print('X20 mission editor: route clipped to the map (point 2 km off the top) OK')
        render('medit_%s.png' % tag, 2)
        _btn('Send')
        for _ in range(40): step(0.2)
        assert len(_ap.mission) == len(d2) + 1 and _ap.mission[s2][0] == 21, ('X20: the aircraft holds the edited mission', len(_ap.mission))
        render('medit_sent_%s.png' % tag, 2)
        cv = Canvas(); wt['paint'](widget)
        bl = ED._boxes(); bx = {str(bl[i].k): bl[i] for i in range(1, len(bl) + 1)}
        _btn('Done')
        assert not ED.active and widget.page == 2, 'X20: Done leaves the editor'
        print('X20 mission editor: EDIT, add, +1 m / -1 m, Type, Send (written + verified), Done OK')
        # 1.1.1m: an open editor stays open while Betaflight / INAV over MAVLink is only a guess
        # (genGuess: it can be an ArduPilot) and closes once it is known
        cv = Canvas(); wt['paint'](widget)
        eb = widget.editBtn
        _tap(eb.x + eb.w / 2, eb.y + eb.h / 2)
        assert ED.active, 'X20: EDIT opens the editor again'
        Tm.s.mavFc, Tm.s.genGuess = 'INAV', True
        step(0.2)
        assert ED.active, 'X20: only a guess, the editor stays open'
        Tm.s.mavFc, Tm.s.genGuess = 'Betaflight', None
        step(0.2)
        assert not ED.active, 'X20: Betaflight over MAVLink closes the editor'
        Tm.s.mavFc = None
        print('X20 mission editor: open through a guess, closed by Betaflight over MAVLink OK')
    widget.apMission = 0
    step(0.2)
# ---- PX4 PARAMS over the mLRS bridge (OD_PX4=copter|plane|vtol, CRSF): mLRS sends its passthrough
# plus the aircraft's MAVLink in bridge frames; tools/fake_px4.py answers as PX4 1.17. px4.lua and the
# list load only now (the ArduPilot part above never loads them); every tab read, an option saved as
# INT32, and the page's memory freed after leaving (X18 / smaller radios are short of Lua memory)
_PX4 = os.environ.get('OD_PX4', '')
if _PX4 and not SPORT and not NATIVE:
    from fake_px4 import FakePX4
    _px = FakePX4({'copter': 2, 'plane': 1, 'vtol': 22}[_PX4])
    _pxq, _pxt = [], [-1.0]
    _pl = lambda t: [int(t[k]) for k in range(1, len(t) + 1)]
    def _pxpush(cmd, data):
        if int(cmd) in (0x81, 0xAA): _px.from_radio(int(cmd), _pl(data))
        return True
    def _pxpop():
        if sim_time[0] != _pxt[0]:                      # the aircraft's stream: once per time step
            _pxt[0] = sim_time[0]
            _px.tick(sim_time[0])
            _pxq.extend(_px.frames())
        if not _pxq: return None
        c, f = _pxq.pop(0)
        return c, L.table_from(list(f))
    _keep = (G._CRSFPUSH, G._POPBRIDGE)
    G._CRSFPUSH, G._POPBRIDGE = _pxpush, _pxpop
    # PX4 known from the mLRS mode text first (Tx firmware 2026-11-29+): the page must still wake
    # the bridge (it stayed on "need mLRS cbridge" before 2026-12-03)
    st['mode'] = 0; st['cfm'] = 'POSI'
    st['armed'] = False
    widget.paramsPage, widget.page = 1, 6
    _first = {'copter': 'MPC_XY_VEL_MAX', 'plane': 'FW_AIRSPD_STALL', 'vtol': 'FW_AIRSPD_STALL'}[_PX4]
    _pr = None
    for _ in range(150):
        step(0.2)
        _pr = _PRfind(wt)
        if _pr is not None and _pr.mav.ap == 12 and _pr._list()[1][2] == _first and not _pr._blocked(Tm.s): break
    assert _pr is not None and _pr.mav.ap == 12 and _pr._list()[1][2] == _first, ('PX4 list', _pr and _pr.mav.ap, _pr and _pr._list()[1][2], _pr and _pr._blocked(Tm.s))
    # Return: RTL_TYPE read through the bridge (telem.lua): the top bar shows "Return Home" ...
    _rt = int(_px.px['RTL_TYPE'][1])
    st['cfm'] = 'RTL *'
    for _ in range(60):
        step(0.1)
        if Tm.s.rtlType is not None: break
    assert Tm.s.mode == 'Return' and Tm.s.rtlType == _rt, ('PX4 return type', Tm.s.mode, Tm.s.rtlType, _rt)
    print('PX4 Return: RTL_TYPE %d -> top bar "%s"' % (_rt, Tm.RTL_SHORT[_rt]))
    st['cfm'] = 'POSI'; step(1)
    assert _pr.PX.mod is not None, 'px4.lua loaded for the PX4'
    _n = len(_pr._list())
    render('px4params_%s_%s.png' % (_PX4, tag), 6)
    S_ = Tm.s
    _tabs = []
    for _ in range(4): _pr.key(S_, 'back')
    for _ in range(20): _pr.key(S_, 'left')
    for _ in range(20):
        _t = _pr._hi()
        if _t is None or _t in _tabs: break
        _tabs.append(_t)
        _pr.key(S_, 'enter')
        _rows = [_pr._list()[i][2] for i in range(1, _n + 1) if _pr._list()[i][1] == _t]
        for _ in range(200):
            step(0.2)
            if all(_pr.valueOf(n) is not None for n in _rows): break
        assert all(_pr.valueOf(n) is not None for n in _rows), ('tab read', _t, [n for n in _rows if _pr.valueOf(n) is None])
        _bad = [n for n in _rows if abs(_pr.valueOf(n) - _px.px[n][1]) > 1e-4 * max(1, abs(_px.px[n][1]))]
        assert not _bad, ('values as PX4 has them', _t, _bad)
        if len(_tabs) == 1: render('px4params_rows_%s_%s.png' % (_PX4, tag), 6)
        _pr.key(S_, 'back')
        _pr.key(S_, 'right')
    # a save: NAV_RCL_ACT 2 -> 3 (an option with gaps; INT32 to the aircraft)
    _px.px['NAV_RCL_ACT'] = (6, 2)
    _tab = next(_pr._list()[i][1] for i in range(1, _n + 1) if _pr._list()[i][2] == 'NAV_RCL_ACT')
    for _ in range(20): _pr.key(S_, 'left')
    for _ in range(20):
        if _pr._hi() == _tab: break
        _pr.key(S_, 'right')
    _pr.key(S_, 'enter')
    for _ in range(60):
        if _pr._row() == 'NAV_RCL_ACT': break
        _pr.key(S_, 'right')
    for _ in range(10): step(0.2)
    _pr.key(S_, 'enter'); step(0.2); _pr.key(S_, 'right')
    render('px4params_edit_%s_%s.png' % (_PX4, tag), 6)
    _pr.key(S_, 'enter')
    for _ in range(60):
        step(0.2)
        if _pr.phase() == 'Saved and verified': break
    assert _px.px['NAV_RCL_ACT'] == (6, 3) and not _px.refused and _pr.phase() == 'Saved and verified', (_px.px['NAV_RCL_ACT'], _px.refused, _pr.phase())
    for _ in range(4): _pr.key(S_, 'back')
    # leaving the page frees the module, px4.lua and the PX4 list with it
    _pr = None
    _mem = lambda: L.eval('function() collectgarbage("collect") return collectgarbage("count") end')()
    _m_open = _mem()
    widget.page = 1
    for _ in range(60): step(0.2)
    _m_after = _mem()
    assert _PRfind(wt) is None and _m_open - _m_after > 100, ('PX4 params page freed after leaving', round(_m_open), round(_m_after))
    print('PX4 %s PARAMS over mLRS (Ethos %s): %d rows, %d tabs read, option save INT32 OK, freed %d KB after leaving (%d -> %d KB)' % (
        _PX4, tag, _n, len(_tabs), _m_open - _m_after, _m_open, _m_after))
    G._CRSFPUSH, G._POPBRIDGE = _keep
    widget.page = 6
widget.paramsPage, widget.page = 0, 1
G._SPORTPUSH, G._POPMSPSPORT = _old

# ---- Betaflight 2026.6+ over ELRS MAVLink mode (tester 2026-12-06): the ELRS Tx turns its MAVLink
# into ArduPilot passthrough without the autopilot type; its "Arming disabled:" text says Betaflight
if not NATIVE:
    st['armed'], st['mode'] = False, 0
    text('Arming disabled: RXLOSS BOOTGRACE CALIB', 5)
    for _ in range(10): step(0.2)
    assert Tm.s.mavFc == 'Betaflight' and Tm.s.mode == 'ACRO', ('BF from its arming text', Tm.s.mavFc, Tm.s.mode)
    st['mode'] = 1
    for _ in range(5): step(0.2)
    assert Tm.s.mode == 'ANGLE', ('BF mode names', Tm.s.mode)
    for _ in range(10): step(1)
    assert Tm.s.armReady is None, ('BF: no ready / not ready guess', Tm.s.armReady)
    widget.paramsPage, widget.page, _seen = 1, 1, set()
    for _ in range(10):
        wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0); _seen.add(int(widget.page))
    assert 6 not in _seen, ('PARAMS out of the cycle for Betaflight over MAVLink', _seen)
    # 1.1.1m: ... and no mission EDIT button (X20), as no PARAMS (momo 2026-12-22: EDIT still showed)
    _pg0, _am0 = widget.page, widget.apMission
    widget.apMission, widget.page = 1, 2
    cv = Canvas(); wt['paint'](widget)
    assert not widget.editBtn, 'Betaflight over MAVLink: no mission EDIT button'
    widget.apMission, widget.page = _am0, _pg0
    text('PreArm: Throttle too high', 2)
    for _ in range(10): step(0.2)
    assert Tm.s.mavFc is None and Tm.s.mode == 'CIRCLE', ('an ArduPilot text undoes it', Tm.s.mavFc, Tm.s.mode)
    widget.apMission, widget.page = 1, 2
    cv = Canvas(); wt['paint'](widget)
    assert bool(widget.editBtn) == (W > 480), ('ArduPilot again: EDIT back on the X20 (the X18 has no editor)', widget.editBtn)
    widget.apMission, widget.page = _am0, _pg0
    print('mission EDIT (Ethos %s): hidden on Betaflight over MAVLink, back on ArduPilot OK' % tag)
    _seen = set()
    for _ in range(10):
        wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0); _seen.add(int(widget.page))
    assert 6 in _seen, ('PARAMS back for ArduPilot', _seen)
    widget.paramsPage, widget.page, st['mode'] = 0, 1, 5
    Tm.s.prearmAt = None
    for _ in range(5): step(0.2)
    print('Betaflight over ELRS MAVLink (Ethos %s): arming text -> BF modes, no ready guess, no PARAMS OK' % tag)
    # INAV over ELRS MAVLink: its OSD message in capitals says INAV; ArduPlane numbers -> INAV names
    st['mode'] = 5
    text('WAITING FOR GPS FIX', 5)
    for _ in range(10): step(0.2)
    assert Tm.s.mavFc is None and Tm.s.mode == 'FBWA', ('one all-caps text is not INAV', Tm.s.mavFc, Tm.s.mode)
    text('WAITING FOR GPS FIX', 5)   # INAV repeats it: the second one counts
    for _ in range(10): step(0.2)
    assert Tm.s.mavFc == 'INAV' and Tm.s.mode == 'ANGLE', ('INAV from its OSD text', Tm.s.mavFc, Tm.s.mode)
    st['mode'] = 11
    for _ in range(5): step(0.2)
    assert Tm.s.mode == 'RTH', ('INAV mode names', Tm.s.mode)
    # the whole plane table (INAV 9.1 numbers), 23 = Course Hold unless the failsafe flag is set
    for _n, _nm in ((0, 'MANUAL'), (2, 'HORIZON'), (4, 'ACRO'), (6, 'ALT HOLD'), (7, 'CRUISE'), (10, 'WP'),
                    (12, 'POS HOLD'), (13, 'LAUNCH'), (15, 'POS HOLD'), (23, 'CRS HOLD'), (26, 'LAND')):
        st['mode'] = _n
        for _ in range(5): step(0.2)
        assert Tm.s.mode == _nm, ('INAV plane mode', _n, Tm.s.mode, _nm)
    _fs0 = st.get('failsafe')
    st['failsafe'] = True
    for _n, _nm in ((23, 'FAILSAFE'), (10, 'LAND'), (11, 'RTH')):
        st['mode'] = _n
        for _ in range(5): step(0.2)
        assert Tm.s.mode == _nm, ('INAV plane failsafe mode', _n, Tm.s.mode, _nm, Tm.s.failsafe, Tm.s.mavFc)
    st['failsafe'] = _fs0
    st['mode'] = 11
    for _ in range(5): step(0.2)
    widget.paramsPage, widget.page, _seen = 1, 1, set()
    for _ in range(10):
        wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0); _seen.add(int(widget.page))
    assert 6 not in _seen, ('PARAMS out of the cycle for INAV over MAVLink', _seen)
    text('PreArm: Throttle too high', 2)
    for _ in range(10): step(0.2)
    assert Tm.s.mavFc is None, ('an ArduPilot text undoes INAV', Tm.s.mavFc)
    widget.paramsPage, widget.page, st['mode'] = 0, 1, 5
    Tm.s.prearmAt = None
    for _ in range(5): step(0.2)
    print('INAV over ELRS MAVLink (Ethos %s): OSD text -> INAV modes, no PARAMS OK' % tag)
    # INAV 10: "Arming disabled:" first (looks like Betaflight), then its "INAV: Entering" text
    st['mode'] = 2
    text('Arming disabled: RCLINK SENSORS', 5)
    for _ in range(10): step(0.2)
    assert Tm.s.mavFc == 'Betaflight', ('INAV 10 arming text first', Tm.s.mavFc)
    text('Notice: INAV: Entering ANGLE HOLD', 5)
    for _ in range(10): step(0.2)
    assert Tm.s.mavFc == 'INAV' and Tm.s.mode == 'ANGLE HOLD', ('INAV 10 by its mode text', Tm.s.mavFc, Tm.s.mode)
    st['mode'] = 6
    for _ in range(5): step(0.2)
    assert Tm.s.mode == 'ALT HOLD', ('INAV number after the text', Tm.s.mode)
    text('PreArm: Throttle too high', 2)
    for _ in range(10): step(0.2)
    assert Tm.s.mavFc is None, ('ArduPilot text undoes INAV 10', Tm.s.mavFc)
    st['mode'] = 5
    Tm.s.prearmAt = None
    for _ in range(5): step(0.2)
    print('INAV 10 over ELRS MAVLink (Ethos %s): Arming disabled then INAV text -> INAV, mode text OK' % tag)

# ---- TOOLS page (7, 1.0.1h): one-tap commands for the detected flight controller (tools.lua over the
# PARAMS module's link). INAV / Betaflight (--inav, OD_FC=BF..) over MSP; ArduPilot over S.Port MAVlite
# (tools/fake_mavlite.py: Stratos with the calibrations, then stock: baro + reboot only)
_TOfind = L.eval('''function(wt)
  local seen = {}
  local function find(f, d)
    if type(f) ~= "function" or seen[f] or d > 4 then return nil end
    seen[f] = true
    for i = 1, 300 do
      local n, v = debug.getupvalue(f, i)
      if n == nil then break end
      if n == "TO" and type(v) == "table" then return v end
      local r = find(v, d + 1) if r then return r end
    end
  end
  for _, k in ipairs({ "wakeup0", "paint0", "event0", "wakeup", "paint", "event" }) do local r = find(wt[k], 0) if r then return r end end
end''')
def _tpaint():
    global cv
    cv = Canvas(); wt['paint'](widget)
def _ttap(key):
    """tap the TOOLS button whose name or label is key (as drawn last)"""
    for _ in range(80):   # a person waits for the last command's answer
        if not _PRfind(wt).TL.busy(): break
        step(0.2)
    _tpaint()
    for bx in _TOfind(wt)._boxes().values():
        if bx.back: continue
        if bx.b.name == key or bx.b.label == key:
            tapxy(bx.x + bx.w // 2, bx.y + bx.h // 2)
            return
    raise AssertionError('no TOOLS button %r' % key)
def _twait(cond, what, n=80):
    for _ in range(n):
        step(0.2)
        if cond(): return
    raise AssertionError('TOOLS: %s (result %r)' % (what, _PRfind(wt).TL.res))

assert widget.toolsPage == 0, 'tools page off by default'
widget.page, _seen = 1, set()
step(0.2)   # (one update off the PARAMS page: it closes the group that was open)
for _ in range(10):
    wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0); _seen.add(int(widget.page))
assert 7 not in _seen, ('tools page out of the cycle while Off', _seen)
_tools_ap = not NATIVE and SPORT
if _tools_ap:
    _ap.cmds, _ap.reboots, _ap.tools = [], 0, True
    G._SPORTPUSH, G._POPMSPSPORT = _ap_push, _ap_pop
widget.toolsPage, widget.page = 1, 1
for _ in range(10):
    wt['event'](widget, consts['EVT_KEY'], consts['KEY_ENTER_BREAK'], 0, 0)
    if widget.page == 7: break
assert widget.page == 7, ('tools page in the cycle when On', widget.page)
# order: sensor check, TOOLS, PARAMS, main
widget.paramsPage = 1
KEY('KEY_RTN_BREAK')
assert widget.page not in (6, 7), ('RTN on TOOLS -> previous page (2026-12-12)', widget.page)
print('RTN on TOOLS -> page %s OK' % widget.page)
widget.page = 7
KEY('KEY_ENTER_BREAK')
assert widget.page == 6, ('TOOLS -> PARAMS (ENTER)', widget.page)
for _ in range(3): step(0.2)
assert _PRx(wt)._focus() == 'none' and _PRx(wt)._hi() is None, ('PARAMS opens with nothing picked', _PRx(wt)._focus())
KEY('KEY_RTN_BREAK')   # nothing picked: RTN = the page before (user 2026-12-12)
assert widget.page == 7, ('RTN on PARAMS -> TOOLS, the page before', widget.page)
KEY('KEY_ENTER_BREAK'); assert widget.page == 6
KEY('KEY_ENTER_BREAK')   # nothing picked: ENTER = the next page (main)
assert widget.page == 1, ('ENTER on PARAMS with nothing picked -> main page', widget.page)
print('PARAMS nothing picked: RTN -> TOOLS, ENTER -> main OK')
# the on-screen button: < BACK in a group (one step, to nothing picked), NEXT > with nothing picked
# (the next page, as ENTER: main); RTN keys unchanged (user 2026-12-12)
def _pbtn(k):
    for b in _PRx(wt)._boxes().values():
        if b.k == k: return b
    raise AssertionError('no %s box' % k)
if _BF not in ('BFOLD', 'BFNEW'):   # (no rows there)
    widget.page = 7; KEY('KEY_ENTER_BREAK'); assert widget.page == 6
    for _ in range(3): step(0.2)
    KEY('KEY_ROTARY_RIGHT'); KEY('KEY_ENTER_BREAK')          # highlight the open group, open it
    assert _PRx(wt)._focus() == 'rows', _PRx(wt)._focus()
    render('params_back_btn_%dx%d.png' % (W, H), 6)
    _b = _pbtn('back'); tapxy(_b.x + _b.w // 2, _b.y + _b.h // 2)
    assert widget.page == 6 and _PRx(wt)._focus() == 'none', ('BACK in a group: nothing picked, page stays', widget.page, _PRx(wt)._focus())
    render('params_next_btn_%dx%d.png' % (W, H), 6)
    _b = _pbtn('back'); tapxy(_b.x + _b.w // 2, _b.y + _b.h // 2)
    assert widget.page == 1, ('NEXT with nothing picked -> the next page (main)', widget.page)
    print('PARAMS button: BACK one step, NEXT -> next page OK')
widget.paramsPage, widget.page = 0, 7
for _ in range(60):
    step(0.2)
    _pt = _PRfind(wt)
    if _pt is not None and _pt.TL.ready() and not _pt.TL.blocked(Tm.s): break
_pt = _PRfind(wt)
assert _pt is not None and _TOfind(wt) is not None, 'TOOLS: params + tools modules loaded'
render('tools_%s%s.png' % (_BF.lower() + '_' if _BF else '', tag), 7)
def _tback(tap):
    """no BACK button (Marcin 2026-12-06): a tap anywhere but a button turns the page, as before"""
    _bxs = list(_TOfind(wt)._boxes().values())
    assert not any(getattr(b, 'back', None) for b in _bxs), 'TOOLS: no BACK button'
    if _bxs:
        _b0 = _bxs[0]
        tap(6, _b0.y + _b0.h // 2)            # the caption column, beside the buttons
    else:
        tap(W // 2, H // 2)
    assert widget.page != 7, ('TOOLS: a tap beside the buttons turns the page', widget.page)
    widget.page = 7
_tpaint()
_tback(tapxy)
print('TOOLS (Ethos %s): no BACK, a tap beside the buttons turns the page OK' % tag)
if NATIVE and _BF in ('BFOLD', 'BFNEW'):
    print('TOOLS (Ethos %s): old Betaflight shows the blocked screen OK' % tag)
elif NATIVE and _BF:
    _twait(lambda: _pt.TL.ready(), 'Betaflight ready')
    _s0 = _FBF.stores
    _ttap('Pitch +'); _twait(lambda: _FBF.trim == [1, 0] and _pt.TL.resCol == 'ok', 'acc trim pitch +1')
    _ttap('Roll -'); _twait(lambda: _FBF.trim == [1, -1] and _pt.TL.resCol == 'ok', 'acc trim roll -1')
    _twait(lambda: _FBF.stores > _s0, 'trim stored after the disarm (EEPROM)')
    _ttap('PID profile 3'); _twait(lambda: _FBF.pid_prof == 2 and _pt.inav.profile == 2, 'PID profile 3')
    _ttap('Rate profile 2'); _twait(lambda: _FBF.rate_prof == 1 and _pt.inav.rprof == 1, 'rate profile 2')
    _ttap('Acc calibration'); _twait(lambda: (205, []) in _FBF.tools and _pt.TL.resCol == 'ok', 'acc calibration')
    render('tools_%s_done_%s.png' % (_BF.lower(), tag), 7)
    _FBF.armed = True
    _twait(lambda: _pt.armedNow, 'Betaflight armed seen')
    _n = len(_FBF.tools); _ttap('Mag calibration')
    assert _pt.TL.res == 'Disarm first' and len(_FBF.tools) == _n, ('armed: nothing sent', _pt.TL.res)
    _FBF.armed = False
    _twait(lambda: not _pt.armedNow, 'Betaflight disarmed seen')
    def _bfsens(v): _FBF.sensors = v
    _cal_bf(_ttap, _twait, _pt, _FBF.cal, _bfsens, tag='(Ethos %s %s)' % (_BF, tag), shot=lambda n: render('tools_cal_%s_%s.png' % (n, tag), 7))
    from fake_bf import run_erase
    run_erase(_ttap, _twait, _pt, _FBF.flash, lambda s: sim_time.__setitem__(0, sim_time[0] + s), tag='(Ethos %s %s)' % (_BF, tag), shot=lambda n: render('tools_erase_%s_%s.png' % (n, tag), 7))
    print('TOOLS Betaflight %s (Ethos %s): trim +/- stored, PID / rate profile, acc cal, armed lock OK' % (_BF, tag))
elif NATIVE:
    _twait(lambda: _pt.TL.ready(), 'INAV ready')
    _ttap('Acc calibration'); _twait(lambda: (205, []) in INAV_TOOLS and _pt.TL.resCol == 'ok', 'acc calibration')
    _ttap('Profile 2'); _twait(lambda: INAV_PROF['ctl'] == 1 and _pt.inav.tprof == 1, 'profile 2 active')
    _ttap('Battery 3'); _twait(lambda: INAV_BAT[0] == 2 and _pt.inav.tbat == 2, 'battery profile 3')
    render('tools_inav_done_%s.png' % tag, 7)
    _ttap('Reboot')
    assert not any(c == 68 for c, _ in INAV_TOOLS) and _pt.TL.res.startswith('Tap Reboot again'), ('reboot asks first', _pt.TL.res)
    _ttap('Reboot'); _twait(lambda: any(c == 68 for c, _ in INAV_TOOLS), 'reboot sent')
    _twait(lambda: widget.page == 1, 'reboot sent -> main page')
    assert not _pt.TL.res, ('reboot result cleared on the way to main', _pt.TL.res)
    widget.page = 7
    _twait(lambda: _pt.inav.state == 'reboot', 'waits for the reboot')
    _twait(lambda: _pt.inav.state == 'ready', 'INAV found again after the reboot')
    assert not _pt.TL.res, ('reboot result cleared on the way to main', _pt.TL.res)
    INAV_ARMED[0] = True
    _twait(lambda: _pt.armedNow, 'INAV armed seen')
    _n = len(INAV_TOOLS); _ttap('Mag calibration')
    assert _pt.TL.res == 'Disarm first' and len(INAV_TOOLS) == _n, ('armed: nothing sent', _pt.TL.res)
    INAV_ARMED[0] = False
    _twait(lambda: not _pt.armedNow, 'INAV disarmed seen')
    def _insens(v): INAV_SENS[0] = v
    _cal_inav(_ttap, _twait, _pt, INAV_CAL, _insens, tag='(Ethos %s)' % tag, shot=lambda n: render('tools_cal_%s_%s.png' % (n, tag), 7))
    print('TOOLS INAV (Ethos %s): acc cal, profile 2, battery 3, reboot with confirm + reconnect, armed lock OK' % tag)
elif _tools_ap:
    _ttap('Level'); _twait(lambda: _ap.cmds and _ap.cmds[-1][0] == 241 and _ap.cmds[-1][1][4] == 2 and _pt.TL.resCol == 'ok', 'level (Stratos)')
    _ttap('Baro + airspeed'); _twait(lambda: _ap.cmds[-1][1][2] == 1 and _pt.TL.resCol == 'ok', 'baro (Stratos)')
    _ttap('Compass (nose north)')
    assert _pt.TL.res.startswith('Tap Compass N again'), _pt.TL.res
    _ttap('Compass (nose north)'); _twait(lambda: _ap.cmds[-1][0] == 42006 and _pt.TL.resCol == 'ok', 'compass (Stratos)')
    render('tools_ap_done_%s.png' % tag, 7)
    _ap.tools = False   # stock ArduPilot
    _ttap('Simple accel'); _twait(lambda: _ap.cmds[-1][1][4] == 4 and _pt.TL.resCol == 'bad', 'simple accel refused (stock)')
    assert 'Stratos' in _pt.TL.res, _pt.TL.res
    _ttap('Gyro'); _twait(lambda: _ap.cmds[-1][1][0] == 1 and _pt.TL.resCol == 'bad', 'gyro refused (stock)')
    _ttap('Baro + airspeed'); _twait(lambda: _ap.cmds[-1][1][2] == 1 and _pt.TL.resCol == 'ok', 'baro works on stock')
    _ttap('Reboot'); _ttap('Reboot'); _twait(lambda: _ap.reboots == 1, 'reboot (no ack)')
    # the restart: no telemetry, the receiver stays connected (tools/test_tools_reboot.py has the other links)
    _t0 = sim_time[0]
    while widget.page != 1 and sim_time[0] - _t0 < 10:   # (no step(): no telemetry)
        sim_time[0] += 0.05; wt['wakeup'](widget)
    print('reboot -> main page after %.1f s without telemetry' % (sim_time[0] - _t0))
    assert widget.page == 1 and sim_time[0] - _t0 < 2, ('main page soon after the reboot', widget.page, _pt.TL.res, sim_time[0] - _t0)
    assert not _pt.TL.res, ('reboot result cleared on the way to main', _pt.TL.res)
    widget.page = 7
    _ap.armed = True
    _ttap('Reboot'); _ttap('Reboot'); _twait(lambda: _pt.TL.resCol == 'bad', 'armed: reboot refused')
    for _ in range(10): step(0.2)
    assert widget.page == 7, ('a refused reboot stays on TOOLS', widget.page)
    _ttap('Level'); _twait(lambda: _pt.TL.resCol == 'bad' and _ap.cmds[-1][1][4] == 2, 'armed: refused')
    _ap.armed, _ap.tools = False, True
    print('TOOLS ArduPilot S.Port (Ethos %s): Stratos level / baro / compass, stock refusals named, reboot, armed refusal OK' % tag)
    G._SPORTPUSH, G._POPMSPSPORT = _old
else:
    print('TOOLS (Ethos %s): page drawn (%s)' % (tag, _pt.TL.res or 'no command'))
widget.toolsPage, widget.page = 0, 1

# ---- message grouping (1.0.1h): a repeating cycle of PreArm messages stays one line each, with a count
def _grp_check(T, where):
    m = T.s.msgs
    n0 = len(m)
    cyc = ['PreArm: Compass not calibrated', 'PreArm: GPS 1: Bad fix', 'PreArm: Battery 1 below minimum arming voltage']
    for _ in range(5):
        for t in cyc: T.pushMsg(t, 2)
    got = [m[i].text for i in range(n0 + 1, len(m) + 1)]
    assert got == [t + ' (x5)' for t in cyc], ('PreArm cycle grouped', where, got)
    T.pushMsg('Flight mode changed', 6)
    T.pushMsg(cyc[0], 2)
    got = [m[i].text for i in range(n0 + 1, len(m) + 1)]
    assert got[-1] == cyc[0] + ' (x6)' and got[-2] == 'Flight mode changed' and len(got) == 4, ('match moves to the bottom', where, got)
    print('message grouping (%s): 3-message PreArm cycle x5 -> 3 lines, a repeat moves to the bottom OK' % where)
_grp_check(Tm, 'Ethos %s' % tag)
if not os.environ.get('OD_PX4'):   # (the PX4 bridge runs have a real HEARTBEAT stream)
    import hbcheck; hbcheck.check(L, Tm, 'Ethos %s' % tag)

# 0x5001 mode filter: one odd packet changes nothing, two in a row change the mode
if not (NATIVE or INAV or os.environ.get('OD_PX4')):
    def _p(mode, armed=1): Tm.decodePassthrough(0x5001, (mode + 1) | (armed << 8))
    _s = Tm.s
    _p(5); _p(5); assert _s.mode == 'FBWA', _s.mode
    _p(4); assert _s.mode == 'FBWA', ('one ACRO packet', _s.mode)
    _p(5); _p(4); assert _s.mode == 'FBWA', ('ACRO then FBWA then ACRO', _s.mode)
    _p(5); _p(10); _p(10); assert _s.mode == 'AUTO', ('two packets change it', _s.mode)
    print('mode filter OK')

# the firmware version on the Sensor check page (INAV over CRSF: with the MSL checks above)
if (SPORT or not NATIVE) and not os.environ.get('OD_NOMSL'): msl_test()
if not SPORT and not NATIVE and not os.environ.get('OD_NOMSL'): bfmav_msl_test()
