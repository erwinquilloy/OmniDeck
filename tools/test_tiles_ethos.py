#!/usr/bin/env python3
"""Checks the Ethos tile loader (targets/ethos/x18|x20/tiles.lua, test43) against Ethos's real
lcd.loadBitmap behaviour, and measures its Lua cost against the test42 loader.

    python tools/test_tiles_ethos.py [--old <tiles.lua of an older test>]

Ethos (b14ckyy's ETHOS-API-QUIRKS notes, simulator 1.6.4-26.1.2): lcd.loadBitmap() returns a
handle at once and decodes at the first draw; a MISSING file gives a handle of width 0 (no error,
no nil). The stub here does the same. Cases: a JPG set, a PNG-only set (the test42 loader locked
in .jpg on the first missing-file handle and showed nothing), Yaapu's Google folder only, its
GMapCatcher folder (1.1.2), tiles missing at the edge of the covered area, and how many wakeups fill a screen.
"""
import math
import os
import shutil
import sys
import tempfile

from lupa import LuaRuntime

HERE = os.path.dirname(os.path.abspath(__file__))
TARGETS = [os.path.join(HERE, '..', 'targets', 'ethos', d, 'tiles.lua') for d in ('x18', 'x20')]


def runtime(sd):
    L = LuaRuntime()
    L.globals()._SD = sd.replace('\\', '/')
    L.execute('''
      local rawopen = io.open
      OPENS = 0
      io.open = function(p, m) OPENS = OPENS + 1 return rawopen(_SD .. p, m) end
      LOADS = 0
      lcd = { loadBitmap = function(p)
        LOADS = LOADS + 1
        local f = rawopen(_SD .. p, "rb")
        if f then f:close() return { path = p, width = function() return 100 end } end
        return { path = nil, width = function() return 0 end }    -- Ethos: no error, no nil
      end }
      system = nil
    ''')
    return L


def make_tiles(sd, base, z, xs, ys, ext, esri=False, yaapu=None, skip=()):
    for x in xs:
        for y in ys:
            if (x, y) in skip:
                continue
            if yaapu:
                d = os.path.join(sd, 'bitmaps', 'yaapu', 'maps', yaapu, str(z), str(y))
                name = 's_%d%s' % (x, ext)
            else:
                d = os.path.join(sd, 'bitmaps', 'ethosmaps', 'maps', *base.split('/'), str(z), str(y if esri else x))
                name = '%d%s' % (x if esri else y, ext)
            os.makedirs(d, exist_ok=True)
            open(os.path.join(d, name), 'wb').write(b'x')


def make_gmc(sd, z, xs, ys):
    """GMapCatcher tiles in Yaapu's folder: sat_tiles/<17-z>/<x/1024>/<x%1024>/<y/1024>/s_<y%1024>.png"""
    for x in xs:
        for y in ys:
            d = os.path.join(sd, 'bitmaps', 'yaapu', 'maps', 'sat_tiles', str(17 - z), str(x // 1024), str(x % 1024), str(y // 1024))
            os.makedirs(d, exist_ok=True)
            open(os.path.join(d, 's_%d.png' % (y % 1024)), 'wb').write(b'x')


def scan(L, TL, sd):
    """TL.scan() of the card: { label: the set }"""
    L.globals().system = L.table_from({'listFiles': lambda p: L.table_from(
        sorted(os.listdir(sd + p)) if os.path.isdir(sd + p) else [])})
    sets = TL.scan()
    return {sets[i].label: sets[i] for i in range(1, len(sets) + 1)}


def fill(L, TL, z, x0, y0, x1, y1, max_wakeups=200):
    """paint + wakeup until nothing is pending; returns wakeups used"""
    TL.want(z, x0, y0, x1, y1, (x0 + x1) // 2, (y0 + y1) // 2)
    for n in range(1, max_wakeups + 1):
        TL.process()
        if TL.pending() == 0:
            return n
    return None


def shown(TL, z, x0, y0, x1, y1):
    got = {}
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            b = TL.get(z, x, y)
            got[(x, y)] = None if b is None else (False if b is False else b.path)
    return got


def check(path):
    name = os.path.basename(os.path.dirname(path))
    z, x0, y0, x1, y1 = 16, 1000, 2000, 1008, 2004          # an X20 full map: 9 x 5 tiles
    rx, ry = range(x0 - 1, x1 + 2), range(y0 - 1, y1 + 2)   # plus the ring of one

    def fresh(setup):
        sd = tempfile.mkdtemp()
        setup(sd)
        L = runtime(sd)
        TL = L.execute('return dofile(...)', path)
        return sd, L, TL

    # 1. JPG set: every tile shown, centre first, in a few wakeups
    sd, L, TL = fresh(lambda sd: make_tiles(sd, 'GOOGLE/Satellite', z, rx, ry, '.jpg'))
    TL.setSet(L.table_from({'provider': 'GOOGLE', 'type': 'Satellite', 'minZ': 14, 'maxZ': 18}))
    TL.want(z, x0, y0, x1, y1, 1004, 2002)
    TL.process(1, 1)
    first = [k for k, v in shown(TL, z, x0, y0, x1, y1).items() if v]
    assert first == [(1004, 2002)], 'centre tile first: %s' % first
    n = fill(L, TL, z, x0, y0, x1, y1)
    s = shown(TL, z, x0, y0, x1, y1)
    assert all(isinstance(v, str) and v.endswith('.jpg') for v in s.values()), 'jpg set shown'
    assert TL.cached() == len(rx) * len(ry), 'visible + ring cached: %s' % TL.cached()
    print('  %s jpg set: %d tiles + ring in %d wakeups (test42: %d)' % (name, len(s), n, (len(rx) * len(ry) + 1) // 2))
    shutil.rmtree(sd)

    # 2. PNG-only set: the format is found with io.open, so PNG tiles show
    sd, L, TL = fresh(lambda sd: make_tiles(sd, 'ESRI/Satellite', z, rx, ry, '.png', esri=True))
    TL.setSet(L.table_from({'provider': 'ESRI', 'type': 'Satellite', 'minZ': 14, 'maxZ': 18}))
    fill(L, TL, z, x0, y0, x1, y1)
    s = shown(TL, z, x0, y0, x1, y1)
    assert all(isinstance(v, str) and v.endswith('.png') for v in s.values()), 'png-only set shown: %s' % list(s.values())[:3]
    print('  %s png-only ESRI set: shown' % name)
    shutil.rmtree(sd)

    # 3. Yaapu's Google folder only
    sd, L, TL = fresh(lambda sd: make_tiles(sd, None, z, rx, ry, '.png', yaapu='GoogleSatelliteMap'))
    TL.setSet(L.table_from({'provider': 'GOOGLE', 'type': 'Satellite', 'minZ': 14, 'maxZ': 18, 'dirY': 'GoogleSatelliteMap'}))
    fill(L, TL, z, x0, y0, x1, y1)
    s = shown(TL, z, x0, y0, x1, y1)
    assert all(isinstance(v, str) and '/yaapu/' in v for v in s.values()), 'yaapu fallback shown'
    print('  %s Yaapu Google folder: shown' % name)
    shutil.rmtree(sd)

    # 4. edge of the covered area: the right two columns are missing. The fast path hands back
    #    empty handles; the idle check (drawn tiles only) turns each into false
    miss = {(x, y) for x in (x1 - 1, x1, x1 + 1) for y in ry}
    sd, L, TL = fresh(lambda sd: make_tiles(sd, 'GOOGLE/Satellite', z, rx, ry, '.jpg', skip=miss))
    TL.setSet(L.table_from({'provider': 'GOOGLE', 'type': 'Satellite', 'minZ': 14, 'maxZ': 18}))
    fill(L, TL, z, x0, y0, x1, y1)
    clock = L.eval('function(t) os.clock = function() return t end end')
    t = 1000.0
    for _ in range(200):
        t += 0.31
        clock(t)
        TL.process()
        if TL.unverified() == 0 or all(v is False for k, v in shown(TL, z, x0, y0, x1, y1).items() if k in miss):
            break
    s = shown(TL, z, x0, y0, x1, y1)
    bad = [k for k, v in s.items() if (k in miss) != (v is False)]
    assert not bad, 'missing tiles marked, present ones kept: %s' % bad[:5]
    print('  %s missing tiles at the edge: marked as missing after the idle check' % name)
    shutil.rmtree(sd)

    # 5. moving one tile east: the left column goes, the new column (and ring) is queued
    sd, L, TL = fresh(lambda sd: make_tiles(sd, 'GOOGLE/Satellite', z, range(x0 - 1, x1 + 3), ry, '.jpg'))
    TL.setSet(L.table_from({'provider': 'GOOGLE', 'type': 'Satellite', 'minZ': 14, 'maxZ': 18}))
    fill(L, TL, z, x0, y0, x1, y1)
    n = fill(L, TL, z, x0 + 1, y0, x1 + 1, y1)
    assert TL.cached() == len(rx) * len(ry), 'cache window follows: %s' % TL.cached()
    assert all(isinstance(v, str) for v in shown(TL, z, x0 + 1, y0, x1 + 1, y1).values())
    print('  %s one tile east: new column in %d wakeup(s)' % (name, n))
    shutil.rmtree(sd)

    # 5b. zoom swap, as Yaapu: right after a zoom change one TL.process() (map.lua calls it from
    # paint) loads every tile on screen; "ZOOM n" for 1 s; the first view swaps nothing
    z2, X0, Y0, X1, Y1 = z + 1, 2 * x0, 2 * y0, 2 * x0 + 8, 2 * y0 + 4
    sd, L, TL = fresh(lambda sd: (make_tiles(sd, 'GOOGLE/Satellite', z, rx, ry, '.jpg'),
                                  make_tiles(sd, 'GOOGLE/Satellite', z2, range(X0 - 1, X1 + 2), range(Y0 - 1, Y1 + 2), '.jpg')))
    TL.setSet(L.table_from({'provider': 'GOOGLE', 'type': 'Satellite', 'minZ': 14, 'maxZ': 18}))
    clock = L.eval('function(t) os.clock = function() return t end end')
    clock(10.0)
    fill(L, TL, z, x0, y0, x1, y1)
    assert not TL.swapping() and TL.zoomMsg() is None, 'first view: no swap, no ZOOM text'
    TL.want(z2, X0, Y0, X1, Y1, X0 + 4, Y0 + 2)
    assert TL.swapping() and TL.zoomMsg() == z2, 'zoom change: swap on, ZOOM %d shown' % z2
    TL.process()
    vis = shown(TL, z2, X0, Y0, X1, Y1)
    assert all(isinstance(v, str) for v in vis.values()), 'all %d tiles on screen in one call: %d' % (
        len(vis), sum(isinstance(v, str) for v in vis.values()))
    assert not TL.swapping(), 'swap ends once the screen is loaded'
    clock(10.9)
    assert TL.zoomMsg() == z2, 'ZOOM text still up at 0.9 s'
    clock(11.1)
    assert TL.zoomMsg() is None, 'ZOOM text gone after 1 s'
    print('  %s zoom swap: %d tiles in one call, ZOOM text for 1 s' % (name, len(vis)))
    shutil.rmtree(sd)

    # 5c. Yaapu's GMapCatcher folder (1.1.2): level = 17 - zoom, x and y split by 1024 and cut off, as
    # GMapCatcher does (four of its folders meet on this screen). Alone on the card: one file check, then
    # the fast path, at each zoom
    zg, gx0, gy0 = 17, 64 * 1024 - 3, 43 * 1024 - 2
    gx1, gy1 = gx0 + 8, gy0 + 4
    gx, gy = range(gx0 - 1, gx1 + 2), range(gy0 - 1, gy1 + 2)
    hx0, hy0 = gx0 // 4, gy0 // 4
    hx, hy = range(hx0 - 1, hx0 + 10), range(hy0 - 1, hy0 + 6)
    own = lambda sd: (make_gmc(sd, zg, gx, gy), make_gmc(sd, zg - 2, hx, hy))
    sd, L, TL = fresh(own)
    sets = scan(L, TL, sd)
    assert list(sets) == ['GOOGLE Satellite'] and (sets['GOOGLE Satellite'].minZ, sets['GOOGLE Satellite'].maxZ) == (15, 17), 'sat_tiles found: %s' % list(sets)
    TL.setSet(sets['GOOGLE Satellite'])
    o = L.eval('OPENS')
    fill(L, TL, zg, gx0, gy0, gx1, gy1)
    s = shown(TL, zg, gx0, gy0, gx1, gy1)
    assert all(isinstance(v, str) and '/sat_tiles/0/' in v for v in s.values()), 'sat_tiles shown: %s' % list(s.values())[:3]
    assert L.eval('OPENS') - o == 1, 'one file check for the screen: %d' % (L.eval('OPENS') - o)
    TL.want(zg - 2, hx0, hy0, hx0 + 8, hy0 + 4, hx0 + 4, hy0 + 2)
    TL.process()
    s = shown(TL, zg - 2, hx0, hy0, hx0 + 8, hy0 + 4)
    assert all(isinstance(v, str) and '/sat_tiles/2/' in v for v in s.values()), 'the next zoom in one call'
    shutil.rmtree(sd)

    # 5d. the same beside the demo Yaapu comes with (Google folders 2 to 20, another place): still one guess
    # per zoom, so a zoom step costs about what it does with Google tiles (X18: Ethos stops at about 14000
    # instructions). With the middle and the west also in ethosmaps: those from there, the rest from sat_tiles
    # within a second and a half (ten checks at a time). tileAt: a tile, no tile, no folder for that zoom
    def mixed(sd):
        own(sd)
        for z_ in range(2, 21):
            make_tiles(sd, None, z_, [1], [1], '.png', yaapu='GoogleSatelliteMap')
        if west:
            make_tiles(sd, 'GOOGLE/Satellite', zg, range(gx0 - 1, gx0 + 6), gy, '.jpg')
    west = False
    sd, L, TL = fresh(mixed)
    TL.setSet(scan(L, TL, sd)['GOOGLE Satellite'])
    fill(L, TL, zg, gx0, gy0, gx1, gy1)
    TL.want(zg - 2, hx0, hy0, hx0 + 8, hy0 + 4, hx0 + 4, hy0 + 2)
    o = L.eval('OPENS')
    cost = L.eval('''function(f) local n = 0 debug.sethook(function() n = n + 1 end, "", 1) f() debug.sethook() return n end''')(TL.process)
    s = shown(TL, zg - 2, hx0, hy0, hx0 + 8, hy0 + 4)
    assert all(isinstance(v, str) and '/sat_tiles/2/' in v for v in s.values()), 'zoom step beside the demo'
    assert L.eval('OPENS') - o <= 3 and cost < 11000, 'zoom step: %d file checks, %d instructions' % (L.eval('OPENS') - o, cost)
    shutil.rmtree(sd)
    west = True
    sd, L, TL = fresh(mixed)
    ts = scan(L, TL, sd)['GOOGLE Satellite']
    assert (ts.minZ, ts.maxZ) == (2, 20), 'one set with the demo: z%s-%s' % (ts.minZ, ts.maxZ)
    TL.setSet(ts)
    clock = L.eval('function(t) os.clock = function() return t end end')
    good = lambda: all(isinstance(v, str) and ('/ethosmaps/' in v) == (k[0] < gx0 + 6) for k, v in shown(TL, zg, gx0, gy0, gx1, gy1).items())
    TL.want(zg, gx0, gy0, gx1, gy1, gx0 + 4, gy0 + 2)
    n = 0
    while not good() and n < 60:         # a wakeup every 50 ms
        n += 1
        clock(500 + n * 0.05)
        TL.process()
    assert good() and n * 0.05 <= 1.5, 'ethosmaps where it has tiles, the rest from sat_tiles: %.2f s' % (n * 0.05)
    n17 = 2.0 ** zg
    lon = (gx0 + 6.5) / n17 * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (gy0 + 2.5) / n17))))
    assert [TL.tileAt(lat, lon, z_) for z_ in (17, 15, 18)] == [True, True, False], 'tileAt'
    shutil.rmtree(sd)
    sd, L, TL = fresh(own)
    TL.setSet(scan(L, TL, sd)['GOOGLE Satellite'])
    assert TL.tileAt(lat, lon, 17) is True and TL.tileAt(lat, lon, 16) is None, 'tileAt: no folder for that zoom'
    print('  %s GMapCatcher (sat_tiles): shown, zoom step %d instructions; beside Google tiles: all in %.2f s' % (name, cost, n * 0.05))
    shutil.rmtree(sd)

    # 6. Lua cost per paint (want + get of every visible tile) and per filling wakeup
    sd, L, TL = fresh(lambda sd: make_tiles(sd, 'GOOGLE/Satellite', z, rx, ry, '.jpg'))
    TL.setSet(L.table_from({'provider': 'GOOGLE', 'type': 'Satellite', 'minZ': 14, 'maxZ': 18}))
    count = L.eval('''function(f, ...)
      local n = 0
      debug.sethook(function() n = n + 1 end, "", 1)
      f(...)
      debug.sethook()
      return n end''')
    paint = L.eval('''function(TL, z, x0, y0, x1, y1) return function()
      TL.want(z, x0, y0, x1, y1, (x0 + x1) // 2, (y0 + y1) // 2)
      for ty = y0, y1 do for tx = x0, x1 do TL.get(z, tx, ty) end end end end''')(TL, z, x0, y0, x1, y1)
    paint()
    worst = 0
    while True:
        worst = max(worst, count(TL.process))
        if TL.pending() == 0:
            break
    print('  %s Lua per paint (45 tiles): %d   worst filling wakeup: %d   (rebuild included)' % (
        name, count(paint), worst))
    shutil.rmtree(sd)


def main():
    for p in TARGETS:
        check(os.path.normpath(p))
    print('tile loader checks OK')


if __name__ == '__main__':
    main()
