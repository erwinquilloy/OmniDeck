"""
Off-radio test harness for the OmniDeck EdgeTX widget (TX16S MK2 480x272 by default).

Builds WIDGETS/OmniDeck with tools/build_edgetx.py into a fake SD card, runs it in
Lua 5.2 (EdgeTX's version) against stubbed EdgeTX calls, and checks:
  - every widget call stays under EdgeTX's instruction limit (a hook every 200
    instructions, "CPU limit" after 100 of them, as radio/src/lua/widgets.cpp)
  - nothing is drawn outside the widget's area
  - telemetry decodes (ArduPilot passthrough over CRSF or S.Port, or native
    INAV/Betaflight sensors by their EdgeTX names), pages, touch and keys, sound

  python tools/sim_edgetx.py [outdir] [--sport] [--native] [--res 480x272]
"""
import math, os, shutil, sys
from lupa import lua52
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from simtelem import packets, text_chunks, project, dist_brg
import build_edgetx

args = [a for a in sys.argv[1:] if not a.startswith('--')]
OUT = os.path.abspath(args[0]) if args else os.path.join(HERE, 'out_edgetx')
SPORT = '--sport' in sys.argv
NATIVE = '--native' in sys.argv
# --otx: OpenTX 2.3 instead of EdgeTX. No lcd.sizeText, triangles, circles or dir(),
# refresh(widget) gets no event, and the limit is 10,000 instructions per call (half of
# EdgeTX's). The run measures every page against that limit and stops before the EdgeTX checks.
OTX = '--otx' in sys.argv or '--otx-panels' in sys.argv
# --otx-panels: write the OpenTX bitmaps of the data blocks' fixed layer (one per speed unit)
# into targets/opentx/WIDGETS/OmniDeck/otx/, from ui.lua's own drawing code, then stop
OTX_PANELS = '--otx-panels' in sys.argv
# --etx-panels: the same for EdgeTX (targets/edgetx .../fixed/): the blocks' shapes (labels stay
# live, so one bitmap per screen size) and the HUD overlay
ETX_PANELS = '--etx-panels' in sys.argv
RES = '480x272'
for i, a in enumerate(sys.argv):
    if a == '--res': RES = sys.argv[i + 1]
W, H = map(int, RES.split('x'))
os.makedirs(OUT, exist_ok=True)
tag = ('native' if NATIVE else 'ap') + ('_sport' if SPORT else '_crsf') + '_' + RES

# ------------------------------------------------------------------ fake SD card
SD = os.path.join(OUT, 'sd_' + tag)
if os.path.isdir(SD): shutil.rmtree(SD)
build_edgetx.build(SD, otx=OTX)
for pack in ('Aria', 'Michelle'):                       # voice folders, contents don't matter here
    os.makedirs(os.path.join(SD, 'WIDGETS', 'OmniDeck', 'audio', pack), exist_ok=True)
def sd_path(p): return os.path.join(SD, *[x for x in str(p).split('/') if x])
# OD_PANEL=1: OpenTX's top-right panel set to the radar in the model's settings file (0 = logo)
if os.environ.get('OD_PANEL') is not None:
    with open(sd_path('/WIDGETS/OmniDeck/Sim_Plane.cfg'), 'w') as _f: _f.write('panel=%s\nvoice=Aria\n' % os.environ['OD_PANEL'])   # with the voice, as a real settings file (none = voice off)

# OD_BATTMAIN=1: the battery block shows the average cell (OmniDeck Setup "Battery block shows")
if os.environ.get('OD_BATTMAIN') is not None:
    with open(sd_path('/WIDGETS/OmniDeck/Sim_Plane.cfg'), 'w') as _f: _f.write('battMain=%s\nvoice=Aria\n' % os.environ['OD_BATTMAIN'])

# OD_LAYOUT=2 / 3: OmniDeck Setup "Main page layout" Layout 2 (layout2.lua) / Layout 3
if os.environ.get('OD_LAYOUT') is not None:
    with open(sd_path('/WIDGETS/OmniDeck/Sim_Plane.cfg'), 'w') as _f: _f.write('layout=%s\nvoice=Aria\n' % os.environ['OD_LAYOUT'] + ('capMode=%s\n' % os.environ['OD_CAPMODE'] if os.environ.get('OD_CAPMODE') else '') + ('battMain=%s\n' % os.environ['OD_BATTMAIN'] if os.environ.get('OD_BATTMAIN') else ''))

# OD_CFG=<file>: start from a radio's own model settings file (as copied from its card)
if os.environ.get('OD_CFG'):
    import shutil as _sh
    _sh.copyfile(os.environ['OD_CFG'], sd_path('/WIDGETS/OmniDeck/Sim_Plane.cfg'))

# ------------------------------------------------------------------ drawing
# approximate EdgeTX colour-screen font heights at 480x272 (pixels)
FONT_PX = {0: 15, 0x200: 12, 0x300: 20, 0x400: 28, 0x500: 48, 0x600: 9}
# 800x480 (TX16S MK3): EdgeTX's 'lrg' font set is 1.375x the 480x272 one (radio/src/fonts/lvgl/
# make_fonts.sh: STD 22 vs 16, XS 18 vs 13, L 33 vs 24, XL 44 vs 32, XXL 88 vs 64, XXS 12 vs 9)
if W >= 800: FONT_PX = {0: 21, 0x200: 17, 0x300: 28, 0x400: 39, 0x500: 66, 0x600: 12}
# OD_RADIOFONTS=1: the radio's own sizes and face (EdgeTX's LVGL fonts are Roboto: std 9/13/16/24/32,
# lrg 12/18/22/33/44 px), for layout work that must look as on the radio (MK2 / MK3 photos 2026-12-16:
# the Arial stand-ins above are narrower and shorter, so a fit that passed here failed there)
RADIOFONTS = bool(os.environ.get('OD_RADIOFONTS'))
if RADIOFONTS:
    FONT_PX = ({0: 22, 0x200: 18, 0x300: 33, 0x400: 44, 0x500: 88, 0x600: 12} if W >= 800 else
               {0: 16, 0x200: 13, 0x300: 24, 0x400: 32, 0x500: 64, 0x600: 9})
_RB = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'otxfonts', 'Roboto-Bold.ttf')
fonts = {k: ImageFont.truetype(_RB if RADIOFONTS else ('C:/Windows/Fonts/arialbd.ttf' if k != 0x600 else 'C:/Windows/Fonts/arial.ttf'), v)
         for k, v in FONT_PX.items()}
def font_of(flags): return fonts.get(int(flags or 0) & 0xF00, fonts[0])

class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new('RGB', (w, h), (255, 0, 255))
        self.d = ImageDraw.Draw(self.img)
        self.outside = []
    def check(self, what, x1, y1, x2, y2):
        # EdgeTX clips text to the widget itself, so only shapes are checked here
        if what.startswith('text'): return
        if x1 < -0.5 or y1 < -0.5 or x2 > self.w + 0.5 or y2 > self.h + 0.5:
            self.outside.append((what, round(x1), round(y1), round(x2), round(y2)))

cv = Canvas(W, H)
colors = {}
import collections
DRAWS = collections.Counter()
TEXTS = []
TEXTBOX = []   # (text, x1, y1, x2, y2) as drawn (EdgeTX fonts; not filled for OpenTX)
CUSTOM = 0x8000
def rgb(r, g=None, b=None):
    if g is None: return int(r)
    return (int(r) << 16) | (int(g) << 8) | int(b)
def col(): c = colors.get(CUSTOM, 0); return ((c >> 16) & 255, (c >> 8) & 255, c & 255)
def set_color(i, c): DRAWS['setcolor'] += 1; colors[int(i)] = int(c)
# EdgeTX's lcd.sizeText height is the LVGL font's line_height, and drawText puts the top of that
# line box at y (baseline = y + line_height - base_line). Taken from EdgeTX radio/src/fonts/lvgl/
# std (480x272, 480x320) and lrg (800x480) lv_font_en_*.c: { line_height, base_line } per size flag.
LINE_M = {0: (21, 5), 0x200: (17, 4), 0x300: (29, 6), 0x400: (40, 9), 0x500: (69, 15), 0x600: (12, 3)}
if W >= 800: LINE_M = {0: (27, 6), 0x200: (23, 5), 0x300: (42, 9), 0x400: (55, 12), 0x500: (93, 20), 0x600: (17, 4)}
def line_m(flags): return LINE_M.get(int(flags or 0) & 0xF00, LINE_M[0])
def size_text(t, flags=0):
    f = font_of(flags); b = f.getbbox(str(t))
    return b[2] - b[0], line_m(flags)[0]
# OpenTX: text as the radio draws it, Roboto at OpenTX's sizes (radio/src/fonts/480x272/
# CMakeLists.txt) with each glyph advanced by OpenTX's own widths, read from the W_* tables in
# etx.lua so the simulator and the widget measure alike. The fonts are OpenTX's copies of
# Roboto (Apache 2.0) in tools/otxfonts/; without them the PC font is used.
OTX_TEXT = None
if OTX:
    import re
    _here = os.path.dirname(os.path.abspath(__file__))
    _fd = os.path.join(_here, 'otxfonts')
    _src = open(os.path.join(build_edgetx.target_dir(OTX), 'WIDGETS', 'OmniDeck', 'etx.lua'), encoding='utf-8').read()
    _wt = {m.group(1): [int(v) for v in m.group(2).split(',')] for m in re.finditer(r'local W_(\w+) = \{ ([^}]*) \}', _src)}
    if len(_wt) == 6 and os.path.isfile(os.path.join(_fd, 'Roboto-Regular.ttf')):
        _reg, _bold = os.path.join(_fd, 'Roboto-Regular.ttf'), os.path.join(_fd, 'Roboto-Bold.ttf')
        OTX_TEXT = {k: (ImageFont.truetype(f, px), _wt[n]) for k, (f, px, n) in {
            0x600: (_reg, 9, 'TIN'), 0x200: (_reg, 13, 'SML'), 0: (_reg, 16, 'STD'),
            0x300: (_reg, 24, 'MID'), 0x400: (_bold, 32, 'DBL'), 0x500: (_bold, 64, 'XXL')}.items()}
# OD_FONTLOG=file: every text drawn with its font's digit height and size (EdgeTX / Ethos sizing compare)
FONTLOG = set() if os.environ.get('OD_FONTLOG') else None
if FONTLOG is not None:
    import atexit
    atexit.register(lambda: open(os.environ['OD_FONTLOG'], 'w', encoding='utf-8').write(''.join('%s\t%d\t%d\n' % e for e in sorted(FONTLOG))))
def draw_text(x, y, t, flags=0):
    DRAWS['text'] += 1
    TEXTS.append(str(t))
    flags = int(flags or 0)
    if OTX_TEXT:
        fnt, wt = OTX_TEXT.get(flags & 0xF00, OTX_TEXT[0])
        t = str(t)
        adv = [wt[ord(c) - 32] if 32 <= ord(c) < 127 else wt[16] for c in t]
        w = sum(adv)
        if flags & 0x10000: x = x - w / 2
        elif flags & 0x20000: x = x - w
        cv.check('text ' + t, x, y, x + w, y + fnt.size)
        for c, a in zip(t, adv):
            cv.d.text((x, y), c, fill=col(), font=fnt)
            x += a
        return
    w, h = size_text(t, flags)
    if flags & 0x10000: x = x - w / 2          # CENTER
    elif flags & 0x20000: x = x - w            # RIGHT
    TEXTBOX.append((str(t), x, y, x + w, y + h))
    cv.check('text ' + str(t), x, y, x + w, y + h)
    lh, base = line_m(flags)
    fnt = font_of(flags)
    if FONTLOG is not None:
        _b = fnt.getbbox('0'); FONTLOG.add((str(t), _b[3] - _b[1], fnt.size))
    cv.d.text((x, y + lh - base - fnt.getmetrics()[0]), str(t), fill=col(), font=fnt)
def frect(x, y, w, h, flags=0, opacity=0):
    DRAWS['frect'] += 1
    if w <= 0 or h <= 0: return
    cv.check('frect', x, y, x + w, y + h)
    if opacity:   # EdgeTX: 0 solid .. 15 clear
        box = (int(x), int(y), int(x + w), int(y + h))
        part = cv.img.crop(box)
        cv.img.paste(Image.blend(part, Image.new(part.mode, part.size, col()), (15 - int(opacity)) / 15.0), box)
        return
    cv.d.rectangle([x, y, x + w - 1, y + h - 1], fill=col())
def rect(x, y, w, h, flags=0, t=1):
    DRAWS['rect'] += 1
    cv.check('rect', x, y, x + w, y + h)
    cv.d.rectangle([x, y, x + w - 1, y + h - 1], outline=col())
def line(x1, y1, x2, y2, pattern=0, flags=0):
    DRAWS['line'] += 1
    # C: luaL_check* truncates toward zero, as in line_clip below. The EdgeTX trail fast path
    # (map.lua, OD_LITE) passes unrounded coordinates on purpose: 479.6 is drawn at 479, inside a
    # 480-wide widget; checked unrounded it read as 480.6 and failed "drawn outside the widget".
    x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
    cv.check('line', min(x1, x2), min(y1, y2), max(x1, x2) + 1, max(y1, y2) + 1)
    cv.d.line([x1, y1, x2, y2], fill=col())
def tri(x1, y1, x2, y2, x3, y3, flags=0):
    DRAWS['tri'] += 1
    cv.check('tri', min(x1, x2, x3), min(y1, y2, y3), max(x1, x2, x3) + 1, max(y1, y2, y3) + 1)
    cv.d.polygon([(x1, y1), (x2, y2), (x3, y3)], fill=col())
def circle(x, y, r, flags=0):
    DRAWS['circle'] += 1
    cv.check('circle', x - r, y - r, x + r + 1, y + r + 1)
    cv.d.ellipse([x - r, y - r, x + r, y + r], outline=col())
def fcircle(x, y, r, flags=0):
    DRAWS['fcircle'] += 1
    cv.check('fcircle', x - r, y - r, x + r + 1, y + r + 1)
    cv.d.ellipse([x - r, y - r, x + r, y + r], fill=col())
# EdgeTX version the widget sees (getVersion): OD_ETXVER=2.12.0. Up to 2.10.x the colour-LCD API
# reads coordinates unsigned (luaL_checkunsigned), so a negative one wraps; 2.11.0 switched to
# luaL_checkinteger (api_colorlcd.cpp at v2.10.5 vs v2.11.0).
ETXVER = tuple(int(v) for v in os.environ.get('OD_ETXVER', '2.9.4').split('.'))
NEG_OK = ETXVER >= (2, 11, 0)
def coord(v, what):
    v = int(v)                                   # C: luaL_check* truncates toward zero
    if v < 0 and not NEG_OK: DRAWS['negative ' + what] += 1
    return v
def line_clip(x1, y1, x2, y2, xmin, xmax, ymin, ymax, pattern=0, flags=0):
    # lcd.drawLineWithClipping: the line through the buffer's own drawLine, clip box intersected
    DRAWS['line'] += 1; DRAWS['clipline'] += 1
    x1, y1, x2, y2 = (coord(v, 'clipline') for v in (x1, y1, x2, y2))
    xmin, xmax, ymin, ymax = (coord(v, 'clipline') for v in (xmin, xmax, ymin, ymax))
    if xmax < xmin or ymax < ymin: return
    layer = cv.img.copy()
    ImageDraw.Draw(layer).line([x1, y1, x2, y2], fill=col())
    box = (max(0, xmin), max(0, ymin), min(cv.w, xmax + 1), min(cv.h, ymax + 1))   # max taken as inclusive
    if box[2] > box[0] and box[3] > box[1]: cv.img.paste(layer.crop(box), box[:2])
def hud_rect(pitch, roll, xmin, xmax, ymin, ymax, flags=0):
    # lcd.drawHudRectangle: line for line the C helper drawHudRectangle (api_colorlcd.cpp, same
    # maths in 2.9.4 .. 2.12.0). coord_t casts truncate toward zero like C.
    DRAWS['hudrect'] += 1
    xmin, xmax, ymin, ymax = (coord(v, 'hudrect') for v in (xmin, xmax, ymin, ymax))
    pitch, roll = float(pitch), float(roll)
    G2R = 0.017453293
    c = col()
    def hline(x, y, w):
        if w > 0: cv.d.line([x, y, x + w - 1, y], fill=c); cv.check('hudrect', x, y, x + w, y + 1)
    def fill(x, y, w, h):
        if w > 0 and h > 0: cv.d.rectangle([x, y, x + w - 1, y + h - 1], fill=c); cv.check('hudrect', x, y, x + w, y + h)
    dx = math.sin(G2R * roll) * pitch
    dy = math.cos(G2R * roll) * pitch * 1.85
    angle = math.tan(-G2R * roll)
    ox = 0.5 * (xmin + xmax) + dx
    oy = 0.5 * (ymin + ymax) + dy
    yw = ymax - ymin
    if roll == 0.0:
        fill(xmin, max(ymin, ymin + (yw // 2 + int(dy))), xmax - xmin, max(0, min(yw, yw // 2 - int(dy))))
    elif abs(roll) >= 180.0:
        fill(xmin, ymin, xmax - xmin, min(yw, yw // 2 + int(abs(dy))))
    else:
        inverted = abs(roll) > 90.0
        need = False
        ybot = 0 if inverted else LCD_H_C
        for s in range(yw):
            yy = ymin + s
            xx = int(ox + (yy - oy) / angle)
            if roll > 0.0:
                if xmin <= xx <= xmax: hline(xx, yy, xmax - xx + 1)
                elif xx < xmin: ybot = (max(yy, ybot) + 1) if inverted else min(yy, ybot); need = True
            else:
                if xmin <= xx <= xmax: hline(xmin, yy, xx - xmin)
                elif xx > xmax: ybot = (max(yy, ybot) + 1) if inverted else min(yy, ybot); need = True
        if need:
            ytop = ymin if inverted else ybot
            hgt = (ybot - ymin) if inverted else (ymax - ybot)
            fill(xmin, ytop, xmax - xmin, hgt)
LCD_H_C = H
bitmaps = {}
# EdgeTX's limit for all Lua bitmaps together (LUA_MEM_EXTRA_MAX, 2 MB on the colour radios): once
# over it Bitmap.open gives an empty bitmap, no error; memory comes back only when the GC has run
BMP_MAX = 2 * 1024 * 1024
bmp_mem = {'used': 0, 'peak': 0, 'refused': 0}
def bmp_free(size): bmp_mem['used'] -= int(size)
def bitmap_open(p):
    fp = sd_path(p)
    if not os.path.isfile(fp): return L.table_from({'_id': 0})   # EdgeTX: an empty bitmap, never nil
    if bmp_mem['used'] > BMP_MAX:
        bmp_mem['refused'] += 1
        return L.table_from({'_id': 0})
    img = Image.open(fp)
    img = img.convert('RGBA') if img.mode in ('RGBA', 'LA', 'P') else img.convert('RGB')   # keep transparency
    bitmaps[id(img)] = img
    size = img.width * img.height * 2
    bmp_mem['used'] += size
    bmp_mem['peak'] = max(bmp_mem['peak'], bmp_mem['used'])
    return G._OD_BMP(L.table_from({'_id': id(img), '_size': size}))
def draw_bitmap(bmp, x, y, scale=100):
    if not bmp['_id']: return                                    # empty bitmap: EdgeTX draws nothing
    img = bitmaps[bmp['_id']]
    if scale and scale != 100:   # EdgeTX: one whole-percent scale for both sides
        img = img.resize((max(1, img.width * int(scale) // 100), max(1, img.height * int(scale) // 100)))
    # EdgeTX can't clip bitmaps: overhang is allowed here; a transparent PNG is drawn through its alpha
    cv.img.paste(img, (int(x), int(y)), img if img.mode == 'RGBA' else None)

L = lua52.LuaRuntime(unpack_returned_tuples=True)
G = L.globals()
G.lcd = L.table_from({'RGB': rgb, 'setColor': set_color, 'sizeText': size_text, 'drawText': draw_text,
    'drawFilledRectangle': frect, 'drawRectangle': rect, 'drawLine': line, 'drawFilledTriangle': tri,
    'drawCircle': circle, 'drawFilledCircle': fcircle, 'drawBitmap': draw_bitmap,
    'drawLineWithClipping': line_clip, 'drawHudRectangle': hud_rect})
G.getVersion = L.eval('function() return "%d.%d.%d", "tx16s", %d, %d, %d, "EdgeTX" end' % (ETXVER * 2))
def bitmap_size(bmp):   # OpenTX / EdgeTX Bitmap.getSize(bitmap) -> width, height
    if not bmp['_id']: return 0, 0
    img = bitmaps[bmp['_id']]
    return img.width, img.height
G._OD_BMPFREE = bmp_free
G._OD_BMP = L.eval('''(function() local free = _OD_BMPFREE
  local mt = { __gc = function(b) free(b._size) end }
  return function(b) return setmetatable(b, mt) end end)()''')
G.Bitmap = L.table_from({'open': bitmap_open, 'getSize': bitmap_size})
for k, v in {'LCD_W': W, 'LCD_H': H, 'CUSTOM_COLOR': CUSTOM, 'SOLID': 0, 'SMLSIZE': 0x200, 'MIDSIZE': 0x300,
             'DBLSIZE': 0x400, 'XXLSIZE': 0x500, 'TINSIZE': 0x600, 'VALUE': 1, 'BOOL': 2, 'CENTER': 0x10000, 'RIGHT': 0x20000,
             'EVT_TOUCH_FIRST': 0x1001, 'EVT_TOUCH_BREAK': 0x1002, 'EVT_TOUCH_SLIDE': 0x1003, 'EVT_TOUCH_TAP': 0x1004,
             'EVT_VIRTUAL_ENTER': 0x2001, 'EVT_VIRTUAL_NEXT': 0x2002, 'EVT_VIRTUAL_PREV': 0x2003, 'EVT_VIRTUAL_EXIT': 0x2004}.items():
    G[k] = v

# ------------------------------------------------------------------ radio services
sim_time = [0.0]
G.getTime = lambda: int(sim_time[0] * 100)
COST = [1]   # an update costs this many times what it does here (with G._LIM = 100 / COST): the mLRS start check
G.getUsage = lambda: int((G._USE or 0) * COST[0])
played = []
G.playFile = lambda p: played.append(str(p))
G.playNumber = lambda n, unit, *a: played.append('#%d/%d' % (n, unit))   # EdgeTX: the unit is required
def dir_iter(p):
    fp = sd_path(p)
    names = sorted(os.listdir(fp)) if os.path.isdir(fp) else []
    it = iter(names)
    return lambda *a: next(it, None)
G.dir = dir_iter
# EdgeTX's del(path) (2.9 and later): 0 when deleted, 4 (FR_NO_FILE) when there is no such file
def del_file(p):
    fp = sd_path(p)
    if os.path.isfile(fp):
        os.remove(fp)
        return 0
    return 4
G['del'] = del_file
files = {}
def io_open(p, mode='r'):
    fp = sd_path(p)
    if str(mode) in ('w', 'a'):
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        h = len(files) + 1; files[h] = [fp, None]
        if str(mode) == 'w': open(fp, 'w').close()      # 'a' keeps what is there
        return h
    if not os.path.isfile(fp): return None
    h = len(files) + 1; files[h] = [open(fp, 'rb').read(), 0]; return h
def io_write(h, text):
    fp = files[h][0]
    with open(fp, 'a', encoding='latin-1') as f: f.write(str(text))
def io_read(h, n):
    data, pos = files[h]; chunk = data[pos:pos + int(n)]; files[h][1] = pos + len(chunk)
    return chunk.decode('latin-1')
def io_close(h): files.pop(h, None)
G.io = L.table_from({'open': io_open, 'read': io_read, 'write': io_write, 'close': io_close})
# the radio's clock (EdgeTX getDateTime; the flight log stamps entries with it)
G.getDateTime = lambda *a: L.table_from({'year': 2026, 'mon': 11, 'day': 10, 'hour': 9, 'min': 5, 'sec': 7})
def read_file(p):
    fp = sd_path(p)
    return open(fp, encoding='utf8').read() if os.path.isfile(fp) else None
G._READ = read_file
L.execute('''
-- EdgeTX 2.9.4: the third argument (env) does not work; the chunk gets _ENV = nil and dies at
-- its first global ("attempt to index upvalue '_ENV'", TX16S MK2 tester 2026-11-03). Same here.
function loadScript(path, mode, env)
  local src = _READ(path)
  if not src then return nil, path .. ": not found" end
  if env ~= nil then return load(src, "@" .. path, "t", nil) end
  return load(src, "@" .. path, "t", _G)
end
-- EdgeTX's widget instruction limit: hook every 200 instructions, error after 100 hooks
_MAXN = {}
function _CALL(what, f, ...)
  local n = 0
  local lim = _NOLIMIT and 1e9 or (_LIM or 100)
  _USE = 0
  if _PROF then   -- OD_PROF: sample the running function every 200 instructions
    debug.sethook(function()
      n = n + 1 _USE = n
      local k
      if _PROFPARTS then
        -- the screen part being drawn: the innermost safe(part, fn) on the stack keeps the part's
        -- name in its first local; outside drawing, the function ui.wakeup is in the middle of
        for lv = 2, 40 do
          local i = debug.getinfo(lv, "Sn")
          if not i then break end
          if i.name == "safe" then
            local nm, v = debug.getlocal(lv, 1)
            if nm == "part" then k = "draw " .. tostring(v) break end
          end
          if i.name == "wakeup" and string.find(i.short_src or "", "ui.lua", 1, true) then
            local c = debug.getinfo(lv - 1, "Sn")
            k = "update " .. ((c and c.name) or "?")
            break
          end
        end
        k = k or "other"
      elseif _PROFLINE then
        -- the line of OmniDeck code running (adapter work charged to the line that called it)
        for lv = 2, 40 do
          local i = debug.getinfo(lv, "Sl")
          if not i then break end
          local f = string.match(i.short_src or "?", "[^/]*$")
          if f ~= "etx.lua" and f ~= "[C]" then k = f .. ":" .. (i.currentline or 0) break end
        end
        k = k or "etx.lua"
      elseif _PROFCALLER then
        -- the innermost function outside the adapter (etx.lua): adapter work is charged to the
        -- OmniDeck function that asked for it
        for lv = 2, 40 do
          local i = debug.getinfo(lv, "Sn")
          if not i then break end
          local f = string.match(i.short_src or "?", "[^/]*$")
          if f ~= "etx.lua" then k = f .. ":" .. (i.linedefined or 0) .. " " .. (i.name or "?") break end
        end
        k = k or "etx.lua"
      else
        local i = debug.getinfo(2, "Sn")
        if i then k = string.match(i.short_src or "?", "[^/]*$") .. ":" .. (i.linedefined or 0) .. " " .. (i.name or "?") end
      end
      if k then _PROF[k] = (_PROF[k] or 0) + 1 end
      if n > lim then debug.sethook() error("CPU limit") end
    end, "", 200)
  else            -- the plain hook: anything extra in here counts as widget work
    debug.sethook(function() n = n + 1 _USE = n if n > lim then debug.sethook() error("CPU limit") end end, "", 200)
  end
  local ok, a = pcall(f, ...)
  debug.sethook()
  if (_MAXN[what] or 0) < n then _MAXN[what] = n end
  _LASTN = n
  if not ok then error(what .. ": " .. tostring(a), 0) end
  return a
end
''')

# telemetry
class _RadioQueue(list):
    """The radio's Lua telemetry queue. OpenTX 2.3: one 256-byte FIFO (telemetry.h
    LUA_TELEMETRY_INPUT_FIFO_SIZE) holding 8-byte S.Port packets, or CRSF frames as length + command
    + payload; a frame that doesn't fit is dropped (counted). EdgeTX has the same 256 bytes (2.9 to
    main): modelled with OD_BRIDGE_RATE (the mLRS bridge load test), else no limit."""
    def __init__(self, crsf):
        super().__init__()
        self.crsf, self.dropped = crsf, 0
    def _size(self, item):
        return (len(item[1]) + 2) if self.crsf else 8
    def append(self, item):
        if (OTX or _FIFO256) and sum(self._size(i) for i in self) + self._size(item) > 255:
            self.dropped += 1
            return
        super().append(item)
_FIFO256 = False   # True only while the bridge test (OD_BRIDGE_RATE) runs
crsf_q, sport_q = _RadioQueue(True), _RadioQueue(False)
class _ByteQueue:
    """EdgeTX (radio/src/lua/api_general.cpp, 2.9 to main): ONE byte queue for Lua. A CRSF frame goes
    in as length + command + payload, an S.Port packet as 8 bytes, and both pops take bytes from the
    front whatever they are: until 2026-12-23 this simulator had a queue for each, so it never showed
    the frames OmniDeck lost by reading both (Telemetry link = Auto, INAV 8 over mLRS mspX).
    OD_QRACE=0.02: that share of the frames arrives just after a read that found the queue empty (on
    the radio frames come in at any moment, also between OmniDeck's two reads)."""
    def __init__(self):
        self.b, self.late = bytearray(), []
        self.sent, self.whole, self.broken, self.wrong = None, 0, 0, 0   # (OD_QTEST: what was put in; read whole / damaged / by the other reader)
        self.race, self.rnd = float(os.environ.get('OD_QRACE', 0) or 0), __import__('random').Random(7)
    def push(self, side, raw):
        if self.late or (self.race and self.rnd.random() < self.race): self.late.append((side, raw))
        else: self._in(side, raw)
    def _in(self, side, raw):
        if _FIFO256 and len(self.b) + len(raw) > 255: side.dropped += 1
        else: self.b += raw
    def empty(self):   # a read that found nothing: what was on its way comes in after this one or a later one
        if self.late and self.rnd.random() < 0.34:
            for side, raw in self.late: self._in(side, raw)
            self.late = []
    def take(self, n):
        r = bytes(self.b[:n]); del self.b[:n]
        return r
    def crsf_pop(self):
        if not self.b or len(self.b) < self.b[0]: return self.empty()
        n = max(2, self.b[0])
        r = self.take(n)
        if self.sent is not None: self._count(r, SPORT)
        return (r[1] if len(r) > 1 else 0), L.table_from(list(r[2:]))
    def sport_pop(self):
        if len(self.b) < 8: return self.empty()
        r = self.take(8)
        if self.sent is not None: self._count(r, not SPORT)
        return r[0], r[1], r[2] + r[3] * 256, int.from_bytes(r[4:8], 'little')
    def _count(self, r, other):
        if r in self.sent: self.whole += 1; self.sent.discard(r)
        else: self.broken += 1
        if other: self.wrong += 1
class _Side:   # the way in for one kind of frame (crsf_q / sport_q)
    def __init__(self, crsf): self.crsf, self.dropped = crsf, 0
    def append(self, it):
        if self.crsf: raw = bytes([len(it[1]) + 2, int(it[0])] + [int(x) & 0xFF for x in it[1]])
        else: raw = bytes([int(it[0]), int(it[1]), int(it[2]) & 0xFF, int(it[2]) >> 8]) + (int(it[3]) & 0xFFFFFFFF).to_bytes(4, 'little')
        _bytes.push(self, raw)
    def clear(self): _bytes.b.clear(); _bytes.late = []
    def __len__(self): return len(_bytes.b)
if not OTX:
    _bytes = _ByteQueue()
    crsf_q, sport_q = _Side(True), _Side(False)
streaming = [True]
G.getRSSI = lambda: 90 if streaming[0] else 0
def crsf_pop():
    if not OTX: return _bytes.crsf_pop()
    if not crsf_q: return None
    cmd, data = crsf_q.pop(0)
    return cmd, L.table_from(data)
G.crossfireTelemetryPop = crsf_pop
G.crossfireTelemetryPush = lambda cmd, data: True
def sport_pop():
    if not OTX: return _bytes.sport_pop()
    if not sport_q: return None
    return tuple(sport_q.pop(0))
G.sportTelemetryPop = sport_pop
G.sportTelemetryPush = lambda *a: True

native = {}
NO_VSPD = [False]   # a link with no vertical-speed sensor (Betaflight)
NA_HOOK = [None]    # the sensor values of tools/noalt_test.py
BF_TEXT = [False]   # Betaflight's mode text while disarmed (ANGL*), not INAV's (OK)
units = {}       # EdgeTX unit numbers
STICK = [-1024]   # the radio's throttle stick (getValue("thr"))
def get_value(name):
    name = str(name)
    if name == 'tx-voltage': return 8.1
    if name == 'thr': return STICK[0]
    v = native.get(name)
    if isinstance(v, dict): return L.table_from(v)
    return v
G.getValue = get_value
# id: the sensor's name (getValue takes either), as layout2/4 read CRSF RSNR / TPWR by fi.id
G.getFieldInfo = lambda name: L.table_from({'name': str(name), 'id': str(name)}) if str(name) in native else None
sensor_list = []
def get_sensor(i):
    i = int(i)
    # EdgeTX hands back a table for every slot, a free one too (api_model.cpp luaModelGetSensor)
    if i >= 60: return None
    if i >= len(sensor_list): return L.table_from({'type': 0, 'name': '', 'unit': 0, 'prec': 0, 'id': 0, 'instance': 0})
    n = sensor_list[i]
    return L.table_from({'name': n, 'unit': units.get(n, 0)})
# EdgeTX's model.getModule returns a plain table (no enable()); with an Ethos-style check
# the link was never detected and INAV/BF over TBS showed NO TELEM (TX16S MK2, EdgeTX 2.12)
# OD_MODULES=6,5: the types of the internal and external module (modules_constants.h: 0 off, 5 Crossfire /
# ELRS / mLRS, 6 Multi, 7 R9M). Default: the external one of the link that is simulated.
MODULES = [int(x) for x in os.environ.get('OD_MODULES', '0,7' if '--sport' in sys.argv else '0,5').split(',')]
def get_module_etx(i):
    return L.table_from({'Type': MODULES[int(i)], 'protocol': 0, 'subType': 0})
G.model = L.table_from({'getSensor': get_sensor, 'getModule': get_module_etx,
                        'getInfo': lambda *a: L.table_from({'name': 'Sim Plane'})})

# ------------------------------------------------------------------ vehicle
HOME = (43.49323, 142.88785)
st = dict(lat=HOME[0], lon=HOME[1], hlat=HOME[0], hlon=HOME[1], mode=5, armed=True, thr=55, sats=14, hdop=0.8,
          altmsl=160, volt=15.8, curr=12.3, mah=0, alt=0, vs=0, **{'as': 17.0}, gs=18.5, yaw=0, roll=0, pitch=0,
          wdir=270, wspd=4.2, wpn=0, wpd=0, wpb=0)

feed_n = [0]
LINK_OVR = {}   # CRSF link sensors to override (diversity / mLRS test)
def feed():
    feed_n[0] += 1
    if NATIVE:
        fm = st.get('fm') or ('ANGL' if st['armed'] else 'ANGL*' if BF_TEXT[0] else 'OK')
        native.update({'GPS': {'lat': st['lat'], 'lon': st['lon']}, 'Alt': st['alt'], 'VSpd': st['vs'],
                       'GSpd': st['gs'] * 3.6, 'Hdg': st['yaw'], 'Yaw': st['yaw'], 'Sats': st['sats'],
                       'Roll': st['roll'], 'Ptch': -st['pitch'], 'RxBt': st['volt'], 'Curr': st['curr'],
                       'Capa': st['mah']})
        if NO_VSPD[0]: native.pop('VSpd', None)
        if st.get('noyaw'):
            native.pop('Yaw', None)
            if 'Yaw' in sensor_list: sensor_list.remove('Yaw')
        if st.get('nobaro'): native.pop('Alt', None)
        if NA_HOOK[0]: NA_HOOK[0]()
        if SPORT:
            native.update({'Tmp1': st.get('tmp1') or (14 if st['armed'] else 1), 'RSSI': 88 - feed_n[0] % 2, 'VFAS': st['volt']})
            for k in ('RxBt', 'Capa', 'Yaw'): native.pop(k, None)
        else:
            native.update({'FM': fm, 'RQly': 96, '1RSS': -72 - feed_n[0] % 2, 'RSNR': 9, 'TPWR': 250})
            if not SPORT: native.update(LINK_OVR)
        units.update({'GSpd': 7, 'Alt': 9, 'VSpd': 5, 'Hdg': 20, 'Roll': 20, 'Ptch': 20})
        for n in native:
            if n not in sensor_list: sensor_list.append(n)
        return
    native.update({'RQly': 96, '1RSS': -72, 'RSNR': 9, 'TPWR': 250} if not SPORT else {'RSSI': 88})
    if not SPORT: native.update(LINK_OVR)
    if os.environ.get('OD_APVSPD'):   # ArduPilot 4.6 and later: its CRSF vario frames
        native['VSpd'] = st['vs']
        if 'VSpd' not in sensor_list: sensor_list.append('VSpd')
    pk = packets(st)
    if SPORT:
        for a, v in pk: sport_q.append([0x1B, 0x10, a, v])
    else:
        for i in range(0, len(pk), 6):
            grp = pk[i:i + 6]
            data = [0xF2, len(grp)]
            for a, v in grp:
                data += [a & 0xFF, a >> 8, v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF]
            crsf_q.append((0x80, data))
def send_text(t, sev=6):
    for chunk in text_chunks(t, sev):
        if SPORT: sport_q.append([0x1B, 0x10, 0x5000, chunk])
        else: crsf_q.append((0x80, [0xF0, 0x00, 0x50, chunk & 0xFF, (chunk >> 8) & 0xFF, (chunk >> 16) & 0xFF, chunk >> 24]))

# ------------------------------------------------------------------ load the widget like EdgeTX does
CALL = G._CALL
G._NOLIMIT = bool(os.environ.get('OD_NOLIMIT'))
if OTX:
    L.execute('''
    lcd.sizeText, lcd.drawFilledTriangle, lcd.drawCircle, lcd.drawFilledCircle = nil, nil, nil, nil
    lcd.drawLineWithClipping, lcd.drawHudRectangle = nil, nil   -- OpenTX: Yaapu falls back to Lua for both
    dir = nil
    getVersion = function() return "2.3.15", "x10", 2, 3, 15 end
    ''')
    # OpenTX 2.3.0+ has getUsage() (api_general.cpp): percent of the 10,000-instruction limit used
    # so far in this call, counted live by its hook (interface.cpp). One sim hook = 200 = 2 %.
    G.getUsage = lambda: int(2 * (G._USE or 0))
    G._LIM = 50            # 50 hooks x 200 = 10,000 instructions
    # measure, don't stop: every update runs to the end and its count is recorded against 50
    G._NOLIMIT = not os.environ.get('OD_OTX_STRICT')
_NOLIM0 = G._NOLIMIT
# EdgeTX 2.9 strings have no metatable: text:sub(...) fails there with "attempt to index
# local 'text' (a string value)" (TX16S MK2 tester, 2026-11-03). Only string.sub(text, ...) works.
L.execute('debug.setmetatable("", nil)')
# OD_NONATIVE=1: the widget as before, without EdgeTX's clipped line and HUD fill (reference runs)
if os.environ.get('OD_NONATIVE'): L.execute('lcd.drawLineWithClipping, lcd.drawHudRectangle = nil, nil')
main_chunk = G.loadScript('/WIDGETS/OmniDeck/main.lua')
assert main_chunk is not None, 'main.lua did not compile'
widget_def = CALL('load', main_chunk)
assert widget_def['name'] == 'OmniDeck'
opts = {}
for i in range(1, 20):
    o = widget_def['options'][i]
    if o is None: break
    opts[o[1]] = o[3]
assert len(opts) <= 5, 'EdgeTX takes at most 5 options on older versions: %s' % list(opts)
print('options', opts)
options = L.table_from(opts)
FULL = L.table_from({'x': 0, 'y': 0, 'w': W, 'h': H})
wd = CALL('create', widget_def['create'], FULL, options)
# the welcome plays from create(), before any update, as Yaapu's: EdgeTX only updates the screen on
# show, so a widget on another screen at power-on would otherwise stay silent
if not OTX:
    assert played == ['/WIDGETS/OmniDeck/audio/Aria/omniready.wav'], 'welcome from create(): %s' % played
S = None
worst = {}
heavy = []

_TAPGAP = [False]
def frame(evt=0, touch=None, zone=None):
    """one refresh: evt 0 = full screen without an event, None = in a layout zone"""
    global cv
    # a finger needs time between two presses (main.lua drops a press within 80 ms of the last):
    # 0.1 s of ordinary refreshes first, as the radio would run them
    if evt in (G.EVT_TOUCH_FIRST, G.EVT_TOUCH_TAP) and not _TAPGAP[0]:
        _TAPGAP[0] = True
        try: step(0.1)
        finally: _TAPGAP[0] = False
    cv = Canvas(W, H) if zone is None else Canvas(zone[0], zone[1])
    if zone is not None:
        wd.zone = L.table_from({'x': 0, 'y': 0, 'w': zone[0], 'h': zone[1]})
    t = L.table_from(touch) if touch else None
    if OTX:
        CALL('refresh', widget_def['refresh'], wd)          # OpenTX: refresh(widget) only
    else:
        CALL('refresh', widget_def['refresh'], wd, evt, t)
    key = 'page%s%s' % (wd.page, '' if zone is None else ' zone')
    worst[key] = max(worst.get(key, 0), G._LASTN)
    if G._LASTN >= 80: heavy.append((G._LASTN, round(sim_time[0], 2), key, evt))
    if zone is not None:
        wd.zone = FULL
    assert not cv.outside, 'drawn outside the widget: %s' % cv.outside[:5]

# the radio updates the widget about every 50 ms; ArduPilot's passthrough brings
# one full set of values (about three CRSF frames) every quarter second
REFRESH_S, FEED_S = 0.05, 0.25
pre_frame = []   # called before every refresh (the bridge load: frames arrive between updates)
last_feed = [-1.0]
def step(dt=0.1, n=1):
    for _ in range(n):
        end = sim_time[0] + dt - 1e-9
        while sim_time[0] < end:
            sim_time[0] += REFRESH_S
            if sim_time[0] - last_feed[0] >= FEED_S - 1e-9:
                last_feed[0] = sim_time[0]
                feed()
            for _h in pre_frame: _h()
            frame()

UIm = None
def ui_module():
    # ui.lua's table: the upvalue UI of refresh
    get = L.execute('''return function(f, name) for i = 1, 200 do local n, v = debug.getupvalue(f, i)
        if n == nil then return nil end if n == name then return v end end end''')
    return get(widget_def['refresh'], 'UI')

step(0.1, 40)
UIm = ui_module()
if OTX_PANELS or ETX_PANELS:
    pdir = (os.path.join(build_edgetx.target_dir(True), 'WIDGETS', 'OmniDeck', 'otx') if OTX_PANELS
            else os.path.join(build_edgetx.target_dir(False), 'WIDGETS', 'OmniDeck', 'fixed'))
    os.makedirs(pdir, exist_ok=True)
    for unit in (range(4) if OTX_PANELS else [0]):
        wd.spdUnit = unit
        cv = Canvas(W, H)
        px, py, pw, ph = UIm.exportPanel(wd, W, H)
        key = {0: 'kmh', 1: 'ms', 2: 'kt', 3: 'mph'}[unit]
        img = cv.img.crop((int(px), int(py), int(px + pw), int(py + ph))).convert('RGB')
        out = os.path.join(pdir, ('panel_%dx%d_%s.png' % (W, H, key)) if OTX_PANELS else ('panel_%dx%d.png' % (W, H)))
        img.save(out, optimize=True)
        print('wrote', out, img.size)
    wd.spdUnit = 0
    # the HUD's fixed layer (hud.lua H.drawFixed) on a transparent background, drawn over the
    # horizon each update as Yaapu draws its hud.png; the canvas magenta is the transparency
    cv = Canvas(W, H)
    hx, hy, hw, hh = UIm.exportHud(wd, W, H)
    img = cv.img.crop((int(hx), int(hy), int(hx + hw), int(hy + hh))).convert('RGBA')
    img.putdata([(0, 0, 0, 0) if p[:3] == (255, 0, 255) else p for p in img.getdata()])
    out = os.path.join(pdir, 'hud_%dx%d.png' % (int(hw), int(hh)))
    img.save(out, optimize=True)
    print('wrote', out, img.size, 'opaque px', sum(1 for p in img.getdata() if p[3]))
    if ETX_PANELS:
        # Layout 2: its fixed layer (page background, boxes, bar outlines, labels), and the
        # overlay for its narrower HUD
        cv = Canvas(W, H)
        px, py, pw, ph = UIm.exportL2(wd, W, H)
        img = cv.img.crop((int(px), int(py), int(px + pw), int(py + ph))).convert('RGB')
        out = os.path.join(pdir, 'l2_%dx%d.png' % (W, H))
        img.save(out, optimize=True)
        print('wrote', out, img.size)
        cv = Canvas(W, H)
        hx, hy, hw, hh = UIm.exportL2Hud(wd, W, H)
        img = cv.img.crop((int(hx), int(hy), int(hx + hw), int(hy + hh))).convert('RGBA')
        img.putdata([(0, 0, 0, 0) if p[:3] == (255, 0, 255) else p for p in img.getdata()])
        out = os.path.join(pdir, 'hud_%dx%d.png' % (int(hw), int(hh)))
        img.save(out, optimize=True)
        print('wrote', out, img.size)
        # Layout 3: Layout 1's blocks without AS / GS beside a HUD as narrow as Layout 2's
        cv = Canvas(W, H)
        px, py, pw, ph = UIm.exportPanel(wd, W, H, True)
        img = cv.img.crop((int(px), int(py), int(px + pw), int(py + ph))).convert('RGB')
        out = os.path.join(pdir, 'panel3_%dx%d.png' % (W, H))
        img.save(out, optimize=True)
        print('wrote', out, img.size)
        cv = Canvas(W, H)
        hx, hy, hw, hh = UIm.exportHud(wd, W, H, True)
        img = cv.img.crop((int(hx), int(hy), int(hx + hw), int(hy + hh))).convert('RGBA')
        img.putdata([(0, 0, 0, 0) if p[:3] == (255, 0, 255) else p for p in img.getdata()])
        out = os.path.join(pdir, 'hud_%dx%d.png' % (int(hw), int(hh)))
        img.save(out, optimize=True)
        print('wrote', out, img.size)
        # Layout 5 LRS: its fixed layer and HUD overlay
        cv = Canvas(W, H)
        px, py, pw, ph = UIm.exportL5(wd, W, H)
        img = cv.img.crop((int(px), int(py), int(px + pw), int(py + ph))).convert('RGB')
        out = os.path.join(pdir, 'l5_%dx%d.png' % (W, H))
        img.save(out, optimize=True)
        print('wrote', out, img.size)
        cv = Canvas(W, H)
        hx, hy, hw, hh = UIm.exportL5Hud(wd, W, H)
        img = cv.img.crop((int(hx), int(hy), int(hx + hw), int(hy + hh))).convert('RGBA')
        img.putdata([(0, 0, 0, 0) if p[:3] == (255, 0, 255) else p for p in img.getdata()])
        out = os.path.join(pdir, 'hud_%dx%d.png' % (int(hw), int(hh)))
        img.save(out, optimize=True)
        print('wrote', out, img.size)
    sys.exit(0)
def msl_test():
    """INAV over CRSF: the MSL is asked for (INAV 7 - 9 send the height as the GPS altitude; MomoBrut, INAV 8 over
    ELRS, 2026-12-23: "MSL is not working, keep showing AGL"). The checks: tools/fake_rawgps.py"""
    import fake_rawgps
    global REFRESH_S
    _keep = (wd.page, wd.layout, st['armed'], st.get('fm'), st['sats'], G.crossfireTelemetryPush, REFRESH_S)
    _keep2 = (G.sportTelemetryPush, wd.checkPage, wd.sumAuto)
    wd.checkPage, wd.sumAuto = 1, 0
    REFRESH_S = max(REFRESH_S, 0.1)   # (10 screens a second are enough here)
    _py = lambda t: [int(t[k]) for k in range(1, len(t) + 1)]
    _f = [None]
    if NATIVE and 'GAlt' not in sensor_list: sensor_list.append('GAlt')
    def _new(ver, link, ground, sea=False):
        f = _f[0] = fake_rawgps.RawGps(ver, link, lambda: (st['lat'] + f.shift, st['lon']), lambda: f.ground + f.h)
        f.shift, f.drift, f.ground, f.h, f.sea = 0.0, 0.0, ground, 0.0, sea or ver >= 10   # sea: the sensor is the sea level (INAV 10, Betaflight)
        UIm.T.resetModel(); UIm.T.bridgeAt = None; crsf_q.clear()   # (no mLRS bridge heard just now)
        G.crossfireTelemetryPush = lambda cmd, data: f.push(int(cmd), _py(data), sim_time[0])
        G.sportTelemetryPush = lambda *a: f.sport_push(*[int(x) for x in a[:4]], sim_time[0]) if len(a) >= 4 else True
        return f
    def _go(fm, h, secs, sats=14):
        st['fm'], st['sats'], st['armed'] = fm, sats, fm not in ('OK', 'WAIT', '!ERR') and fm[-1] not in '*!?'
        for _ in range(round(secs / 0.2)):
            f = _f[0]; f.h = h
            if NATIVE: native['GAlt'] = h + f.drift + (f.ground if f.sea else 0)
            for x in f.due(sim_time[0]):
                if x[0] == 0x32: sport_q.append((0x1B, 0x32) + x[1])
                else: crsf_q.append(x)
            step(0.2)
    def _pages():
        # not on the PARAMS / TOOLS page, and only for the layout that shows it
        for _pg, _ly in ((6, 5), (7, 5), (1, 3)):
            f = _new(8, 'crsf', 655); wd.page, wd.layout = _pg, _ly
            _go('OK', 0.0, 8)
            assert wd.page == _pg and f.asked == 0, ('asked on page / layout', _pg, _ly, wd.page, f.log)
        wd.page, wd.layout = 1, 5
        print('MSL: not asked on PARAMS / TOOLS or with another layout OK')
    wd.page, wd.layout = 1, 5
    def _page(n, ly): wd.page, wd.layout = n, ly
    _lk = ('sport' if SPORT else 'crsf') if NATIVE else ('apsport' if SPORT else 'ap')
    def _shot(name):
        del TEXTBOX[:]; frame(); cv.img.convert('RGB').save(os.path.join(OUT, name + '_%dx%d.png' % (W, H)))
        return [(b[0], b[3], W) for b in TEXTBOX]
    _vs = fake_rawgps.versions(_new, _go, lambda: UIm.T.s, UIm.T, _page, _lk, _shot)
    fake_rawgps.run(_new, _go, lambda: UIm.T.s, UIm.T, ([_pages] if _lk == 'crsf' else []) + _vs, msl=_lk == 'crsf')
    G.crossfireTelemetryPush, REFRESH_S = _keep[5:]
    G.sportTelemetryPush, wd.checkPage, wd.sumAuto = _keep2
    wd.page, wd.layout, st['armed'], st['fm'], st['sats'] = _keep[:5]
    if NATIVE: native.pop('GAlt', None); sensor_list.remove('GAlt')
    crsf_q.clear(); sport_q.clear(); UIm.T.resetModel(); step(0.2, 40)
def bfmav_msl_test(part=None):
    """Betaflight over mLRS mavlinkX: the MSL moves with the height (the checks: tools/bf_msl.py)"""
    import bf_msl
    global REFRESH_S
    _keep = (wd.page, wd.layout, wd.sumAuto, REFRESH_S)
    wd.page, wd.layout, wd.sumAuto = 1, 5, 0
    REFRESH_S = max(REFRESH_S, 0.1)
    def _sensor(which, v):
        k = {'gps': 'GAlt', 'alt': 'Alt', 'vspd': 'VSpd'}[which]
        if v is None:
            native.pop(k, None)
            if k in sensor_list: sensor_list.remove(k)
        else:
            native[k] = v
            if NATIVE and k == 'GAlt':   # one CRSF frame has them all
                native['Sats'] = st['sats']; native['GPS'] = {'lat': st['lat'], 'lon': st['lon']}
            if k not in sensor_list: sensor_list.append(k)
    bf_msl.check(type('Sim', (), dict(T=UIm.T, st=st, native=NATIVE, dt=0.1, now=lambda s: sim_time[0], step=lambda s, dt: step(dt),
                                      clear=lambda s: crsf_q.clear(), sensor=lambda s, k, v: _sensor(k, v),
                                      bridge=lambda s, d: crsf_q.append((0x82, d))))(), part)
    wd.page, wd.layout, wd.sumAuto, REFRESH_S = _keep
    step(0.2, 40)
if os.environ.get('OD_MSLTEST', '')[:2] == 'bf': bfmav_msl_test(int(os.environ['OD_MSLTEST'][2:])); sys.exit(0)   # bf1 ... bf12
if os.environ.get('OD_MSLTEST'): msl_test(); sys.exit(0)   # (only this: the MSL and the firmware version; 1/4 ... 4/4: in parts)

# OD_QTEST=1 (with --native, OD_QRACE=0.02): the one Lua queue under a steady stream, as on the radio: 31
# mLRS bridge frames a second, or 30 S.Port packets a second in uneven bunches. Every frame must come out
# whole, none through the other link's reader. OD_MODULES says which RF modules the model has on.
if os.environ.get('OD_QTEST'):
    _r = _bytes.rnd
    _bytes.b.clear(); _bytes.late = []; _bytes.sent = set()
    _nq, _upd = 0, 450
    for _i in range(_upd):
        for _ in range(_r.choice((2, 3, 3, 4)) if not SPORT else _r.choice((0, 1, 2, 3, 4, 5, 6))):
            _nq += 1
            _pl = [_nq & 0xFF, _nq >> 8] + [_r.randrange(256) for _ in range(14)]
            if SPORT: _raw = [0x1B, 0x32, _pl[0] + 256 * _pl[1], int.from_bytes(bytes(_pl[2:6]), 'little')]
            else: _raw = (0x82, [0x66, _nq & 0xFF, 16] + _pl)
            _bytes.sent.add(bytes([0x1B, 0x32, _pl[0], _pl[1]] + _pl[2:6]) if SPORT else bytes([len(_raw[1]) + 2, 0x82] + _raw[1]))
            (sport_q if SPORT else crsf_q).append(_raw)
        step(0.1)
    _lost = _nq - _bytes.whole
    print('one queue, %s stream, modules %s, setting %s: %d frames in %d s, %d read whole, %d damaged, %d by the wrong reader' % (
        'S.Port' if SPORT else 'mLRS', MODULES, wd.linkMode, _nq, _upd / 10, _bytes.whole, _bytes.broken, _bytes.wrong))
    assert _bytes.broken == 0 and _bytes.wrong == 0 and _lost <= 6, 'the telemetry queue is read whole'
    print('TELEMETRY QUEUE OK')
    sys.exit(0)
S = UIm.T.s
print('decoded: fc %s link %s mode %s armed %s alt %s gspd %s aspd %s volt %s sats %s lq %s rssi %s' % (
    S.fc, S.link, S.mode, S.armed, S.alt, S.gspd, S.aspd, S.volt, S.sats, S.lq, S.rssi))
if NATIVE:
    assert S.fc == 'INAV/BF' and S.armed is True and abs(S.gspd - st['gs']) < 0.1, 'native decode'
    assert S.mode == ('ANGLE' if SPORT else 'ANGL'), S.mode
    if not SPORT:
        # PX4 over ELRS / Crossfire (tester 2026-12-07): PX4's own CRSF mode names, no disarmed
        # mark -> PX4, arming unknown (never ARMED), modes as sent; an INAV / BF text ends it
        for _fm, _want in (('Position', 'Position'), ('Auto', 'Auto'), ('(unknown)', 'Unknown'), ('Manual', 'Manual')):
            st['fm'] = _fm
            step(0.2, 6)
            assert S.px4 and S.px4crsf and S.mode == _want and S.armed is None, ('PX4 CRSF', _fm, S.mode, S.armed, S.px4)
        st['fm'] = None
        step(0.2, 6)
        assert not S.px4 and not S.px4crsf and S.armed is True and S.mode == 'ANGL', ('INAV text ends PX4', S.mode, S.armed, S.px4)
        print('PX4 over ELRS CRSF (EdgeTX): own mode names, arming unknown OK')
else:
    assert S.fc == 'ArduPilot' and S.mode == 'FBWA' and S.armed is True, 'passthrough decode'
    assert abs(S.aspd - st['as']) < 0.6 and abs(S.gspd - st['gs']) < 0.6 and S.cap == 5000, 'speeds and capacity'
    assert S.link == ('S.Port' if SPORT else 'CRSF')

# fly a bit so the map, trail and figures have something to show
for k in range(120):
    st['yaw'] = (st['yaw'] + 2) % 360
    st['lat'], st['lon'] = project(st['lat'], st['lon'], st['gs'] * 0.5, st['yaw'])
    st['alt'] = min(120, st['alt'] + 1.5); st['mah'] += 20; st['roll'] = 20; st['pitch'] = 5
    step(0.5)
if not NATIVE: send_text('Low battery! Check RTL', 4)
step(0.1, 10)

if OTX:
    # OpenTX budget per page: instructions per refresh against the 10,000 limit
    OTX_LIM = 50
    _starved = L.execute('''return function(f) for i = 1, 200 do local n, v = debug.getupvalue(f, i)
        if n == nil then return nil end if n == "E" then return v.lcd.starved end end end''')(widget_def['refresh'])
    STARVED = {}
    MEDIAN = {}
    def otx_page(page, frames=40, mission=False, name=None):
        wd.page = page
        worst_n = 0
        cut = 0
        all_n = []
        if mission and os.environ.get('OD_PROF'):
            G._PROF = L.table_from({})
        for _ in range(frames):
            st['yaw'] = (st['yaw'] + 2) % 360
            st['lat'], st['lon'] = project(st['lat'], st['lon'], st['gs'] * 0.5, st['yaw'])
            if mission: st['wpn'] = 60
            for _ in range(3 if mission else 1): feed()
            sim_time[0] += 0.05
            frame()
            worst_n = max(worst_n, G._LASTN)
            all_n.append(G._LASTN)
            if _starved and _starved(): cut += 1
        STARVED[name] = cut
        MEDIAN[name] = sorted(all_n)[len(all_n) // 2]
        if mission and os.environ.get('OD_PROF'):
            prof[name] = sorted(((int(v), str(k)) for k, v in G._PROF.items()), reverse=True)
            G._PROF = None
        return worst_n
    rep = {}
    prof = {}
    for page, name in ((1, 'main'), (2, 'map'), (3, 'messages'), (5, 'sensor check')):
        if os.environ.get('OD_PROF'):
            G._PROF = L.table_from({})
            G._PROFPARTS = os.environ.get('OD_PROF') == 'parts'   # OD_PROF=parts: by screen part
            G._PROFCALLER = os.environ.get('OD_PROF') == 'caller' # OD_PROF=caller: adapter work charged to its caller
            G._PROFLINE = os.environ.get('OD_PROF') == 'line'     # OD_PROF=line: by line of OmniDeck code
        DRAWS.clear()
        rep[name] = otx_page(page, name=name)
        print('  draws per update on %s: %s' % (name, {k: round(v / 40) for k, v in sorted(DRAWS.items())}))
        if os.environ.get('OD_PROF'):
            prof[name] = sorted(((int(v), str(k)) for k, v in G._PROF.items()), reverse=True)
            G._PROF = None
        cv.img.save(os.path.join(OUT, 'otx_%s_%s.png' % (name.replace(' ', '_'), tag)))
    get = L.execute('''return function(f, name) for i = 1, 200 do local n, v = debug.getupvalue(f, i)
        if n == nil then return nil end if n == name then return v end end end''')
    TAB, NL = chr(9), chr(10)
    lines = ['QGC WPL 110', TAB.join(['0', '1', '0', '16', '0', '0', '0', '0', '%.7f' % HOME[0], '%.7f' % HOME[1], '0', '1'])]
    for i in range(1, 121):
        la, lo = project(HOME[0], HOME[1], 150 + 25 * i, (i * 37) % 360)
        lines.append(TAB.join([str(i), '0', '3', '16', '0', '0', '0', '0', '%.7f' % la, '%.7f' % lo, '100', '1']))
    open(sd_path('/WIDGETS/OmniDeck/missions/big.waypoints'), 'w').write(NL.join(lines) + NL)
    # OpenTX draws no missions (ui.lua): the file is offered and must not show; these two runs
    # are the waypoint flight (active WP, 0x500D) with telemetry at 3x the normal rate
    UIm.MI.loadFile('big.waypoints')
    _m = UIm.MI.current()
    assert (_m[0] if isinstance(_m, tuple) else _m) is None, 'OpenTX: no mission'
    assert UIm.MSPC.state() == 'off', 'OpenTX: no INAV mission download'
    rep['main, WP flight, 3x feed'] = otx_page(1, mission=True, name='main, WP flight, 3x feed')
    rep['map, WP flight, 3x feed'] = otx_page(2, mission=True, name='map, WP flight, 3x feed')
    st['armed'] = False
    step(0.2, 12)
    rep['flight summary'] = otx_page(4, name='flight summary') if wd.page == 4 else None
    if rep['flight summary'] is not None:
        cv.img.save(os.path.join(OUT, 'otx_flight_summary_%s.png' % tag))
    print('OpenTX telemetry queue (256 bytes): %d CRSF / %d S.Port frames dropped while full' % (crsf_q.dropped, sport_q.dropped))
    print('OpenTX budget (limit %d instructions per call):' % (OTX_LIM * 200))
    for k, n in rep.items():
        if n is None: print('  %-24s not reached' % k); continue
        print('  %-24s %6d instructions  %4d%%  %-4s  median %3d%%  drawing cut short in %d of 40 updates' % (k, n * 200, round(100 * n / OTX_LIM), 'OK' if n <= OTX_LIM * 0.88 else 'OVER', round(100 * MEDIAN.get(k, 0) / OTX_LIM), STARVED.get(k, 0)))
    for name, rows in prof.items():
        tot = sum(c for c, _ in rows) or 1
        print('profile %s (%d samples over 40 updates):' % (name, tot))
        for c, k in rows[:int(os.environ.get('OD_PROF_TOP', '14'))]:
            print('  %5.1f%%  %s' % (100 * c / tot, k))
    sys.exit(0)

def render(name, page):
    wd.page = page
    frame()
    p = os.path.join(OUT, name)
    cv.img.save(p)
    print('wrote', p)

for page, name in ((1, 'main'), (2, 'map'), (3, 'msgs')):
    render('etx_%s_%s.png' % (name, tag), page)
# --shots: the screenshots above only, no tests (layout work)
if '--shots' in sys.argv:
    sys.exit(0)
# near wings level the roll pointer meets the heading box: the box must stay on top (as drawn live)
_r, _p = st['roll'], st['pitch']
for rl in (0, 3, -3):
    st['roll'], st['pitch'] = rl, 0
    step(0.5)
    render('etx_main_roll%+d_%s.png' % (rl, tag), 1)
st['roll'], st['pitch'] = _r, _p
step(0.5)

# OD_GEO=1: the horizon's ground edge must lie on the white horizon line at any attitude. Every
# sky/ground boundary in a column must have the line within 2 px. Columns left and right of the
# aircraft symbol, between the tapes.
if os.environ.get('OD_GEO'):
    SKY, GND, WHT = (40, 110, 190), (130, 80, 40), (255, 255, 255)
    gx, gy = W / 480, H / 272
    cols = [int(x * gx) for x in range(52, 88, 3)] + [int(x * gx) for x in range(184, 214, 3)]
    geo_bad, tiles = [], []
    keep = (st['roll'], st['pitch'])
    for roll, pitch in ((0, 0), (0, 10), (0, -15), (30, 0), (30, 10), (-30, 10), (45, 20), (60, 10),
                        (-60, -10), (89, 0), (90, 5), (120, 5), (150, -10), (179, 0), (-170, 5)):
        st['roll'], st['pitch'] = roll, pitch
        wd.page = 1
        step(1.0, 1)
        frame()
        im = cv.img
        bad = 0
        bounds = 0
        for x in cols:
            last, gap_white, gap = None, False, 0
            for y in range(int(28 * gy), int(248 * gy)):
                p = im.getpixel((x, y))
                k = 's' if p == SKY else ('g' if p == GND else None)
                if k is None:
                    gap += 1
                    if p == WHT: gap_white = True
                    continue
                if last is not None and k != last:
                    bounds += 1
                    near = gap_white or any(im.getpixel((x, yy)) == WHT for yy in range(y - 3 - gap, y + 3))
                    if not near or gap > 4: bad += 1
                last, gap_white, gap = k, False, 0
        geo_bad.append((roll, pitch, bounds, bad))
        tiles.append((roll, pitch, im.crop((0, int(24 * gy), int(270 * gx), int(252 * gy))).resize((270, 228))))
    st['roll'], st['pitch'] = keep
    print('GEO (roll, pitch, boundaries checked, off the line):', geo_bad)
    sheet = Image.new('RGB', (270 * 5, 228 * 3), (0, 0, 0))
    for i, (r, p, t) in enumerate(tiles):
        sheet.paste(t, ((i % 5) * 270, (i // 5) * 228))
        ImageDraw.Draw(sheet).text(((i % 5) * 270 + 4, (i // 5) * 228 + 200), 'roll %d pitch %d' % (r, p), fill=(255, 255, 0))
    sheet.save(os.path.join(OUT, 'geo_%s.png' % tag))
    assert all(b == 0 for _, _, _, b in geo_bad), 'ground edge off the horizon line: %s' % geo_bad
    assert DRAWS['negative clipline'] == 0 and DRAWS['negative hudrect'] == 0, 'negative coordinates on %s' % (ETXVER,)

# test42 main page: blocks HOME (TOT note) | FLIGHT TIME, ALT | AS / GS (GS alone without
# airspeed), no MAX AS / MAX GS; the tapes are labelled with the unit alone
wd.page = 1
del TEXTS[:]
frame()
txt = list(TEXTS)
S = UIm.T.s
L2SIM = os.environ.get('OD_LAYOUT') == '2'   # Layout 2 has no ALT / AS / GS blocks (the HUD has both)
L4SIM = False   # LR (layout 4) was dropped 2026-12-17: a model saved on it shows LRS
L5SIM = os.environ.get('OD_LAYOUT', '5') == '5'   # LRS: HUD boxes, text columns, bars; fixed/l5_WxH.png
if L5SIM:
    want = ['V', 'km/h', 'm'] + ([] if NATIVE else ['GS', 'WS', 'M']) + (['88', 'dB'] if SPORT else ['96', '%', '-72', 'dBm', '250', 'mW'])
    for v in want:
        assert v in txt, ('LRS value', v, txt)
    if os.environ.get('OD_BATTMAIN') == '1': assert '3.95V' in txt and '15.8V pack' in txt, ('LRS average cell', txt)
    else: assert '15.8V' in txt and '3.95V cell' in txt, ('LRS BATT', txt)
    assert any(t[:2] in ('N ', 'S ') and '.' in t for t in txt) and any(t[:2] in ('E ', 'W ') and '.' in t for t in txt), ('LRS GPS', txt)
    assert not any(t in ('THR', 'RPM') for t in txt), ('LRS has no throttle', txt)
    # TIME (and REM once 30 s are flown with a pack size) as minutes:seconds
    import re as _re
    assert any(_re.fullmatch(r'\d{2,3}:\d\d', t) for t in txt), ('LRS TIME mm:ss', txt)
    _get = L.execute('''return function(f, name) for i = 1, 200 do local n, v = debug.getupvalue(f, i)
        if n == nil then return nil end if n == name then return v end end end''')
    L5m = _get(UIm.exportL5, 'layout5')()
    # REM arithmetic (worked example: 5000 mAh, 20 %, 600 s flown, 1500 mAh, 12 km, 3 km home = 850 s)
    _f = L.eval('function(t) return t end')
    def _rem(s, f, ft, res=20, now=None):
        return L5m.remaining(L.table_from(s), L.table_from(f), ft, res, now)
    assert abs(_rem({'armed': True, 'cap': 5000, 'mah': 1500, 'homeDist': 3000}, {'used': 1500, 'dist': 12000}, 600) - 850) < 1e-6
    assert abs(_rem({'armed': True, 'cap': 5000, 'mah': 1500}, {'used': 1500, 'dist': 12000}, 600) - 1000) < 1e-6   # no GPS home
    assert _rem({'armed': True, 'cap': 5000, 'mah': 1500}, {'used': 1500}, 20) is None                              # under 30 s
    assert _rem({'armed': False, 'cap': 5000, 'mah': 1500}, {'used': 1500}, 600) is None                            # disarmed
    assert _rem({'armed': True, 'mah': 1500}, {'used': 1500}, 600) is None                                          # no pack size
    assert _rem({'armed': True, 'cap': 5000, 'mah': 1500, 'link': 'S.Port', 'fc': 'INAV'}, {'used': 1500}, 600) is None        # INAV / BF S.Port: held
    assert abs(_rem({'armed': True, 'cap': 5000, 'mah': 1500, 'link': 'S.Port', 'fc': 'ArduPilot'}, {'used': 1500}, 600) - 1000) < 1e-6   # ArduPilot S.Port
    assert abs(_rem({'armed': True, 'cap': 5000, 'mah': 1500, 'link': 'CRSF', 'fc': 'INAV'}, {'used': 1500}, 600) - 1000) < 1e-6        # INAV CRSF
    assert _rem({'armed': True, 'cap': 5000, 'mah': 4500}, {'used': 1500}, 600) == 0                                # past the reserve
    assert abs(_rem({'armed': True, 'cap': 5000, 'mah': 1500, 'homeDist': 3000}, {'used': 1500, 'dist': 50}, 600) - 1000) < 1e-6  # < 100 m flown
    # ArduPilot: 2 min armed on the ground before flying: the burn over the 12 min armed (1500 / 720)
    assert abs(_rem({'armed': True, 'cap': 5000, 'mah': 1500}, {'used': 1500, 'startT': 0}, 600, 20, 720) - 1200) < 1e-6
    print('LRS REM arithmetic OK')
    # what REM shows now (cell 8: the text ending at its right edge)
    del TEXTBOX[:]; frame()
    _g0 = L5m.geo(W, H)
    _r = [b[0] for b in TEXTBOX if abs(b[3] - _g0.cell[8].right) < 1 and _g0.cell[8].cy - 30 < b[2] < _g0.cell[8].cy + 30]
    print('LRS REM shown: %s (fc %s, cap %s, mah %s, armed %s, flight %s s, home %s m)' % (_r[-1] if _r else None, UIm.T.s.fc, UIm.T.s.cap, UIm.T.s.mah, UIm.T.s.armed, UIm.FS.timer(L.eval('os.clock')()), UIm.T.s.homeDist))
    # past 99 minutes: TIME 123:45 and REM 104:10 step down a size, inside their cells, clear of the labels
    _s = UIm.T.s
    if _s.cap and _s.mah and _s.armed:
        _real_t, _real_live = UIm.FS.timer, UIm.FS.live
        _left = _s.cap * 0.8 - _s.mah
        UIm.FS.timer = L.eval('function(now) return 7425, true end')
        UIm.FS.live = L.eval('function() return { used = %r, dist = 0 } end' % (_left / 6250 * 7425))
        del TEXTBOX[:]; frame()
        cv.img.save(os.path.join(OUT, 'etx_main_lrs_longtime_%dx%d.png' % (W, H)))
        UIm.FS.timer, UIm.FS.live = _real_t, _real_live
        _g = L5m.geo(W, H)
        for _i, _want in ((9, '123:45'), (8, '104:10')):
            _c = _g.cell[_i]
            _b = [b for b in TEXTBOX if b[0] == _want]
            assert _b, ('LRS long time drawn', _want, [b[0] for b in TEXTBOX if ':' in b[0]])
            _t, x1, y1, x2, y2 = _b[-1]
            assert x2 <= _c.right + 0.5 and x1 >= _c.right - _c.maxW - 0.5, ('LRS long time fit', _want, x1, x2, _c.right, _c.maxW)
            # the digits (about half of EdgeTX's line box, centred in it) inside the panel rows
            _dh = (y2 - y1) * 0.52
            assert (y1 + y2) / 2 - _dh / 2 >= _g.ty and (y1 + y2) / 2 + _dh / 2 <= _g.bottom, ('LRS long time rows', _want, y1, y2)
        print('LRS times past 99 min fit (%s)' % W)

    if not NATIVE:   # capacity setting 2: the mAh used, whatever the pack size; then back
        _cm = wd.capMode; wd.capMode = 2; step(0.2, 3); del TEXTBOX[:]; frame(); _t = [b[0] for b in TEXTBOX]
        assert 'mAh used' in _t and '%d' % round(st['mah']) in _t and not any('%' in str(t) and 'mAh' in str(t) for t in _t), ('LRS mAh used', _t, st['mah'])
        wd.capMode = _cm; step(0.2, 3); print('LRS capacity setting mAh used OK')
    if os.environ.get('OD_CAPMODE') == '1':
        if not NATIVE: assert any(t.endswith('%') and t[:-1].isdigit() for t in txt) and any(t.endswith(' mAh') for t in txt), ('LRS CAP %', txt)
    elif not NATIVE: assert any(t.startswith('mAh  ') for t in txt) and '12.0' in txt, ('LRS CAP / CURR', txt)
if L4SIM:
    # LR: LQ, RSSI (dBm), HOME, BATT, REMAIN (capacity left), CURRENT as value + unit; RSNR and TX
    # PWR from the CRSF sensors (9 dB, 250 mW), '--' on S.Port. The top-right panel as OG's.
    want = ['459', '15.8', 'V', 'A'] + (['88', 'dB'] if SPORT else ['96', '%', '-72', 'dBm', '9', '250', 'mW'])
    if not NATIVE: want += ['2600', 'mAh', '12.0']   # REMAIN = capacity left, ArduPilot's pack size
    for v in want:
        assert v in txt, ('LR block', v, txt)
    assert (not SPORT or txt.count('--') >= 2) and '300m' in txt, ('LR RSNR / TX PWR / minimap', txt)
    if not SPORT:
        # diversity: the better antenna is shown (2RSS -60 over 1RSS -72, MomoBrut 2026-12-14)
        LINK_OVR['2RSS'] = -60
        step(0.2, 5)
        assert UIm.T.s.rssi == -60, ('better antenna', UIm.T.s.rssi)
        # mLRS: RSNR "unknown" (-1) for 3 s+, its MAVLink LQ in 2RSS: 1RSS only, RSNR --
        LINK_OVR.update({'RSNR': -1, '2RSS': -40})
        step(0.2, 25)
        del TEXTS[:]; frame(); _t2 = list(TEXTS)
        assert UIm.T.s.rssi in (-72, -73) and '-1' not in _t2 and _t2.count('--') >= 1, ('mLRS link', UIm.T.s.rssi, _t2)
        LINK_OVR.clear()
        step(0.2, 5)
        print('LR link: better antenna, mLRS RSNR -- OK')
assert L2SIM or L4SIM or L5SIM or ('HOME' in txt and 'FLIGHT TIME' in txt and 'ALT' in txt), 'blocks %s' % txt
assert not any(t.startswith('MAX AS') or t.startswith('MAX GS') for t in txt), 'no max-speed blocks %s' % txt
if L2SIM or L4SIM or L5SIM:
    pass
elif S.aspd is not None:
    assert any(t.startswith('AS / GS ') for t in txt), 'AS / GS block %s' % txt
else:
    assert any(t.startswith('GS ') for t in txt), 'GS block %s' % txt
assert L5SIM or ('km/h' in txt and 'm' in txt and not any(t.startswith('ALT ') for t in txt)), 'unit-only tape labels %s' % txt
assert not any(t.startswith('TOTAL ') for t in txt), 'TOT, not TOTAL %s' % txt
print('test42 main page OK')

# flight summary on disarm
st['armed'] = False
step(0.2, 12)
assert wd.page == 4, 'summary opens on disarm, page %s' % wd.page
render('etx_summary_%s.png' % tag, 4)
if not OTX:
    # the summary's values: as large as the main page's readings, all twelve inside their boxes, the
    # longest ones too (MomoBrut 2026-12-29: 16 px on the TX15 beside the main page's 24)
    _fs = L.execute('''return function(f) local seen = {}
        local function go(v, d)
          if d > 6 or seen[v] then return nil end
          seen[v] = true
          if type(v) == "table" then
            for _, x in pairs(v) do if type(x) == "function" then local r = go(x, d + 1) if r then return r end end end
          elseif type(v) == "function" then
            for i = 1, 200 do
              local n, x = debug.getupvalue(v, i)
              if n == nil then break end
              if n == "FS" and type(x) == "table" and x.last then return x end
              if type(x) == "function" or type(x) == "table" then local r = go(x, d + 1) if r then return r end end
            end
          end
        end
        return go(f, 0) end''')(widget_def['refresh'])
    def _sum_fit(what):
        del TEXTBOX[:]; frame()
        barH, vf = int(H * 0.09 + 0.5), 0x400 if H >= 400 else 0x300
        (lh, base), tw, th = line_m(vf), (W - 6) / 3, (H - int(H * 0.09 + 0.5) - 3 - 9) / 4
        vals = [b for b in TEXTBOX if b[2] > barH and abs(b[4] - b[2] - lh) < 0.5]
        assert len(vals) == 12, 'summary, %s: %d values in the main page size: %s' % (what, len(vals), [b[0] for b in vals])
        for t_, x1, y1, x2, y2 in vals:
            c, r = int((x1 + x2) / 2 // (tw + 3)), int((y1 - barH - 3) // (th + 3))
            assert x1 >= c * (tw + 3) + 2 and x2 <= c * (tw + 3) + tw - 2, 'summary, %s: %s wider than its box' % (what, t_)
            assert y1 + lh - base <= barH + 3 + r * (th + 3) + th - 2, 'summary, %s: %s below its box' % (what, t_)
        return [b[0] for b in vals]
    _sum_fit('this flight')
    _lf = _fs.last(); _long = dict(time=6157, dist=118420, maxHome=45310, maxAlt=3763, maxGspd=51.3, maxAspd=49.5, used=21500,
                                   minVolt=44.6, maxCurr=132.5, lost=3723)
    _was = {k: _lf[k] for k in _long}
    for k, v in _long.items(): _lf[k] = v
    _t = _sum_fit('longest values')
    assert '1:42:37' in _t and '118.42km' in _t and '21500mAh' in _t and '1:02:03' in _t, _t
    cv.img.save(os.path.join(OUT, 'etx_summary_long_%s.png' % tag))
    for k, v in _was.items(): _lf[k] = v
    print('summary: values in the main page size, inside their boxes, longest too OK')
    # test43: the flight is saved as logs/<model>-<date>-<time>.txt (getDateTime); a second flight
    # in the same second (the sim's clock stands still) gets -2, so nothing is overwritten
    ld = sd_path('/WIDGETS/OmniDeck/logs')
    names = sorted(os.listdir(ld)) if os.path.isdir(ld) else []
    assert names and names[0] == 'Sim Plane-2026-11-10-090507.txt', 'log file %s' % names
    lt = read_file('/WIDGETS/OmniDeck/logs/' + names[-1]) or ''
    assert 'Model          Sim Plane' in lt and 'Date           2026-11-10 09:05:07' in lt and 'Flight time' in lt, 'flight log %s' % lt[:300]
    assert all(n == names[0] or n == names[0][:-4] + '-%d.txt' % i for i, n in enumerate(names[1:], 2)), names
    print('flight log OK')

# touch and keys: a tap moves to the next page, ENTER too, the wheel zooms the map
wd.page = 1
frame(G.EVT_TOUCH_FIRST, {'x': 100, 'y': 100})
frame(G.EVT_TOUCH_BREAK, {'x': 101, 'y': 101})
assert wd.page == 2, 'tap -> map, page %s' % wd.page
frame(G.EVT_VIRTUAL_ENTER)
# test42: messages for ArduPilot only (INAV / Betaflight send none); flight stats and sensor
# check only when switched on (both off by default)
assert wd.msgPage == 0 and wd.statsPage == 0 and wd.checkPage == 0, 'page settings default'
assert wd.page == (1 if NATIVE else 3), 'enter -> messages for ArduPilot only, page %s' % wd.page
if not NATIVE:
    frame(G.EVT_VIRTUAL_ENTER)
    assert wd.page == 1, 'stats and sensor check off by default, page %s' % wd.page
wd.statsPage, wd.checkPage = 1, 1
wd.page = 3 if not NATIVE else 2
frame(G.EVT_VIRTUAL_ENTER)
assert wd.page == 4, 'flight stats page switched on (a flight to show), page %s' % wd.page
frame(G.EVT_VIRTUAL_ENTER)
assert wd.page == 5, 'sensor check page switched on, page %s' % wd.page
# sensor check rows that don't fit scroll: wheel next = further down, drag up = further down
frame()
mx, lv0 = wd.chkMax, wd.level
for _ in range(50): frame(G.EVT_VIRTUAL_NEXT)
assert wd.chkScroll == mx, ('wheel to the end', wd.chkScroll, mx)
if mx > 0:
    frame(); cv.img.save(os.path.join(OUT, 'check_scrolled_%s.png' % tag))
    rh = wd.chkRowH
    frame(G.EVT_TOUCH_FIRST, {'x': 200, 'y': 60})
    frame(G.EVT_TOUCH_SLIDE, {'x': 200, 'y': 60 + 2 * rh})
    frame(G.EVT_TOUCH_BREAK, {'x': 200, 'y': 60 + 2 * rh})
    assert wd.chkScroll == max(0, mx - 2) and wd.page == 5, ('drag', wd.chkScroll, wd.page)
for _ in range(50): frame(G.EVT_VIRTUAL_PREV)
assert wd.chkScroll == 0 and wd.level == lv0, 'wheel back to the top; map zoom untouched'
print('sensor check scroll OK (rows hidden at the top: %d)' % mx)
frame(G.EVT_VIRTUAL_ENTER)
assert wd.page == 1, 'then back to page 1, page %s' % wd.page
wd.msgPage = 1 if NATIVE else 2
wd.statsPage, wd.checkPage = 0, 0
wd.page = 2
frame(G.EVT_VIRTUAL_ENTER)
assert wd.page == (3 if NATIVE else 1), 'messages page On (INAV) / Off (ArduPilot), page %s' % wd.page
wd.msgPage = 0
print('test42 page cycle OK')

# ---- PARAMS page (6): ArduPilot only, S.Port / F.Port (MAVlite to a copy of ArduPilot's code)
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
_PL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'targets', 'edgetx', 'WIDGETS', 'OmniDeck', 'plist.lua')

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
    # tab column: wheel the highlight to the tab (nothing opens), ENTER = open it, cursor on its first row; wheel to the row
    t, r = _plist_pos(name, qon, _PL)
    for _ in range(20): frame(G.EVT_VIRTUAL_PREV)
    for _ in range(t): frame(G.EVT_VIRTUAL_NEXT)
    frame(G.EVT_VIRTUAL_ENTER)
    for _ in range(r): frame(G.EVT_VIRTUAL_NEXT)
# the PARAMS module from ui.lua's upvalues (test harness)
_findPRg = L.eval('''function(fs)
  local seen = {}
  local function find(f, d)
    if type(f) ~= "function" or seen[f] or d > 5 then return nil end
    seen[f] = true
    for i = 1, 300 do
      local n, v = debug.getupvalue(f, i)
      if n == nil then break end
      if n == "PR" and type(v) == "table" then return v end
      local r = find(v, d + 1) if r then return r end
    end
  end
  for _, f in pairs(fs) do local r = find(f, 0) if r then return r end end
end''')
_ap = FakeAP({'Q_ENABLE': 0.0, 'AIRSPEED_CRUISE': 18.0, 'AIRSPEED_MIN': 12.0, 'TRIM_THROTTLE': 45.0,
              'THR_MAX': 100.0, 'ROLL_LIMIT_DEG': 45.0, 'PTCH_LIM_MAX_DEG': 20.0, 'STAB_PITCH_DOWN': 2.0,
              'ARSPD_USE': 1.0, 'ARMING_SKIPCHK': 512.0, 'RLL_RATE_P': 0.08}, dup=True)
def _push(*a):
    if len(a) >= 4 and a[1] == 0x30: _ap.uplink(int(a[2]), int(a[3]))
    return True
def _ap_pump():
    while _ap.down:
        appid, val = _ap.down.pop(0)
        sport_q.append((0x1B, 0x32, appid, val))
    for t in _ap.texts: send_text(t, 4)
    _ap.texts.clear()
G.sportTelemetryPush = _push
# plane mode 26 over S.Port (1.1.2): RTL_ALT_HOME asked for, no PARAMS page and no mission download (as in sim.py)
if SPORT and not NATIVE and not OTX:
    _m0 = st['mode']
    for _who in ('Stratos', 'stock'):
        S.stratos = None; st['mode'] = 5; step(0.2, 60); assert S.mode == 'FBWA', S.mode
        if _who == 'Stratos': _ap.p['RTL_ALT_HOME'] = 100.0
        else: _ap.p.pop('RTL_ALT_HOME', None)
        st['mode'] = 26; _g = []
        for _ in range(40):
            step(0.2); _ap_pump()
            if not _g or _g[-1] != S.mode: _g.append(S.mode)
        _w = 'COURSE HOLD' if _who == 'Stratos' else 'AUTOLAND'
        assert [_m for _m in _g if _m not in (None, 'FBWA')] == [_w] and S.stratos == (_who == 'Stratos'), (_who, _g, S.stratos)
        assert not any('RTL_ALT_HOME' in str(_m.text) for _m in S.msgs.values()), 'its own question is not for the message list'
    S.stratos = None; st['mode'] = _m0; step(0.2, 60)
    print('mode 26 over S.Port: COURSE HOLD on Stratos, AUTOLAND on stock ArduPilot OK')
assert wd.paramsPage == 0, 'params page off by default'
wd.paramsPage = 1
# OD_USER_LIST=1 (ArduPilot runs): "Params page" = User with params_example.txt as the pilot's
# params.txt: its @plane part = the same 77 rows, through P.UL (split, then 4 lines an update), under
# the real limit
# OD_USER_LIST=sample: tools/list_samples/plane.txt instead (a short list, for the README's screens)
_ULP = os.environ.get('OD_USER_LIST') in ('1', 'sample') and not NATIVE
_ULN = 77
if _ULP:
    if os.environ.get('OD_USER_LIST') == 'sample':
        _smp = os.path.join(HERE, 'list_samples', 'plane.txt')
        _ap.p.update({'RTL_ALTITUDE': 100.0, 'FS_LONG_ACTN': 1.0, 'TKOFF_ALT': 50.0, 'TKOFF_THR_MAX': 100.0})   # (screen values)
        shutil.copy(_smp, sd_path('/WIDGETS/OmniDeck/params.txt'))
        _ULN = sum(1 for _l in open(_smp, encoding='utf-8') if _l.split('#')[0].strip() and not _l.strip().startswith(('[', '@')))
    else:
        shutil.copy(sd_path('/WIDGETS/OmniDeck/params_example.txt'), sd_path('/WIDGETS/OmniDeck/params.txt'))
    wd.paramsPage = 2
wd.page = 3 if not NATIVE else 2
frame(G.EVT_VIRTUAL_ENTER)
if NATIVE:
    # ---- INAV PARAMS page (EdgeTX since 1.0.0c, INAV 9.1+ over MSPv2; tools/fake_inav_settings.py)
    from fake_inav_settings import FakeInav
    from fake_bf import FakeBF
    _BF = os.environ.get('OD_FC', '') if os.environ.get('OD_FC', '').startswith('BF') else ''
    # OD_MLRS_BRIDGE=1: mLRS cbridge with the MSP-over-cbridge Tx firmware (raw MSP in 0x81 / 0x82 frames)
    _MLRS = os.environ.get('OD_MLRS_BRIDGE') == '1' and not SPORT
    # OD_INAV_VER=8 / 9.0: an older INAV (over the bridge its settings work, 1.1.1s; over ELRS / S.Port not)
    _IVER = tuple(int(x) for x in (os.environ.get('OD_INAV_VER', '9.1') + '.0').split('.')[:2]) + (0,)
    _NOFEAT = os.environ.get('OD_BF_NOFEAT') == '1'   # Betaflight built without dyn notch / RPM filter
    _fi = FakeBF(api={'BF45': 46, 'BF2025': 47, 'BF2026': 48, 'BF2612': 49, 'BFNEW': 50, 'BFOLD': 45}[_BF], bridge=_MLRS, nofeat=_NOFEAT) if _BF else FakeInav(ver=_IVER, bridge=_MLRS)
    _fi.cal.clock = lambda: sim_time[0]
    if _BF: _fi.flash.clock = _fi.cal.clock
    _IOLD = not _BF and (_IVER < (9, 1, 0) if not _MLRS else _IVER < (7, 0, 0))   # too old for PARAMS on this link
    _lst = lambda t: [int(t[k]) for k in range(1, len(t) + 1)] if not isinstance(t, (list, tuple)) else list(t)
    G.crossfireTelemetryPush = lambda cmd, data: _fi.crsf_push(int(cmd), _lst(data))
    G.sportTelemetryPush = lambda *a: _fi.sport_push(*[int(x) for x in a[:4]]) if len(a) >= 4 else True
    def _ipump(n=1, dt=0.05):
        for _ in range(n):
            while _fi.down:
                d = _fi.down.pop(0)
                if d[0] == 'crsf': crsf_q.append((0x7B, d[1]))
                elif d[0] == 'bridge': crsf_q.append(d[1])   # (0x82 or 0xAA, payload)
                else: sport_q.append((0x1B, 0x32, d[1], d[2]))
            step(dt)
    _IPL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'targets', 'edgetx', 'WIDGETS', 'OmniDeck', 'iplist.lua')
    def _igoto(name):
        import re as _re
        tabs, rows = [], {}
        for _l in open(_IPL, encoding='utf-8'):
            m = _re.match(r'\s*\{ "([^"]+)", "([a-z0-9_]+)"', _l)
            if not m: continue
            if m.group(1) not in rows: tabs.append(m.group(1)); rows[m.group(1)] = []
            rows[m.group(1)].append(m.group(2))
        t = [i for i, g in enumerate(tabs) if name in rows[g]][0]
        r = rows[tabs[t]].index(name)
        frame(G.EVT_VIRTUAL_EXIT); frame(G.EVT_VIRTUAL_EXIT)   # editor / rows -> tab column (or next page)
        wd.page = 6; frame()
        for _ in range(20): frame(G.EVT_VIRTUAL_PREV)
        for _ in range(t): frame(G.EVT_VIRTUAL_NEXT)
        frame(G.EVT_VIRTUAL_ENTER)
        for _ in range(r): frame(G.EVT_VIRTUAL_NEXT)
    _findPR = L.eval('''function(fs)
      local seen = {}
      local function find(f, d)
        if type(f) ~= "function" or seen[f] or d > 5 then return nil end
        seen[f] = true
        for i = 1, 300 do
          local n, v = debug.getupvalue(f, i)
          if n == nil then break end
          if n == "PR" and type(v) == "table" then return v end
          local r = find(v, d + 1) if r then return r end
        end
      end
      for _, f in pairs(fs) do local r = find(f, 0) if r then return r end end
    end''')
    if _BF:
        # ---- Betaflight PARAMS (bfplist.lua; tools/fake_bf.py). OD_FC=BF45 / BF2025 / BF2026 / BFOLD
        assert wd.page == 6, ('params page in the cycle for Betaflight', wd.page)
        _pr0 = None
        for _ in range(300):
            _ipump(1)
            _pr0 = _pr0 or _findPR(UIm) or _findPR(widget_def)
            if _pr0 is not None: _pr0.debug()     # the Sensor check line through the start-up steps
        PRi = _findPR(UIm) or _findPR(widget_def)
        if _BF in ('BFOLD', 'BFNEW'):
            assert PRi.inav.variant == 'BTFL' and PRi.inav.state == 'bfold', ('old Betaflight refused', PRi.inav.state)
            render('etx_bfparams_%s_%s.png' % (_BF[2:].lower(), tag), 6)
            assert not _fi.sets, 'nothing written to an unsupported Betaflight'
            print('Betaflight PARAMS (EdgeTX): API %s gets the "needs 4.5 or 2025.12 to 2026.12" screen, nothing read or set OK' % PRi.inav.bfapi)
        else:
            _api = {'BF2025': 47, 'BF2026': 48, 'BF2612': 49}.get(_BF, 46)
            assert PRi.inav.variant == 'BTFL' and PRi.inav.state == 'ready', ('Betaflight detected', PRi.inav.state)
            assert PRi.inav.ver == {46: '4.5.5', 47: '2025.12.5', 48: '2026.6.2', 49: '2026.12.2'}[_api], ('version', PRi.inav.ver)
            _v = lambda n: PRi.valueOf(n)
            def _bwait(name, n=600):
                for _ in range(n):
                    if _v(name) is not None: return
                    _ipump(1)
            BF_TABS = [('SLIDERS', ['simplified_pids_mode', 'simplified_master_multiplier', 'simplified_pi_gain', 'simplified_d_gain',
                                    'simplified_feedforward_gain', 'simplified_d%s_gain' % ('_max' if _api >= 47 else 'max'), 'simplified_i_gain',
                                    'simplified_pitch_d_gain', 'simplified_pitch_pi_gain', 'simplified_gyro_filter',
                                    'simplified_gyro_filter_multiplier', 'simplified_dterm_filter', 'simplified_dterm_filter_multiplier']),
                       ('PID', ['p_roll', 'i_roll', 'd_roll', 'p_pitch', 'i_pitch', 'd_pitch', 'p_yaw', 'i_yaw', 'd_yaw']),
                       ('FF D', ['f_roll', 'f_pitch', 'f_yaw'] + ['d_%s_%s' % ('max' if _api >= 47 else 'min', a) for a in ('roll', 'pitch', 'yaw')] + ['d_max_gain', 'feedforward_transition', 'feedforward_averaging', 'feedforward_smooth_factor',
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
            def _bgoto(name):
                t = [i for i, (g, rs) in enumerate(BF_TABS) if name in rs][0]
                r = BF_TABS[t][1].index(name)
                frame(G.EVT_VIRTUAL_EXIT); frame(G.EVT_VIRTUAL_EXIT)
                wd.page = 6; frame()
                for _ in range(20): frame(G.EVT_VIRTUAL_PREV)
                for _ in range(t): frame(G.EVT_VIRTUAL_NEXT)
                frame(G.EVT_VIRTUAL_ENTER)
                for _ in range(r): frame(G.EVT_VIRTUAL_NEXT)
                _bwait(name); _ipump(10)
            def _bsave(name, steps):
                _bgoto(name)
                frame(G.EVT_VIRTUAL_ENTER); _ipump(10)
                for _ in range(abs(steps)): frame(G.EVT_VIRTUAL_NEXT if steps > 0 else G.EVT_VIRTUAL_PREV)
                n0, s0 = len(_fi.sets), _fi.stores
                frame(G.EVT_VIRTUAL_ENTER); _ipump(300)
                assert PRi.phase() == 'Saved, verified and stored', (name, PRi.phase())
                assert _fi.stores == s0 + 1, (name, 'EEPROM written once', _fi.stores - s0)
                return _fi.sets[n0:]
            from fake_bf import PID, ADV, RC, FIL, SIM, get as _get
            # reads, scaled
            _bwait('simplified_master_multiplier')   # the page opens on SLIDERS
            _bgoto('p_roll')
            assert [_v(n) for n in ('p_roll', 'i_roll', 'd_roll', 'd_yaw')] == [45, 80, 40, 0], [_v(n) for n in ('p_roll', 'i_roll', 'd_roll')]
            render('etx_bfparams_pid_%s.png' % tag, 6)
            # 1 PID: the whole 15-byte block goes back, P roll +2
            adv0 = list(_fi.block(ADV))
            s = _bsave('p_roll', 2)
            assert _fi.value(PID, 0) == 47 and s == [(202, 15)], ('PID set', _fi.value(PID, 0), s)
            assert _fi.block(PID)[1:] == [80, 40, 47, 84, 46, 45, 80, 0, 0, 0, 0, 0, 0, 0], _fi.block(PID)
            render('etx_bfparams_saved_%s.png' % tag, 6)
            # 2 feedforward: PID_ADVANCED cut after its group (39 bytes); everything after untouched
            s = _bsave('f_pitch', 3)
            a = _fi.block(ADV)
            assert _fi.value(ADV, 34, 2) == 128 and s == [(95, 39)], ('FF set', _fi.value(ADV, 34, 2), s)
            assert a[:34] == adv0[:34] and a[36:] == adv0[36:], 'only F pitch changed'
            # D max / D min label by version
            _dn = 'd_max_roll' if _api >= 47 else 'd_min_roll'     # Betaflight's CLI name per version
            _bgoto(_dn)
            lab = L.eval('function(P, n) for _, r in ipairs(P._list()) do if r[2] == n then return r[3] end end end')(PRi, _dn)
            assert lab == ('Roll D max' if _api >= 47 else 'Roll D min') and _v(_dn) == 30, ('D min / D max row', lab, _v(_dn))
            render('etx_bfparams_ff_%s.png' % tag, 6)
            # 3 rates (profile 1 = ACTUAL: centre / max rate in deg/s); roll RC rate +1 must not drag pitch
            _bwait('roll_rc_rate')
            _bgoto('roll_rc_rate')
            assert _v('roll_rc_rate') == 70 and _v('roll_srate') == 670, ('ACTUAL rates in deg/s', _v('roll_rc_rate'), _v('roll_srate'))
            lab = L.eval('function(P, n) for _, r in ipairs(P._list()) do if r[2] == n then return r[3] .. "|" .. r[4] end end end')(PRi, 'roll_rc_rate')
            assert lab == 'Roll center|deg/s', lab
            s = _bsave('roll_rc_rate', 1)
            assert _fi.value(RC, 0) == 8 and _fi.value(RC, 12) == 7 and s == [(204, 14)], ('roll rate only', _fi.block(RC), s)
            render('etx_bfparams_rates_%s.png' % tag, 6)
            # 3b the rows added for 1.0.0f (TUNE tab, FF details, throttle limit): one field each, the
            # SET cut at the end of that field's group, nothing else in the block changes
            adv1, rc1 = list(_fi.block(ADV)), list(_fi.block(RC))
            _bwait('tpa_breakpoint')
            got = [_v(n) for n in ('anti_gravity_gain', 'tpa_rate', 'tpa_breakpoint', 'dyn_idle_min_rpm', 'angle_limit')]
            assert got == [80, 65, 1350, 3000, 60], ('TUNE reads', got)
            s = _bsave('anti_gravity_gain', 1)
            assert _fi.value(ADV, 21, 2) == 85 and s == [(95, 23)], ('anti gravity', _fi.value(ADV, 21, 2), s)
            s = _bsave('tpa_breakpoint', 2)
            assert _fi.value(ADV, 59, 2) == 1370 and s == [(95, 61)], ('TPA breakpoint', _fi.value(ADV, 59, 2), s)
            s = _bsave('tpa_mode', 1)
            assert _fi.value(ADV, 57) == 1 and s == [(95, 61)], ('TPA mode PD -> D', _fi.value(ADV, 57), s)
            s = _bsave('dyn_idle_min_rpm', 1)
            assert _fi.value(ADV, 49) == 31 and s == [(95, 50)], ('dyn idle 3000 -> 3100 rpm', _fi.value(ADV, 49), s)
            s = _bsave('feedforward_smooth_factor', -1)
            assert _fi.value(ADV, 51) == 24 and s == [(95, 57)], ('FF smoothing', _fi.value(ADV, 51), s)
            a = _fi.block(ADV)
            assert [i for i in range(len(a)) if a[i] != adv1[i]] == [21, 49, 51, 57, 59], ('only those bytes', a, adv1)
            s = _bsave('throttle_limit_type', 2)
            r = _fi.block(RC)
            assert _fi.value(RC, 14) == 2 and s == [(204, 16)], ('throttle limit CLIP', _fi.value(RC, 14), s)
            assert [i for i in range(len(r)) if r[i] != rc1[i]] == [14], ('only the limit type', r, rc1)
            render('etx_bfparams_tune_%s.png' % tag, 6)
            if _NOFEAT:
                # dyn notch / RPM filter not compiled in: zeros from the FC, shown n/a, never a made-up 0
                _bgoto('dyn_notch_q')
                for _ in range(60): _ipump(1)
                assert all(_v(n) is False for n in ('dyn_notch_count', 'dyn_notch_q', 'dyn_notch_min_hz', 'dyn_notch_max_hz',
                                                    'rpm_filter_harmonics', 'rpm_filter_min_hz')), [_v(n) for n in ('dyn_notch_q', 'rpm_filter_min_hz')]
                assert _v('gyro_lpf2_static_hz') == 500, ('the other filter rows still read', _v('gyro_lpf2_static_hz'))
                render('etx_bfparams_nofeat_%s.png' % tag, 6)
                print('Betaflight without dyn notch / RPM filter: those 6 rows n/a, the rest read OK')
                raise SystemExit(0)
            # 4 filters: dyn notch max +1 step (10 Hz), 47 bytes; gyro LPF1 (bytes 20-21) survives the first byte
            fil0 = list(_fi.block(FIL))
            s = _bsave('dyn_notch_max_hz', 1)
            f = _fi.block(FIL)
            assert _get(f, 45, 2) == 610 and s == [(93, 47)], ('notch max', _get(f, 45, 2), s)
            assert _get(f, 20, 2) == 250 and f[:45] == fil0[:45] and f[47:] == fil0[47:], 'only the notch max changed'
            render('etx_bfparams_filters_%s.png' % tag, 6)
            # SLIDERS: master 1.00 -> 1.10, whole 53-byte block (MSP 141); PIDs read again afterwards
            _bwait('simplified_master_multiplier')
            assert _v('simplified_master_multiplier') == 1.0 and _v('simplified_pids_mode') == 2, ('sliders read', _v('simplified_master_multiplier'))
            _bgoto('simplified_master_multiplier'); render('etx_bfparams_sliders_%s.png' % tag, 6)
            _bgoto('simplified_dterm_filter_multiplier'); render('etx_bfparams_sliders2_%s.png' % tag, 6)
            s = _bsave('simplified_master_multiplier', 2)
            assert _fi.value(SIM, 1) == 110 and s == [(141, 53)], ('master slider', _fi.value(SIM, 1), s)
            _bgoto('p_roll'); _bwait('p_roll')
            assert _v('p_roll') == 50 and _v('p_pitch') == 52, ('PIDs read again after the slider', _v('p_roll'), _v('p_pitch'))
            # armed (Betaflight's own flag), "Edit in flight" Off: view only
            _fi.armed = True; st['armed'] = False
            _bgoto('i_pitch'); _ipump(60)
            assert PRi.inav.armed is True, ('armed from MSP_STATUS_EX', PRi.inav.armed)
            frame(G.EVT_VIRTUAL_ENTER); _ipump(10)
            frame(G.EVT_VIRTUAL_NEXT)
            assert PRi.phase() == 'Armed: view only', PRi.phase()
            n0 = len(_fi.sets)
            frame(G.EVT_VIRTUAL_ENTER); _ipump(30)
            assert len(_fi.sets) == n0, 'nothing set while armed'
            frame(G.EVT_VIRTUAL_EXIT)
            _fi.armed = False; _ipump(60)
            # another PID profile made active on the FC: the page reads its values
            _fi.pid_prof = 2
            for _ in range(400):
                _ipump(1)
                if PRi.inav.profile == 2 and _v('p_roll') is not None: break
            _bgoto('p_roll'); _bwait('p_roll')
            assert PRi.inav.profile == 2 and _v('p_roll') == 47, ('profile 3 read', PRi.inav.profile, _v('p_roll'))
            line = PRi.inavLine()
            assert 'PID profile 3' in line and {46: '4.5.5', 47: '2025.12.5', 48: '2026.6.2', 49: '2026.12.2'}[_api] in line, line
            render('etx_bfparams_profile3_%s.png' % tag, 6)
            print('Betaflight %s PARAMS (EdgeTX): detect + version, PID / FF / rates (ACTUAL, roll without pitch) / filters saved, verified, stored; '
                  'only the edited bytes and their group sent; armed lock; profile switch on the FC re-read OK' % PRi.inav.ver)
        frame(G.EVT_VIRTUAL_EXIT); frame(G.EVT_VIRTUAL_EXIT)
        wd.page = 1
        G.crossfireTelemetryPush = lambda cmd, data: True
        G.sportTelemetryPush = _push
        _ipump(250)
    if not _BF:
        assert wd.page == 6, ('params page in the cycle for INAV', wd.page)
        # the Sensor check line (P.debug) at every step of INAV's start-up too: 1.0.0d stopped on the
        # variant / version / status steps, which carry no name (TX16S MK3 2026-11-25)
        _pr0, _dbg = None, set()
        for _ in range(300):
            _ipump(1)
            _pr0 = _pr0 or _findPR(UIm) or _findPR(widget_def)
            if _pr0 is not None: _dbg.add(str(_pr0.debug()).split('  ')[0][:40])
        assert any('waiting variant' in d or 'waiting version' in d for d in _dbg) or _pr0 is not None, _dbg
        PRi = _findPR(UIm) or _findPR(widget_def)
        if _IOLD:   # an INAV whose settings can't be reached on this link: the page says so, nothing is asked for
            _want = 'buggy' if _IVER[:2] == (9, 0) else 'old'
            assert PRi is not None and PRi.inav.state == _want, ('INAV %d.%d' % _IVER[:2], PRi and PRi.inav.state)
            assert not [c for c in _fi.req if c in (0x1003, 0x1004, 0x1007)], 'no setting asked for'
            _lnk = 'mLRS' if _MLRS else 'S.Port' if SPORT else 'ELRS'
            _why, _more = PRi._blocked(UIm.T.s)
            assert _why == ('Parameters need INAV 7 or later' if _MLRS else 'Parameters need INAV 9.1 or later on this link'), _why
            assert ('older than INAV 9.0' if PRi.inav.ver is None else 'INAV %d.%d.0' % _IVER[:2]) in _more and all(len(x) <= 60 for x in _more.split('\n')), _more   # (TOOLS doesn't wrap)
            assert ('mspX' in _more) == (not _MLRS), _more
            render('etx_iparams_old%d_%s_%s.png' % (_IVER[0], _lnk.replace('.', ''), tag), 6)
            wd.toolsPage = 1
            wd.page = 7
            _ipump(20)
            render('etx_itools_old%d_%s_%s.png' % (_IVER[0], _lnk.replace('.', ''), tag), 7)
            print('INAV %d.%d over %s (EdgeTX): "%s", no setting asked for OK' % (_IVER[0], _IVER[1], _lnk, _why))
            sys.exit(0)
        assert PRi is not None and PRi.inav.state == 'ready' and PRi.inav.ver == '%d.%d.0' % _IVER[:2], ('INAV detected', PRi and PRi.inav.state, PRi and PRi.inav.ver)
        _v = lambda n: PRi.valueOf(n)
        if not SPORT:
            assert ('MSP bridge' if _MLRS else 'MSP native') in PRi.debugCore(), ('MSP path picked', PRi.debugCore())
            print('INAV MSP path (EdgeTX): %s OK' % ('mLRS bridge' if _MLRS else 'native CRSF'))
        def _iwait(name, n=600):
            for _ in range(n):
                if _v(name) is not None: return
                _ipump(1)
        _iwait('max_angle_inclination_rll')
        assert abs(_v('max_angle_inclination_rll') - 45) < 1e-6, ('FLIGHT read and scaled', _v('max_angle_inclination_rll'))
        render('etx_iparams_%s.png' % tag, 6)
        # save: cruise throttle 1400 -> 1420, read back, EEPROM
        _igoto('nav_fw_cruise_thr'); _iwait('nav_fw_cruise_thr'); _ipump(10)
        assert _v('nav_fw_cruise_thr') == 1400, ('cruise thr read', _v('nav_fw_cruise_thr'))
        frame(G.EVT_VIRTUAL_ENTER); _ipump(10)
        frame(G.EVT_VIRTUAL_NEXT); frame(G.EVT_VIRTUAL_NEXT)
        _st0 = _fi.stores
        frame(G.EVT_VIRTUAL_ENTER); _ipump(300)
        assert _fi.set['nav_fw_cruise_thr']['v'] == 1420, ('INAV got 1420', _fi.set['nav_fw_cruise_thr']['v'])
        assert _fi.stores == _st0 + 1, ('EEPROM written once', _fi.stores - _st0)
        assert PRi.phase() == 'Saved, verified and stored', PRi.phase()
        render('etx_iparams_saved_%s.png' % tag, 6)
        # lookup names from the flight controller
        _igoto('nav_rth_alt_mode'); _iwait('nav_rth_alt_mode'); _ipump(10)
        frame(G.EVT_VIRTUAL_ENTER); _ipump(10)
        render('etx_iparams_lookup_%s.png' % tag, 6)
        # EZ TUNE on a VTOL in fixed-wing mode (mixer profile 1 = AIRPLANE, linking ON): shown, locked
        frame(G.EVT_VIRTUAL_EXIT)
        _igoto('ez_response'); _iwait('ez_response'); _ipump(10)
        assert PRi.inav.vlink is True and PRi.inav.plat == 'AIRPLANE', ('VTOL seen', PRi.inav.vlink, PRi.inav.plat)
        frame(G.EVT_VIRTUAL_ENTER); _ipump(10)
        assert PRi.phase() == 'EZ Tune: switch the VTOL to multirotor to edit', ('EZ locked in FW mode', PRi.phase())
        frame(G.EVT_VIRTUAL_EXIT); _ipump(10)
        # the VTOL switched to multirotor (mixer + control profile 2): EZ TUNE editable
        _fi.prof['mix'], _fi.prof['ctl'] = 1, 1
        PRi.inav.plat = None; _ipump(40)
        assert PRi.inav.plat == 'MULTIROTOR', PRi.inav.plat
        _igoto('ez_response'); _iwait('ez_response'); _ipump(10)
        # EZ TUNE: response 100 -> 105 by name, then MSP2_PID makes INAV apply it to the hover PIDs
        assert _v('ez_response') == 100, ('ez read', _v('ez_response'))
        render('etx_iparams_eztune_%s.png' % tag, 6)
        _r0, _st0 = getattr(_fi, 'ez_reads', 0), _fi.stores
        frame(G.EVT_VIRTUAL_ENTER); _ipump(10)
        for _ in range(5): frame(G.EVT_VIRTUAL_NEXT)
        frame(G.EVT_VIRTUAL_ENTER); _ipump(300)
        assert _fi.set['ez_response']['v'] == 105, ('ez set', _fi.set['ez_response']['v'])
        assert _fi.ez_reads == _r0 + 1 and _fi.stores == _st0 + 1, ('applied once + stored', _fi.ez_reads - _r0, _fi.stores - _st0)
        assert _fi.set['mc_p_roll']['v'][_fi.prof['ctl']] == 42, _fi.set['mc_p_roll']['v']
        assert PRi.phase() == 'Saved, verified and stored', PRi.phase()
        # a plane (linking OFF) in fixed-wing mode: no EZ TUNE tab
        frame(G.EVT_VIRTUAL_EXIT); frame(G.EVT_VIRTUAL_EXIT)
        _fi.prof['mix'], _fi.prof['ctl'] = 0, 0
        _fi.set['mixer_control_profile_linking']['v'] = 0
        PRi.inav.plat = None; PRi.inav.vlink = None; _ipump(60)
        _gr = list(PRi._groups().values())
        assert PRi.inav.vlink is False and 'EZ TUNE' not in _gr and 'MC PID' in _gr, ('plane: EZ TUNE hidden', PRi.inav.vlink, _gr)
        _fi.set['mixer_control_profile_linking']['v'] = 1
        PRi.inav.plat = None; PRi.inav.vlink = None; _ipump(60)
        assert 'EZ TUNE' in list(PRi._groups().values()), 'VTOL again: EZ TUNE back'
        # INAV armed while the radio's flight mode reads disarmed: "Edit in flight" Off = view only
        _fi.armed = True; st['armed'] = False
        _igoto('fw_p_roll'); _iwait('fw_p_roll'); _ipump(60)
        _before = _fi.set['fw_p_roll']['v'][0]
        assert PRi.inav.armed is True, ('INAV status read as armed', PRi.inav.armed)
        frame(G.EVT_VIRTUAL_ENTER); _ipump(10)
        frame(G.EVT_VIRTUAL_NEXT)
        assert PRi.phase() == 'Armed: view only', ('locked from INAV status', PRi.phase())
        frame(G.EVT_VIRTUAL_ENTER); _ipump(20)
        assert _fi.set['fw_p_roll']['v'][0] == _before, 'nothing set while INAV is armed'
        render('etx_iparams_inavarmed_%s.png' % tag, 6)
        # "Gains and trim": set now, the refused EEPROM write waits for INAV's disarm, on any page
        wd.flightEdit = 1
        _st0 = _fi.stores
        frame(G.EVT_VIRTUAL_ENTER); _ipump(10)
        frame(G.EVT_VIRTUAL_NEXT)
        frame(G.EVT_VIRTUAL_ENTER); _ipump(300)
        assert _fi.set['fw_p_roll']['v'][0] == _before + 1, ('in-flight set', _fi.set['fw_p_roll']['v'])
        assert _fi.stores == _st0 and PRi.inav.dirty, ('not stored while INAV is armed', _fi.stores - _st0, PRi.inav.dirty)
        render('etx_iparams_inflight_%s.png' % tag, 6)
        frame(G.EVT_VIRTUAL_EXIT); frame(G.EVT_VIRTUAL_EXIT)
        wd.page = 1
        _fi.armed = False
        _ipump(300)
        assert _fi.stores == _st0 + 1 and not PRi.inav.dirty, ('stored once INAV says disarmed', _fi.stores - _st0, PRi.inav.dirty)
        wd.flightEdit = 0                                 # left disarmed: the voice test below arms
        G.crossfireTelemetryPush = lambda cmd, data: True
        G.sportTelemetryPush = _push
        _ipump(250)                                       # params module unloaded off the page
        print('INAV params (EdgeTX): read/scale, save+verify+EEPROM, lookup names, INAV-status arming lock, in-flight set stored at disarm OK')
else:
    assert wd.page == 6, 'params page in the cycle for ArduPilot, page %s' % wd.page
    for _ in range(25):
        _ap_pump(); step(0.05)
    _ap_pump(); frame()
    render('etx_params_reading_%s.png' % tag, 6)   # progress bar under the top bar
    for _ in range(95):
        _ap_pump(); step(0.05)
    _ap_pump(); frame()
    render('etx_params_%s.png' % tag, 6)
    if os.environ.get('OD_USER_LIST') == 'sample':   # README screens only: the rest needs the built-in list
        print('User list sample: screens drawn')
        sys.exit(0)
    # two columns (Marcin 2026-11-15): the wheel on the tabs moves a highlight only
    for _ in range(_plist_pos('TECS_CLMB_MAX', False, _PL)[0]): frame(G.EVT_VIRTUAL_NEXT)
    for _ in range(10): _ap_pump(); step(0.05)
    _ap_pump(); frame()
    render('etx_params_tabhi_%s.png' % tag, 6)      # TECS highlighted, FLIGHT still open
    frame(G.EVT_VIRTUAL_ENTER)                        # open TECS: first row selected, arrow strip (TECS doesn't fit)
    for _ in range(60): _ap_pump(); step(0.05)
    for _ in range(20): frame(G.EVT_VIRTUAL_NEXT)     # the wheel stops at the last TECS row
    _ap_pump(); frame()
    render('etx_params_tecs_%s.png' % tag, 6)
    frame(G.EVT_TOUCH_FIRST, {'x': 240, 'y': 4}); frame(G.EVT_TOUCH_BREAK, {'x': 240, 'y': 4})   # the top bar: no button there
    assert wd.page == 6, 'a tap off the buttons keeps the params page, page %s' % wd.page
    frame(G.EVT_VIRTUAL_EXIT)                         # rows -> tab column
    if SPORT:
        _goto('AIRSPEED_CRUISE', False)
        for _ in range(60): _ap_pump(); step(0.05)   # the selected row is read first
        frame(G.EVT_VIRTUAL_ENTER)         # editor
        for _ in range(20): _ap_pump(); step(0.05)
        for _ in range(4): frame(G.EVT_VIRTUAL_NEXT)
        render('etx_params_edit_%s.png' % tag, 6)
        frame(G.EVT_VIRTUAL_ENTER)         # save
        for _ in range(60): _ap_pump(); step(0.05)
        assert abs(_ap.p['AIRSPEED_CRUISE'] - 20.0) < 1e-6, ('saved', _ap.p['AIRSPEED_CRUISE'])
        render('etx_params_saved_%s.png' % tag, 6)
        frame(G.EVT_VIRTUAL_EXIT); frame(G.EVT_VIRTUAL_EXIT)   # editor closed, rows -> tab column
        _goto('ARMING_SKIPCHK', False)                          # (Q rows hidden: Q_ENABLE 0)
        for _ in range(30): _ap_pump(); step(0.05)
        frame(G.EVT_VIRTUAL_ENTER)
        for _ in range(20): _ap_pump(); step(0.05)
        render('etx_params_skipchk_%s.png' % tag, 6)
        assert abs(_ap.p['ARMING_SKIPCHK'] - 512.0) < 1e-6
        print('ARMING_SKIPCHK editor opened (value 512 = Airspeed skipped)')
        for _ in range(3): frame(G.EVT_VIRTUAL_PREV)     # cursor 1 -> Save -> Back -> All off
        frame(G.EVT_VIRTUAL_ENTER)                       # All off
        render('etx_params_skipchk_alloff_%s.png' % tag, 6)
        for _ in range(2): frame(G.EVT_VIRTUAL_NEXT)     # -> Save
        frame(G.EVT_VIRTUAL_ENTER)
        for _ in range(60): _ap_pump(); step(0.05)
        assert abs(_ap.p['ARMING_SKIPCHK'] - -1.0) < 1e-6, ('All off saves -1', _ap.p['ARMING_SKIPCHK'])
        print('ARMING_SKIPCHK All off: -1 saved and verified')
        frame(G.EVT_VIRTUAL_EXIT); frame(G.EVT_VIRTUAL_EXIT)
        # TX16S MK3 2026-11-27: one tap = FIRST, BREAK, TAP; it stepped twice and BACK went back twice
        PRa = _findPRg(UIm) or _findPRg(widget_def)
        def _pbox(k, i=None):
            for b in PRa._boxes().values():
                if b.k == k and (i is None or b.i == i): return b
            raise AssertionError('no %s box %s' % (k, i))
        def _mk3tap(b):
            x, y = int(b.x + b.w / 2), int(b.y + b.h / 2)
            frame(G.EVT_TOUCH_FIRST, {'x': x, 'y': y}); frame(G.EVT_TOUCH_BREAK, {'x': x, 'y': y})
            frame(G.EVT_TOUCH_TAP, {'x': x, 'y': y})
        _goto('AIRSPEED_CRUISE', False)
        for _ in range(30): _ap_pump(); step(0.05)
        frame(G.EVT_VIRTUAL_ENTER)
        for _ in range(20): _ap_pump(); step(0.05)
        _ap_pump(); frame()
        d0 = PRa._draft()[0]
        _mk3tap(_pbox('btn', '+')); step(0.3)
        assert abs(PRa._draft()[0] - d0 - 0.5) < 1e-6, ('one + tap = one step', d0, PRa._draft()[0])
        _mk3tap(_pbox('btn', '-')); _mk3tap(_pbox('btn', '-')); step(0.3)
        assert abs(PRa._draft()[0] - d0 + 0.5) < 1e-6, ('two - taps = two steps', d0, PRa._draft()[0])
        # holding + still repeats until the lift; the lift (BREAK, then TAP) adds nothing
        _b = _pbox('btn', '+'); _x, _y = int(_b.x + _b.w / 2), int(_b.y + _b.h / 2)
        h0 = PRa._draft()[0]
        frame(G.EVT_TOUCH_FIRST, {'x': _x, 'y': _y})
        for _ in range(30): _ap_pump(); step(0.05)          # 1.5 s held
        h1 = PRa._draft()[0]
        assert h1 - h0 >= 0.5 * 8, ('hold repeats', h0, h1)
        frame(G.EVT_TOUCH_BREAK, {'x': _x, 'y': _y}); frame(G.EVT_TOUCH_TAP, {'x': _x, 'y': _y})
        h2 = PRa._draft()[0]
        for _ in range(20): _ap_pump(); step(0.05)
        assert PRa._draft()[0] == h2 and h2 - h1 <= 0.5 + 1e-6, ('repeat stops at the lift', h1, h2, PRa._draft()[0])
        print('PARAMS hold +: %.1f -> %.1f in 1.5 s, stops at the lift OK' % (h0, h2))
        # leaving the page with the change not saved drops it (user 2026-11-27)
        wd.page = 1
        for _ in range(5): _ap_pump(); step(0.05)
        wd.page = 6
        for _ in range(5): _ap_pump(); step(0.05)
        _ap_pump(); frame()
        assert not PRa.editing(), 'editor closed after the page was left'
        assert abs(_ap.p['AIRSPEED_CRUISE'] - 20.0) < 1e-6, ('nothing saved', _ap.p['AIRSPEED_CRUISE'])
        # coming back: nothing picked (user 2026-12-12); a tap on a group opens it again
        assert PRa._focus() == 'none' and PRa._hi() is None, ('back on PARAMS: nothing picked', PRa._focus())
        _mk3tap(_pbox('grp', PRa._tab())); step(0.3)
        assert PRa._focus() == 'rows', PRa._focus()
        # BACK in a tab: one tap = one step (rows -> nothing picked), the page stays
        _mk3tap(_pbox('back')); step(0.3)
        assert wd.page == 6 and PRa._focus() == 'none', ('one BACK tap = one step back', wd.page, PRa._focus())
        frame()   # (painted again: the button now reads NEXT >)
        _mk3tap(_pbox('back')); step(0.3)
        assert wd.page == 1, ('NEXT with nothing picked -> the next page (main)', wd.page)
        wd.page = 6; frame()
        print('MK3 FIRST+BREAK+TAP: one step per tap, BACK once; unsaved edit dropped on leaving OK')
        PRa = _b = None   # let the PARAMS module be freed (checked below)
        print('params page S.Port: read, edit, save verified OK')
    # RTN steps out (rows -> groups -> nothing picked), then goes to the page before (user 2026-12-12)
    _w6 = wd.page; UIm.prevPage(wd); _want = wd.page; wd.page = _w6
    for _ in range(4):
        if wd.page != 6: break
        frame(G.EVT_VIRTUAL_EXIT)
    assert wd.page == _want and _want != 6, ('RTN with nothing picked: the page before', wd.page, _want)
    wd.page = 1; frame()   # (the main page: TOOLS would keep the PARAMS code loaded)
    if wd.apMission != 1:
        # the PARAMS code leaves memory 10 s after the page is left, and comes back when opened
        _memf = L.eval('function() collectgarbage("collect") return collectgarbage("count") end')
        _mem = lambda: (lambda r: r[0] if isinstance(r, tuple) else r)(_memf())
        _m_open = _mem()
        for _ in range(100): _ap_pump(); step(0.05)    # 5 s on the main page: still loaded
        _m5 = _mem()
        for _ in range(140): _ap_pump(); step(0.05)    # past 10 s: unloaded
        _m12 = _mem()
        assert _m_open - _m12 > 100, ('params unloaded after 10 s', round(_m_open), round(_m5), round(_m12))
        assert _m_open - _m5 < 50, ('params kept for 10 s', round(_m_open), round(_m5))
        wd.page = 6
        for _ in range(60): _ap_pump(); step(0.05)
        _ap_pump(); frame()
        render('etx_params_reopen_%s.png' % tag, 6)
        print('params page: freed %d KB 10 s after leaving (%d -> %d KB), reopens OK' % (_m_open - _m12, _m_open, _m12))
        wd.page = 1
# ArduPilot mission download (Stratos firmware) onto the map, any page
if SPORT and not NATIVE:
    _h = (st['lat'], st['lon'])
    _ap.mission = [(16, 0, 0.0, 0.0, 0.0, 0.0, 0.0), (22, 3, _h[0] + 0.0010, _h[1] + 0.0010, 40.0, 0.0, 0.0)]
    for _i in range(5):
        _ap.mission.append((16, 3, _h[0] + 0.003 * (_i + 1), _h[1] + 0.002 * (_i % 2) - 0.001, 60.0, 0.0, 0.0))
    _ap.mission.append((21, 3, _h[0] - 0.001, _h[1], 0.0, 0.0, 0.0))
    wd.apMission = 1
    wd.page = 2
    for _ in range(80):
        _ap_pump(); step(0.05)
    render('etx_map_apmission_%s.png' % tag, 2)
    _pr = None
    print('ArduPilot mission download on the map page OK')
    # ---- mission editor (EdgeTX TX16S / MK3): EDIT, tap to add, Type, +1 m, Send, Done
    def _tap(x, y):
        frame(G.EVT_TOUCH_FIRST, {'x': int(x), 'y': int(y)})
        frame(G.EVT_TOUCH_BREAK, {'x': int(x), 'y': int(y)})
    frame()
    eb = wd.editBtn
    assert eb, 'EDIT button on the map page (mission download On, ArduPilot)'
    _tap(eb.x + eb.w / 2, eb.y + eb.h / 2)
    ED = UIm.editor()
    assert ED and ED.active, 'EDIT opens the editor'
    d0, s0, _f0 = ED._draft()
    n0 = len(d0)
    assert wd.page == 2
    frame()
    tx, ty = W * 0.75, H * 0.40
    la_want, lo_want = UIm.MAP.toLatLon(tx, ty)     # the view the tap lands on
    la_want, lo_want = UIm.MAP.toLatLon(int(tx), int(ty))   # the editor acts on the press, on the view shown
    frame(G.EVT_TOUCH_FIRST, {'x': int(tx), 'y': int(ty)})
    frame(G.EVT_TOUCH_BREAK, {'x': int(tx), 'y': int(ty)})
    d1, s1, _f1 = ED._draft()
    assert len(d1) == n0 + 1 and s1 == s0 + 1, ('tap on the map adds a waypoint after the selected one', len(d1), s1)
    new = d1[s1]
    assert abs(new.lat - la_want) < 1e-9 and abs(new.lon - lo_want) < 1e-9 and new.cmd == 16, ('new point at the tapped spot', new.lat, la_want, new.lon, lo_want)
    assert new.alt == 60, ('a new waypoint takes the last waypoint altitude (60 m), not the landing 0 m', new.alt)
    frame()
    _bl = ED._boxes()
    bx = {}
    for _i in range(1, len(_bl) + 1):
        _k = _bl[_i].k
        bx[_k.decode() if isinstance(_k, bytes) else str(_k)] = _bl[_i]
    assert 'Type' in bx and 'Send' in bx, ('editor buttons drawn', list(bx))
    def _btn(k): b = bx[k]; _tap(b.x + b.w / 2, b.y + b.h / 2)
    alt0 = new.alt
    _btn('Type')
    d1, s1, f1 = ED._draft()
    assert d1[s1].cmd == 17 and d1[s1].p3 == 0, ('Type -> LOITER UNLIM, radius 0 (WP_LOITER_RAD)', d1[s1].cmd)
    _btn('Field'); _btn('+'); _btn('+')
    assert ED._draft()[0][s1].p3 == 20, ('loiter unlimited: Field -> radius, + + = 20 m', ED._draft()[0][s1].p3)
    _btn('Type'); _btn('+')
    d2, s2, f2 = ED._draft()
    assert d2[s2].cmd == 18 and d2[s2].p1 == 3 and d2[s2].alt == alt0 + 1, ('Type -> Loiter turns 3, + = altitude +1 m', d2[s2].cmd, d2[s2].alt)
    _btn('Field'); _btn('+'); _btn('Field'); _btn('+'); _btn('+')
    d2, s2, f2 = ED._draft()
    assert d2[s2].p1 == 4 and d2[s2].p3 == 20 and f2 == 3, ('Field: turns 3 -> 4, radius 0 -> 20 m', d2[s2].p1, d2[s2].p3, f2)
    # a speed change after it: add a waypoint, Type x6 -> SPEED (no position), + -> 19 m/s
    frame()
    _tap(W * 0.30, H * 0.62)
    for _ in range(6): _btn('Type')
    d3, s3, f3 = ED._draft()
    assert d3[s3].cmd == 178 and d3[s3].p2 == 18, ('Type x6 -> SPEED 18 m/s', d3[s3].cmd, d3[s3].p2)
    _btn('+')
    assert ED._draft()[0][s3].p2 == 19
    for _ in range(19): _btn('-')                   # 19 -> 1 m/s, then one more: -1 = no change
    assert ED._draft()[0][s3].p2 == -1, ('speed: one step below 1 m/s is -1 (no change)', ED._draft()[0][s3].p2)
    _btn('+')
    assert ED._draft()[0][s3].p2 == 1, ('speed: one step up from -1 is 1 m/s', ED._draft()[0][s3].p2)
    for _ in range(18): _btn('+')                   # back to 19
    # DO_JUMP: a jump item after it, Type x8 from Waypoint (16 17 18 19 21 20 178 189 177)
    _sel_before = ED._draft()[1]
    frame()
    _n0 = len(ED._draft()[0])
    _tap(W * 0.18, H * 0.55)
    assert len(ED._draft()[0]) == _n0 + 1, 'a new point for the jump'
    for _ in range(8): _btn('Type')
    dj, sj, fj = ED._draft()
    assert dj[sj].cmd == 177 and dj[sj].p1 == 2 and dj[sj].p2 == 1, ('Type x8 -> JUMP to #2, once', dj[sj].cmd, dj[sj].p1, dj[sj].p2)
    _btn('Field'); _btn('-'); _btn('-')
    assert ED._draft()[0][sj].p2 == -1, ('jump repeat 1 -> 0 -> -1 (forever)', ED._draft()[0][sj].p2)
    _btn('Field')
    for _ in range(99): _btn('+')
    assert ED._draft()[0][sj].p1 == len(ED._draft()[0]), ('jump target stops at the last item', ED._draft()[0][sj].p1)
    for _ in range(99): _btn('-')
    assert ED._draft()[0][sj].p1 == 1
    _btn('+')
    _btn('Del')                                     # (the rest of the flow expects no jump item)
    print('mission editor -1: speed "no change", JUMP repeat forever, target within the list OK')
    # info line: left third = previous item (the loiter), right third = back to the speed item
    _bl0 = ED.infoY
    _tap(10, _bl0 + 2)
    assert ED._draft()[1] == s3 - 1, ('info line left: previous item', ED._draft()[1])
    _tap(W - 10, _bl0 + 2)
    assert ED._draft()[1] == s3
    # move the speed item one earlier (before the loiter), then back
    _btn('<')
    assert ED._draft()[0][s3 - 1].cmd == 178 and ED._draft()[1] == s3 - 1, '< moves it earlier'
    _btn('>')
    assert ED._draft()[0][s3].cmd == 178
    d2, s2 = ED._draft()[0], s3
    # a point far above the map: its legs must stop at the map edge, not cross the top bar
    # (TX16S 2026-11-15: route lines over the info line and the top bar)
    _bar = int(H * 0.09)
    _k = max(k for k in range(1, len(d2) + 1) if d2[k].cmd == 16)
    wd.page = 2; frame(); _top0 = cv.img.crop((0, 0, W, _bar)).tobytes()
    _lat0 = d2[_k].lat; d2[_k].lat = _lat0 + 0.02
    frame(); _top1 = cv.img.crop((0, 0, W, _bar)).tobytes()
    render('etx_medit_offmap_%s.png' % tag, 2)
    d2[_k].lat = _lat0
    assert _top0 == _top1, 'EdgeTX editor: a leg to a point off the map is drawn over the top bar'
    print('mission editor: route clipped to the map (point 2 km off the top) OK')
    render('etx_medit_%s.png' % tag, 2)
    nsent = len(d2)
    _btn('Send')
    for _ in range(160):
        _ap_pump(); step(0.05)
    frame()
    snd = UIm.editor() and None
    m = _ap.mission
    assert len(m) == nsent + 1, ('the aircraft holds the edited mission (+home)', len(m), nsent)
    _lo = [x for x in m if x[0] == 18][-1]
    assert abs(_lo[2] - la_want) < 2e-6 and abs(_lo[4] - (alt0 + 1)) < 1e-3 and _lo[5] == 4 and _lo[6] == 20, ('loiter turns item on the aircraft', _lo)
    _sp = [x for x in m if x[0] == 178][-1]
    assert abs(_sp[7] - 19) < 1e-6 and _sp[2] == 0, ('speed item on the aircraft, 19 m/s in param2, no position', _sp)
    render('etx_medit_sent_%s.png' % tag, 2)
    # editing centres the map on the selected item (ED.focus)
    _getMAP = L.execute('return function(f) for i = 1, 300 do local n, v = debug.getupvalue(f, i) if n == nil then break end if n == "MAP" then return v end end end')
    _MAPm = _getMAP(ED.paint)
    def _free_spot():
        _d = ED._draft()[0]
        pts = []
        for _i in range(1, len(_d) + 1):
            if _d[_i].lat and (_d[_i].lat != 0 or _d[_i].lon != 0):
                pts.append(_MAPm.toScreen(_d[_i].lat, _d[_i].lon))
        for fy in (0.40, 0.50, 0.60, 0.70, 0.32):
            for fx in (0.15, 0.30, 0.45, 0.60, 0.75):
                x, y = W * fx, H * fy
                if all((x - px) ** 2 + (y - py) ** 2 > 45 ** 2 for px, py in pts): return x, y
        raise AssertionError('no free spot on the map')
    for _ in range(80): _tap(10, ED.infoY + 2)
    _tap(W - 10, ED.infoY + 2)                       # item 2
    frame()
    _d, _s2, _ = ED._draft()
    if _d[_s2].lat and (_d[_s2].lat != 0 or _d[_s2].lon != 0):
        assert abs(_MAPm.view.lat - _d[_s2].lat) < 1e-7 and abs(_MAPm.view.lon - _d[_s2].lon) < 1e-7, ('map centred on the selected item', _MAPm.view.lat, _d[_s2].lat)
        print('editing: map centred on the selected waypoint OK')
    # Del on item k selects item k-1, and a tap then re-inserts at position k (replace a waypoint)
    _dk = 3
    for _ in range(80): _tap(10, ED.infoY + 2)
    for _ in range(_dk - 1): _tap(W - 10, ED.infoY + 2)
    assert ED._draft()[1] == _dk
    _n = len(ED._draft()[0]); _next = ED._draft()[0][_dk + 1].cmd
    _btn('Del')
    assert ED._draft()[1] == _dk - 1 and len(ED._draft()[0]) == _n - 1, ('Del selects the item before', ED._draft()[1])
    frame()
    _tap(*_free_spot())
    assert ED._draft()[1] == _dk and len(ED._draft()[0]) == _n and ED._draft()[0][_dk + 1].cmd == _next, 'the new point takes the place of the deleted one'
    print('Del + tap replaces a waypoint in place OK')
    # Del on the takeoff twice: a new mission (takeoff only)
    for _ in range(80): P_ = ED._draft(); _tap(10, ED.infoY + 2)
    assert ED._draft()[1] == 1
    _btn('Del')
    assert len(ED._draft()[0]) > 1, 'one Del on the takeoff only asks'
    _btn('Del')
    assert len(ED._draft()[0]) == 1 and ED._draft()[0][1].cmd == 22, 'Del twice on the takeoff: new mission'
    _btn('Done')
    assert not ED.active and wd.page == 2, 'Done leaves the editor, stays on the map'
    # an open editor: a guess (genGuess) leaves it open, a known Betaflight over MAVLink closes it
    frame()
    _tap(wd.editBtn.x + wd.editBtn.w / 2, wd.editBtn.y + wd.editBtn.h / 2)
    assert UIm.editor().active
    UIm.T.s.mavFc, UIm.T.s.genGuess = 'INAV', True
    _ap_pump(); step(0.05)
    assert UIm.editor().active, 'only a guess: the editor stays open'
    UIm.T.s.mavFc, UIm.T.s.genGuess = 'Betaflight', None
    _ap_pump(); step(0.05)
    assert not UIm.editor().active, 'Betaflight over MAVLink closes the editor'
    UIm.T.s.mavFc = None
    for _ in range(80): _ap_pump(); step(0.05)      # ArduPilot again: the mission is downloaded again
    print('mission editor: open through a guess, closed by Betaflight over MAVLink OK')
    # ---- VTOL items on a quadplane (Q_ENABLE 1): VTOL takeoff, VTOL land, transitions
    _ap.p['Q_ENABLE'] = 1.0
    frame()
    _tap(wd.editBtn.x + wd.editBtn.w / 2, wd.editBtn.y + wd.editBtn.h / 2)
    for _ in range(60): _ap_pump(); step(0.05)
    assert UIm.editor().active
    PRm = UIm.editor() and None
    frame()
    _bl = ED._boxes(); bx = {}
    for _i in range(1, len(_bl) + 1):
        _k = _bl[_i].k; bx[_k.decode() if isinstance(_k, bytes) else str(_k)] = _bl[_i]
    for _ in range(80): _tap(10, ED.infoY + 2)      # back to item 1, the takeoff
    assert ED._draft()[1] == 1
    assert UIm.editor() and True
    _btn('Del'); _btn('Del')                         # Del twice on the takeoff: a new mission
    dv = ED._draft()[0]
    assert len(dv) == 1 and dv[1].cmd == 84, ('quadplane: a new mission starts with a VTOL takeoff', dv[1].cmd)
    _btn('Type')
    assert ED._draft()[0][1].cmd == 22, 'Type on the first item: VTOL takeoff -> Takeoff'
    _btn('Type')
    assert ED._draft()[0][1].cmd == 84, '... and back to VTOL takeoff'
    frame()
    _tap(W * 0.70, H * 0.45)                         # WP after the takeoff
    for _ in range(8): _btn('Type')                  # 16 17 18 19 21 85 20 178 3000 -> transition
    dv, sv, fv = ED._draft()
    assert dv[sv].cmd == 3000 and dv[sv].p1 == 4, ('Type x8 -> TRANSITION to FW', dv[sv].cmd, dv[sv].p1)
    _btn('+')
    assert ED._draft()[0][sv].p1 == 3, '+ toggles the transition: to VTOL'
    _btn('+')
    frame()
    _tap(W * 0.30, H * 0.65)                         # a point after the transition
    for _ in range(5): _btn('Type')                  # 16 17 18 19 21 85 -> VTOL land
    dv, sv, fv = ED._draft()
    assert dv[sv].cmd == 85, ('Type x5 -> VTOL LAND', dv[sv].cmd)
    render('etx_medit_vtol_%s.png' % tag, 2)
    assert not any('Sent and verified' in t for t, c in [(str(x[0]), 0) for x in texts_drawn()]) if 'texts_drawn' in globals() else True
    _btn('Send')
    for _ in range(160): _ap_pump(); step(0.05)
    assert [x[0] for x in _ap.mission[1:]] == [84, 3000, 85] and _ap.mission[2][5] == 4, ('the aircraft holds the VTOL mission', [x[0] for x in _ap.mission])
    _btn('Done')
    _ap.p['Q_ENABLE'] = 0.0
    print('mission editor VTOL: VTOL takeoff, transition to FW / to VTOL, VTOL land, Send OK')
    _tap(W * 0.5, H * 0.5)
    assert wd.page != 2, 'after Done a tap on the map turns the page again'
    wd.page = 2
    print('mission editor: EDIT, add, Type, +1 m, Send (written + verified), Done OK')
    wd.apMission = 0
    step(0.2)
    assert UIm.MI.current()[1] != 'ardupilot', 'setting Off clears the downloaded mission'
    print('mission download Off: the downloaded mission leaves the map OK')
if _ULP:
    _findUL = L.eval('''function(fs)
      local seen = {}
      local function find(f, d)
        if type(f) ~= "function" or seen[f] or d > 5 then return nil end
        seen[f] = true
        for i = 1, 300 do
          local n, v = debug.getupvalue(f, i)
          if n == nil then break end
          if n == "PR" and type(v) == "table" then return v end
          local r = find(v, d + 1) if r then return r end
        end
      end
      for _, f in pairs(fs) do local r = find(f, 0) if r then return r end end
    end''')
    _PRu = _findUL(UIm) or _findUL(widget_def)
    assert _PRu is not None and _PRu._list().user is not None and len(_PRu._list()) == _ULN, ('the plane list from params.txt @plane', _ULN, _PRu and _PRu.phase())
    print('User list: params.txt @plane (%d rows) shown for the plane' % _ULN)
wd.paramsPage = 0
G.sportTelemetryPush = lambda *a: True
wd.page = 2
lv = wd.level
frame(G.EVT_VIRTUAL_NEXT)
assert wd.level != lv, 'wheel zooms'
frame(G.EVT_TOUCH_FIRST, {'x': 100, 'y': 100})
frame(G.EVT_TOUCH_SLIDE, {'x': 100, 'y': 160})
frame(G.EVT_TOUCH_BREAK, {'x': 100, 'y': 160})
assert wd.page == 2, 'a drag is not a tap'
# every order a tap may arrive in turns the page once, on the main and the map page: EdgeTX hands
# one event per update, so a FIRST or a BREAK can be missing (MK3 2026-11-27: map taps did nothing)
# ('BREAK',) and ('SLIDE', 'BREAK'): the FIRST lost and no TAP (a press a little long or not quite
# still) - the MK3 "tap twice" (user 2026-12-06)
for _seq in (('FIRST', 'BREAK'), ('FIRST', 'TAP'), ('FIRST', 'BREAK', 'TAP'), ('BREAK', 'TAP'), ('TAP',),
             ('BREAK',), ('SLIDE', 'BREAK'), ('SLIDE', 'BREAK', 'TAP')):
    for _p0 in (1, 2):
        wd.page = _p0
        step(0.6)
        for _e in _seq: frame(getattr(G, 'EVT_TOUCH_' + _e), {'x': 100, 'y': 100})
        step(0.3)
        _want = 1 if (NATIVE and _p0 == 2) else _p0 + 1   # INAV / Betaflight: no messages page
        assert wd.page == _want, ('one page per tap', _seq, _p0, wd.page)
# MK3: the BREAK can look like a drag (moved); the TAP after it is the tap
for _p0 in (1, 2):
    wd.page = _p0
    step(0.6)
    frame(G.EVT_TOUCH_FIRST, {'x': 100, 'y': 100}); frame(G.EVT_TOUCH_BREAK, {'x': 100, 'y': 160})
    frame(G.EVT_TOUCH_TAP, {'x': 100, 'y': 100})
    step(0.3)
    _want = 1 if (NATIVE and _p0 == 2) else _p0 + 1
    assert wd.page == _want, ('drag-like BREAK then TAP: one page', _p0, wd.page)
    # the same without the TAP: no SLIDE came, so it is still a tap (MK3 user 2026-12-06)
    wd.page = _p0
    step(0.6)
    frame(G.EVT_TOUCH_FIRST, {'x': 100, 'y': 100}); frame(G.EVT_TOUCH_BREAK, {'x': 100, 'y': 160})
    step(0.3)
    assert wd.page == _want, ('drag-like BREAK, no TAP: one page', _p0, wd.page)
    # a real drag whose FIRST was lost: SLIDEs then the lift, no page
    wd.page = _p0
    step(0.6)
    frame(G.EVT_TOUCH_SLIDE, {'x': 100, 'y': 100}); frame(G.EVT_TOUCH_SLIDE, {'x': 100, 'y': 160})
    frame(G.EVT_TOUCH_BREAK, {'x': 100, 'y': 160})
    step(0.3)
    assert wd.page == _p0, ('a drag with its FIRST lost is not a tap', _p0, wd.page)
print('tap orders FIRST/BREAK/TAP: one page each on main + map OK')
step(0.4)   # 12.6 s above + 0.4 = whole telemetry feeds (0.25 s): later checks keep their timing

# in a layout zone: minimap only, inside the zone
wd.page = 1
frame(None, zone=(225, 122))
cv.img.save(os.path.join(OUT, 'etx_zone_%s.png' % tag))

# sound: voice option 1 = first folder (Aria), tones for messages
del played[:]
st['armed'] = True
step(0.2, 15)
assert any(p.startswith('/WIDGETS/OmniDeck/audio/Aria/') for p in played), 'voice plays from the widget folder %s' % played
if not NATIVE:
    del played[:]
    for _ in range(15): step(0.2)
    send_text('Mission: 1 WP', 6)
    step(0.2, 10)
    assert '/WIDGETS/OmniDeck/tones/info.wav' in played, 'message beep %s' % played
    # repeats beep too (grouping raises the count only; user TX16S MK2 2026-12-06)
    for txt in ('Mission: 2 WP', 'Mission: 1 WP', 'Mission: 1 WP'):
        step(0.2, 15)
        del played[:]
        send_text(txt, 6)
        step(0.2, 10)
        assert '/WIDGETS/OmniDeck/tones/info.wav' in played, 'repeat beep (%s) %s' % (txt, played)
    m = UIm.T.s.msgs
    assert m[len(m)].text == 'Mission: 1 WP (x3)', 'grouped %s' % m[len(m)].text
    # the waypoint number after the clip, in the radio's voice; the same text again (the next lap) too
    if not OTX:
        for _t, _w in (('Reached waypoint #3 dist 90m', ['3466823.wav', '#3/0']), ('Passed waypoint #12 dist 8m', ['4597275.wav', '#12/0']),
                       ('Reached waypoint #3 dist 90m', ['3466823.wav', '#3/0'])):
            step(0.2, 20); del played[:]
            send_text(_t, 6); step(0.2, 15)
            assert [p.split('/', 4)[-1].split('/')[-1] if p[0] == '/' else p for p in played if 'tones' not in p] == _w, ('waypoint number', _t, played)
        step(0.2, 15); del played[:]
        # "GPS home acquired" on the EKF's origin, on the ground (a plane without a compass gets "is using
        # GPS" only in flight, user 2026-12-24)
        def _homes(t):
            step(0.2, 20); del played[:]
            send_text(t, 6); step(0.2, 15)
            return len([p for p in played if p.endswith('/Aria/4170928.wav')])
        assert _homes('EKF3 IMU0 origin set') == 0, ('origin set in flight: not said', played)
        st['armed'] = False; step(0.2, 25)
        assert UIm.T.s.fix >= 3 and not UIm.T.s.armed, ('on the ground with a fix', UIm.T.s.fix, UIm.T.s.armed)
        for _t, _w in (('EKF3 IMU0 is using GPS', 0), ('AHRS: EKF3 active', 0), ('EKF3 IMU1 origin set', 0),
                       ('EKF3 IMU0 origin set', 1), ('EKF2 IMU0 origin set', 1),
                       ('EKF3 IMU0 origin set', 1)):      # the last: the flight controller restarted, its line is in the list
            assert _homes(_t) == _w, ('GPS home acquired', _t, _w, played)
        m = UIm.T.s.msgs
        assert m[len(m)].n > 1, ('the restart was a repeated line', m[len(m)].text)
        st['fix'] = 1; step(0.2, 25)
        assert _homes('EKF3 IMU0 origin set') == 0, ('an origin set by hand, no GPS fix: not said', played)
        st['fix'] = 3; step(0.2, 25)
        st['armed'] = True; step(0.2, 25)
        print('voice: waypoint numbers, GPS home acquired on the EKF\'s origin, once per start, not in flight OK')
    # Betaflight 2026.6+ over ELRS MAVLink mode (tester 2026-12-06): "Arming disabled:" says BF
    _m0 = st['mode']
    st['mode'] = 0
    send_text('Arming disabled: RXLOSS CALIB MSP', 5)   # (the sim's first chunk may be lost: still found)
    step(0.2, 10)
    _mm = UIm.T.s.msgs
    assert UIm.T.s.mavFc == 'Betaflight' and UIm.T.s.mode == 'ACRO', ('BF from its arming text', UIm.T.s.mavFc, UIm.T.s.mode, [_mm[i].text for i in range(max(1, len(_mm) - 2), len(_mm) + 1)])
    # ... and no mission editor there, as no PARAMS / TOOLS (momo 2026-12-22: EDIT still showed)
    _pg, _am = wd.page, wd.apMission
    wd.apMission, wd.page = 1, 2
    frame()
    assert wd.editBtn is None, 'Betaflight over MAVLink: no mission EDIT button'
    send_text('PreArm: Throttle too high', 2)
    step(0.2, 10)
    assert UIm.T.s.mavFc is None, ('an ArduPilot text undoes it', UIm.T.s.mavFc)
    wd.page = 2
    frame()
    assert wd.editBtn is not None, 'ArduPilot again: EDIT is back'
    wd.apMission, wd.page = _am, _pg
    step(0.2, 2)
    print('mission EDIT: hidden on Betaflight over MAVLink, shown on ArduPilot OK')
    UIm.T.s.prearmAt = None
    st['mode'] = _m0
    step(0.2, 5)
    print('Betaflight over ELRS MAVLink (EdgeTX): arming text -> BF OK')
    _m0 = st['mode']
    st['mode'] = 11
    send_text('AIRCRAFT IS NOT LEVEL', 5)
    step(0.2, 10)
    assert UIm.T.s.mavFc is None, ('one all-caps text is not INAV', UIm.T.s.mavFc, UIm.T.s.mode)
    send_text('AIRCRAFT IS NOT LEVEL', 5)   # INAV repeats it: the second one counts
    step(0.2, 10)
    assert UIm.T.s.mavFc == 'INAV' and UIm.T.s.mode == 'RTH', ('INAV from its OSD text', UIm.T.s.mavFc, UIm.T.s.mode)
    send_text('PreArm: Throttle too high', 2)
    step(0.2, 10)
    assert UIm.T.s.mavFc is None, ('an ArduPilot text undoes INAV', UIm.T.s.mavFc)
    UIm.T.s.prearmAt = None
    st['mode'] = _m0
    step(0.2, 5)
    print('INAV over ELRS MAVLink (EdgeTX): OSD text -> INAV OK')
    if not SPORT:
        # INAV over mLRS without cbridge, no text: mLRS leaves the flight mode text empty for a
        # non-ArduPilot autopilot -> INAV after 3 s; a mode text (ArduPilot) ends it
        _m0 = st['mode']
        st['mode'] = 5
        native['FM'] = ''
        step(0.2, 30)
        assert UIm.T.s.mavFc == 'INAV' and UIm.T.s.mode == 'ANGLE', ('INAV from the empty mLRS mode text', UIm.T.s.mavFc, UIm.T.s.mode)
        send_text('Arming disabled: RXLOSS CALIB', 5)
        step(0.2, 10)
        assert UIm.T.s.mavFc == 'Betaflight', ('Betaflight text beats the guess', UIm.T.s.mavFc)
        UIm.T.s.mavFc, UIm.T.s.bfText = None, None
        native['FM'] = 'FBWA'
        step(0.2, 30)
        assert UIm.T.s.mavFc is None and UIm.T.s.mode == 'FBWA', ('ArduPilot mode text: no guess', UIm.T.s.mavFc, UIm.T.s.mode)
        native.pop('FM', None)
        st['mode'] = _m0
        step(0.2, 5)
        print('INAV over mLRS without cbridge (EdgeTX): empty mode text -> INAV OK')

# ArduPilot over ELRS, flight battery pulled on the bench (TX16S, 2026-11-03): passthrough stops
# while the radio still reports RSSI and the native "FM" sensor keeps ArduPilot's last mode text.
# ArduPilot marks disarmed with "*" only with RC_OPTIONS CRSF_FM_DISARM_STAR, so "QHOV" (no
# mark) read as ARMED and the "disarm" that followed opened the flight summary.
if not NATIVE and not SPORT:
    st['armed'] = False
    step(0.2, 15)
    assert UIm.T.s.armed is False, 'disarmed before the battery is pulled'
    wd.page = 1
    native.update({'FM': 'QHOV', 'RQly': 96, '1RSS': -72})
    if 'FM' not in sensor_list: sensor_list.append('FM')
    crsf_q.clear()
    for _ in range(60):                        # 6 s: passthrough silent, RSSI still live
        sim_time[0] += 0.1
        frame()
    assert UIm.T.s.armed is False, 'ArduPilot FM text without "*" must not read as armed'
    assert not UIm.T.alive(), 'no passthrough for 6 s: ArduPilot telemetry is lost'
    assert wd.page == 1, 'no flight summary on a pulled battery, page %s' % wd.page
    print('AP battery pull OK')
    native.pop('FM', None)
    st['armed'] = True
    step(0.2, 15)

# PX4 over mLRS (mLRS issue #561): 0x5001 is always mode 0 (custom_mode + 1 = 1) and mLRS 1.5.01+
# puts PX4's mode into the CRSF "FM" text. ArduPilot first: a mode change whose text arrives
# before its 0x5001 must not read as PX4.
if not NATIVE and not SPORT:
    S = UIm.T.s
    if 'FM' not in sensor_list: sensor_list.append('FM')
    st['mode'] = 0; native['FM'] = 'MANU'; step(0.2, 15)
    assert not S.px4 and S.mode == 'MANUAL', 'AP manual %s %s' % (S.px4, S.mode)
    native['FM'] = 'FBWA'; step(0.2, 5)                  # text 1 s ahead of 0x5001
    st['mode'] = 5; step(0.2, 5)
    assert not S.px4 and S.mode == 'FBWA', 'AP mode change is not PX4: %s %s' % (S.px4, S.mode)
    st['mode'] = 0; native['FM'] = 'POSI'; step(0.2, 15)
    assert S.px4 and S.mode == 'Position', 'PX4 position (QGC name, every vehicle type) %s %s %s' % (S.px4, S.mode, S.frame)
    native['FM'] = 'MISS'; step(0.2, 3)
    assert S.mode == 'Mission', 'PX4 mission %s' % S.mode
    native['FM'] = 'RTL '; step(0.2, 3)
    assert S.mode == 'Return', 'PX4 return %s' % S.mode
    st['armed'] = False; native['FM'] = 'LAND*'; step(0.2, 3)
    assert S.mode == 'Land' and S.armed is False, 'PX4 land disarmed %s %s' % (S.mode, S.armed)
    st['armed'] = True; st['mode'] = 5; native.pop('FM', None); step(0.2, 5)
    assert not S.px4 and S.mode == 'FBWA', 'back to ArduPilot %s %s' % (S.px4, S.mode)
    print('PX4 mode over mLRS OK')
    # stock ArduPilot copter over ELRS before its frame type (0x5007 id 1): STABILIZE sends "STAB"
    # on mode 0, also a PX4 name; it latched PX4 (MomoBrut, 1.1.0i, 2026-12-12). No guess until then.
    st['noframe'] = True; step(0.2, 5); S.frame = None   # (frames already queued drain first)
    st['mode'] = 0; native['FM'] = 'STAB'; step(0.2, 25)
    assert not S.px4, 'ArduPilot copter STAB before the frame type taken for PX4'
    st['noframe'] = False; st['frame'] = 2; step(0.2, 15)
    assert not S.px4, 'ArduPilot copter STAB (frame 2) taken for PX4'
    st['noframe'] = True; step(0.2, 5); S.frame = None
    native['FM'] = 'POSI'; step(0.2, 25)
    assert not S.px4, 'PX4 guessed before the frame type'
    st['noframe'] = False; step(0.2, 15)
    assert S.px4 and S.mode == 'Position', 'PX4 over mLRS once the frame type came: %s %s' % (S.px4, S.mode)
    st['frame'] = 1; st['mode'] = 5; native.pop('FM', None); step(0.2, 5)
    assert not S.px4, 'back to ArduPilot'
    print('PX4 guess waits for the frame type OK')
    # an ArduPilot's first seconds, its vehicle type (0x5007 id 1) not here yet (MomoBrut, 2026-12-28: a copter in
    # Acro was CIRCLE while it started): named by the mode text, without one no name; never another vehicle's
    def _start(num, txt, secs=6):
        st['noframe'] = True; step(0.2, 5)
        S.frame, S.typeAt, S.mode = None, None, None
        played.clear(); st['mode'] = num
        if txt: native['FM'] = txt
        else: native.pop('FM', None)
        got = set()
        for _ in range(int(secs / 0.2)): step(0.2); got.add(S.mode)
        return got - {None}, S.mode
    for _num, _txt, _type, _want in ((1, 'ACRO*', 2, 'ACRO'), (5, 'LOIT', 2, 'LOITER'), (6, 'RTL ', 2, 'RTL'), (7, 'CIRC', 2, 'CIRCLE'), (0, 'STAB*', 2, 'STABILIZE'),
                                     (1, 'CIRC', 1, 'CIRCLE'), (5, 'FBWA*', 1, 'FBWA'), (7, 'CRUS', 1, 'CRUISE'), (0, 'MANU*', 1, 'MANUAL'), (6, 'FBWB', 1, 'FBWB'),
                                     (4, 'HOLD*', 10, 'HOLD'), (6, 'FOLL', 10, 'FOLLOW')):
        _g = _start(_num, _txt)
        assert _g == ({_want}, _want), ('named by its text before the type', _num, _txt, _g)
        st['noframe'] = False; st['frame'] = _type; step(0.2, 15)
        assert S.mode == _want and not S.px4, ('the same once the type is here', _num, _type, S.mode)
    # plane mode 26 (1.1.2): COURSE HOLD on Stratos, AUTOLAND on any other ArduPilot, by ArduPilot's mode text
    st['noframe'] = False; st['frame'] = 1
    for _txt, _want, _clip in (('CRSH', 'COURSE HOLD', 'coursehold'), ('ALND', 'AUTOLAND', 'autoland')):
        S.stratos = None; st['mode'] = 5; native['FM'] = 'FBWA'; step(0.2, 20); played.clear()
        st['mode'] = 26; step(0.2, 3); assert S.mode is None, ('the text is still the old mode', S.mode)
        native['FM'] = _txt; step(0.2, 12)
        assert S.mode == _want and [_p for _p in played if 'coursehold' in str(_p) or 'autoland' in str(_p)] == ['/WIDGETS/OmniDeck/audio/Aria/%s.wav' % _clip], (_want, S.mode, played)
    # Stratos v2.3.2 on: its message "Course Hold" with the mode, where the mode text is the module's own (mLRS: ALND)
    st['mode'] = 5; native['FM'] = 'FBWA'; step(0.2, 20); S.stratos = S.no26 = None; played.clear()
    send_text('Course Hold', 6); st['mode'] = 26; native['FM'] = 'ALND'; step(0.2, 15)
    assert S.mode == 'COURSE HOLD' and not any('autoland' in str(_p) for _p in played) and any('coursehold' in str(_p) for _p in played), (S.mode, played)
    assert not any(str(_m.text) == 'Course Hold' for _m in S.msgs.values()), 'not in the message list'
    S.stratos = None; print('mode 26: COURSE HOLD on Stratos, AUTOLAND on stock ArduPilot OK')
    for _num, _type, _want in ((1, 2, 'ACRO'), (5, 2, 'LOITER'), (5, 1, 'FBWA')):
        _g = _start(_num, None, 2)
        assert _g == (set(), None), ('no text and no type: no name', _num, _g)
        st['noframe'] = False; st['frame'] = _type; step(0.2, 15)
        assert S.mode == _want, ('named once the type is here', _num, _type, S.mode)
        assert not any('circle' in str(_p) for _p in played), played
    st['frame'], st['mode'] = 1, 5; native.pop('FM', None); st['noframe'] = False; step(0.2, 10)
    assert S.mode == 'FBWA' and not S.mavFc and not S.px4, ('back to the plane', S.mode, S.mavFc, S.px4)
    print('ArduPilot starting: no other vehicle\'s mode name before its type is known OK')

# ---- PX4 PARAMS over the mLRS bridge (OD_PX4=copter|plane|vtol): mLRS sends its passthrough (the
# usual feed) plus the aircraft's MAVLink in 0x82 bridge frames; tools/fake_px4.py answers as PX4 1.17.
# The whole widget runs under the CPU limit; the list loads a few lines per update.
_PX4 = os.environ.get('OD_PX4', '')
if _PX4 and not NATIVE and not SPORT:
    from fake_px4 import FakePX4
    _px = FakePX4({'copter': 2, 'plane': 1, 'vtol': 22}[_PX4])
    _pl = lambda t: [int(t[k]) for k in range(1, len(t) + 1)] if not isinstance(t, (list, tuple)) else list(t)
    _pxerr = []
    def _pxpush(cmd=None, data=None):
        if cmd is None: return True              # EdgeTX: no arguments = "ready to send?"
        try:
            if int(cmd) in (0x81, 0xAA): _px.from_radio(int(cmd), _pl(data))
        except Exception as _e:
            _pxerr.append(repr(_e)[:200]); raise
        return True
    G.crossfireTelemetryPush = _pxpush
    st['mode'] = 0; native['FM'] = 'POSI*'      # PX4 Position, disarmed (the mLRS mode text)
    _f0 = st.get('frame'); st['frame'] = {'copter': 2, 'plane': 1, 'vtol': 22}[_PX4]   # MAV_TYPE in the passthrough
    _feed0 = feed
    # OD_BRIDGE_RATE=4100: the aircraft streams that many bytes a second (filler messages the radio has
    # no use for, as AHRS2 / GPS_RAW_INT ...), the link carries at most that, frames arrive before every
    # update, and EdgeTX's 256-byte queue drops what doesn't fit (as on the radio)
    _BR = float(os.environ.get('OD_BRIDGE_RATE', 0) or 0)
    if _BR:
        # OD_REFRESH_S=0.08: the radio updates the widget less often during the bridge test only
        REFRESH_S = float(os.environ.get('OD_REFRESH_S', 0.05))
        _FIFO256 = True
        _px.bytes_per_tick = _BR * REFRESH_S
        _brst = {'drop0': 0}
        def _bridge_tick():
            _before = len(_px.out)
            _px.tick(sim_time[0])
            _want = _BR * REFRESH_S - (len(_px.out) - _before)
            if len(_px.out) < 4 * _BR * REFRESH_S:          # (the aircraft's own buffer: the rest is held back)
                while _want > 0:
                    _px.emit(_px.mv.named_value_float_encode(int(sim_time[0] * 1000), b'FILL', 1.0), lossy=False); _want -= 30
            for _c, _f in _px.frames(): crsf_q.append((_c, _f))
        pre_frame.append(_bridge_tick)
        def feed(): _feed0()
    else:
        def feed():
            _feed0()
            _px.tick(sim_time[0])
            for _c, _f in _px.frames(): crsf_q.append((_c, _f))
    st['armed'] = False
    step(0.2, 15)                 # the disarm opens the flight summary (sumAuto); then the PARAMS page
    # OD_USER_LIST=1: "Params page" = User with params_example.txt as the pilot's params.txt: its
    # @px4_copter / @px4_plane parts (a VTOL reads both) through the text parser, 4 lines an update
    _ULX = os.environ.get('OD_USER_LIST') == '1'
    if _ULX:
        shutil.copy(sd_path('/WIDGETS/OmniDeck/params_example.txt'), sd_path('/WIDGETS/OmniDeck/params.txt'))
        wd.paramsPage = 2
    if os.environ.get('OD_SHIFT'): step(float(os.environ['OD_SHIFT']))   # (the same run shifted in time: peaks vs timing)
    wd.page = 6; frame()
    _findPX = L.eval('''function(fs)
      local seen = {}
      local function find(f, d)
        if type(f) ~= "function" or seen[f] or d > 5 then return nil end
        seen[f] = true
        for i = 1, 300 do
          local n, v = debug.getupvalue(f, i)
          if n == nil then break end
          if n == "PR" and type(v) == "table" then return v end
          local r = find(v, d + 1) if r then return r end
        end
      end
      for _, f in pairs(fs) do local r = find(f, 0) if r then return r end end
    end''')
    _PR = None
    for _ in range(200):
        step(0.1)
        _PR = _PR or _findPX(UIm) or _findPX(widget_def)
        if _PR is not None and _PR.mav.ap == 12 and _PR._list()[1][2] == {'copter': 'MPC_XY_VEL_MAX', 'plane': 'FW_AIRSPD_STALL', 'vtol': 'FW_AIRSPD_STALL'}[_PX4] and not _PR._blocked(UIm.T.s): break
    assert _PR is not None, 'params module'
    _first = {'copter': 'MPC_XY_VEL_MAX', 'plane': 'FW_AIRSPD_STALL', 'vtol': 'FW_AIRSPD_STALL'}[_PX4]
    assert _PR.mav.ap == 12 and _PR._list()[1][2] == _first, ('PX4 list loaded', _PR.mav.ap, _PR._list()[1][2], _PR._blocked(UIm.T.s))
    # every vehicle type: Position reads "Position" (QGroundControl's name)
    _wantpos = 'Position'
    assert UIm.T.s.mode == _wantpos, ('PX4 position mode name', _PX4, UIm.T.s.mode)
    # Return: RTL_TYPE read through the bridge (telem.lua, PARAMS page or not): the top bar's name
    _rt = int(_px.px['RTL_TYPE'][1])
    native['FM'] = 'RTL *'
    for _ in range(60):
        step(0.1)
        if UIm.T.s.rtlType is not None and UIm.T.s.mode == 'Return': break
    assert UIm.T.s.mode == 'Return' and UIm.T.s.rtlType == _rt, ('PX4 return type', UIm.T.s.mode, UIm.T.s.rtlType, _rt)
    _short = UIm.T.RTL_SHORT[_rt]
    render('etx_px4_%s_return.png' % _PX4, 1)
    print('PX4 Return: RTL_TYPE %d -> top bar "%s"' % (_rt, _short))
    native['FM'] = 'POSI*'; step(1)
    if _ULX:
        _want_f = {'copter': 'params.txt @px4_copter', 'plane': 'params.txt @px4_plane', 'vtol': 'params.txt @px4_plane + params.txt @px4_copter'}[_PX4]
        assert _PR.px4x.file == _want_f, ('the own PX4 lists', _PR.px4x.file)
        print('User list: %s (%d rows) shown' % (_PR.px4x.file, len(_PR._list())))
    render('etx_px4_%s_tabs.png' % _PX4, 6)
    # every tab: open it, wait for its rows (the full widget, the real per-update limit)
    _tabs, _ttimes = [], []
    for _ in range(20): frame(G.EVT_VIRTUAL_PREV)
    for _ in range(20):
        _t = _PR._hi()
        if _t in _tabs: break
        _tabs.append(_t)
        frame(G.EVT_VIRTUAL_ENTER)
        _rows = [_PR._list()[i][2] for i in range(1, len(_PR._list()) + 1) if _PR._list()[i][1] == _t]
        _tt0 = sim_time[0]
        for _ in range(400 if not _BR else 1200):
            step(0.1)
            if all(_PR.valueOf(n) is not None and (not _BR or _PR.valueOf(n) is not False) for n in _rows): break
        _ttimes.append(round(sim_time[0] - _tt0, 1))
        assert all(_PR.valueOf(n) is not None for n in _rows), ('tab read', _t, [n for n in _rows if _PR.valueOf(n) is None], _PR.debug(), _PR.debugCore(), 'state', _PR._state(), 'page', wd.page, 'hi', _PR._hi(), 'focus', _PR._focus(), 'frames_in', _px.frames_in, 'err', _pxerr[:3], 'sets', _px.sets, 'stats', _PR.stats.tx, _PR.stats.rx, _PR.stats.bad, 'q', len(crsf_q))
        _bad = [n for n in _rows if abs(_PR.valueOf(n) - _px.px[n][1]) > 1e-4 * max(1, abs(_px.px[n][1]))]
        assert not _bad, ('values as PX4 has them', _t, _bad, _ttimes, _PR.answerDiag(), 'edgetx drop', crsf_q.dropped, 'crc bad', _PR.stats.bad, 'rx', _PR.stats.rx, _PR.debugCore())
        if len(_tabs) == 1: render('etx_px4_%s_rows.png' % _PX4, 6)
        frame(G.EVT_VIRTUAL_EXIT)
        frame(G.EVT_VIRTUAL_NEXT)
    # editors: an option row (gaps), a one-sided range, a ranged number; each drawn, then closed
    def _editor(name, png):
        for _ in range(3): frame(G.EVT_VIRTUAL_EXIT) if _PR.editing() or _PR._focus() == 'rows' else None
        wd.page = 6; frame()
        _tab = next(_PR._list()[i][1] for i in range(1, len(_PR._list()) + 1) if _PR._list()[i][2] == name)
        for _ in range(20): frame(G.EVT_VIRTUAL_PREV)
        for _ in range(20):
            if _PR._hi() == _tab: break
            frame(G.EVT_VIRTUAL_NEXT)
        frame(G.EVT_VIRTUAL_ENTER)
        for _ in range(60):
            if _PR._row() == name: break
            frame(G.EVT_VIRTUAL_NEXT)
        frame(G.EVT_VIRTUAL_ENTER); step(0.5)
        assert _PR.editing(), ('editor open', name)
        render(png, 6)
        frame(G.EVT_VIRTUAL_EXIT); frame(G.EVT_VIRTUAL_EXIT)
    _editor('NAV_RCL_ACT', 'etx_px4_%s_edit_option.png' % _PX4)
    _editor('RTL_RETURN_ALT', 'etx_px4_%s_edit_minonly.png' % _PX4)
    _editor('BAT_LOW_THR', 'etx_px4_%s_edit_range.png' % _PX4)
    # a save through the whole widget: NAV_RCL_ACT 2 -> 3, INT32 to the aircraft
    _px.px['NAV_RCL_ACT'] = (6, 2)
    for _ in range(3): frame(G.EVT_VIRTUAL_EXIT) if _PR.editing() or _PR._focus() == 'rows' else None
    _tab = next(_PR._list()[i][1] for i in range(1, len(_PR._list()) + 1) if _PR._list()[i][2] == 'NAV_RCL_ACT')
    for _ in range(20): frame(G.EVT_VIRTUAL_PREV)
    for _ in range(20):
        if _PR._hi() == _tab: break
        frame(G.EVT_VIRTUAL_NEXT)
    frame(G.EVT_VIRTUAL_ENTER)
    for _ in range(60):
        if _PR._row() == 'NAV_RCL_ACT': break
        frame(G.EVT_VIRTUAL_NEXT)
    step(2)
    frame(G.EVT_VIRTUAL_ENTER); step(0.5); frame(G.EVT_VIRTUAL_NEXT); frame(G.EVT_VIRTUAL_ENTER)
    for _ in range(60):
        step(0.1)
        if _PR.phase() == 'Saved and verified': break
    assert _px.px['NAV_RCL_ACT'] == (6, 3) and not _px.refused and _PR.phase() == 'Saved and verified', (_px.px['NAV_RCL_ACT'], _px.refused, _PR.phase())
    render('etx_px4_%s_saved.png' % _PX4, 6)
    frame(G.EVT_VIRTUAL_EXIT); frame(G.EVT_VIRTUAL_EXIT)
    print('PX4 %s PARAMS over mLRS (whole widget): %d tabs read, option save INT32 OK' % (_PX4, len(_tabs)))
    if _BR:
        _ed = G.OD_ENV.OD_ENVDROP() if G.OD_ENV and G.OD_ENV.OD_ENVDROP else '?'
        print('  bridge %d B/s, update every %d ms: tab read times %s s (total %.1f s); EdgeTX queue dropped %d frames, OmniDeck queue dropped %s; %s; crc bad %d' % (
            _BR, REFRESH_S * 1000, _ttimes, sum(_ttimes), crsf_q.dropped, _ed, _PR.answerDiag(), _PR.stats.bad))
        pre_frame.remove(_bridge_tick)
        REFRESH_S, _FIFO256 = 0.05, False   # the rest of the run as without the test
    feed = _feed0
    G.crossfireTelemetryPush = lambda cmd, data: True
    st['armed'] = True
    wd.page = 1; step(0.2, 5)

# ---- ArduCopter / Rover PARAMS (OD_AP_VEHICLE=copter|heli|rover|boat, with --sport): the MAV_TYPE in
# the passthrough changes, the page loads cplist.lua / rplist.lua (the file in one update, params.txt
# in the next) and reads every tab: the whole widget, under the real per-update limit.
_APV = os.environ.get('OD_AP_VEHICLE', '')
if _APV and SPORT and not NATIVE:
    import re as _re
    _vt = {'copter': 2, 'heli': 4, 'rover': 10, 'boat': 11}[_APV]
    _lf = 'rplist.lua' if _vt in (10, 11) else 'cplist.lua'
    _src = open(os.path.join(HERE, '..', 'targets', 'edgetx', 'WIDGETS', 'OmniDeck', _lf), encoding='utf-8').read()
    _rows = _re.findall(r'^  \{ "[^"]+", "([A-Z0-9_]+)", "[^"]*", "[^"]*", (-?[0-9.]+), (-?[0-9.]+)', _src, _re.M)
    _absent = 'ACRO_RP_RATE' if _vt not in (10, 11) else 'WP_PIVOT_ANGLE'
    for _n, _mn, _mx in _rows:
        _ap.p.pop(_n, None)
        if _n != _absent: _ap.p[_n] = (float(_mn) + float(_mx)) / 2 if _n != 'ARMING_SKIPCHK' else 0.0
    G.sportTelemetryPush = _push
    def _apstep(dt=0.1, n=1):
        for _ in range(n):
            _ap_pump(); step(dt)
    st['armed'] = False
    _apstep(0.2, 15)
    st['frame'] = _vt
    _apstep(0.2, 10)
    assert UIm.T.s.frame == _vt, ('MAV_TYPE in the telemetry', UIm.T.s.frame)
    # copter speeds: GS only. 0x5005 with the airspeed bit is dropped (ELRS MAVLink mode sends the
    # EKF's ground velocity there); WIND 0 (EKF3 without drag fusion) is not shown until it moves
    if _vt in (2, 4):
        _dp, _ts = UIm.T.decodePassthrough, UIm.T.s
        assert _ts.aspd is None, ('copter: AS cleared when the frame type arrives', _ts.aspd)
        _dp(0x5005, (1 << 28) | (50 << 10)); assert _ts.aspd is None, ('copter AS dropped', _ts.aspd)
        _dp(0x5005, 40 << 10); assert abs(_ts.gspd - 4.0) < 0.01, ('copter GS kept', _ts.gspd)
        _ts.windSeen, _ts.windSpd = None, None
        _dp(0x500C, 10); assert _ts.windSpd is None, ('copter WIND 0 hidden', _ts.windSpd)
        _dp(0x500C, (30 << 8) | 10); assert abs(_ts.windSpd - 3.0) < 0.01 and _ts.windDir == 30, ('copter real wind shown', _ts.windSpd, _ts.windDir)
        _dp(0x500C, 10); assert _ts.windSpd == 0, ('copter wind back to 0 stays shown', _ts.windSpd)
        _ts.frame = 1; _ts.windSeen, _ts.windSpd = None, None
        _dp(0x5005, (1 << 28) | (50 << 10)); assert abs(_ts.aspd - 5.0) < 0.01, ('plane AS kept', _ts.aspd)
        _dp(0x500C, 10); assert _ts.windSpd == 0, ('plane WIND 0 shown', _ts.windSpd)
        _ts.frame = _vt; _ts.aspd = None
        print('copter speeds: AS dropped, WIND 0 hidden until non-zero; plane unchanged')
    # the mode name follows the vehicle: Rover 4.7.3 numbers for a rover / boat (4 = HOLD, 12 = SMART RTL)
    _m0 = st.get('mode')
    st['mode'] = 4; _apstep(0.2, 10)
    _want_m = 'HOLD' if _vt in (10, 11) else 'GUIDED'
    assert UIm.T.s.mode == _want_m, ('mode 4 name', _APV, UIm.T.s.mode, _want_m)
    st['mode'] = _m0 if _m0 is not None else 0; _apstep(0.2, 5)
    print('mode 4 shows %s for %s' % (_want_m, _APV))
    # OD_USER_LIST=1: "Params page" = User with params_example.txt as the pilot's params.txt: its
    # @copter / @rover part (split, then 4 lines an update) = the same rows, through P.UL
    _UL = os.environ.get('OD_USER_LIST') == '1'
    if _UL:
        _key = 'rover' if _vt in (10, 11) else 'copter'
        shutil.copy(sd_path('/WIDGETS/OmniDeck/params_example.txt'), sd_path('/WIDGETS/OmniDeck/params.txt'))
        wd.paramsPage = 2
    wd.page = 6; frame()
    _findAV = L.eval('''function(fs)
      local seen = {}
      local function find(f, d)
        if type(f) ~= "function" or seen[f] or d > 5 then return nil end
        seen[f] = true
        for i = 1, 300 do
          local n, v = debug.getupvalue(f, i)
          if n == nil then break end
          if n == "PR" and type(v) == "table" then return v end
          local r = find(v, d + 1) if r then return r end
        end
      end
      for _, f in pairs(fs) do local r = find(f, 0) if r then return r end end
    end''')
    _PR = None
    _first = _rows[0][0]
    for _ in range(200):
        _apstep(0.1)
        _PR = _PR or _findAV(UIm) or _findAV(widget_def)
        if _PR is not None and _PR._list()[1][2] == _first and not _PR._blocked(UIm.T.s): break
    assert _PR is not None and _PR._list()[1][2] == _first, ('%s list loaded' % _APV, _PR and _PR._list()[1][2], _PR and _PR._blocked(UIm.T.s))
    if _UL:
        assert _PR._list().user is not None and _PR.phase() == 'Your list: params.txt @%s' % _key, ('the own list', _PR.phase())
        print('User list: params.txt @%s (%d rows) shown' % (_key, len(_PR._list())))
    render('etx_ap_%s_tabs.png' % _APV, 6)
    _tabs = []
    for _ in range(20): frame(G.EVT_VIRTUAL_PREV)
    for _ in range(20):
        _t = _PR._hi()
        if _t in _tabs: break
        _tabs.append(_t)
        frame(G.EVT_VIRTUAL_ENTER)
        _tr = [_PR._list()[i][2] for i in range(1, len(_PR._list()) + 1) if _PR._list()[i][1] == _t]
        for _ in range(600):
            _apstep(0.1)
            if all(_PR.valueOf(n) is not None for n in _tr): break
        assert all(_PR.valueOf(n) is not None for n in _tr), ('tab read', _APV, _t, [n for n in _tr if _PR.valueOf(n) is None], _PR.debug())
        _bad = [n for n in _tr if (_PR.valueOf(n) is False) != (n not in _ap.p)
                or (n in _ap.p and abs(_PR.valueOf(n) - _ap.p[n]) > 1e-4 * max(1, abs(_ap.p[n])))]
        assert not _bad, ('values as ArduPilot has them', _t, _bad)
        if len(_tabs) == 1: render('etx_ap_%s_rows.png' % _APV, 6)
        frame(G.EVT_VIRTUAL_EXIT)
        frame(G.EVT_VIRTUAL_NEXT)
    _want = {'copter': 7, 'heli': 7, 'rover': 7, 'boat': 7}[_APV]
    assert len(_tabs) >= _want, ('tabs', _tabs)
    print('ArduPilot %s PARAMS (whole widget, S.Port): %s, %d tabs read, %s n/a' % (_APV, _lf, len(_tabs), _absent))
    for _ in range(3): frame(G.EVT_VIRTUAL_EXIT) if _PR.editing() or _PR._focus() == 'rows' else None
    st['frame'] = 1
    st['armed'] = True
    wd.page = 1; _apstep(0.2, 5)


# ArduPilot over ELRS sends no 0x0800 in passthrough, only the native CRSF GPS frame: the
# position must follow the "GPS" sensor (X20 + ELRS 2026-11-08: map kept the saved position)
if not NATIVE and not SPORT:
    real_packets = packets
    keep_pos = (st['lat'], st['lon'])
    def packets(s, _p=real_packets): return [(a, v) for a, v in _p(s) if a != 0x0800]
    if 'GPS' not in sensor_list: sensor_list.append('GPS')
    for k in range(30):
        st['lat'], st['lon'] = project(keep_pos[0], keep_pos[1], 30 * (k + 1), 70)
        native['GPS'] = {'lat': st['lat'], 'lon': st['lon']}
        step(0.2)
    step(0.3)   # the link sensors (and this GPS) are read 5 times a second: the last read may be 0.25 s old
    S = UIm.T.s
    assert S.fc == 'ArduPilot', 'still passthrough: %s' % S.fc
    assert abs(S.lat - st['lat']) < 1e-4 and abs(S.lon - st['lon']) < 1e-4, \
        'native CRSF position followed (%s, %s) vs (%s, %s)' % (S.lat, S.lon, st['lat'], st['lon']) + ' posAt age %s nativePosAt age %s lastPt age %s q %d lq %s link %s px4 %s' % (
            sim_time[0] - (S.posAt or -99), sim_time[0] - (S.nativePosAt or -99), sim_time[0] - (S.lastPt or -99), len(crsf_q), S.lq, S.link, S.px4)
    # passthrough pausing past 3 s with the link up (ArduPilot slows it to every 3 s on TBS at low
    # rates, AP_CRSF_Telem): the GPS sensor keeps the position moving (test42)
    def packets(s, _p=real_packets): return []
    keep2 = (st['lat'], st['lon'])
    for k in range(30):                  # 6 s with no passthrough at all
        st['lat'], st['lon'] = project(keep2[0], keep2[1], 30 * (k + 1), 160)
        native['GPS'] = {'lat': st['lat'], 'lon': st['lon']}
        step(0.2)
    step(0.3)   # (as above)
    S = UIm.T.s
    assert S.fc == 'ArduPilot' and abs(S.lat - st['lat']) < 1e-4, 'passthrough gap: position followed (%s vs %s, %s)' % (S.lat, st['lat'], S.fc)
    print('AP CRSF passthrough gap OK')
    packets = real_packets
    native.pop('GPS', None); sensor_list.remove('GPS')
    st['lat'], st['lon'] = keep_pos
    step(0.2, 15)
    assert abs(UIm.T.s.lat - st['lat']) < 1e-4, '0x0800 back in charge'
    print('AP CRSF native position OK')

# ArduPilot over Crossfire at 50 Hz: passthrough every 3 s, but the CRSF GPS frame every 1 s and the
# battery frame every 2 s. Between bursts ground speed, satellites, distance to home and the battery
# follow GSpd / Sats / RxBt / Curr / Capa; at 150 Hz they stay on passthrough.
if not NATIVE and not SPORT:
    real_packets2 = packets
    burst = [True]
    def packets(s, _p=real_packets2): return [(a, v) for a, v in _p(s) if a != 0x0800] if burst[0] else []
    units['GSpd'] = 7
    added = [k for k in ('GSpd', 'Sats', 'RxBt', 'Curr', 'Capa', 'GPS') if k not in sensor_list]
    sensor_list.extend(added)                      # discovered on the radio, as the tester's were
    def crsf_sensors(gs_kmh, sats, volt, curr, mah, lat, lon):
        native.update({'GSpd': gs_kmh, 'Sats': sats, 'RxBt': volt, 'Curr': curr, 'Capa': mah,
                       'GPS': {'lat': lat, 'lon': lon}})
    assert UIm.T.s.homeLat is not None, 'home known before the 50 Hz test'
    def link_msg(t):
        crsf_q.append((0x80, [0xF1, 6] + list(t.encode()) + [0]))
    # ELRS: ArduPilot keeps it on its fast schedule, so nothing here may change (3 s windows)
    link_msg('ELRS: Link rate 500Hz, Telemetry rate 62Hz')
    step(0.3)
    burst[0] = False
    crsf_sensors(72.0, 11, 15.1, 7.5, 3333, st['lat'], st['lon'])
    step(0.2, 11)
    assert UIm.T.s.sats == min(st['sats'], 15), 'ELRS: no fill from CRSF sensors (sats %s)' % UIm.T.s.sats
    step(0.2, 6)                                   # 3.4 s without passthrough
    assert not UIm.T.alive(), 'ELRS: lost after 3 s as before'
    burst[0] = True
    step(0.2, 5)
    link_msg('CRSFv3: Link rate 50Hz, Telemetry rate 50Hz')
    step(0.3)
    assert UIm.T.s.crsfSlow == True, 'CRSFv3 50 Hz message read'
    crsf_sensors(999.0, 3, 99.0, 99.0, 9999, st['lat'], st['lon'])
    step(0.2, 10)                                  # 150 Hz: passthrough wins
    S = UIm.T.s
    assert abs(S.gspd - st['gs']) < 1.0 and S.sats == min(st['sats'], 15) and abs(S.volt - st['volt']) < 0.2,         '150 Hz: passthrough values kept (gs %s sats %s volt %s)' % (S.gspd, S.sats, S.volt)
    # a 50 Hz message on a link that never pauses (an ELRS link named before the receiver answered):
    # still off - it also takes one real gap that ends with a burst
    assert not S.crsfGap, 'no gap seen yet on a fast link'
    burst[0] = False
    step(0.2, 10)                                  # 2 s gap ...
    burst[0] = True
    step(0.3)                                      # ... ended by a burst: a slow link
    assert UIm.T.s.crsfGap == True, 'gap seen'
    step(0.3)                                      # one more burst, then CRSF frames only
    burst[0] = False
    lat1, lon1 = project(st['lat'], st['lon'], 400, 200)
    crsf_sensors(72.0, 11, 15.1, 7.5, 3333, lat1, lon1)
    step(0.2, 3)                                   # 0.6 s: passthrough still fresh enough
    S = UIm.T.s
    assert S.sats == min(st['sats'], 15), 'no fill within 1 s of a burst: sats %s' % S.sats
    step(0.2, 8)                                   # 2.2 s after the burst (EdgeTX looks up 4 sensors per update: the fifth comes on the next round)
    S = UIm.T.s
    exp_d = UIm.T.distBrg(lat1, lon1, S.homeLat, S.homeLon)[0]
    assert abs(S.gspd - 20.0) < 0.05, '50 Hz: ground speed from GSpd, got %s' % S.gspd
    assert S.sats == 11 and abs(S.volt - 15.1) < 1e-6 and abs(S.curr - 7.5) < 1e-6 and S.mah == 3333,         '50 Hz: sats/battery from CRSF (%s %s %s %s)' % (S.sats, S.volt, S.curr, S.mah)
    assert abs(S.homeDist - exp_d) < 1, '50 Hz: home distance from the CRSF position %s vs %s' % (S.homeDist, exp_d)
    assert UIm.T.alive(), '50 Hz: link still alive 2.2 s after a burst'
    step(0.2, 6)                                   # 3.4 s: past the old 3 s window, no lost-link flash
    assert UIm.T.alive(), '50 Hz: still alive 3.4 s after a burst'
    burst[0] = True
    step(0.3)                                      # the next burst takes over again
    S = UIm.T.s
    assert S.sats == min(st['sats'], 15) and abs(S.volt - st['volt']) < 0.2, 'burst: passthrough back in charge'
    link_msg('CRSFv3: Link rate 150Hz, Telemetry rate 150Hz')
    step(0.3)
    assert not UIm.T.s.crsfSlow, '150 Hz message: slow-link handling off'
    packets = real_packets2
    for k in ('GSpd', 'Sats', 'RxBt', 'Curr', 'Capa', 'GPS'): native.pop(k, None)
    for k in added: sensor_list.remove(k)
    step(0.2, 10)
    print('AP CRSF 50 Hz fill OK')

# more than 15 satellites: passthrough has 4 bits, ArduPilot sends at most 15. S.Port: "15+";
# CRSF: the real count from the standard GPS frame (Sats)
if not NATIVE:
    st['sats'] = 18
    step(0.2, 6)
    wd.page = 1
    del TEXTS[:]; frame()
    assert UIm.T.s.sats == 15 and UIm.T.s.satsPlus == True and any(t.endswith(' 15+') for t in TEXTS),         'capped at 15: %s %s' % (UIm.T.s.sats, [t for t in TEXTS if '3D' in t])
    if not SPORT:
        native['Sats'] = 18
        if 'Sats' not in sensor_list: sensor_list.append('Sats')
        step(0.2, 10)
        del TEXTS[:]; frame()
        assert UIm.T.s.sats == 18 and not UIm.T.s.satsPlus and '3D 18' in TEXTS,             'CRSF real count: %s %s' % (UIm.T.s.sats, [t for t in TEXTS if '3D' in t])
        native.pop('Sats', None); sensor_list.remove('Sats')
    st['sats'] = 14
    step(0.2, 20)
    assert UIm.T.s.sats == 14 and not UIm.T.s.satsPlus, 'back under 15: %s' % UIm.T.s.sats
    print('satellites above 15 OK')

# Betaflight 4.5: CRSF "GPS alt" is sea level while disarmed and the height above the arming point
# once armed; the reading at the arm edge was sea level (X18 + BF + TBS: MAX ALT -278 m, 2026-11-08).
# Newer Betaflight sends sea level all along, which must still be subtracted.
if NATIVE and not SPORT:
    BF_TEXT[0] = True
    FIELD = 300.0
    if 'GAlt' not in sensor_list: sensor_list.append('GAlt')
    def gstep(v, n=1):
        for _ in range(n):
            native['GAlt'] = v
            step(0.2)
    st['armed'] = False
    gstep(FIELD, 35)                    # 7 s: "GPS alt" is found (sources looked up again every 5 s)
    st['armed'] = True
    gstep(FIELD, 2)                     # armed in the mode text before the GPS frame jumps
    gstep(0.0, 3); gstep(25.0, 5)
    assert abs(UIm.T.s.alt - 25) < 1, 'BF 4.5: height above the arming point, not %s' % UIm.T.s.alt
    st['armed'] = False
    gstep(FIELD, 10)
    st['armed'] = True
    gstep(FIELD, 5); gstep(FIELD + 40, 5)
    assert abs(UIm.T.s.alt - 40) < 1, 'sea level all along: height above home, not %s' % UIm.T.s.alt
    st['armed'] = False
    native.pop('GAlt', None); sensor_list.remove('GAlt')
    step(0.2, 30)
    print('Betaflight GPS altitude OK')


# Betaflight over ELRS (MomoBrut, TX16S MK2, 2026-12-20): barometer altitude and GPS altitude but no
# vertical-speed sensor on the radio (its OSD vario is worked out inside the flight controller):
# the vario is worked out from the altitude, and the GPS altitude is the MSL
if NATIVE and not SPORT:
    NO_VSPD[0] = True
    if 'GAlt' not in sensor_list: sensor_list.append('GAlt')
    _a0 = st['alt']
    native['GAlt'] = 400.0
    step(0.2, 40)                                   # the sources are looked up again every 5 s
    for _ in range(30):                             # 6 s climbing at 3 m/s
        st['alt'] += 0.6
        native['GAlt'] = 400.0 + (st['alt'] - _a0)
        step(0.2)
    _vs, _msl = UIm.T.s.vspd, UIm.T.s.altMSL
    assert _vs is not None and abs(_vs - 3.0) < 0.6, ('derived vario while climbing 3 m/s', _vs)
    assert _msl is not None and abs(_msl - (400.0 + st['alt'] - _a0)) < 1, ('MSL from the GPS altitude', _msl)
    step(0.2, 30)                                   # level for 6 s
    assert abs(UIm.T.s.vspd) < 0.4, ('derived vario level', UIm.T.s.vspd)
    for _ in range(20):                             # 4 s sinking at 2 m/s
        st['alt'] -= 0.4
        native['GAlt'] = 400.0 + (st['alt'] - _a0)
        step(0.2)
    assert abs(UIm.T.s.vspd + 2.0) < 0.6, ('derived vario sinking 2 m/s', UIm.T.s.vspd)
    # how fast it follows (MomoBrut, 2026-12-23: 1.1.1 was "really slow", 3 s): 90 % of a 3 m/s climb
    # within 1.6 s of its start, and back near 0 within 2 s of levelling off
    step(0.2, 25)
    _t90 = None
    for _i in range(25):
        st['alt'] += 0.6
        step(0.2)
        if _t90 is None and UIm.T.s.vspd >= 2.7: _t90 = (_i + 1) * 0.2
    assert _t90 is not None and _t90 <= 1.6, ('derived vario: 90 % of the climb after', _t90)
    step(0.2, 10)
    assert abs(UIm.T.s.vspd) < 0.4, ('derived vario 2 s after levelling off', UIm.T.s.vspd)
    # a jump (Betaflight 4.5: GPS altitude -> height at the arm) is not a climb
    st['alt'] += 300; step(0.2, 3)
    assert abs(UIm.T.s.vspd) < 0.1, ('altitude jump', UIm.T.s.vspd)
    st['alt'] -= 300; step(0.2, 3)
    print('derived vario: 90 %% of a climb after %.1f s OK' % _t90)
    NO_VSPD[0] = False
    step(0.2, 10)
    assert abs(UIm.T.s.vspd - st['vs']) < 0.2, ('a vario sensor is used when there is one', UIm.T.s.vspd, st['vs'])
    st['alt'] = _a0
    native.pop('GAlt', None); sensor_list.remove('GAlt')
    step(0.2, 30)
    BF_TEXT[0] = False; step(0.2, 5)   # (its last text must have left the link: it says which Betaflight this is)
    print('Betaflight without a vario sensor: vario from the altitude, MSL from the GPS altitude OK')

if not NATIVE and not SPORT and not OTX and not os.environ.get('OD_NOMSL'): bfmav_msl_test()
if NATIVE and not SPORT and not OTX and not os.environ.get('OD_NOMSL'): msl_test()   # (OD_NOMSL=1: when it runs on its own beside this)

# Betaflight over mLRS (passthrough made from its MAVLink): climb always 0, the vario comes from the
# altitude; the first climb that is not 0 (ArduPilot) is used as it is from then on
if not NATIVE and not SPORT:
    _keep = {k: st[k] for k in ('alt', 'vs')}
    _T = UIm.T.s
    for _sens in (True, False):                     # mLRS 1.5 and later (Alt sensor), older (none)
        for _k in ('climbSeen', 'climbCalc', 'climbAlt0', 'climbSens0', 'climbOff'): _T[_k] = None
        st['alt'], st['vs'] = 20, 0
        native.pop('Alt', None)
        if _sens:
            native['Alt'] = st['alt']; units['Alt'] = 9
            if 'Alt' not in sensor_list: sensor_list.append('Alt')
        step(0.2, 40)
        assert _T.vspd == 0, ('level, climb 0', _T.vspd)
        for _ in range(20):
            st['alt'] += 0.6
            if _sens: native['Alt'] = st['alt']
            step(0.2)
        assert abs(_T.vspd - 3) < 0.6, ('climb 0 over MAVLink: vario from the altitude', _sens, _T.vspd)
        step(0.2, 20)
        assert abs(_T.vspd) < 0.4, ('... level again', _sens, _T.vspd)
        if _sens:   # (1.1.1q) as on a radio: 2 altitudes a second, about 7 screen updates a second
            _h0, _tt, _nx, _up, _dn, _cl = st['alt'], 0.0, 0.0, None, None, []
            while _tt < 14:
                step(0.14); _tt += 0.14
                if _tt >= _nx:
                    # the altitude of the moment the flight controller sent it, not of this screen update
                    st['alt'] = round(_h0 + 3 * min(max(_nx - 3, 0), 6), 1); native['Alt'] = st['alt']; _nx += 0.52
                if _up is None and _tt > 3 and _T.vspd >= 2.7: _up = _tt - 3
                if 5.5 < _tt < 9: _cl.append(_T.vspd)
                if _dn is None and _tt > 9 and abs(_T.vspd) <= 0.3: _dn = _tt - 9
            assert _up and _up <= 1.4 and _dn and _dn <= 1.9, ('Betaflight vario: climb shown / back to 0 after', _up, _dn)
            assert min(_cl) > 2.3 and max(_cl) < 3.7, ('Betaflight vario steady in a climb', min(_cl), max(_cl))
            print('Betaflight over mLRS: climb after %.1f s, back to 0 after %.1f s, %.1f - %.1f in a 3 m/s climb' % (_up, _dn, min(_cl), max(_cl)))
        st['vs'] = 1.5
        step(0.2, 6)
        assert abs(_T.vspd - 1.5) < 0.1 and not _T.climbCalc, ('a real climb is used', _T.vspd)
        st['vs'] = 0; st['alt'] += 5
        step(0.2, 6)
        assert _T.vspd == 0, ('ArduPilot: climb 0 stays 0', _T.vspd)
    native.pop('Alt', None)
    if 'Alt' in sensor_list: sensor_list.remove('Alt')
    st.update(_keep)
    step(0.2, 30)
    print('climb always 0 over MAVLink (Betaflight, mLRS): vario from the altitude OK')

# (1.1.1r) the arming box on the horizon and the voice, per flight controller and link: only where the
# flight controller tells it (ArduPilot: from its PreArm messages)
if not OTX:
    _S, _keep, _pg0 = UIm.T.s, dict(st), wd.page
    def _chips():
        wd.page = 1
        del TEXTBOX[:]; frame()
        return [b[0] for b in TEXTBOX if b[0].startswith(('READY', 'NOT READY', 'CHECKING ARM', 'WAITING FOR'))
                and b[0] not in ('READY', 'NOT READY')]
    def _voice(): return [p.split('/')[-1] for p in played if 'readytoarm' in p or 'notready' in p]
    st['armed'] = False
    if NATIVE and not SPORT:
        def _fm(txt, ready, box):
            st['fm'] = txt; step(0.2, 3)
            assert _S.armReady is ready and _chips() == ([box] if box else []), ('arming box', txt, _S.armReady, _chips())
        for _new in ('AIR!', 'ACRO?', 'ANGL*'):                 # Betaflight 2025.12 and newer
            _S.bfNew = None
            _fm('AIR*', None, None)                             # not known yet which one it is
            _fm(_new, _new != 'AIR!', {'AIR!': 'NOT READY TO ARM', 'ACRO?': 'READY, NO GPS RESCUE', 'ANGL*': 'READY TO ARM'}[_new])
            _fm('AIR*', True, 'READY TO ARM')
            _fm('ACRO!', False, 'NOT READY TO ARM')
            _fm('!FS!', None, None)
            _fm('HOR*', True, 'READY TO ARM')
        LINK_OVR['RQly'] = 0; step(0.2, 32); LINK_OVR.pop('RQly')   # battery out, another aircraft: Betaflight 4.5
        st['fm'] = 'AIR*'; step(0.2, 3); played.clear()
        for _old in ('AIR*', 'ACRO*', 'HOR*', 'WAIT*', 'STAB*', '!ERR*', 'AIR*'): _fm(_old, None, None)
        step(0.2, 20)
        assert _S.armed is False and not _voice(), ('Betaflight 4.5: disarmed, nothing said', _S.armed, _voice())
        _fm('ANGL*', True, 'READY TO ARM'); _fm('STAB*', None, None); _fm('AIR*', None, None)   # an old name ends it
        _fm('OK', True, 'READY TO ARM'); _fm('!ERR', False, 'NOT READY TO ARM'); _fm('WAIT', False, 'WAITING FOR GPS')   # INAV
        print('arming box over CRSF: INAV and Betaflight 2025.12+ shown, Betaflight 4.5 and older hidden OK')
        def _homes(*fms):                     # how often "GPS home acquired" is said over these mode texts
            played.clear()
            for f in fms: st['fm'] = f; step(0.2, 15)
            return len([p for p in played if p.endswith('/4170928.wav')])
        def _battery(): LINK_OVR['RQly'] = 0; step(0.2, 32); LINK_OVR.pop('RQly')
        st['fm'] = 'WAIT'; step(0.2, 25); _battery()
        assert _homes('WAIT') == 0 and _homes('!ERR') == 1, ('INAV home over CRSF: WAIT -> !ERR', played)
        assert _homes('OK', 'WAIT', 'OK') == 0, ('said once per battery', played)
        _battery(); assert _homes('WAIT', 'OK') == 1, ('the next battery: said again', played)
        _battery(); assert _homes('WAIT', 'ACRO', 'ACRO*') == 0, ('armed without home (bypass): nothing said', played)
        st['fm'] = 'OK'; step(0.2, 20)
        print('voice: INAV GPS home acquired over CRSF (WAIT, then OK / !ERR), once per battery OK')
    elif NATIVE:
        for _d, _r, _b in ((1, True, 'READY TO ARM'), (2, False, 'NOT READY TO ARM'), (12, False, 'NOT READY TO ARM')):
            st['tmp1'] = _d; step(0.2, 5)
            assert _S.armReady is _r and _chips() == [_b], ('arming box, S.Port', _d, _S.armReady, _chips())
        print('arming box over S.Port (INAV / Betaflight): shown OK')
        def _home(sats, tmp1=1):              # INAV frskyGetGPSState: 1000 = fix, 2000 = home set
            played.clear(); st['sats'], st['tmp1'] = sats, tmp1; step(0.2, 20)
            return len([p for p in played if p.endswith('/4170928.wav')])
        _sats0 = st['sats']
        assert _home(1914) == 0 and _S.sats == 14, ('fix, no home yet', played, _S.sats)
        assert _home(3914) == 1 and _S.sats == 14, ('INAV home over S.Port', played, _S.sats)
        assert _home(3915) == 0 and _home(1914) == 0 and _home(3914) == 0, ('said once', played)
        st['sats'] = _sats0
        print('voice: INAV GPS home acquired over S.Port / F.Port (home flag), once OK')
    else:
        def _late(): _S.prearmSince = (_S.prearmSince or G.getTime() / 100) - 41; step(0.2, 3)   # 41 s later
        def _again(): _S.prearmSince = _S.prearmAt = None; step(0.2, 3)
        st['mode'] = 5; step(0.2, 5); _again()
        assert not _S.mavFc and not _S.px4 and _chips() == ['CHECKING ARMING'], ('ArduPilot, first 40 s', _S.mavFc, _S.px4, _chips())
        _late(); assert _S.armReady is True and _chips() == ['READY TO ARM'], ('ArduPilot, no PreArm for 40 s', _chips())
        # (over CRSF as ArduPilot's own status frame: after one, the 4-letter pieces are ignored on purpose)
        if SPORT: send_text('PreArm: Gyros inconsistent', 2)
        else: crsf_q.append((0x80, [0xF1, 2] + list(b'PreArm: Gyros inconsistent') + [0]))
        step(0.2, 12)
        assert _S.armReady is False and _chips() == ['NOT READY TO ARM'], ('ArduPilot, PreArm', _chips())
        for _who in ('Betaflight', 'INAV'):
            _again(); _S.mavFc = _who; step(0.2, 3); played.clear()
            assert _S.armReady is None and _chips() == [], ('MAVLink: no box', _who, _chips())
            _late(); step(0.2, 20)
            assert _S.mavFc == _who and _S.armReady is None and _chips() == [] and not _voice(), ('MAVLink: no box later', _who, _chips(), _voice())
        _S.mavFc = None
        if not SPORT:                                           # PX4 is known only over mLRS
            _again(); st['mode'] = 0; native['FM'] = 'POSI*'
            if 'FM' not in sensor_list: sensor_list.append('FM')
            for _ in range(50):                                 # the new sensor is seen within 5 s, then 2 s of PX4 modes
                step(0.2)
                if _S.px4: break
            played.clear()
            assert _S.px4 and _S.armed is False and _chips() == [], ('PX4: no box', _S.px4, _S.armed, _chips())
            _late(); step(0.2, 20)
            assert _S.px4 and _S.armReady is None and _chips() == [] and not _voice(), ('PX4: no box later', _S.armReady, _chips(), _voice())
            st['mode'] = 5; native.pop('FM', None); step(0.2, 5)
        _again(); _late()
        assert not _S.px4 and _chips() == ['READY TO ARM'], ('ArduPilot again', _S.px4, _chips())
        print('arming box over passthrough / MAVLink: ArduPilot shown, INAV, Betaflight and PX4 hidden OK')
    # the sensor check: the Alt sensor has its own row
    _had = 'Alt' in native
    if not _had: native['Alt'] = 12.3; units['Alt'] = 9; sensor_list.append('Alt')
    for _ in range(12):
        step(0.2, 2)
        _rows = {r.key: r for r in UIm.T.sensorCheck().values() if not isinstance(r, str)}
        if _rows['baro'].name in ('Alt', 'Altitude'): break         # (found by its CRSF name or by its S.Port ID)
    assert _rows['baro'].name in ('Alt', 'Altitude') and _rows['baro'].value == '%.6g' % native['Alt'], ('sensor check: baro', _rows['baro'].name, _rows['baro'].value)
    if not _had: native.pop('Alt'); sensor_list.remove('Alt')
    st.clear(); st.update(_keep); step(0.2, 20); wd.page = _pg0
    print('sensor check: baro row (Alt sensor) OK')

# An ArduCopter starting (TX15, 1.1.1: "CPU limit" while it starts, MomoBrut 2026-12-23): about 20 texts
# with no sound of their own within seconds, on the main page. Every update under the limit, and the
# screen drawn at least every third update
if not NATIVE and not SPORT:
    _drawn = [0]
    G._PAINTED = lambda: _drawn.__setitem__(0, _drawn[0] + 1)
    L.execute("function _COUNTPAINT(ui) local p = ui.paint ui.paint = function(w) _PAINTED() return p(w) end return p end")
    _p0 = G._COUNTPAINT(UIm)
    _pg, _fr, _peak, _gap, _most = wd.page, st.get('frame'), 0, 0, 0
    st['frame'] = 2; wd.page = 1
    _boot = ['ArduCopter V4.7.3 (1a2b3c4d)', 'ChibiOS: 88b84600', 'FlywooH743Pro 003A0021 3233510A', 'RCOut: DS600:1-4 PWM:5-13',
             'IMU0: fast sampling enabled 8.0kHz/1.0kHz', 'Frame: QUAD/X', 'Barometer 1 calibration complete',
             'GPS 1: probing for u-blox at 230400 baud', 'EKF3 IMU0 initialised', 'EKF3 IMU1 initialised', 'AHRS: EKF3 active',
             'EKF3 IMU0 tilt alignment complete', 'EKF3 IMU1 tilt alignment complete', 'PreArm: Compass not calibrated',
             'PreArm: GPS 1: Bad fix', 'PreArm: Battery 1 below minimum arming voltage', 'GPS 1: detected u-blox']
    for _i in range(120):
        if _i < len(_boot): crsf_q.append((0x80, [0xF1, 6] + list(_boot[_i].encode()) + [0]))
        _n0 = _drawn[0]
        step(0.05)
        _peak = max(_peak, G._LASTN)
        _gap = 0 if _drawn[0] > _n0 else _gap + 1
        _most = max(_most, _gap)
    assert _peak <= 97, ('ArduCopter starting: %d %% of the limit' % _peak)
    assert _most <= 2, ('ArduCopter starting: %d updates in a row not drawn' % _most)
    UIm.paint = _p0
    st['frame'] = _fr if _fr is not None else 1
    wd.page = _pg
    step(0.2, 10)
    print('ArduCopter starting, %d texts: at most %d %% of the limit, %d updates in a row not drawn OK' % (len(_boot), _peak, _most))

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
_grp_check(UIm.T, 'EdgeTX %s' % tag)
if not os.environ.get('OD_PX4'):   # (the PX4 bridge runs have a real HEARTBEAT stream)
    import hbcheck; hbcheck.check(L, UIm.T, 'EdgeTX %s' % tag)

# ---- TOOLS page (7, 1.0.1h): one-tap commands for the detected flight controller (tools.lua over
# the PARAMS module's link). INAV / Betaflight (--native, OD_FC=BF..) over MSP; ArduPilot over
# S.Port MAVlite (Stratos with the calibrations, then stock). Every update stays under the limit.
_findTOg = L.eval('''function(fs)
  local seen = {}
  local function find(f, d)
    if type(f) ~= "function" or seen[f] or d > 5 then return nil end
    seen[f] = true
    for i = 1, 300 do
      local n, v = debug.getupvalue(f, i)
      if n == nil then break end
      if n == "TO" and type(v) == "table" then return v end
      local r = find(v, d + 1) if r then return r end
    end
  end
  for _, f in pairs(fs) do local r = find(f, 0) if r then return r end end
end''')
if not OTX:
    assert wd.toolsPage == 0, 'tools page off by default'
    st['armed'] = False
    for _ in range(40): step(0.05)   # the disarm reaches the widget (the flight summary opens)
    wd.page = 1
    _seen = set()
    for _ in range(10):
        frame(G.EVT_VIRTUAL_ENTER); _seen.add(int(wd.page))
    assert 7 not in _seen, ('tools page out of the cycle while Off', _seen)
    _tools_ap = SPORT and not NATIVE
    if NATIVE:
        _fi.armed = False
        G.crossfireTelemetryPush = lambda cmd, data: _fi.crsf_push(int(cmd), _lst(data))
        G.sportTelemetryPush = lambda *a: _fi.sport_push(*[int(x) for x in a[:4]]) if len(a) >= 4 else True
        _tpump = _ipump
    else:
        _ap.armed, _ap.tools, _ap.cmds, _ap.reboots = False, True, [], 0
        G.sportTelemetryPush = _push
        def _tpump(n=1, dt=0.05):
            for _ in range(n): _ap_pump(); step(dt)
    # short RTN turns the page back, ENTER on (as on Ethos, 2026-12-12)
    wd.page = 2
    frame(G.EVT_VIRTUAL_EXIT)
    assert wd.page == 1, ('RTN from the map: main page', wd.page)
    frame(G.EVT_VIRTUAL_EXIT)
    _last = wd.page
    assert _last != 1, 'RTN from the main page: the last page of the cycle'
    frame(G.EVT_VIRTUAL_ENTER)
    assert wd.page == 1, ('ENTER from the last page: main page', wd.page)
    print('RTN previous page OK (main <- map, main -> %s)' % _last)
    wd.toolsPage = 1
    for _ in range(10):
        frame(G.EVT_VIRTUAL_ENTER)
        if wd.page == 7: break
    assert wd.page == 7, ('tools page in the cycle when On', wd.page)
    # order: sensor check, TOOLS, PARAMS, main
    wd.paramsPage = 1
    frame(G.EVT_VIRTUAL_EXIT)
    assert wd.page not in (6, 7), ('RTN on TOOLS -> previous page (2026-12-12)', wd.page)
    print('RTN on TOOLS -> page %s OK' % wd.page)
    wd.page = 7
    frame(G.EVT_VIRTUAL_ENTER)
    assert wd.page == 6, ('TOOLS -> PARAMS (ENTER)', wd.page)
    for _ in range(3): _tpump(1)
    frame(G.EVT_VIRTUAL_EXIT)   # PARAMS opens with nothing picked: RTN = the page before (user 2026-12-12)
    assert wd.page == 7, ('RTN on PARAMS -> TOOLS, the page before', wd.page)
    frame(G.EVT_VIRTUAL_ENTER); assert wd.page == 6
    frame(G.EVT_VIRTUAL_ENTER)   # nothing picked: ENTER = the next page (main)
    assert wd.page == 1, ('ENTER on PARAMS with nothing picked -> main page', wd.page)
    print('PARAMS nothing picked: RTN -> TOOLS, ENTER -> main OK')
    wd.paramsPage, wd.page = 0, 7
    G._MAXN['refresh'] = 0
    _pt = None
    for _ in range(300):
        _tpump(1)
        _pt = _findPRg(UIm) or _findPRg(widget_def)
        if _pt is not None and _pt.TL.ready() and not _pt.TL.blocked(UIm.T.s): break
    _to = _findTOg(UIm) or _findTOg(widget_def)
    assert _pt is not None and _to is not None, 'TOOLS: params + tools modules loaded'
    def _ttap(key):
        for _ in range(400):   # a person waits for the last command's answer
            if not _pt.TL.busy(): break
            _tpump(1)
        frame()
        for bx in _to._boxes().values():
            if bx.back: continue
            if bx.b.name == key or bx.b.label == key:
                x, y = int(bx.x + bx.w // 2), int(bx.y + bx.h // 2)
                _p0 = int(wd.page)
                frame(G.EVT_TOUCH_FIRST, {'x': x, 'y': y}); frame(G.EVT_TOUCH_BREAK, {'x': x, 'y': y})
                if os.environ.get('OD_TDBG'): print('TAPDBG', key, x, y, _p0, int(wd.page), _pt.TL.res)
                return
        raise AssertionError('no TOOLS button %r' % key)
    def _twait(cond, what, n=400):
        for _ in range(n):
            _tpump(1)
            if cond(): return
        raise AssertionError('TOOLS: %s (result %r, fc tools %r, state %r, busy %r, q %r)' % (what, _pt.TL.res, (_fi.tools[-3:] if NATIVE else _ap.cmds[-3:]), _pt.inav.state, _pt.TL.busy(), _pt.TL.q))
    _tbf = NATIVE and _BF
    render('etx_tools_%s%s.png' % ((_BF.lower() + '_') if _tbf else '', tag), 7)
    # no BACK button (Marcin 2026-12-06): a tap anywhere but a button turns the page, as before
    def _etap(x, y):
        frame(G.EVT_TOUCH_FIRST, {'x': int(x), 'y': int(y)}); frame(G.EVT_TOUCH_BREAK, {'x': int(x), 'y': int(y)})
    frame()
    _bxs = list(_to._boxes().values())
    assert not any(getattr(b, 'back', None) for b in _bxs), 'TOOLS: no BACK button'
    if _bxs: _etap(6, _bxs[0].y + _bxs[0].h // 2)
    else: _etap(W // 2, H // 2)
    assert int(wd.page) != 7, ('TOOLS: a tap beside the buttons turns the page', wd.page)
    wd.page = 7
    frame()
    print('TOOLS (EdgeTX %s): no BACK, a tap beside the buttons turns the page OK' % tag)
    if _tbf in ('BFOLD', 'BFNEW'):
        print('TOOLS (EdgeTX %s): old Betaflight shows the blocked screen OK' % tag)
    elif _tbf:
        _twait(lambda: _pt.TL.ready(), 'Betaflight ready')
        _s0 = _fi.stores
        _ttap('Pitch +'); _twait(lambda: _fi.trim == [1, 0] and _pt.TL.resCol == 'ok', 'acc trim pitch +1')
        _ttap('Roll -'); _twait(lambda: _fi.trim == [1, -1] and _pt.TL.resCol == 'ok', 'acc trim roll -1')
        _twait(lambda: _fi.stores > _s0, 'trim stored (EEPROM)')
        _ttap('PID profile 3'); _twait(lambda: _fi.pid_prof == 2 and _pt.inav.profile == 2, 'PID profile 3')
        _ttap('Rate profile 2'); _twait(lambda: _fi.rate_prof == 1 and _pt.inav.rprof == 1, 'rate profile 2')
        _ttap('Acc calibration'); _twait(lambda: (205, []) in _fi.tools and _pt.TL.resCol == 'ok', 'acc calibration')
        render('etx_tools_%s_done_%s.png' % (_BF.lower(), tag), 7)
        _fi.armed = True
        _twait(lambda: _pt.armedNow, 'Betaflight armed seen')
        _n = len(_fi.tools); _ttap('Mag calibration')
        assert _pt.TL.res == 'Disarm first' and len(_fi.tools) == _n, ('armed: nothing sent', _pt.TL.res)
        _fi.armed = False
        _twait(lambda: not _pt.armedNow, 'Betaflight disarmed seen')
        from fake_cal import run_bf
        run_bf(_ttap, _twait, _pt, _fi.cal, lambda v: setattr(_fi, 'sensors', v), tag='(EdgeTX %s %s)' % (_BF, tag), shot=lambda n: render('etx_tools_cal_%s_%s.png' % (n, tag), 7))
        from fake_bf import run_erase
        run_erase(_ttap, _twait, _pt, _fi.flash, lambda s: sim_time.__setitem__(0, sim_time[0] + s), tag='(EdgeTX %s %s)' % (_BF, tag), shot=lambda n: render('etx_tools_erase_%s_%s.png' % (n, tag), 7))
        print('TOOLS Betaflight %s (EdgeTX %s): trim +/- stored, PID / rate profile, acc cal, armed lock OK' % (_BF, tag))
    elif NATIVE:
        _twait(lambda: _pt.TL.ready(), 'INAV ready')
        _ttap('Acc calibration'); _twait(lambda: (205, []) in _fi.tools and _pt.TL.resCol == 'ok', 'acc calibration')
        _ttap('Profile 2'); _twait(lambda: _fi.prof['ctl'] == 1 and _pt.inav.tprof == 1, 'profile 2 active')
        _ttap('Battery 3'); _twait(lambda: _fi.bat == 2 and _pt.inav.tbat == 2, 'battery profile 3')
        render('etx_tools_inav_done_%s.png' % tag, 7)
        _ttap('Reboot')
        assert not any(c == 68 for c, _ in _fi.tools) and _pt.TL.res.startswith('Tap Reboot again'), ('reboot asks first', _pt.TL.res)
        _ttap('Reboot'); _twait(lambda: any(c == 68 for c, _ in _fi.tools), 'reboot sent')
        _twait(lambda: wd.page == 1, 'reboot sent -> main page')
        assert not _pt.TL.res, ('reboot result cleared on the way to main', _pt.TL.res)
        wd.page = 7
        _twait(lambda: _pt.inav.state == 'reboot', 'waits for the reboot')
        _twait(lambda: _pt.inav.state == 'ready', 'INAV found again after the reboot')
        assert not _pt.TL.res, ('reboot result cleared on the way to main', _pt.TL.res)
        _fi.armed = True
        _twait(lambda: _pt.armedNow, 'INAV armed seen')
        _n = len(_fi.tools); _ttap('Mag calibration')
        assert _pt.TL.res == 'Disarm first' and len(_fi.tools) == _n, ('armed: nothing sent', _pt.TL.res)
        _fi.armed = False
        _twait(lambda: not _pt.armedNow, 'INAV disarmed seen')
        from fake_cal import run_inav
        run_inav(_ttap, _twait, _pt, _fi.cal, lambda v: setattr(_fi, 'sensors', v), tag='(EdgeTX %s)' % tag, shot=lambda n: render('etx_tools_cal_%s_%s.png' % (n, tag), 7))
        print('TOOLS INAV (EdgeTX %s): acc cal, profile 2, battery 3, reboot with confirm + reconnect, armed lock OK' % tag)
    elif _tools_ap:
        _ttap('Level'); _twait(lambda: _ap.cmds and _ap.cmds[-1][0] == 241 and _ap.cmds[-1][1][4] == 2 and _pt.TL.resCol == 'ok', 'level (Stratos)')
        _ttap('Compass (nose north)')
        assert _pt.TL.res.startswith('Tap Compass N again'), _pt.TL.res
        _ttap('Compass (nose north)'); _twait(lambda: _ap.cmds[-1][0] == 42006 and _pt.TL.resCol == 'ok', 'compass (Stratos)')
        render('etx_tools_ap_done_%s.png' % tag, 7)
        _ap.tools = False
        _ttap('Gyro'); _twait(lambda: _ap.cmds[-1][1][0] == 1 and _pt.TL.resCol == 'bad', 'gyro refused (stock)')
        assert 'Stratos' in _pt.TL.res, _pt.TL.res
        _ttap('Baro + airspeed'); _twait(lambda: _ap.cmds[-1][1][2] == 1 and _pt.TL.resCol == 'ok', 'baro works on stock')
        _ttap('Reboot'); _ttap('Reboot'); _twait(lambda: _ap.reboots == 1, 'reboot (no ack)')
        # the restart: no telemetry, the receiver stays connected (tools/test_tools_reboot.py has the other links)
        crsf_q.clear(); sport_q.clear(); _ap.down.clear()
        _t0 = sim_time[0]
        while wd.page != 1 and sim_time[0] - _t0 < 10: sim_time[0] += 0.05; frame()   # (no step(): no telemetry)
        print('reboot -> main page after %.1f s without telemetry' % (sim_time[0] - _t0))
        assert wd.page == 1 and sim_time[0] - _t0 < 2, ('main page soon after the reboot', wd.page, _pt.TL.res, sim_time[0] - _t0)
        assert not _pt.TL.res, ('reboot result cleared on the way to main', _pt.TL.res)
        wd.page = 7
        _ap.tools = True
        print('TOOLS ArduPilot S.Port (EdgeTX %s): Stratos level / compass, stock refusal named, baro, reboot OK' % tag)
    else:
        print('TOOLS (EdgeTX %s): page drawn (%s)' % (tag, _pt.TL.res or 'no command'))
    print('TOOLS page: max %d%% of the EdgeTX limit' % G._MAXN['refresh'])
    _pt = None
    wd.toolsPage, wd.page = 0, 1
    if NATIVE:
        G.crossfireTelemetryPush = lambda cmd, data: True
        G.sportTelemetryPush = _push
    _tpump(250)    # the PARAMS + TOOLS modules leave memory off the page
    assert (_findTOg(UIm) or _findTOg(widget_def)) is None, 'tools module released with the params module'

# telemetry stops: EdgeTX keeps old values, OmniDeck must see the link as lost
streaming[0] = False
crsf_q.clear(); sport_q.clear()
for _ in range(40):
    sim_time[0] += 0.1
    frame()
assert not UIm.T.alive(), 'link lost when telemetry stops'
posf = sd_path('/WIDGETS/OmniDeck/lastpos.txt')
assert not os.path.isfile(posf), 'test43: lastpos.txt is no longer written (memory only)'
render('etx_lost_%s.png' % tag, 1)

# a long mission (INAV allows 120 waypoints) loaded from a Mission Planner file, plus a
# telemetry backlog: the widget must stay under the limit (waypoints are capped on EdgeTX)
get = L.execute('''return function(f, name) for i = 1, 200 do local n, v = debug.getupvalue(f, i)
    if n == nil then return nil end if n == name then return v end end end''')
E = get(widget_def['refresh'], 'E')
maxn = {k: v for k, v in G._MAXN.items()}
TAB, NL = chr(9), chr(10)
lines = ['QGC WPL 110', TAB.join(['0', '1', '0', '16', '0', '0', '0', '0', '%.7f' % HOME[0], '%.7f' % HOME[1], '0', '1'])]
WPN = int(os.environ.get('OD_WPN', '120'))   # OD_WPN=20: a shorter mission
for i in range(1, WPN + 1):
    la, lo = project(HOME[0], HOME[1], 150 + 25 * i, (i * 37) % 360)
    lines.append(TAB.join([str(i), '0', '3', '16', '0', '0', '0', '0', '%.7f' % la, '%.7f' % lo, '100', '1']))
open(sd_path('/WIDGETS/OmniDeck/missions/big.waypoints'), 'w').write(NL.join(lines) + NL)
if WPN: UIm.MI.loadFile('big.waypoints')   # OD_WPN=0: the same run with no mission
mis, kind = UIm.MI.current()
assert WPN == 0 or kind == 'file' and len(mis) >= WPN, 'mission file loads through the EdgeTX io adapter (%s)' % (UIm.MI.fileError(),)
streaming[0] = True
starved = 0
for page in (1, 2):
    wd.page = page
    G._MAXN['refresh'] = 0
    if os.environ.get('OD_PROF'):   # OD_PROF=1: where the mission updates spend their time
        G._PROF = L.table_from({}); G._PROFPARTS = os.environ.get('OD_PROF') == 'parts'
    for k in range(40):
        st['yaw'] = (st['yaw'] + 2) % 360
        st['lat'], st['lon'] = project(st['lat'], st['lon'], st['gs'] * 0.5, st['yaw'])
        st['wpn'] = min(60, WPN)
        for _ in range(3): feed()
        sim_time[0] += 0.05
        frame()
        starved += 1 if E.lcd.starved() else 0
    print('120-waypoint mission, page %d: max %d%% of the limit' % (page, G._MAXN['refresh']))
    if os.environ.get('OD_PROF'):
        rows = sorted(((int(v), str(k)) for k, v in G._PROF.items()), reverse=True); tot = sum(c for c, _ in rows) or 1
        print('  profile mission page %d:' % page); [print('    %5.1f%%  %s' % (100 * c / tot, k)) for c, k in rows[:12]]
        G._PROF = None
    maxn['refresh mission p%d' % page] = G._MAXN['refresh']
print('updates that hit the safety net: %d' % starved)

print('heaviest:', sorted(heavy, reverse=True)[:12], len(heavy))
if os.environ.get('OD_HEAVY'): print('heaviest updates (hooks x200, time, page, event):', sorted(heavy, reverse=True)[:10])
print('max instructions per call (x200):', {k: v for k, v in maxn.items()}, 'refresh by page:', worst)
# 88 %: test15 drains the radio's telemetry queues completely every update (+1-2 %); the
# widget's own net skips drawing at 90 %, EdgeTX stops it at 100 %
assert os.environ.get('OD_BENCH') or all(v <= 88 for k, v in maxn.items()), 'within 88%% of the CPU limit: %s' % maxn
# SYS > Tools > OmniDeck Check, as the tester runs it (no string metatable, like EdgeTX 2.9)
if os.path.isfile(sd_path('/SCRIPTS/TOOLS/OmniDeck Check.lua')):
    L.execute('''
    if getVersion == nil then getVersion = function() return "2.9.4", "tx16s", 2, 9, 4, "EdgeTX" end end
    if EVT_VIRTUAL_EXIT == nil then EVT_VIRTUAL_EXIT = 999 end
    if lcd.clear == nil then lcd.clear = function() end end
    ''')
    tool = G.loadScript('/SCRIPTS/TOOLS/OmniDeck Check.lua')
    assert tool is not None, 'check tool did not compile'
    t = tool()
    L.globals()._NOLIMIT = True
    t.init()
    out = []
    L.globals()._CAP = lambda x, y, txt, *a: out.append(str(txt))
    saved = L.eval('lcd.drawText'); L.execute('lcd.drawText = function(x, y, t, ...) _CAP(x, y, t) end')
    t.run(0)
    L.globals().lcd.drawText = saved
    G._NOLIMIT = _NOLIM0
    print('check tool:', out)
    assert any('OK: create' in x for x in out), 'check tool reports create OK %s' % out
else:
    print('check tool not on the fake SD card')
# SYS > Tools > OmniDeck Setup: change settings by name, saved per model, read by the widget
import re as _re0
_re_ver = _re0.compile(r'local VERSION = "([^"]+)"')
if os.path.isfile(sd_path('/SCRIPTS/TOOLS/OmniDeck Setup.lua')):
    L.execute('''
    if model.getInfo == nil then model.getInfo = function() return { name = "Sim Plane" } end end
    for k, v in pairs({ EVT_VIRTUAL_ENTER = EVT_VIRTUAL_ENTER or 0x2001, EVT_VIRTUAL_NEXT = EVT_VIRTUAL_NEXT or 0x2002,
                        EVT_VIRTUAL_PREV = EVT_VIRTUAL_PREV or 0x2003, EVT_VIRTUAL_EXIT = EVT_VIRTUAL_EXIT or 999 }) do _G[k] = v end
    if lcd.clear == nil then lcd.clear = function() end end
    ''')
    setup = G.loadScript('/SCRIPTS/TOOLS/OmniDeck Setup.lua')
    assert setup is not None, 'setup tool did not compile'
    st_t = setup()
    L.globals()._NOLIMIT = True
    st_t.init()
    G_ = L.globals()
    del TEXTS[:]
    st_t.run(0)
    cv.img.save(os.path.join(OUT, 'etx_setup_%s.png' % tag))   # the tool draws the whole screen
    # (the copy under test: OD_TARGET_DIR when set, as build_edgetx.target_dir)
    _ver = _re_ver.search(open(os.path.join(os.environ.get('OD_TARGET_DIR') or os.path.join(HERE, '..', 'targets', 'edgetx'), 'WIDGETS', 'OmniDeck', 'ui.lua'), encoding='utf-8').read()).group(1)
    assert ('OmniDeck Setup ' + _ver) in TEXTS, 'setup title shows the version %s: %s' % (_ver, TEXTS[:3])
    # row 1 = Telemetry link: ENTER, NEXT (Auto -> CRSF; S.Port runs NEXT again -> S.Port), ENTER.
    # The link the run uses: the widget reads the saved file, and a CRSF setting on an S.Port run
    # left it deaf to S.Port for the map checks after this (fixed view: 0 moves)
    _lm = 2 if SPORT else 1
    for e in ['EVT_VIRTUAL_ENTER'] + ['EVT_VIRTUAL_NEXT'] * _lm + ['EVT_VIRTUAL_ENTER']: st_t.run(G_[e])
    # down to Speed units (its row in cfg.lua's list, which is grouped and may move), ENTER,
    # NEXT x2 (km/h -> knots), ENTER
    import re as _re
    _keys = _re.findall(r'^\s*\{ "(\w+)", "', open(os.path.join(HERE, '..', 'targets', 'edgetx', 'WIDGETS', 'OmniDeck', 'cfg.lua'), encoding='utf-8').read(), _re.M)
    _down = _keys.index('spdUnit') - _keys.index('linkMode')
    for e in ['EVT_VIRTUAL_NEXT'] * _down + ['EVT_VIRTUAL_ENTER'] + ['EVT_VIRTUAL_NEXT'] * 2 + ['EVT_VIRTUAL_ENTER']: st_t.run(G_[e])
    cfgp = sd_path('/WIDGETS/OmniDeck/Sim_Plane.cfg')
    assert os.path.isfile(cfgp), 'setup tool wrote no file'
    txt = open(cfgp).read()
    assert ('linkMode=%d' % _lm) in txt and 'spdUnit=2' in txt, 'setup values saved: %s' % txt
    assert 'voice=Aria' in txt, 'a first save keeps the voice on: %s' % txt
    # battery capacity: 50 mAh a tick, up and down, never below 0 (1.1.1s)
    st_b = setup(); st_b.init(); st_b.run(0)
    _cap = lambda: int(_re.search(r'^batCap=(\d+)', open(cfgp).read(), _re.M).group(1))
    for e in ['EVT_VIRTUAL_NEXT'] * _keys.index('batCap') + ['EVT_VIRTUAL_ENTER', 'EVT_VIRTUAL_NEXT']: st_b.run(G_[e])
    _c1 = _cap()
    for _ in range(26): st_b.run(G_['EVT_VIRTUAL_NEXT'])
    _c2 = _cap()
    del TEXTS[:]; st_b.run(0); assert '1350 mAh' in TEXTS, ('capacity shown', [t for t in TEXTS if 'mAh' in t])
    for _ in range(30): st_b.run(G_['EVT_VIRTUAL_PREV'])
    assert (_c1, _c2, _cap()) == (50, 1350, 0), ('capacity in steps of 50 mAh', _c1, _c2, _cap())
    print('OmniDeck Setup: battery capacity in steps of 50 mAh (50, 1350, back to 0) OK')
    open(cfgp, 'w').write(txt)
    # README screen: the Params rows (User, Gains and trim), from a fresh run of the tool
    open(cfgp, 'a').write('paramsPage=2\nflightEdit=1\n')
    st_d = setup(); st_d.init(); st_d.run(0)
    for e in ['EVT_VIRTUAL_NEXT'] * _keys.index('flightEdit'): st_d.run(G_[e])
    cv.img.save(os.path.join(OUT, 'etx_setup_params_%s.png' % tag))
    for e in ['EVT_VIRTUAL_NEXT'] * (len(_keys) - 1 - _keys.index('flightEdit')): st_d.run(G_[e])
    cv.img.save(os.path.join(OUT, 'etx_setup_end_%s.png' % tag))
    open(cfgp, 'w').write(txt)
    # the widget again from here on, and with it the limit (1.1.1o: until then it stayed off, for the tools'
    # sake, in every check after them)
    G._NOLIMIT = _NOLIM0
    # page switch outside full screen: SH pressed (momentary) -> next page; position mode on SC
    G_._GFI_OLD = G_.getFieldInfo
    G_.getFieldInfo = L.eval('function(n) if n == "sh" or n == "sc" or n == "s1" then return { name = n } end return _GFI_OLD and _GFI_OLD(n) end')
    open(cfgp, 'a').write('pageSwitch=sh\npageSwMode=0\n')
    CALL('update', widget_def['update'], wd, options)
    SW = {'sh': -1024, 'sc': -1024, 's1': -1024}
    G_._SWV = lambda n: SW.get(n)
    L.execute('local g = getValue; getValue = function(n) local v = _SWV(n) if v ~= nil then return v end return g(n) end')
    wd.page = 1
    frame(None, zone=(W, H)); p0 = wd.page
    SW['sh'] = 1024; frame(None, zone=(W, H))
    assert p0 == 1 and wd.page == 2, 'SH press outside full screen: next page (%s -> %s)' % (p0, wd.page)
    SW['sh'] = -1024; frame(None, zone=(W, H)); SW['sh'] = 1024; frame(None, zone=(W, H))
    # test42: the next page skips Messages for INAV / Betaflight
    assert wd.page == (1 if NATIVE else 3), 'second press: next page, got %s' % wd.page
    open(cfgp, 'a').write('pageSwitch=sc\npageSwMode=1\n')
    CALL('update', widget_def['update'], wd, options)
    SW['sc'] = 0; frame(None, zone=(W, H)); assert wd.page == 2, 'SC middle = Map, got %s' % wd.page
    SW['sc'] = 1024; frame(None, zone=(W, H)); assert wd.page == 3, 'SC down = Messages, got %s' % wd.page
    SW['sc'] = -1024; frame(None, zone=(W, H)); assert wd.page == 1, 'SC up = Main, got %s' % wd.page
    # Up previous, down next (user 2026-11-27): middle does nothing, up one page back, down one on
    open(cfgp, 'a').write('pageSwitch=sc\npageSwMode=2\n')
    CALL('update', widget_def['update'], wd, options)
    SW['sc'] = 0; wd.page = 2; frame(None, zone=(W, H)); frame(None, zone=(W, H))
    assert wd.page == 2, 'mode 2 middle: stays, got %s' % wd.page
    SW['sc'] = 1024; frame(None, zone=(W, H)); frame(None, zone=(W, H))
    _nx = 1 if NATIVE else 3
    assert wd.page == _nx, 'mode 2 down: next page once, got %s' % wd.page
    SW['sc'] = 0; frame(None, zone=(W, H)); assert wd.page == _nx, 'mode 2 back to middle: stays'
    SW['sc'] = -1024; frame(None, zone=(W, H)); frame(None, zone=(W, H))
    assert wd.page == 2, 'mode 2 up: previous page once, got %s' % wd.page
    SW['sc'] = 0; frame(None, zone=(W, H)); SW['sc'] = -1024; frame(None, zone=(W, H))
    assert wd.page == 1, 'mode 2 up again: previous page, got %s' % wd.page
    print('page switch OK')
    # Map zoom control: knob S1 picks the range step, all steps across its travel
    open(cfgp, 'a').write('pageSwitch=\nzoomSrc=s1\n')
    CALL('update', widget_def['update'], wd, options)
    SW['s1'] = -1024; frame(); lo = wd.level
    SW['s1'] = 1024; frame(); hi = wd.level
    SW['s1'] = 0; frame(); mid = wd.level
    assert lo == 1 and hi > 10 and lo < mid < hi, 'S1 zooms the map: %s %s %s' % (lo, mid, hi)
    print('zoom knob OK', lo, mid, hi)
    # one OmniDeck per telemetry screen: the Page option picks each instance's page
    CALL('update', widget_def['update'], wd, L.table_from({'Page': 3}))
    assert wd.page == 3, 'Page option 3 -> Messages, got %s' % wd.page
    w2 = CALL('create', widget_def['create'], FULL, L.table_from({'Page': 2}))
    assert w2.page == 2, 'second instance on the Map page, got %s' % w2.page
    CALL('update', widget_def['update'], wd, L.table_from({'Page': 0}))
    print('Page option OK')
    # Map tiles: a tile set on the card is listed by OmniDeck Setup; Auto / Off / by name
    tdir = sd_path('/IMAGES/ethosmaps/maps/GOOGLE/Satellite/15/27470')
    os.makedirs(tdir, exist_ok=True)
    Image.new('RGB', (100, 100), (30, 90, 40)).save(os.path.join(tdir, '15200.jpg'))
    st2 = setup()
    st2.init()
    st2.run(0)          # the Setup tool draws its list with the tile set in it (no error)
    for name, want in (('*', 'GOOGLE Satellite'), ('', ''), ('GOOGLE Satellite', 'GOOGLE Satellite')):
        open(cfgp, 'a').write('tileSet=' + name + '\n')
        CALL('update', widget_def['update'], wd, options)
        assert (wd.tileSet or '') == want, 'tileSet %r -> %r, got %r' % (name, want, wd.tileSet)
    # in the tool: row 11 (Map tiles; row 3 is Main page layout), Auto -> Off -> the set found on the card
    open(cfgp, 'a').write('tileSet=*' + chr(10))
    st3 = setup(); st3.init(); st3.run(0)
    for e in ['EVT_VIRTUAL_NEXT'] * 10 + ['EVT_VIRTUAL_ENTER', 'EVT_VIRTUAL_NEXT', 'EVT_VIRTUAL_NEXT', 'EVT_VIRTUAL_ENTER']:
        st3.run(G_[e])
    txt3 = open(cfgp).read()
    assert 'tileSet=GOOGLE Satellite' in txt3, 'tool lists and saves the tile set: %s' % txt3
    print('map tiles setting OK')
    # Yaapu's Google folder only (no ethosmaps set): the tile must load from it (TX15 tester, 1.0.0:
    # EdgeTX's empty bitmap for the missing ethosmaps file hid the Yaapu tile)
    ydir = sd_path('/IMAGES/yaapu/maps/GoogleSatelliteMap/15/27470')
    os.makedirs(ydir, exist_ok=True)
    Image.new('RGB', (100, 100), (30, 90, 40)).save(os.path.join(ydir, 's_15200.jpg'))
    import shutil; shutil.rmtree(sd_path('/IMAGES/ethosmaps'))
    ysz = L.eval('''function()
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      local sets = TL.scan()
      if #sets ~= 1 or sets[1].label ~= "GOOGLE Satellite" then return -1, #sets end
      TL.setSet(sets[1])
      TL.get(15, 15200, 27470)
      for _ = 1, 10 do TL.process(1) end
      local b = TL.get(15, 15200, 27470)
      if not b then return -2, tostring(b) end
      return Bitmap.getSize(b)
    end''')()
    assert tuple(ysz) == (100, 100), 'Yaapu-only tile set loads its tile: %s' % (ysz,)
    # Yaapu's GMapCatcher folder (1.1.2, Shawn's TX15: own maps only in sat_tiles): level = 17 - zoom,
    # x and y split by 1024. Beside another set it adds its zooms; alone it comes last in the list
    gdir = sd_path('/IMAGES/yaapu/maps/sat_tiles/1/30/402/53')
    os.makedirs(gdir, exist_ok=True)
    Image.new('RGB', (100, 100), (30, 90, 40)).save(os.path.join(gdir, 's_669.png'))
    os.makedirs(sd_path('/IMAGES/ethosmaps/maps/ESRI/Street/14/1'), exist_ok=True)
    gmc = L.eval("""function()
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      local sets, o = TL.scan(), {}
      for i, s in ipairs(sets) do o[i] = s.label .. " " .. s.minZ .. "-" .. s.maxZ end
      TL.setSet(sets[1])
      TL.get(16, 31122, 54941)
      for _ = 1, 10 do TL.process(1) end
      local b = TL.get(16, 31122, 54941)
      return table.concat(o, ", "), b and Bitmap.getSize(b) or 0
    end""")
    r = gmc()
    assert r[0] == 'GOOGLE Satellite 15-16, ESRI Street 14-14' and r[1] == 100, ('sat_tiles beside a Google folder', tuple(r))
    os.rename(sd_path('/IMAGES/yaapu/maps/GoogleSatelliteMap'), sd_path('/IMAGES/yaapu/maps/_g'))
    r = gmc()
    assert r[0] == 'ESRI Street 14-14, GOOGLE Satellite 16-16', ('sat_tiles alone: last in the list', tuple(r))
    os.rename(sd_path('/IMAGES/yaapu/maps/_g'), sd_path('/IMAGES/yaapu/maps/GoogleSatelliteMap'))
    shutil.rmtree(sd_path('/IMAGES/yaapu/maps/sat_tiles')); shutil.rmtree(sd_path('/IMAGES/ethosmaps'))
    print('Yaapu sat_tiles (GMapCatcher) read, last in the list when alone OK')
    # bitmap memory (MK3, 2026-12-20: after a zoom step the map stayed blank or half blank until
    # other zooms were visited): an 800 x 480 screen of tiles (9 x 6) at each zoom in turn, then
    # flown across, with 0.6 MB of other bitmaps: every tile on the screen must be there in the end
    G._OD_HOLD = lambda n: bmp_mem.__setitem__('used', bmp_mem['used'] + int(n))
    _bo2 = G.Bitmap['open']
    _img = Image.new('RGB', (100, 100), (40, 60, 90)); bitmaps[id(_img)] = _img
    def _tile_open(p):   # any .jpg is a tile; "broken" ones can't be read
        if bmp_mem['used'] > BMP_MAX: bmp_mem['refused'] += 1; return L.table_from({'_id': 0})
        if G._OD_BROKEN and G._OD_BROKEN in p: return L.table_from({'_id': 0})
        bmp_mem['used'] += 20000; bmp_mem['peak'] = max(bmp_mem['peak'], bmp_mem['used'])
        return G._OD_BMP(L.table_from({'_id': id(_img), '_size': 20000}))
    G._OD_TILE = _tile_open
    L.execute('collectgarbage() collectgarbage()')
    _held = bmp_mem['used']
    bmp_mem['used'] = bmp_mem['peak'] = bmp_mem['refused'] = 0
    mr = L.eval('''function()
      _OD_HOLD(600000)
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      E.lcd.loadBitmap = function(p) if string.sub(p, -4) ~= ".jpg" then return nil end return _OD_TILE(p) end
      TL.setSet({ label = "t", provider = "ESRI", type = "Satellite", minZ = 10, maxZ = 20 })
      local clock = 0
      local function blank(z, x0, y0, x1, y1, k0, k1, k2, k3)
        TL.view(z, x0, y0, x1, y1, math.floor((x0 + x1) / 2), math.floor((y0 + y1) / 2), k0, k1, k2, k3)
        local n = 0
        for y = y0, y1 do for x = x0, x1 do
          local b = TL.get(z, x, y)
          if not b or Bitmap.getSize(b) == 0 then n = n + 1 end
        end end
        return n
      end
      local r = { zoom = 0, fly = 0, small = 0, broken = 0 }
      for _, z in ipairs({ 20, 19, 18, 19, 20, 17, 18, 19 }) do
        for _ = 1, 60 do blank(z, 500, 500, 508, 505) TL.process(2) end
        r.zoom = math.max(r.zoom, blank(z, 500, 500, 508, 505))
      end
      for i = 1, 60 do    -- diagonal, a tile each way every 10 frames
        for _ = 1, 10 do blank(19, 500 + i, 500 + i, 508 + i, 505 + i) TL.process(2) end
        r.fly = math.max(r.fly, blank(19, 500 + i, 500 + i, 508 + i, 505 + i))
      end
      -- a file that can't be read: that tile alone stays empty, the rest load
      _OD_BROKEN = "/702/704.jpg"
      for _ = 1, 60 do blank(18, 700, 700, 708, 705) TL.process(2) end
      r.broken = blank(18, 700, 700, 708, 705)
      _OD_BROKEN = nil
      -- 480 x 272: both zooms fit, the old one stays stretched underneath while the new one loads
      TL.clear() TL.setSet({ label = "t", provider = "ESRI", type = "Satellite", minZ = 10, maxZ = 20 })
      for _ = 1, 40 do blank(18, 500, 500, 505, 503) TL.process(2) end
      blank(19, 1002, 1002, 1007, 1005)
      r.kept = (TL.backs and TL.backs()) ~= nil
      _OD_HOLD(-600000)
      return r
    end''')()
    print('map tiles, 2 MB for bitmaps: blank after zooming %d, flying %d, broken file %d (its own); 480 wide keeps the old zoom: %s; peak %.2f MB, refused %d'
          % (mr.zoom, mr.fly, mr.broken, mr.kept, bmp_mem['peak'] / 1e6, bmp_mem['refused']))
    assert mr.zoom == 0 and mr.fly == 0 and mr.broken == 1 and (mr.kept or os.environ.get('OD_ZOOM_BASE')), ('tiles within the bitmap memory', dict(mr))
    # flying at a steady zoom (aircraft centred, north up): blank tiles seen on the screen while a
    # tile row / column scrolls in. A frame = one wakeup (2 tiles loaded); the aircraft crosses a tile
    # every FPT frames. The screen is complete first, then it flies 40 tiles east and 40 north-east.
    for _fpt, _w, _h in ((2, 6, 4), (4, 6, 4), (8, 6, 4), (2, 9, 6), (4, 9, 6)):
        fl = L.eval('''function(fpt, w, h)
          _OD_HOLD(600000)
          local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
          local TL = E.loadfile("tiles.lua")()
          E.lcd.loadBitmap = function(p) if string.sub(p, -4) ~= ".jpg" then return nil end return _OD_TILE(p) end
          TL.setSet({ label = "t", provider = "ESRI", type = "Satellite", minZ = 10, maxZ = 20 })
          local blanks, frames, worst, first, log = 0, 0, 0, nil, {}
          local function frame(cx, cy)
            local x0, y0 = cx - math.floor(w / 2), cy - math.floor(h / 2)
            local x1, y1 = x0 + w - 1, y0 + h - 1
            TL.view(20, x0, y0, x1, y1, cx, cy)
            local n = 0
            for y = y0, y1 do for x = x0, x1 do
              local b = TL.get(20, x, y)
              if not b or Bitmap.getSize(b) == 0 then n = n + 1 end
            end end
            TL.process(2)
            return n
          end
          for _ = 1, 60 do frame(958763, 634531) end             -- the screen, and the ring if it loads ahead
          local px, py = 958763.5, 634531.5   -- z20 tile numbers at CMAC (Canberra), as large as most of the world's
          for leg = 1, 2 do
            for i = 1, 40 * fpt do
              px = px + 1 / fpt
              if leg == 2 then py = py + 1 / fpt end
              local n = frame(math.floor(px), math.floor(py))
              blanks, frames, worst = blanks + n, frames + 1, math.max(worst, n)
              if first == nil then first = n end
              if n == w * h and #log < 3 then log[#log + 1] = frames end
            end
            for _ = 1, 60 do frame(math.floor(px), math.floor(py)) end
          end
          _OD_HOLD(-600000)
          local klo, khi = TL._keyRange()
          return { blanks = blanks, frames = frames, worst = worst, held = TL.cached(), first = first, full = TL.full and TL.full(), log = table.concat(log, ','), klo = klo, khi = khi }
        end''')(_fpt, _w, _h)
        print('flying, %dx%d tiles, a tile every %d frames: %d blank-tile frames in %d (worst %d at once), %d tiles held; first %s, all-blank at [%s], full=%s, refused %d'
              % (_w, _h, _fpt, fl.blanks, fl.frames, fl.worst, fl.held, fl.first, fl.log, fl.full, bmp_mem['refused']))
        # EdgeTX's Lua is 32-bit (LUA_32BITS): a key past 2^24 is not exact there (1.0.1h-1.1.1i keyed
        # x * 2^21 + y: every one-tile move dropped the whole screen on the radio, never in this 64-bit sim)
        assert fl.klo is not None and fl.klo >= 0 and fl.khi < 2 ** 24, ('tile keys within 0 .. 2^24', fl.klo, fl.khi)
        L.execute('collectgarbage() collectgarbage()')
    zn = L.eval('''function()
      _OD_HOLD(600000)
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      E.lcd.loadBitmap = function(p) if string.sub(p, -4) ~= ".jpg" then return nil end return _OD_TILE(p) end
      TL.setSet({ label = "t", provider = "ESRI", type = "Satellite", minZ = 10, maxZ = 20 })
      local function show(z, x) TL.view(z, x, 500, x + 5, 503, x + 2, 502) for tx = x, x + 5 do for ty = 500, 503 do TL.get(z, tx, ty) end end end
      show(18, 500)
      local first = TL.process(2)                          -- the first view: 2
      for _ = 1, 40 do show(18, 500) TL.process(2) end
      show(19, 700)
      local n, zoom = 0, TL.process(2)                     -- after a zoom step: 4
      while TL.pending() > 0 do show(19, 700) TL.process(2) n = n + 1 end
      local ring = TL.process(2)                           -- the ring after it: 2
      for _ = 1, 40 do show(19, 700) TL.process(2) end
      show(19, 703)
      show(19, 720)
      local fly = TL.process(2)                            -- moving at the same zoom: 2
      _OD_HOLD(-600000)
      return { first = first, zoom = zoom, wakeups = n + 1, ring = ring, fly = fly }
    end''')()
    # right after a zoom step ZOOM_N tiles per wakeup (tiles.lua; 1.1.1m: 3, 1.1.1g's 4 made the MK3 miss
    # taps), 2 otherwise
    import re as _re
    _zn = int(_re.search(r'local ZOOM_N, ZOOM_S = (\d+)', open(os.path.join(build_edgetx.target_dir(), 'WIDGETS', 'OmniDeck', 'tiles.lua'), encoding='utf-8').read()).group(1))
    assert (zn.first, zn.zoom, zn.wakeups, zn.ring, zn.fly) == (2, _zn, -(-24 // _zn), 2, 2), ('%d tiles per wakeup after a zoom step only' % _zn, dict(zn))
    print('zoom step: %d tiles per wakeup until the screen (24 tiles) is loaded in %d wakeups, 2 otherwise OK' % (_zn, zn.wakeups))
    # 1.1.1j: stationary on a tile edge (MK3, 2026-12-22): the window flips one tile back and forth;
    # only the column that leaves the ring may go, the screen stays loaded
    je = L.eval('''function()
      _OD_HOLD(600000)
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      E.lcd.loadBitmap = function(p) if string.sub(p, -4) ~= ".jpg" then return nil end return _OD_TILE(p) end
      TL.setSet({ label = "t", provider = "ESRI", type = "Satellite", minZ = 10, maxZ = 20 })
      local blank, late = 0, 0
      local function frame(x0)
        TL.view(20, x0, 634529, x0 + 8, 634533, x0 + 4, 634531)
        local n = 0
        for y = 634529, 634533 do for x = x0, x0 + 8 do local b = TL.get(20, x, y) if not b or Bitmap.getSize(b) == 0 then n = n + 1 end end end
        TL.process(2)
        return n
      end
      for _ = 1, 80 do frame(958759) end
      local held = TL.cached()
      for i = 1, 200 do
        local n = frame((i % 7 < 3) and 958760 or 958759)
        blank = blank + n
        if i > 14 then late = late + n end   -- after the first two flips both windows are held
      end
      local lo, hi = TL._keyRange()
      _OD_HOLD(-600000)
      return { blank = blank, late = late, held = held, after = TL.cached(), lo = lo, hi = hi }
    end''')()
    # the first flip may find part of the new column not loaded yet (the ring is capped on 800 x 480); after
    # it both windows stay held. 1.0.1h-1.1.1i emptied the whole screen at every flip on the radio
    assert je.blank <= 5 and je.late == 0 and je.lo >= 0 and je.hi < 2 ** 24, ('tile edge jitter: blanks only at the first flip', dict(je))
    print('tile edge jitter (window one tile back and forth, 200 frames): %d blank tile-frames at the first flip, 0 after; %d -> %d held, keys %d..%d OK' % (je.blank, je.held, je.after, je.lo, je.hi))
    # 1.1.1k: TL.draw draws every tile of the window at the same place as the per-tile loop it replaced
    td = L.eval('''function()
      _OD_HOLD(600000)
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      E.lcd.loadBitmap = function(p) if string.sub(p, -4) ~= ".jpg" then return nil end return _OD_TILE(p) end
      E.lcd.setWindow(2000, 2000)
      TL.setSet({ label = "t", provider = "ESRI", type = "Satellite", minZ = 10, maxZ = 20 })
      local got, raw0 = {}, E.OD_RAW.bitmap
      E.OD_RAW.bitmap = function(b, x, y) got[#got + 1] = x .. "," .. y end
      local T, cx, cy, bad, n = TL.TILE, 400, 225, 0, 0
      for i = 1, 8 do
        local gx, gy = 95876312.37 + i * 137.3, 63453136.81 - i * 91.9
        local x0, x1 = math.floor((gx - 400) / T), math.floor((gx + 400) / T)
        local y0, y1 = math.floor((gy - 204) / T), math.floor((gy + 204) / T)
        local fgx, fgy = math.floor(gx), math.floor(gy)
        local function draw() TL.draw(20, x0, y0, x1, y1, cx - (fgx - x0 * T) - (gx - fgx), cy - (fgy - y0 * T) - (gy - fgy)) end
        TL.view(20, x0, y0, x1, y1, math.floor(gx / T), math.floor(gy / T))
        draw()
        for _ = 1, 60 do TL.view(20, x0, y0, x1, y1, math.floor(gx / T), math.floor(gy / T)) TL.process(2) end
        got = {}
        draw()
        local want, m = {}, 0
        for ty = y0, y1 do for tx = x0, x1 do want[math.floor(cx + tx * T - gx) .. "," .. math.floor(cy + ty * T - gy)] = true m = m + 1 end end
        if #got ~= m then bad = bad + 1 end
        for _, q in ipairs(got) do if not want[q] then bad = bad + 1 end end
        n = n + #got
      end
      E.OD_RAW.bitmap = raw0
      _OD_HOLD(-600000)
      return { bad = bad, n = n }
    end''')()
    assert td.bad == 0 and td.n > 300, ('TL.draw: same tiles at the same places as the per-tile loop', dict(td))
    print('tile draw: TL.draw put %d tiles at the same places as the per-tile loop OK' % td.n)
    # 1.1.1: the same tile set in a new table (a rescan, a settings re-read with "*") keeps the cache;
    # another set empties it
    ss = L.eval('''function()
      _OD_HOLD(600000)
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      E.lcd.loadBitmap = function(p) if string.sub(p, -4) ~= ".jpg" then return nil end return _OD_TILE(p) end
      local function set(lbl, p, t) return { label = lbl, provider = p, type = t, dirP = p, dirT = t, minZ = 10, maxZ = 20 } end
      local function show() TL.view(18, 500, 500, 505, 503, 502, 502) for x = 500, 505 do for y = 500, 503 do TL.get(18, x, y) end end end
      TL.setSet(set("GOOGLE Hybrid", "GOOGLE", "Hybrid"))
      for _ = 1, 40 do show() TL.process(2) end
      local r = { held = TL.cached() }
      TL.setSet(set("GOOGLE Hybrid", "GOOGLE", "Hybrid"))       -- same set, new table
      show()
      r.kept, r.pend = TL.cached(), TL.pending()
      TL.setSet(set("ESRI Satellite", "ESRI", "Satellite"))     -- another set
      r.other = TL.cached()
      _OD_HOLD(-600000)
      return r
    end''')()
    assert ss.held >= 24 and ss.kept == ss.held and ss.pend == 0 and ss.other == 0, ('same set kept, another set emptied', dict(ss))
    print('tile set: same set in a new table keeps %d tiles, another set empties the cache OK' % ss.kept)
    L.execute('collectgarbage() collectgarbage()')
    bmp_mem['used'] = _held
    # zoom without a blank map (1.0.1h, Marcin 2026-12-05): after a zoom step the last zoom's tiles are
    # drawn stretched until the new zoom's have loaded; that zoom stays in memory, so zooming back
    # reads nothing from the card
    zroot = '/IMAGES/ethosmaps/maps/GOOGLE/Hybrid'
    for z, x0, y0, n in ((15, 15199, 27469, 3), (16, 30398, 54938, 6)):
        for x in range(x0, x0 + n):
            os.makedirs(sd_path('%s/%d/%d' % (zroot, z, x)), exist_ok=True)
            for y in range(y0, y0 + n):
                Image.new('RGB', (100, 100), (40, 60, 90)).save(sd_path('%s/%d/%d/%d.jpg' % (zroot, z, x, y)))
    _opens = [0]
    _bo = G.Bitmap['open']
    def _counted_open(p):
        _opens[0] += 1
        return _bo(p)
    G.Bitmap['open'] = _counted_open
    zr = L.eval('''function()
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      local set
      for _, s in ipairs(TL.scan()) do if s.label == "GOOGLE Hybrid" then set = s end end
      if not set then return "no set" end
      TL.setSet(set)
      local function show(z, x0, y0, x1, y1)
        TL.view(z, x0, y0, x1, y1, math.floor((x0 + x1) / 2), math.floor((y0 + y1) / 2))
        for y = y0, y1 do for x = x0, x1 do TL.get(z, x, y) end end
      end
      local r = {}
      show(15, 15199, 27469, 15201, 27471)
      for _ = 1, 20 do TL.process(2) end
      r.b15 = (TL.backs and TL.backs()) == nil
      show(16, 30398, 54938, 30403, 54943)                 -- zoom in: the 9 z15 tiles at 200 %
      local b = (TL.backs and TL.backs())
      r.bn, r.bs = b and #b or 0, b and b[1][4] or 0
      TL.process(2)
      r.still = (TL.backs and TL.backs()) ~= nil                          -- not all 36 loaded yet: still drawn
      r.swap = TL.swapping and TL.swapping() and TL.pending() > 0                         -- (1.1.0e) new zoom held back
      for _ = 1, 40 do TL.process(2) end
      r.done = (TL.backs and TL.backs()) == nil
      r.swapEnd = not (TL.swapping and TL.swapping())                                       -- all loaded: shown at once
      show(15, 15199, 27469, 15201, 27471)                                -- back to the kept zoom
      r.backNoHide = TL.pending() == 0                                    -- nothing to wait for
      TL.process(2)
      r.backEnd = not (TL.swapping and TL.swapping())
      return r
    end''')()
    assert not isinstance(zr, str), zr
    if not os.environ.get('OD_ZOOM_BASE'): assert zr.b15 and zr.bn == 9 and zr.bs == 200 and zr.still and zr.done and zr.swap and zr.swapEnd and zr.backNoHide and zr.backEnd, ('zoom in keeps z15 under z16', dict(zr))
    # load ahead (1.1.0g): once the screen is loaded, the ring of one tile around it loads too, so a
    # tile that scrolls in (aircraft-centred map, flying) is there before it shows; never before the screen
    pr = L.eval('''function()
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      local set
      for _, s in ipairs(TL.scan()) do if s.label == "GOOGLE Hybrid" then set = s end end
      TL.setSet(set)
      local function show(x, y)
        TL.view(15, x, y, x, y, x, y)
        return TL.get(15, x, y)
      end
      local r = {}
      show(15200, 27470)
      r.first = TL.process(2) == 1 and TL.pending() == 0     -- the screen tile alone first
      for _ = 1, 10 do TL.process(2) end
      r.n = TL.cached()                                       -- 1 + the ring of 8
      r.ahead = show(15201, 27470) ~= nil and TL.pending() == 0   -- moved one tile: already there
      return r
    end''')()
    if not os.environ.get('OD_ZOOM_BASE'): assert pr.first and pr.n == 9 and pr.ahead, ('load ahead', dict(pr))
    print('map tiles: the ring around the screen loads after it, a tile scrolling in is already loaded OK')
    n_in = _opens[0]
    zr3 = L.eval('''function()
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      local set
      for _, s in ipairs(TL.scan()) do if s.label == "GOOGLE Hybrid" then set = s end end
      TL.setSet(set)
      local function show(z, x0, y0, x1, y1)
        TL.view(z, x0, y0, x1, y1, math.floor((x0 + x1) / 2), math.floor((y0 + y1) / 2))
        for y = y0, y1 do for x = x0, x1 do TL.get(z, x, y) end end
      end
      show(15, 15199, 27469, 15201, 27471)
      for _ = 1, 20 do TL.process(2) end
      show(16, 30398, 54938, 30403, 54943)
      for _ = 1, 40 do TL.process(2) end
      local before = OD_COUNT_OPENS()
      show(15, 15199, 27469, 15201, 27471)                 -- zoom back out: all 9 still in memory
      local b = (TL.backs and TL.backs())
      local bs = b and b[1][4] or 0
      for _ = 1, 5 do TL.process(2) end
      local loaded = true
      for y = 27469, 27471 do for x = 15199, 15201 do if not TL.get(15, x, y) then loaded = false end end end
      return OD_COUNT_OPENS() - before, bs, loaded, (TL.backs and TL.backs()) == nil
    end''')
    G.OD_COUNT_OPENS = lambda: _opens[0]
    reads, bs_out, loaded, gone = zr3()
    if not os.environ.get('OD_ZOOM_BASE'): assert reads == 0 and bs_out == 0 and loaded and gone, ('zoom back out: no card reads, all there at once (nothing stretched)', reads, bs_out, loaded, gone)
    # (1.0.1 tester 2026-12-07: still blinked) a second step before the first zoom had loaded keeps
    # the last complete zoom underneath; a jump of 3 steps is drawn stretched too (800 %)
    zr4 = L.eval('''function()
      local E = loadScript("/WIDGETS/OmniDeck/etx.lua", "bt")()
      local TL = E.loadfile("tiles.lua")()
      local set
      for _, s in ipairs(TL.scan()) do if s.label == "GOOGLE Hybrid" then set = s end end
      TL.setSet(set)
      local function show(z, x0, y0, x1, y1)
        TL.view(z, x0, y0, x1, y1, math.floor((x0 + x1) / 2), math.floor((y0 + y1) / 2))
        for y = y0, y1 do for x = x0, x1 do TL.get(z, x, y) end end
      end
      local r = {}
      show(15, 15199, 27469, 15201, 27471)
      for _ = 1, 20 do TL.process(2) end
      show(16, 30398, 54938, 30403, 54943)
      TL.process(2)                                        -- z16 only partly loaded
      show(17, 60798, 109878, 60805, 109885)               -- next step: z15 stays underneath at 400 %
      local b = TL.backs and TL.backs()
      r.n2, r.s2 = b and #b or 0, b and b[1][4] or 0
      TL.clear() TL.setSet(set)
      show(15, 15199, 27469, 15201, 27471)
      for _ = 1, 20 do TL.process(2) end
      show(18, 121596, 219756, 121611, 219771)             -- 3 steps at once
      b = TL.backs and TL.backs()
      r.n3, r.s3 = b and #b or 0, b and b[1][4] or 0
      return r
    end''')()
    if not os.environ.get('OD_ZOOM_BASE'):
        assert zr4.n2 == 9 and zr4.s2 == 400 and zr4.n3 > 0 and zr4.s3 == 800, ('zoom before load / 3-step jump', dict(zr4))
    print('map zoom: second step before load keeps the complete zoom (z15 at 400 %%, %d tiles), 3-step jump stretched (%d tiles at 800 %%) OK' % (zr4.n2, zr4.n3))
    G.Bitmap['open'] = _bo
    G.OD_COUNT_OPENS = None
    # the same on the widget's map page: zoom in one step; the frame right after shows the stretched
    # z15 tiles (no empty map), within the limit. Tiles labelled by zoom, around the shown position
    from PIL import ImageDraw as _ID
    _lat, _lon = UIm.T.s.lat or HOME[0], UIm.T.s.lon or HOME[1]
    _troot = '/IMAGES/ethosmaps/maps/GOOGLE/Terrain'
    for _z, _col in ((15, (120, 60, 40)), (16, (40, 70, 120))):
        _n = 2 ** _z
        _cx = int((_lon + 180) / 360 * _n)
        _cy = int((1 - math.log(math.tan(math.radians(_lat)) + 1 / math.cos(math.radians(_lat))) / math.pi) / 2 * _n)
        _r = 3 if _z == 15 else 5
        for _x in range(_cx - _r, _cx + _r + 1):
            os.makedirs(sd_path('%s/%d/%d' % (_troot, _z, _x)), exist_ok=True)
            for _y in range(_cy - _r, _cy + _r + 1):
                _im = Image.new('RGB', (100, 100), _col)
                _d = _ID.Draw(_im); _d.rectangle([0, 0, 99, 99], outline=(230, 230, 230)); _d.text((30, 42), 'z%d' % _z, fill=(255, 255, 255))
                _im.save(sd_path('%s/%d/%d/%d.jpg' % (_troot, _z, _x, _y)))
    _keep = (wd.tileSet, wd.page, wd.tz, wd.zoomMode, wd.zoomSource)
    UIm.scanTiles()
    wd.tileSet, wd.page, wd.tz, wd.zoomMode, wd.zoomSource = 'GOOGLE Terrain', 2, 15, 0, None   # no zoom knob
    # where the map starts (1.1.2): the closest zoom with a tile at the aircraft, not the closest on the
    # card (z20 here has a tile of another place only); + and - end the search; home view capped the same
    for _z in (17, 18, 19, 20):   # (four of them: the search takes more than one update, two zooms in each)
        os.makedirs(sd_path('%s/%d/1' % (_troot, _z)), exist_ok=True)
        Image.new('RGB', (100, 100), (0, 0, 0)).save(sd_path('%s/%d/1/1.jpg' % (_troot, _z)))
    UIm.scanTiles()
    wd.tz, wd.tzSet = None, None
    for _ in range(12): frame()
    assert wd.tz == 16, ('starts at the closest zoom with a tile here', wd.tz)
    wd.tz, wd.tzSet = None, None
    frame(); frame(G.EVT_VIRTUAL_PREV); _z0 = wd.tz
    for _ in range(12): frame()
    assert _z0 == 19 and wd.tz == 19, ('zoomed by hand during the search: stays', _z0, wd.tz)
    _h0, wd.zoomMode, wd.tz = (UIm.T.s.homeLat, UIm.T.s.homeLon), 1, 20
    if _h0[0]:
        for _ in range(20): frame()
        assert wd.tz <= 16, ('home-centred: no closer than the tiles at home', wd.tz)
    # nothing to show: the map says so, and which zoom has tiles here (1.1.2); with tiles it says nothing
    def _says():
        del TEXTS[:]; frame()
        assert not [t for t in TEXTS if ' ERR ' in str(t)], TEXTS
        return [t for t in TEXTS if 'tiles' in str(t).lower()]
    wd.zoomMode, wd.tz, wd.tzSet, wd.tzFind = 0, 20, 'GOOGLE Terrain', None
    for _ in range(40): frame()
    assert _says() == ['No map tiles here', 'This place has tiles at zoom 16'], ('zoomed in too far', _says())
    wd.tz = 16
    for _ in range(40): frame()
    assert _says() == [], ('tiles on the screen', _says())
    print('no tiles on the screen: says so, and at which zoom there are some OK')
    wd.zoomMode, wd.tz = 0, 15
    for _z in (17, 18, 19, 20): shutil.rmtree(sd_path('%s/%d' % (_troot, _z)))
    UIm.scanTiles()
    print('map starts at the closest zoom with a tile at the aircraft OK (home known: %s)' % (_h0[0] is not None))
    for _ in range(60): frame()
    assert wd.tz == 15, ('map at z15', wd.tz)
    G._MAXN['refresh'] = 0
    for _ in range(10): frame()
    _z_steady = G._MAXN['refresh']
    render('etx_zoom_before_%s.png' % tag, 2)
    G._MAXN['refresh'] = 0
    frame(G.EVT_VIRTUAL_NEXT)                      # the wheel: zoom in
    _z_step = G._MAXN['refresh']; G._MAXN['refresh'] = 0
    assert wd.tz == 16, ('zoomed in', wd.tz)
    if not os.environ.get('OD_ZOOM_BASE'): assert UIm.TL.backs() is not None, 'z15 kept under z16'
    render('etx_zoom_after_%s.png' % tag, 2)
    for _ in range(60): frame()
    _z_load = G._MAXN['refresh']; G._MAXN['refresh'] = 0
    if not os.environ.get('OD_ZOOM_BASE'): assert UIm.TL.backs() is None, 'stretched tiles dropped once z16 has loaded'
    render('etx_zoom_loaded_%s.png' % tag, 2)
    frame(G.EVT_VIRTUAL_PREV)                      # zoom back out: z15 straight from memory
    render('etx_zoom_back_%s.png' % tag, 2)
    print('map zoom on the widget: steady map %d%%, zoom frame %d%%, loading + zoom back max %d%% of the limit' % (_z_steady, _z_step, max(_z_load, G._MAXN['refresh'])))
    print('  (loading %d%%, zoom back %d%%)' % (_z_load, G._MAXN['refresh']))
    # fixed view (zoomMode 2, as Yaapu): the map stands still while the aircraft crosses it; near an
    # edge the next centre's tiles load while the old view stays, then the map moves in one frame
    _MAPm = UIm.MAP
    _st0 = (st['lat'], st['lon'], st['yaw'], st['gs'])
    _fmode = int(os.environ.get('OD_FMODE', '2'))   # OD_FMODE=0: the same flight aircraft-centred (to compare)
    wd.zoomMode, wd.tz, wd.page = _fmode, 16, 2
    step(0.5)
    G._MAXN['refresh'] = 0
    _jumps, _last, _worst, _maxc, _waits = 0, None, 0.0, 0, []
    _coslat = math.cos(math.radians(_st0[0]))
    _pend = None
    for _dd in range(0, 8001, 20):    # east at 80 m/s (20 m per 0.25 s): a fast plane at a close zoom
        st['lat'], st['lon'] = project(_st0[0], _st0[1], _dd, 90)
        st["yaw"], st["gs"] = 90, 80
        _m0 = G._MAXN['refresh']; G._MAXN['refresh'] = 0
        step(0.25)
        _fc, _fn = _MAPm.fixedState()
        if os.environ.get('OD_FDBG'):
            print('    %5d m  max %3d%%  %s  queue %d  held %d' % (_dd, G._MAXN['refresh'], 'NEXT' if _fn is not None else '    ', UIm.TL.pending(), UIm.TL.cached()))
        G._MAXN['refresh'] = max(_m0, G._MAXN['refresh'])
        if _fmode != 2: _fc = L.eval('{}'); _fc.lat, _fc.lon = UIm.T.s.lat, UIm.T.s.lon
        assert _fc is not None, 'fixed view has a centre'
        if _fn is not None and _pend is None: _pend = sim_time[0]
        if _last is not None and (_fc.lat, _fc.lon) != _last:
            _jumps += 1
            if _pend is not None: _waits.append(sim_time[0] - _pend)
            _pend = None
        _last = (_fc.lat, _fc.lon)
        _mpp = UIm.TL.mpp(_fc.lat, wd.tz)
        _fx = (UIm.T.s.lon - _fc.lon) * 111320 * _coslat / _mpp / (_MAPm.lastHalfW + 8)
        _fy = (UIm.T.s.lat - _fc.lat) * 111320 / _mpp / (_MAPm.lastHalfH + 8)
        _worst = max(_worst, abs(_fx), abs(_fy))
        _maxc = max(_maxc, UIm.TL.cached())
    assert _fmode != 2 or _jumps >= 3 and _worst <= 1.0, 'fixed view: %d moves, aircraft at most %.2f of half the map' % (_jumps, _worst)
    print('fixed view: %d moves over 8 km at z16 and 80 m/s, aircraft at most %.2f of half the map; next screen loaded in %s s; max %d tiles held, %d%% of the limit' % (
        _jumps, _worst, '/'.join('%.1f' % x for x in _waits[:6]), _maxc, G._MAXN['refresh']))
    render('etx_fixed_%s.png' % tag, 2)
    st['lat'], st['lon'], st['yaw'], st['gs'] = _st0
    wd.zoomMode = 0
    step(0.5)
    wd.tileSet, wd.page, wd.tz, wd.zoomMode, wd.zoomSource = _keep
    shutil.rmtree(sd_path('/IMAGES/ethosmaps')); UIm.scanTiles()
    print('map zoom: old zoom drawn stretched until the new one loads (z15 at 200 %%), zoom back = 0 card reads, nothing stretched OK (%d tiles opened for 2 zooms)' % n_in)
    print('Yaapu tile folder OK')
    CALL('update', widget_def['update'], wd, options)
    assert wd.linkMode == _lm and wd.spdUnit == 2, 'widget reads the setup file: link %s spd %s' % (wd.linkMode, wd.spdUnit)
    print('setup tool OK:', txt.replace(chr(10), ' '))
    os.remove(cfgp)
    CALL('update', widget_def['update'], wd, options)
# ArduPilot over ELRS at the rates a TX16S MK2 measured (page-5 link stats, 2026-11-03):
# 8.2 widget updates and 22.3 passthrough frames a second, on the main page. It must keep up:
# nothing dropped, and the horizon shows the roll ArduPilot sent last.
if not NATIVE and not SPORT:
    import re as _re
    old = (REFRESH_S, FEED_S)
    REFRESH_S, FEED_S = 1 / 8.2, 3 / 22.3      # feed() queues 3 frames
    wd.page = 1
    drops = []
    for k in range(30 * 8):
        st['roll'] = (k % 40) - 20
        step(REFRESH_S, 1)
        if k % 41 == 40:
            m = _re.search(r'dropped (\d+)', str(E.OD_STATS()[2]) if len(E.OD_STATS()) > 1 else '')
            if m: drops.append(int(m.group(1)))
    step(1.0, 1)
    print('ELRS rate: dropped per 5 s window', drops, 'roll shown %.1f sent %d' % (UIm.T.s.roll, st['roll']))
    assert drops and all(d == 0 for d in drops[1:]), 'main page keeps up with 22 frames/s at 8 updates/s: %s' % drops
    assert abs(UIm.T.s.roll - st['roll']) < 1.5, 'horizon is current'
    REFRESH_S, FEED_S = old
if not OTX:
    # test43: map page + and - only (no PLANE / HOME button), square and at least 48 px
    wd.page = 2
    frame()
    b = wd.btns
    assert b['auto'] is None and b.plus.w == b.plus.h and b.plus.w >= 48 and b.minus.y > b.plus.y + b.plus.h, 'zoom buttons'
    # near misses: a quarter of the button around it, the gap split in the middle, the press point counts
    keep_ts = wd.tileSet
    wd.tileSet = ''                                # vector map: + and - step w.level (with tiles they step the tile zoom)
    pad = b.plus.w // 4
    gap_mid = (b.plus.y + b.plus.h + b.minus.y) / 2
    cxb = b.plus.x + b.plus.w // 2
    for (tx, ty, d, what) in ((cxb, b.plus.y - pad + 2, -1, 'above +'), (cxb, gap_mid - 1, -1, 'gap, upper half'),
                              (cxb, gap_mid + 1, 1, 'gap, lower half'), (cxb, b.minus.y + b.minus.h + pad - 2, 1, 'below -')):
        wd.level = 5
        frame(G.EVT_TOUCH_FIRST, {'x': tx, 'y': ty})
        frame(G.EVT_TOUCH_BREAK, {'x': tx, 'y': ty})
        assert wd.page == 2 and wd.level == 5 + d, 'near miss %s: page %s level %s' % (what, wd.page, wd.level)
    wd.level = 5
    frame(G.EVT_TOUCH_FIRST, {'x': cxb, 'y': b.plus.y + 5})
    frame(G.EVT_TOUCH_BREAK, {'x': b.plus.x - pad - 8, 'y': b.plus.y + 5})
    assert wd.page == 2 and wd.level == 4, 'press on +, lift outside: %s %s' % (wd.page, wd.level)
    frame(G.EVT_TOUCH_FIRST, {'x': 40, 'y': 100})
    frame(G.EVT_TOUCH_BREAK, {'x': 40, 'y': 100})
    assert wd.page != 2, 'a tap away from the buttons still turns the page'
    wd.page = 2
    wd.tileSet = keep_ts
    frame()
    # model switch: a fresh start - no last flight, the summary is not kept
    assert UIm.FS.last() is not None, 'a flight before the switch'
    G.model.getInfo = lambda *a: L.table_from({'name': 'Other Plane'})
    # the old aircraft still on at the switch: what it sent last waits in the radio's queue, in etx.lua and undecoded in
    # telem.lua. One such value named the next model's Betaflight an ArduPilot, and it showed no telemetry (2026-12-27)
    if not NATIVE:
        for _i in range(3): feed(); frame()
        feed(); assert UIm.T.s.fc == 'ArduPilot' and len(sport_q if SPORT else crsf_q) > 0, 'frames wait at the switch'
    w3 = CALL('create', widget_def['create'], FULL, options)
    assert UIm.FS.last() is None and UIm.FS.live() is None, 'model switch clears the flight'
    if not NATIVE and not OTX:
        for _i in range(12): CALL('background', widget_def['background'], w3)
        assert UIm.T.s.fc is None and UIm.T.s.lastPt < 0 and UIm.T.s.lat is None, 'the old aircraft on the new model: %s' % UIm.T.s.fc
        print('model switch with the old aircraft still on OK')
    G.model.getInfo = lambda *a: L.table_from({'name': 'Sim Plane'})
    print('test43 buttons + model switch OK')
if not OTX:
    # THR: ArduPilot's throttle output; INAV / Betaflight the radio's throttle stick
    wd.page = 1
    STICK[0] = 410
    # (the model switch above is noticed up to 2 s later and clears every value: until 2026-12-23 this waited
    # 1.2 s and, with Betaflight over S.Port, looked in the very update of the clearing)
    step(0.2, 20)
    frame()
    S2 = UIm.T.s
    if NATIVE:
        assert S2.thr == 70, 'stick throttle %s' % S2.thr
    else:
        assert S2.thr == st['thr'], 'ArduPilot throttle %s (sent %s)' % (S2.thr, st['thr'])
    print('throttle OK (%s)' % ('stick' if NATIVE else 'ArduPilot output'))
# Setup "Throttle block shows" RPM (Neo / OG): RPM1 and RPM2 averaged, throttle as the note, the
# throttle bar kept; one sensor (RPM2 sent as 0) shows alone; THR mode as before. Last, so the
# sim time it takes moves none of the timed checks above
if not (L2SIM or L4SIM or L5SIM or NATIVE or OTX):
    wd.page, wd.layout = 1, int(os.environ['OD_LAYOUT'])   # (the settings file is gone by now: the default, LRS, has no THR block)
    st['rpm1'], st['rpm2'] = 8400, 8360
    wd.thrBlock = 1
    step(0.2, 12)
    del TEXTS[:]; frame(); txt = list(TEXTS)
    thr_note = 'THR %d%%' % UIm.T.s.thr
    assert 'RPM' in txt and '8380' in txt and thr_note in txt and 'THR' not in txt, ('RPM block', txt)
    render('etx_main_rpm_%s.png' % tag, 1)
    st['rpm2'] = 0
    step(0.2, 12)
    del TEXTS[:]; frame(); txt = list(TEXTS)
    assert '8400' in txt, ('RPM1 alone', txt)
    wd.thrBlock = 0
    del TEXTS[:]; frame(); txt = list(TEXTS)
    assert 'THR' in txt and 'RPM' not in txt, ('THR mode', txt)
    del st['rpm1'], st['rpm2']
    print('RPM block OK')
# MSL on Betaflight 4.5 (MomoBrut, 2026-12-20): disarmed MSL is the sea level reading; armed the sensor is the height above the arming point and MSL = reading at the arm + it
if NATIVE and not SPORT:
    BF_TEXT[0] = True
    FIELD = 300.0
    if 'GAlt' not in sensor_list: sensor_list.append('GAlt')
    def gstep2(v, n=1):
        for _ in range(n):
            native['GAlt'] = v
            step(0.2)
    st['armed'] = False
    gstep2(FIELD, 35)
    assert abs(UIm.T.s.altMSL - FIELD) < 1, ('disarmed: MSL', UIm.T.s.altMSL)
    # the frame switches in the same step the arm shows (MomoBrut: both boxes then showed the same height)
    st['armed'] = True
    gstep2(0.0, 1); gstep2(30.0, 5)
    assert abs(UIm.T.s.alt - 30) < 1 and abs(UIm.T.s.altMSL - (FIELD + 30)) < 1, ('arm and switch together', UIm.T.s.alt, UIm.T.s.altMSL)
    st['armed'] = False
    gstep2(FIELD, 10)
    assert abs(UIm.T.s.altMSL - FIELD) < 1 and abs(UIm.T.s.alt) < 1, ('disarmed: height 0, MSL', UIm.T.s.alt, UIm.T.s.altMSL)
    native.pop('GAlt', None); sensor_list.remove('GAlt')
    step(0.2, 30)
    BF_TEXT[0] = False; step(0.2, 5)   # (its last text must have left the link: it says which Betaflight this is)
    print('Betaflight MSL: sea level disarmed, arm reading + height armed OK')
    # Betaflight without a barometer and a GPS: nothing there to show (tools/noalt_test.py)
    import noalt_test
    _kna, _pna, REFRESH_S = (dict(st), wd.page, wd.layout, REFRESH_S), G.crossfireTelemetryPush, 0.2
    class _NA:
        push = lambda *a: None
        def link(self, alt, vs, sats):
            def put():
                native['Alt'], native['VSpd'] = alt, vs
                for k in ('GPS', 'GSpd', 'Hdg', 'Sats'): native.pop(k, None)
                if sats is not None: native.update({'GPS': {'lat': HOME[0], 'lon': HOME[1]}, 'GSpd': 0, 'Hdg': 0, 'Sats': sats})
            NA_HOOK[0] = put
        def text(self, k): BF_TEXT[0] = k == 'BF'; st.pop('fm', None)
        def arm(self, on): st['armed'] = on
        def step(self, t): step(0.2, round(t / 0.2))
        def lose(self, t):
            streaming[0] = False; crsf_q.clear()
            for _ in range(round(t / 0.2)): sim_time[0] += 0.2; frame()
            streaming[0] = True
        def answer(self, cmd, d): crsf_q.append((cmd, list(d)))
        def reset(self): UIm.T.resetModel(); UIm.T.bridgeAt = None
        def s(self): return UIm.T.s
        PG = {'main': 1, 'check': 5, 'params': 6}
        def page(self, k): wd.page = self.PG[k]
        def on(self, k): return wd.page == self.PG[k]
        def look(self, name):
            for lay in (5, 1, 2, 3, 4, 5):
                wd.layout, wd.page = lay, 1; step(0.2, 5); del TEXTS[:]; frame()
                assert len(TEXTS) > 8 and '+0.0' not in TEXTS and '+0.0 m/s' not in TEXTS, ('layout %d' % lay, TEXTS)
                cv.img.save(os.path.join(OUT, '%s_layout%d_%s.png' % (name, lay, tag)))
            for pg in (2, 3, 4, 5): wd.page = pg; step(0.2, 3)
            wd.page = 1
    _xna, _ppna = _NA(), (wd.paramsPage, wd.sumAuto)
    wd.paramsPage, wd.sumAuto = 1, 0   # (no summary opening after its flights)
    G.crossfireTelemetryPush = lambda cmd, data: (_xna.push(int(cmd), [int(data[i]) for i in range(1, len(data) + 1)]), True)[1]
    noalt_test.run(_xna); wd.paramsPage, wd.sumAuto = _ppna
    NA_HOOK[0] = None; G.crossfireTelemetryPush = _pna; crsf_q.clear()
    st.clear(); st.update(_kna[0]); wd.page, wd.layout, REFRESH_S = _kna[1:]
    step(0.2, 30); BF_TEXT[0] = False; step(0.2, 5)

if (SPORT or not NATIVE) and not OTX and not os.environ.get('OD_NOMSL'): msl_test()   # (the firmware version on the Sensor check page)
print('EdgeTX checks OK', tag)

# OD_BENCH=1: Lua instructions to decode ArduPilot CRSF passthrough frames (the EdgeTX limit is
# 100 x 200 = 20000 per call); sizes how many frames a screen update can afford
if os.environ.get('OD_BENCH') and not NATIVE and not SPORT:
    crsf_q.clear()
    for _ in range(8): feed()
    nq = len(crsf_q)
    bench = L.execute('''return function(T)
      local c = 0
      debug.sethook(function() c = c + 1 end, "", 10)
      local n = 0
      for _ = 1, 400 do if T.drainCrsf(1e9, 1) == 0 then break end n = n + 1 end
      debug.sethook()
      return c * 10, n end''')
    G._USE = 0
    ins, n = bench(UIm.T)
    print('BENCH frames queued %d, collected %d, instructions %d, per frame %.0f (%.1f%% of the EdgeTX limit)' % (
        nq, n, ins, ins / max(1, n), ins / max(1, n) / 200))
    fl = L.execute('''return function(T)
      local c = 0
      debug.sethook(function() c = c + 1 end, "", 10)
      T.flushPt()
      debug.sethook()
      return c * 10 end''')
    fi = fl(UIm.T)
    print('BENCH flush (decode newest per kind) %d instructions (%.1f%%)' % (fi, fi / 200))
    if os.environ.get('OD_BENCH') == 'prof':
        crsf_q.clear()
        for _ in range(8): feed()
        prof = L.execute('''return function(T)
          local hits = {}
          debug.sethook(function()
            local i = debug.getinfo(2, "S")
            local k = i and ((string.match(i.short_src, "([%w_]+%.lua)") or string.sub(i.short_src, -20)) .. ":" .. i.linedefined) or "?"
            hits[k] = (hits[k] or 0) + 1
          end, "", 1)
          for _ = 1, 400 do if T.drainCrsf(1e9, 1) == 0 then break end end
          debug.sethook()
          hits = {}
          debug.sethook(function()
            local i = debug.getinfo(2, "Sl")
            local k = i and ((string.match(i.short_src, "([%w_]+%.lua)") or string.sub(i.short_src, -20)) .. ":" .. i.currentline) or "?"
            hits[k] = (hits[k] or 0) + 1
          end, "", 1)
          T.flushPt()
          debug.sethook()
          local out = {}
          for k, v in pairs(hits) do out[#out + 1] = { k, v } end
          table.sort(out, function(a, b) return a[2] > b[2] end)
          local r = {}
          for i = 1, math.min(12, #out) do r[#r + 1] = out[i][1] .. " " .. out[i][2] end
          return table.concat(r, string.char(10)) end''')
        print('PROFILE (instructions by function, file:line defined)')
        print(prof(UIm.T))

# 0x5001 mode filter: one odd packet changes nothing, two in a row change the mode, failsafe at once
# (plane mode numbers: not after a PX4 run, whose copter has LOITER as mode 5)
if not (NATIVE or OTX or _PX4):
    _T = UIm.T
    def _p(mode, armed=1): _T.decodePassthrough(0x5001, (mode + 1) | (armed << 8))
    _p(5); _p(5); assert _T.s.mode == 'FBWA', _T.s.mode
    _p(4); assert _T.s.mode == 'FBWA', ('one ACRO packet', _T.s.mode)
    _p(5); _p(4); assert _T.s.mode == 'FBWA', ('ACRO then FBWA then ACRO', _T.s.mode)
    _p(5); _p(10); _p(10); assert _T.s.mode == 'AUTO', ('two packets change it', _T.s.mode)
    print('mode filter OK')

# An ArduCopter starting over mLRS with Tx Ser Port = cbridge, on the LRS main page (MomoBrut, TX15,
# 2026-12-23: "CPU limit" while it starts, up to 1.1.1): its whole MAVLink stream comes as bridge frames
# next to the passthrough and the texts, and the PARAMS code is loaded for the mission download. Run as if
# every update cost 1.2 and 1.5 times as much, as a radio may: never "CPU limit", drawn at least every third
if not NATIVE and not SPORT and not OTX and not os.environ.get('OD_PX4'):
    from pymavlink.dialects.v20 import ardupilotmega as _mv
    import random as _rn
    _r, _m = _rn.Random(5), _mv.MAVLink(None, srcSystem=1, srcComponent=1)
    def _env(msg):   # one message as mLRS sends it: frames of up to 57 bytes
        b = msg.pack(_m); _m.seq = (_m.seq + 1) % 256
        return [(0x82, [0x66, 0, len(b[i:i + 57])] + list(b[i:i + 57])) for i in range(0, len(b), 57)]
    _stream = [lambda: _m.attitude_encode(1000, .01, .02, .3, .001, .002, .003), lambda: _m.vfr_hud_encode(.1, .1, 90, 0, 584., .2),
               lambda: _m.battery_status_encode(0, 0, 0, 32767, [3950] * 4 + [65535] * 6, 40, 12, 7, 98),
               lambda: _m.gps_raw_int_encode(10 ** 9, 3, -353600000, 1491600000, 584000, 80, 120, 3, 9000, 14, 584000, 900, 1200, 300, 0),
               lambda: _m.global_position_int_encode(1000, -353600000, 1491600000, 584000, 120, 3, 2, 1, 9000),
               lambda: _m.sys_status_encode(0x5361ffff, 0x5361ffff, 0x5361ffff, 210, 15800, 40, 98, 0, 0, 0, 0, 0, 0),
               lambda: _m.rc_channels_encode(1000, 16, *([1500] * 16 + [0, 0]), 200), lambda: _m.ahrs2_encode(.01, .02, .3, 584.2, -353600000, 1491600000),
               lambda: _m.scaled_imu2_encode(1000, 10, 20, -1000, 1, 2, 3, 100, 200, 300), lambda: _m.heartbeat_encode(2, 3, 81, 0, 3)]
    _keep = (wd.page, wd.layout, wd.apMission, st.get('frame'))
    wd.page, wd.layout, wd.apMission, st['frame'] = 1, 5, 0, 2
    step(0.5, 24)                                    # 12 s: the PARAMS code has left memory
    _drawn = [0]
    G._PAINTED = lambda: _drawn.__setitem__(0, _drawn[0] + 1)
    L.execute("function _COUNTPAINT(ui) local p = ui.paint ui.paint = function(w) _PAINTED() return p(w) end return p end")
    _p0 = G._COUNTPAINT(UIm)
    L.execute("function _CUT(f) for i = 1, 60 do local n, v = debug.getupvalue(f, i) if n == nil then return end if n == 'E' then return v.lcd.starved() end end end")
    _boot = ['ArduCopter V4.7.3 (1a2b3c4d)', 'ChibiOS: 88b84600', 'FlywooH743Pro 003A0021 3233510A', 'RCOut: DS600:1-4 PWM:5-13',
             'IMU0: fast sampling enabled 8.0kHz/1.0kHz', 'Frame: QUAD/X', 'Barometer 1 calibration complete',
             'GPS 1: probing for u-blox at 230400 baud', 'EKF3 IMU0 initialised', 'EKF3 IMU1 initialised', 'AHRS: EKF3 active',
             'EKF3 IMU0 tilt alignment complete', 'EKF3 IMU1 tilt alignment complete', 'PreArm: Compass not calibrated',
             'PreArm: GPS 1: Bad fix', 'PreArm: Battery 1 below minimum arming voltage', 'GPS 1: detected u-blox']
    wd.apMission, _said = 1, []
    for _cost in (1.2, 1.5):
        COST[0], G._LIM, _FIFO256 = _cost, int(100 / _cost), True
        assert not G._NOLIMIT, 'the limit is off'
        _peak, _gap, _most, _cut = 0, 0, 0, 0
        for _i in range(200):
            # (what the radio holds for one update is 256 bytes: 4 to 6 frames)
            if _i % 6 == 0 and _i // 6 < len(_boot): crsf_q.append((0x80, [0xF1, 6] + list(_boot[_i // 6].encode()) + [0]))
            for _ in range(_r.randrange(2, 5)):
                for _f in _env(_r.choice(_stream)()): crsf_q.append(_f)
            _n0 = _drawn[0]
            step(0.05)                               # ("CPU limit" ends the run here)
            _peak = max(_peak, G._LASTN * _cost)
            _cut += bool(G._CUT(widget_def['refresh']))
            _gap = 0 if _drawn[0] > _n0 else _gap + 1
            _most = max(_most, _gap)
        COST[0], G._LIM, _FIFO256 = 1, None, False
        assert _most <= 2, ('ArduCopter starting over mLRS: %d updates in a row not drawn' % _most)
        # the page ends at 90 % for that update (etx.lua STARVE_PCT) where a radio is slower still
        assert _cost > 1.2 or _peak <= 97, ('ArduCopter starting over mLRS: %d %% of the limit, %d updates cut short' % (_peak, _cut))
        _said.append('%.1f x the cost: at most %d %% of the limit, %d of 200 updates cut short' % (_cost, round(_peak), _cut))
    # and with that over, whole pages again, and no error text left from the pages that were cut short
    del TEXTS[:]
    step(0.05, 6)
    assert not G._CUT(widget_def['refresh']) and len(TEXTS) > 60 and not any(' ERR ' in str(t) for t in TEXTS), ('after the overload', len(TEXTS), TEXTS[-3:])
    UIm.paint = _p0
    wd.page, wd.layout, wd.apMission = _keep[:3]
    st['frame'] = _keep[3] if _keep[3] is not None else 1
    step(0.5, 24)
    print('ArduCopter starting over the mLRS bridge, LRS page: %s OK' % '; '.join(_said))

# 1.1.1n: old compiled files (.luac) are deleted at the first start of a new build (main.lua's
# selfClean: the package's build.txt against compiled.txt), never on later starts; an older
# main.lua that ran (its build is not build.txt's) deletes them all and asks for a restart
if not OTX:
    _wd, _tl = sd_path('/WIDGETS/OmniDeck'), sd_path('/SCRIPTS/TOOLS')
    os.makedirs(_tl, exist_ok=True)
    _bt, _cp = os.path.join(_wd, 'build.txt'), os.path.join(_wd, 'compiled.txt')
    _ship = open(_bt, encoding='utf-8').read()
    assert open(_cp, encoding='utf-8').read() == _ship, 'the first start noted its build in compiled.txt'
    def _mk(wd_names, tl_names):
        for n in wd_names: open(os.path.join(_wd, n), 'w').close()
        for n in tl_names: open(os.path.join(_tl, n), 'w').close()
    def _luac():
        return sorted([n for n in os.listdir(_wd) if n.endswith('.luac')] + ['TOOLS/' + n for n in os.listdir(_tl) if n.endswith('.luac')])
    _env0 = G.OD_ENV
    def _start():
        return CALL('load', G.loadScript('/WIDGETS/OmniDeck/main.lua'))
    os.remove(_cp)
    _mk(['ui.luac', 'tiles.luac', 'etx.luac', 'main.luac'], ['OmniDeck Setup.luac', 'Other.luac'])
    _d1 = _start()
    assert _luac() == ['TOOLS/Other.luac', 'main.luac'], ('first start of a new build: the old .luac deleted', _luac())
    assert open(_cp, encoding='utf-8').read() == _ship and _d1['name'] == 'OmniDeck' and _d1['background'] is not None
    _mk(['ui.luac', 'tiles.luac'], ['OmniDeck Setup.luac'])
    _start()
    assert _luac() == ['TOOLS/OmniDeck Setup.luac', 'TOOLS/Other.luac', 'main.luac', 'tiles.luac', 'ui.luac'], ('later starts delete nothing', _luac())
    with open(_bt, 'w', encoding='utf-8') as f: f.write('9.9.9z test')
    _d3 = _start()
    assert _luac() == ['TOOLS/Other.luac'], ('an older main.lua ran: every OmniDeck .luac deleted', _luac())
    del TEXTS[:]
    _w3 = _d3['create'](L.table_from({'x': 0, 'y': 0, 'w': W, 'h': H}))
    _d3['refresh'](_w3, 0, None)
    assert any('restart the radio' in t for t in TEXTS), ('... and a restart note instead of the old code', TEXTS[:3])
    with open(_bt, 'w', encoding='utf-8') as f: f.write(_ship)
    with open(_cp, 'w', encoding='utf-8') as f: f.write(_ship)
    os.remove(os.path.join(_tl, 'Other.luac'))
    G.OD_ENV = _env0
    print('self-clean: first start of a new build deletes the old .luac (4; the fresh main.luac kept), later starts none, an older main.lua asks for a restart OK')

# OD_REREAD=1 (1.1.1k): the update after a pause re-reads the settings (main.lua: refresh more than
# 1 s apart). On the MK3 it was measured at 91 % of the limit (wakeup 47 %): which work is it?
# A 1.5 s gap (telemetry keeps arriving), then one profiled update, by calling function, on the
# main page and on the map page, next to an ordinary update for comparison
if os.environ.get('OD_REREAD'):
    def _gap_then_profile(page, label):
        global _FIFO256
        _FIFO256 = True    # the radio's 256-byte Lua telemetry queue: what a pause can leave queued
        wd.page = page
        step(0.5)
        # an ordinary update, profiled
        G._PROF = L.table_from({}); G._PROFCALLER = os.environ.get('OD_REREAD') != 'line'; G._PROFLINE = os.environ.get('OD_REREAD') == 'line'
        frame(); n_ord = G._LASTN; p_ord = {str(k): int(v) for k, v in G._PROF.items()}
        # a 1.5 s gap: telemetry arrives, no refresh
        for _ in range(30):
            sim_time[0] += 0.05
            if sim_time[0] - last_feed[0] >= FEED_S - 1e-9:
                last_feed[0] = sim_time[0]; feed()
        G._PROF = L.table_from({}); G._PROFCALLER = os.environ.get('OD_REREAD') != 'line'; G._PROFLINE = os.environ.get('OD_REREAD') == 'line'
        frame(); n_re = G._LASTN; p_re = {str(k): int(v) for k, v in G._PROF.items()}
        G._PROF = None; G._PROFCALLER = False; G._PROFLINE = False
        _FIFO256 = False
        print('%s: ordinary update %d%%, update after a 1.5 s gap %d%% of the limit' % (label, n_ord, n_re))
        rows = sorted(((p_re[k] - p_ord.get(k, 0), p_re[k], p_ord.get(k, 0), k) for k in p_re), reverse=True)
        for d, a, b, k in rows[:12]:
            print('   %+4d  (%3d vs %3d)  %s' % (d, a, b, k))
    _gap_then_profile(1, 'main page')
    _gap_then_profile(2, 'map page')
