-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV). EdgeTX 2.9 breaks loadScript's
-- env argument (_ENV nil), so the module sets it itself; on Ethos OD_ENV is nil and nothing changes.
local _ENV = OD_ENV or _ENV
--[[
  OmniDeck offline map tiles.

  Reads the same SD-card tile sets as the ETHOS Mapping Widget (b14ckyy, after
  Yaapu), so tiles made with the High Resolution Map Generator
  (https://martinovem.github.io/High-Resolution-Map-Generator/, output target
  "b14ckyy ETHOS Mapping Widget") or existing Yaapu Google tiles just work:

    /bitmaps/ethosmaps/maps/GOOGLE/<Type>/<z>/<x>/<y>.jpg     (also OSM, MAPTILER)
    /bitmaps/ethosmaps/maps/ESRI/<Type>/<z>/<y>/<x>.jpg        (ESRI: y before x)
    /bitmaps/yaapu/maps/Google<Type>Map/<z>/<y>/s_<x>.jpg|png  (Yaapu fallback, Google only)
    /bitmaps/yaapu/maps/sat_tiles/<17-z>/<x/1024>/<x%1024>/<y/1024>/s_<y%1024>.png
                         (Yaapu's GMapCatcher tiles, 1.1.2; also tiles = Map, ter_tiles = Terrain)

  Tiles are 100x100 px Web Mercator; formats tried in order jpg, bmp, png.

  Loading follows that widget's measurements on an X20S: lcd.loadBitmap()
  costs ~14 ms per tile (decode, not SD I/O), so tiles are loaded from wakeup()
  a couple at a time, centre first, never inside paint(). Evicted bitmaps are
  only freed by the GC, so a full collect runs before the next load after any
  eviction - otherwise old and new bitmaps coexist and Ethos kills the widget.
]]

local TL = {}

local TILE = 100
TL.TILE = TILE
local ROOT = OD_TILES or "/bitmaps/ethosmaps/maps/"      -- EdgeTX: /IMAGES/ethosmaps/maps/
local YAAPU = OD_YAAPU_TILES or "/bitmaps/yaapu/maps/"   -- EdgeTX: /IMAGES/yaapu/maps/
local PROVIDERS = { "GOOGLE", "ESRI", "OSM", "MAPTILER" }
local TYPES = { "Satellite", "Hybrid", "Map", "Terrain", "Street", "Outdoor", "Topo", "Winter", "OSM Style" }
local YAAPU_GOOGLE = { Satellite = "GoogleSatelliteMap", Hybrid = "GoogleHybridMap", Map = "GoogleMap", Terrain = "GoogleTerrainMap" }
-- Yaapu's GMapCatcher folders (its default map provider): same tiles, other names, level = 17 - zoom
local YAAPU_GMC = { Satellite = "sat_tiles", Map = "tiles", Terrain = "ter_tiles" }

local floor, max, min = math.floor, math.max, math.min

-- ---------------------------------------------------------------- folder scan
local function listDir(path)
  if not (system and system.listFiles) then return {} end
  local ok, entries = pcall(system.listFiles, path)
  if not ok or type(entries) ~= "table" then return {} end
  local out = {}
  for _, n in ipairs(entries) do
    if type(n) == "string" then
      n = string.gsub(n, "/+$", "")
      if n ~= "" and n ~= "." and n ~= ".." then out[#out + 1] = n end
    end
  end
  return out
end

local function zoomsIn(path, zs)
  for _, n in ipairs(listDir(path)) do
    local z = tonumber(n)
    if z and z == floor(z) and z >= 1 and z <= 20 then zs[z] = true end
  end
end

-- the same for a GMapCatcher folder, whose levels count the other way (-2 = z19, 17 = z0)
local function gmcZooms(path)
  local gz
  for _, n in ipairs(listDir(path)) do
    local l = tonumber(n)
    if l and l == floor(l) and l >= -3 and l <= 16 then gz = gz or {} gz[17 - l] = true end
  end
  return gz
end

-- folder names in a directory, keyed by their lower-case form: map makers differ in capitals
-- ("GOOGLE/Hybrid", "Google/hybrid"), so folders are matched ignoring case
local function lowerNames(path)
  local m = {}
  for _, n in ipairs(listDir(path)) do m[string.lower(n)] = n end
  return m
end

-- every provider/type with at least one zoom folder:
-- { {label=, provider=, type=, minZ=, maxZ=, dirP=, dirT=, dirY=, dirG=, gz=, zs=}, ... }
-- (dir*: names as on the card; zs: the zooms with a folder; gz: those in the GMapCatcher folder)
function TL.scan()
  local sets = {}
  local late = {}   -- sets with GMapCatcher tiles only: last, so "*" (the first set) stays what it was
  local seen = {}
  local provs = lowerNames(ROOT)
  local yaapuDirs = lowerNames(YAAPU)
  for _, p in ipairs(PROVIDERS) do
    local dirP = provs[string.lower(p)]
    local types = dirP and lowerNames(ROOT .. dirP) or {}
    for _, t in ipairs(TYPES) do
      local zs = {}
      local dirT = types[string.lower(t)]
      if dirT then zoomsIn(ROOT .. dirP .. "/" .. dirT, zs) end
      local dirY = p == "GOOGLE" and YAAPU_GOOGLE[t] and yaapuDirs[string.lower(YAAPU_GOOGLE[t])] or nil
      if dirY then zoomsIn(YAAPU .. dirY, zs) end
      local other = next(zs) ~= nil
      local dirG = p == "GOOGLE" and YAAPU_GMC[t] and yaapuDirs[YAAPU_GMC[t]] or nil
      local gz = dirG and gmcZooms(YAAPU .. dirG) or nil
      if gz then for z in pairs(gz) do zs[z] = true end else dirG = nil end
      local lo, hi
      for z in pairs(zs) do lo = (lo == nil or z < lo) and z or lo; hi = (hi == nil or z > hi) and z or hi end
      if lo and not seen[p .. t] then
        seen[p .. t] = true
        local to = other and sets or late
        to[#to + 1] = { label = p .. " " .. t, provider = p, type = t, minZ = lo, maxZ = hi,
                        dirP = dirP, dirT = dirT, dirY = dirY, dirG = dirG, gz = gz, zs = zs }
      end
    end
  end
  for _, s in ipairs(late) do sets[#sets + 1] = s end
  return sets
end

-- ---------------------------------------------------------------- probe (no folder listing)
-- OpenTX can't list folders, so the tile set is found by looking for the tile under a
-- position: every provider/type (then Yaapu's Google folders) at the usual zooms first,
-- a few files per call. Once one is found, the zooms around it give the set's range.
-- A full pass that finds nothing waits PROBE_IDLE_S before trying again.
function TL.canList() return system ~= nil and system.listFiles ~= nil end

local ZORDER = { 17, 16, 18, 15, 14, 19, 13, 12, 20, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1 }
local PROBE_PER_CALL, PROBE_IDLE_S = 3, 60
local probe = { c = 1, zi = 1, idleUntil = -1, found = nil }
local cands = nil

local function candList()
  local out = {}
  for _, p in ipairs(PROVIDERS) do
    for _, t in ipairs(TYPES) do out[#out + 1] = { p = p, t = t } end
  end
  for _, t in ipairs({ "Satellite", "Hybrid", "Map", "Terrain" }) do out[#out + 1] = { p = "GOOGLE", t = t, y = YAAPU_GOOGLE[t] } end
  return out
end

local function tileThere(c, z, lat, lon)
  local px, py = TL.toPixel(lat, lon, z)
  local x, y = floor(px / TILE), floor(py / TILE)
  local base
  if c.y then base = string.format("%s%s/%d/%d/s_%d", YAAPU, c.y, z, y, x)
  elseif c.p == "ESRI" then base = string.format("%s%s/%s/%d/%d/%d", ROOT, c.p, c.t, z, y, x)
  else base = string.format("%s%s/%s/%d/%d/%d", ROOT, c.p, c.t, z, x, y) end
  local exists = system.fileExists
  return exists(base .. ".jpg") or exists(base .. ".png") or (not c.y and exists(base .. ".bmp"))
end

-- one step of the search; returns the set once found (and every call after)
function TL.probe(lat, lon, now)
  if probe.found then return probe.found end
  if not (system and system.fileExists) or lat == nil then return nil end
  if now < probe.idleUntil then return nil end
  cands = cands or candList()
  for _ = 1, PROBE_PER_CALL do
    local c, z = cands[probe.c], ZORDER[probe.zi]
    if tileThere(c, z, lat, lon) then
      local lo, hi = z, z
      while lo > 1 and tileThere(c, lo - 1, lat, lon) do lo = lo - 1 end
      while hi < 20 and tileThere(c, hi + 1, lat, lon) do hi = hi + 1 end
      local label = c.p .. " " .. c.t
      probe.found = { label = label, provider = c.p, type = c.t, minZ = lo, maxZ = hi,
                      dirP = c.p, dirT = c.t, dirY = c.y }
      return probe.found
    end
    probe.zi = probe.zi + 1
    if probe.zi > #ZORDER then
      probe.zi, probe.c = 1, probe.c + 1
      if probe.c > #cands then probe.c, probe.idleUntil = 1, now + PROBE_IDLE_S return nil end
    end
  end
  return nil
end

-- ---------------------------------------------------------------- projection
-- absolute Web Mercator pixel of a position at zoom z (world = 2^z * 100 px)
function TL.toPixel(lat, lon, z)
  lat = max(-85.05112878, min(85.05112878, lat))
  local size = (2 ^ z) * TILE
  local sl = math.sin(math.rad(lat))
  local x = (lon + 180) / 360 * size
  local y = (0.5 - math.log((1 + sl) / (1 - sl)) / (4 * math.pi)) * size
  return x, y
end

-- metres per pixel at latitude lat, zoom z
function TL.mpp(lat, z)
  return 40075017 * math.cos(math.rad(lat)) / ((2 ^ z) * TILE)
end

-- ---------------------------------------------------------------- cache + queue
local set = nil            -- active tile set (from scan)
-- one zoom (cz) per table, keyed by a number (building "z/x/y" strings for every tile on every
-- frame, and parsing them back, was most of the MK3 map page's Lua time; Ethos test43 did the same).
-- The key is the tile's offset from an origin near the screen: (x - kox) * UK + (y - koy), always
-- 0 .. 2^24. EdgeTX's Lua is 5.3 with 32-bit integers and single-precision floats (LUA_32BITS):
-- 1.0.1h to 1.1.0 keyed x * 2^21 + y, which overflows there at any useful zoom (x runs up to 2^20
-- at z20). The key still found its own tile, but read back it gave a tile far away, so every move of
-- the window by one tile dropped the whole screen: the map emptied on a stationary aircraft on a
-- tile edge (TX16S MK3, 2026-12-22) and in flight at every tile crossed, where 1.0.0's string
-- keys kept up. The sims run 64-bit Lua and could not see it; they check the key range instead.
local cache = {}           -- key -> bitmap, or false when the file is missing
local UK, KO = 4096, 2048  -- key row length; the origin sits KO tiles up and left of the first window
local kox, koy = nil, nil  -- the key origin (tile x, y) for the current zoom
local count = 0
local queue, queued = {}, {}
local needGC = false
-- zoom (1.0.1h, Marcin 2026-12-05: the map blinked on every zoom step): the last zoom's tiles stay
-- in memory (one zoom back, so zooming back needs no SD reads) and are drawn stretched under the
-- new zoom until its tiles have loaded, instead of an empty map filling in two tiles at a time
-- The kept zoom is its own table, not in cache: view() walks only the current zoom every frame
-- (both zooms in one table took the MK3 map page from 85 to 101 % of the Lua limit)
local cz = nil             -- current zoom
local keep, kz0, kn = nil, nil, 0   -- the kept zoom's cache (same keys), its zoom, its tile count
local backs = nil          -- { bitmap, x, y, scale } of the kept zoom's tiles, in current-zoom pixels
-- the window view() saw last, and whether get() queued anything since: when neither changed, view()
-- has nothing to drop or re-sort (most frames). The MK3 map page with a screen full of tiles was at
-- 90-95 % of the Lua limit doing both on every frame
local w0, w1, w2, w3, w4 = nil, nil, nil, nil, nil
local wk0, wk1, wk2, wk3 = nil, nil, nil, nil   -- the keep bounds view() saw last
local qNew = false
-- load ahead: once every tile on screen has loaded, the ring of one tile around it loads too (view()
-- already keeps that ring), so a row or column scrolling in while the aircraft flies is there before
-- it shows instead of filling in at the edge. Its own list, not the queue: the queue emptying still
-- means "the screen is complete" (the fixed view takes its next screen then), and the screen always
-- goes first. Built once per window; stops at AHEAD_MAX tiles held (the 2 MB for bitmaps) and when
-- the memory is full. A tile missing on the card is tried once per window.
local AHEAD_MAX = 66
-- right after a zoom step the map is empty: ZOOM_N tiles per wakeup until the screen is loaded (at
-- most ZOOM_S seconds), then process()'s own number (2) again. 1.1.1m: 3 (1.1.1g's 4 made the MK3
-- miss taps: EdgeTX decodes a tile while loading it, inside the screen update). The MK3 updates about
-- 7 times a second, so its 45-54 tiles take about 2.4 s instead of 3.5 s
local ZOOM_N, ZOOM_S = 3, 4
local zoomAt = nil         -- when the zoom step was, while its screen is loading
local ahead, aI = {}, 1
local a0, a1, a2, a3, a4 = nil, nil, nil, nil, nil
local wcx, wcy = 0, 0      -- the window's centre tile
local mvx, mvy = 0, 0      -- which way the centre has been moving (the ring loads that side first)
local fmtExt = nil         -- extension that worked last; tried first
-- EdgeTX gives all Lua bitmaps together 2 MB (LUA_MEM_EXTRA_MAX: about 100 tiles, less the panel and
-- HUD bitmaps). Over it Bitmap.open returns an EMPTY bitmap, no error: kept as a tile it stayed
-- blank until two zoom changes threw it away (MK3, 2026-12-20). A dropped tile counts until the GC
-- has freed it. So: resident = tiles in memory, dropped ones included; the GC runs once there are
-- GC_AT of them; the last zoom is kept only when both zooms fit in KEEP_MAX; an empty bitmap is
-- never cached, the tile is tried again after freeing what isn't on the screen.
local GC_AT, GC_MIN, KEEP_MAX, RETRY_S = 52, 4, 65, 0.5
local resident = 0
local full, fulls, retryAt = false, 0, 0   -- out of bitmap memory; times in a row; next try
local lastGood = nil       -- a tile file that loaded (tells "memory full" from "broken file")
local lastKey = nil        -- the file tryLoad() opened last

-- The set is told by its folders, not by the table: a rescan of the card (a settings re-read with
-- "Map tiles" on "*", OmniDeck Setup) makes new tables for the same set, and taking those for a
-- new set emptied the whole cache. A new table of the same set is only adopted.
local setK = nil
local function setKey(s)
  if s == nil then return nil end
  return tostring(s.provider) .. "|" .. tostring(s.type) .. "|" .. tostring(s.dirP) .. "|" .. tostring(s.dirT) .. "|" .. tostring(s.dirY) .. "|" .. tostring(s.dirG)
end
function TL.setSet(s)
  if s ~= set then
    local k = setKey(s)
    if k == nil or k ~= setK then TL.clear() end
    setK = k
  end
  set = s
end
function TL.active() return set end

function TL.clear()
  -- nil each entry so the GC sees the dropped references before new loads
  for k in pairs(cache) do cache[k] = nil end
  cache, count, queue, queued, fmtExt = {}, 0, {}, {}, nil
  cz, keep, kz0, kn, backs = nil, nil, nil, 0, nil
  w0, qNew, a0, kox, koy, zoomAt = nil, false, nil, nil, nil, nil
  full, fulls, retryAt, lastGood = false, 0, 0, nil
  needGC = true
end

local function tryLoad(path)
  local ok, bmp = pcall(lcd.loadBitmap, path)
  if ok and bmp ~= nil then lastKey = path return bmp end
  return nil
end

-- an empty bitmap: no memory left, or a file EdgeTX can't read
local function isEmpty(bmp)
  if not (Bitmap and Bitmap.getSize) then return false end
  local w = Bitmap.getSize(bmp)
  return w == nil or w == 0
end

-- a tile's file names without the extension: ethosmaps, Yaapu Google, Yaapu GMapCatcher (nil: none)
local function bases(z, x, y)
  local p, t = set.provider, set.type
  local dp, dt = set.dirP or p, set.dirT or t
  local base, yb, gb
  if p == "ESRI" then base = string.format("%s%s/%s/%d/%d/%d", ROOT, dp, dt, z, y, x)
  else base = string.format("%s%s/%s/%d/%d/%d", ROOT, dp, dt, z, x, y) end
  if p == "GOOGLE" and YAAPU_GOOGLE[t] then
    yb = string.format("%s%s/%d/%d/s_%d", YAAPU, set.dirY or YAAPU_GOOGLE[t], z, y, x)
  end
  if set.gz and set.gz[z] then
    gb = string.format("%s%s/%d/%d/%d/%d/s_%d", YAAPU, set.dirG, 17 - z,
                       floor(x / 1024), x % 1024, floor(y / 1024), y % 1024)
  end
  return base, yb, gb
end

local EXTS = { ".jpg", ".bmp", ".png" }
local YEXTS = { ".jpg", ".png" }
local function loadTile(z, x, y)
  local base, yb, gb = bases(z, x, y)
  if fmtExt then
    local b = tryLoad(base .. fmtExt)
    if b then return b end
  end
  for _, e in ipairs(EXTS) do
    if e ~= fmtExt then
      local b = tryLoad(base .. e)
      if b then fmtExt = e return b end
    end
  end
  if yb then
    for _, e in ipairs(YEXTS) do
      local b = tryLoad(yb .. e)
      if b then return b end
    end
  end
  return gb and tryLoad(gb .. ".png") or false
end

-- is there a tile file for this position at zoom z? (1.1.2: the zoom the map starts at, ui.lua)
-- nil: that zoom has no folder at all, so no file was looked for
function TL.tileAt(lat, lon, z)
  if set == nil or not (system and system.fileExists) then return false end
  if set.zs and not set.zs[z] then return nil end
  local px, py = TL.toPixel(lat, lon, z)
  local base, yb, gb = bases(z, floor(px / TILE), floor(py / TILE))
  for _, e in ipairs(EXTS) do if system.fileExists(base .. e) then return true end end
  if yb then for _, e in ipairs(YEXTS) do if system.fileExists(yb .. e) then return true end end end
  return gb ~= nil and system.fileExists(gb .. ".png")
end

-- returns the bitmap, false (no such tile on the card) or nil (not loaded yet)
function TL.get(z, x, y)
  if z ~= cz then
    if cz ~= nil then return nil end   -- view() changes the zoom first; this only starts the first one
    cz = z
  end
  if kox == nil then kox, koy = x - KO, y - KO end
  -- (no range check here, every tile of every update: view() has moved the origin for the window
  -- and the tiles it keeps, the fixed view's next screen and the minimap's keep window included)
  local k = (x - kox) * UK + (y - koy)
  local v = cache[k]
  if v == nil and not queued[k] then queued[k] = true queue[#queue + 1] = { z, x, y, k } qNew = true end
  return v
end

-- queue order: nearest the aircraft first. The distance is worked out once per tile (e[5]), not in
-- the comparison (a sort of a screen of tiles makes a few hundred: most of the MK3's zoom frame)
local function nearer(a, b) return a[5] < b[5] end
local function order(q, cxT, cyT)
  for i = 1, #q do
    local e = q[i]
    local dx, dy = e[2] - cxT, e[3] - cyT
    e[5] = dx * dx + dy * dy
  end
  table.sort(q, nearer)
end

-- called by the map each frame with the visible tile range; drops everything else
-- and re-orders the queue so tiles nearest the aircraft load first
-- k0..k3 (optional): the tiles to keep instead of the range and its ring (the fixed view's present
-- screen while the next one loads; the map page's window while the minimap is shown)
function TL.view(z, x0, y0, x1, y1, cxT, cyT, k0, k1, k2, k3)
  if cz ~= nil and z ~= cz then
    -- a zoom step, as in 1.0.0: the old zoom goes at once, nothing is kept or drawn stretched under
    -- the new one (the map is empty until its tiles load, two per wakeup, nearest first). Only the
    -- cheaper cache of 1.0.1h and later stays: this is the 1.0.0 look at a lower Lua cost
    for k in pairs(cache) do cache[k] = nil end
    cache, count = {}, 0
    keep, kz0, kn, backs = nil, nil, 0, nil
    needGC = true
    full, fulls, retryAt = false, 0, 0
    queue, queued = {}, {}
    kox, koy, a0 = nil, nil, nil
    zoomAt = os.clock()
  end
  cz = z
  if k0 == nil then k0, k1, k2, k3 = x0 - 1, y0 - 1, x1 + 1, y1 + 1 end
  -- the key origin: set at the first window of a zoom; moved only when the tiles to keep reach the
  -- edge of its key range (about 2000 tiles flown: 75 km at z20). The keys change, so the cache goes
  if kox == nil or k0 < kox or k2 >= kox + UK or k1 < koy or k3 >= koy + UK then
    if kox ~= nil and next(cache) ~= nil then
      for k in pairs(cache) do cache[k] = nil end
      cache, count, needGC = {}, 0, true
    end
    queue, queued, a0 = {}, {}, nil
    kox, koy = x0 - KO, y0 - KO
  end
  local same = w0 == z and w1 == x0 and w2 == y0 and w3 == x1 and w4 == y1
               and wk0 == k0 and wk1 == k1 and wk2 == k2 and wk3 == k3
  if same and not qNew then return end
  if w0 == z then
    local dx, dy = cxT - wcx, cyT - wcy
    if dx ~= 0 or dy ~= 0 then mvx, mvy = 0.5 * mvx + dx, 0.5 * mvy + dy end
  else mvx, mvy = 0, 0 end
  w0, w1, w2, w3, w4, qNew = z, x0, y0, x1, y1, false
  wcx, wcy = cxT, cyT
  wk0, wk1, wk2, wk3 = k0, k1, k2, k3
  if same then order(queue, cxT, cyT) return end   -- only new tiles queued: nothing to drop
  local removed = 0
  local r0, r1, r2, r3 = k0 - kox, k1 - koy, k2 - kox, k3 - koy   -- the keep bounds as key offsets
  for k in pairs(cache) do
    local kx = floor(k / UK)
    local ky = k - kx * UK
    if kx < r0 or kx > r2 or ky < r1 or ky > r3 then
      cache[k] = nil
      removed = removed + 1
    end
  end
  count = count - removed
  full, fulls, retryAt = false, 0, 0   -- another window: try again at once
  local q = {}
  for _, e in ipairs(queue) do
    if e[1] == z and e[2] >= x0 - 1 and e[2] <= x1 + 1 and e[3] >= y0 - 1 and e[3] <= y1 + 1 then q[#q + 1] = e
    else queued[e[4]] = nil end
  end
  order(q, cxT, cyT)
  queue = q
end

-- out of bitmap memory: everything not on the screen goes (the kept zoom, the tiles around it)
local function trim()
  keep, kz0, kn, backs = nil, nil, 0, nil
  if w0 ~= nil and kox ~= nil then
    local r0, r1, r2, r3 = w1 - kox, w2 - koy, w3 - kox, w4 - koy
    for k in pairs(cache) do
      local kx = floor(k / UK)
      local ky = k - kx * UK
      if kx < r0 or kx > r2 or ky < r1 or ky > r3 then cache[k] = nil count = count - 1 end
    end
  end
  needGC = true
end

local function aheadNear(a, b) return a[2] < b[2] end
local function loadAhead(n)
  if w0 == nil or w0 ~= cz or full or count >= AHEAD_MAX or kox == nil then return 0 end
  if a0 ~= w0 or a1 ~= w1 or a2 ~= w2 or a3 ~= w3 or a4 ~= w4 then
    a0, a1, a2, a3, a4 = w0, w1, w2, w3, w4
    local m, t = 0, {}
    for tx = w1 - 1, w3 + 1 do
      for ty = w2 - 1, w4 + 1 do
        if tx < w1 or tx > w3 or ty < w2 or ty > w4 then
          m = m + 1
          -- the side the aircraft is heading for first; the nearest first when it isn't moving
          local rx, ry = tx - wcx, ty - wcy
          t[m] = { (tx - kox) * UK + (ty - koy), -(rx * mvx + ry * mvy) * 1000 + rx * rx + ry * ry }
        end
      end
    end
    table.sort(t, aheadNear)
    for i = 1, m do ahead[i] = t[i][1] end
    for i = m + 1, #ahead do ahead[i] = nil end
    aI = 1
  end
  local done = 0
  while done < n and aI <= #ahead and count < AHEAD_MAX do
    local k = ahead[aI]
    aI = aI + 1
    if cache[k] == nil then
      local kx = floor(k / UK)
      local v = loadTile(cz, kx + kox, k - kx * UK + koy)
      if v and isEmpty(v) then aI = #ahead + 1 return done end   -- no room: leave the ring alone
      if v then lastGood = lastKey resident = resident + 1 end
      cache[k] = v
      count = count + 1
      done = done + 1
    end
  end
  return done
end

-- wakeup(): load at most n tiles (2-3 per wakeup measured best on the X20S)
function TL.process(n)
  if set == nil then return 0 end
  if full and os.clock() < retryAt then return 0 end
  if needGC or (resident >= GC_AT and resident - count - kn >= GC_MIN) then
    collectgarbage()
    collectgarbage()   -- second pass frees userdata with finalisers
    needGC = false
    resident = count + kn
  end
  if #queue == 0 then backs, zoomAt = nil, nil return loadAhead(n or 2) end   -- idle: the ring around the screen
  if zoomAt then
    if os.clock() - zoomAt <= ZOOM_S then n = math.max(n or 2, ZOOM_N) else zoomAt = nil end
  end
  local done = 0
  while done < (n or 2) and #queue > 0 do
    local e = table.remove(queue, 1)
    queued[e[4]] = nil
    if cache[e[4]] == nil then
      local v = loadTile(e[1], e[2], e[3])
      if v and isEmpty(v) then
        -- a file that loaded before loads now too: this one is broken, not the memory full
        local g = lastGood and tryLoad(lastGood)
        if g and not isEmpty(g) then
          resident = resident + 1
          v = false
        elseif fulls >= 3 and count == 0 then v = false   -- nothing of ours in memory: not a matter of room
        else
          full, fulls = true, fulls + 1
          if fulls > 1 then retryAt = os.clock() + RETRY_S end
          table.insert(queue, 1, e)
          queued[e[4]] = true
          trim()
          return done
        end
      elseif v then
        lastGood, full, fulls = lastKey, false, 0
        resident = resident + 1
      end
      cache[e[4]] = v
      count = count + 1
      done = done + 1
    end
  end
  if #queue == 0 then backs = nil end   -- the new zoom is complete: the stretched tiles go
  return done
end

-- the kept zoom's tiles to draw under the current one while it loads (nil: none)
function TL.backs() return backs end

function TL.pending() return #queue end
-- The screen's tiles, drawn in one call (1.1.1k). Per tile the map drew through TL.get (a call, the
-- key worked out), two math.floor calls and the adapter's drawBitmap (another call and its clip
-- test): about 55 Lua instructions, 54 tiles on an 800 x 480 map, some 15 % of EdgeTX's per-update
-- limit on every update. Here the key steps by adding, the positions are whole pixels stepped by
-- TILE, the clip test is once per column and the radio's own drawBitmap is called: about 12 per
-- tile. A tile not loaded yet is queued as get() does. px0, py0: the screen position of tile
-- (x0, y0)'s top left corner. Past STOP_PCT of the update's limit the rest of the tiles wait for
-- the next update (as the adapter's text and lines): a heavy update draws less instead of being
-- stopped by EdgeTX ("CPU limit").
local STOP_PCT = 90
-- Returns (1.1.2) "some" (a tile is on the screen), "none" (looked for all of them, the card has none)
-- or nil (not known yet), for the map's "No map tiles here"
function TL.draw(z, x0, y0, x1, y1, px0, py0)
  if z ~= cz or kox == nil then return end
  local some, open = false, false
  local R = OD_RAW
  local raw = R and R.bitmap
  local cl, ct, cr, cb = -100000, -100000, 100000, 100000
  if R and R.clip then cl, ct, cr, cb = R.clip() end
  local usage = getUsage
  local c, q, T = cache, queued, TILE
  local px, iy0 = floor(px0), floor(py0)
  local kcol = (x0 - kox) * UK + (y0 - koy)
  for tx = x0, x1 do
    if usage and usage() >= STOP_PCT then return end
    if px < cr and px + T > cl then
      local k, py = kcol, iy0
      for ty = y0, y1 do
        local v = c[k]
        if v then
          some = true
          if py < cb and py + T > ct then
            if raw then raw(v, px, py) else lcd.drawBitmap(px, py, v) end
          end
        elseif v == nil then
          open = true
          if not q[k] then q[k] = true queue[#queue + 1] = { z, tx, ty, k } qNew = true end
        end
        k, py = k + 1, py + T
      end
    end
    kcol, px = kcol + UK, px + T
  end
  return some and "some" or not open and "none" or nil
end

-- (sims) the smallest and largest key held: must stay within 0 .. 2^24 (exact on EdgeTX's 32-bit Lua)
function TL._keyRange()
  local lo, hi = nil, nil
  for k in pairs(cache) do lo = (lo == nil or k < lo) and k or lo hi = (hi == nil or k > hi) and k or hi end
  return lo, hi
end
-- no room for another tile: the fixed view then takes its next centre with what has loaded
function TL.full() return full end
function TL.cached() return count end

return TL
