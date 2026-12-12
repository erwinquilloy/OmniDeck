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

-- an empty zoom folder doesn't count: it widened the zoom range to levels with no tiles
-- (user 2026-12-12). One listing per folder, once per scan (a few hundred names at most).
local function zoomsIn(path, zs)
  for _, n in ipairs(listDir(path)) do
    local z = tonumber(n)
    if z and z == floor(z) and z >= 1 and z <= 20 and not zs[z] and #listDir(path .. "/" .. n) > 0 then zs[z] = true end
  end
end

-- folder names in a directory, keyed by their lower-case form: map makers differ in capitals
-- ("GOOGLE/Hybrid", "Google/hybrid"), so folders are matched ignoring case
local function lowerNames(path)
  local m = {}
  for _, n in ipairs(listDir(path)) do m[string.lower(n)] = n end
  return m
end

-- every provider/type with at least one zoom folder:
-- { {label=, provider=, type=, minZ=, maxZ=, dirP=, dirT=, dirY=}, ... } (dir*: names as on the card)
function TL.scan()
  local sets = {}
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
      local lo, hi
      for z in pairs(zs) do lo = (lo == nil or z < lo) and z or lo; hi = (hi == nil or z > hi) and z or hi end
      if lo and not seen[p .. t] then
        seen[p .. t] = true
        sets[#sets + 1] = { label = p .. " " .. t, provider = p, type = t, minZ = lo, maxZ = hi,
                            dirP = dirP, dirT = dirT, dirY = dirY }
      end
    end
  end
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
-- one zoom (cz) per table: key x * UK + y (a number: building "z/x/y" strings for every tile on
-- every frame, and parsing them back, was most of the MK3 map page's Lua time; Ethos test43 did the same)
local cache = {}           -- key -> bitmap, or false when the file is missing
local UK = 2097152         -- 2^21: more than the tiles across at zoom 20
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
local kfull = false        -- the kept zoom had finished loading when it was kept
local backs = nil          -- { bitmap, x, y, scale } of the kept zoom's tiles, in current-zoom pixels
-- the window view() saw last, and whether get() queued anything since: when neither changed, view()
-- has nothing to drop or re-sort (most frames). The MK3 map page with a screen full of tiles was at
-- 90-95 % of the Lua limit doing both on every frame
local w0, w1, w2, w3, w4 = nil, nil, nil, nil, nil
local wk0, wk1, wk2, wk3 = nil, nil, nil, nil   -- the keep bounds view() saw last
local qNew = false
local fmtExt = nil         -- extension that worked last; tried first
-- zoom swap (as Yaapu's map, 1.1.0e): the new zoom's tiles are not drawn one by one over the
-- stretched old ones; map.lua keeps the old zoom (or "ZOOM n" when there is none to stretch) until
-- every tile on screen has loaded, then shows the new zoom in one frame. Loading stays 2 per
-- wakeup (EdgeTX decodes at the load). SWAP_MAX_S ends it whatever is left.
local swapZ, swapAt = nil, 0
local SWAP_MAX_S = 5
-- load ahead (see loadAhead): the ring's tile keys, the next one, the window it was built for
local ahead, aI = {}, 1
local a0, a1, a2, a3, a4 = nil, nil, nil, nil, nil

function TL.setSet(s)
  if s ~= set then TL.clear() end
  set = s
end
function TL.active() return set end

function TL.clear()
  -- nil each entry so the GC sees the dropped references before new loads
  for k in pairs(cache) do cache[k] = nil end
  cache, count, queue, queued, fmtExt = {}, 0, {}, {}, nil
  cz, keep, kz0, kn, backs, kfull = nil, nil, nil, 0, nil, false
  w0, qNew = nil, false
  swapZ = nil
  a0 = nil
  needGC = true
end

local function tryLoad(path)
  local ok, bmp = pcall(lcd.loadBitmap, path)
  if ok and bmp ~= nil then return bmp end
  return nil
end

local EXTS = { ".jpg", ".bmp", ".png" }
local function loadTile(z, x, y)
  local p, t = set.provider, set.type
  local dp, dt = set.dirP or p, set.dirT or t
  local base
  if p == "ESRI" then base = string.format("%s%s/%s/%d/%d/%d", ROOT, dp, dt, z, y, x)
  else base = string.format("%s%s/%s/%d/%d/%d", ROOT, dp, dt, z, x, y) end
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
  if p == "GOOGLE" and YAAPU_GOOGLE[t] then
    local yb = string.format("%s%s/%d/%d/s_%d", YAAPU, set.dirY or YAAPU_GOOGLE[t], z, y, x)
    for _, e in ipairs({ ".jpg", ".png" }) do
      local b = tryLoad(yb .. e)
      if b then return b end
    end
  end
  return false
end

-- returns the bitmap, false (no such tile on the card) or nil (not loaded yet)
function TL.get(z, x, y)
  if z ~= cz then
    if cz ~= nil then return nil end   -- view() changes the zoom first; this only starts the first one
    cz = z
  end
  local k = x * UK + y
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
-- and re-orders the queue so tiles nearest the aircraft load first.
-- k0..k3 (optional): the tiles to keep instead of the range and its ring. The main page's minimap
-- passes the map page's window around the same centre, so a visit to the main page doesn't drop
-- the map page's tiles (they were reloaded each time the page cycle came back to the map). Only
-- the minimap's own tiles are queued; the kept ones are no more than the map page already holds.
function TL.view(z, x0, y0, x1, y1, cxT, cyT, k0, k1, k2, k3)
  if cz ~= nil and z ~= cz then
    -- a zoom step: the zoom left becomes the kept one (the one kept before is dropped, unless it is
    -- the zoom now shown: then it is the cache again, no SD reads), and is drawn stretched until
    -- the new zoom has loaded
    local old, oldN, full = cache, count, #queue == 0
    local back = kz0 == z
    if back then cache, count = keep, kn
    else
      cache, count = {}, 0
      if keep then needGC = true end
    end
    -- a second step before the zoom left had loaded (a zoom knob turned on, the auto zoom-out of
    -- several steps): that half-loaded zoom under the new one left holes, the map still blinked
    -- (EdgeTX tester 2026-12-07). The last complete zoom stays the one drawn under it instead
    if not back and not full and keep and kfull and math.abs(z - kz0) <= 3 then
      needGC = true
    else
      keep, kz0, kn, kfull = old, cz, oldN, full
    end
    queue, queued = {}, {}
    -- stretched: only the old tiles over the new view (each one drawn costs Lua on every frame
    -- until the new zoom has loaded); none when going back to the kept zoom, already in memory.
    -- Up to 3 zoom steps either way (800 % .. 12.5 %): the auto zoom-out can drop several at once
    local f, b = 2 ^ (z - kz0), {}
    if not back and f ~= 1 and f <= 8 and f >= 0.125 then
      local sc = floor(100 * f)
      local tf = TILE * f
      local px0, px1, py0, py1 = (x0 - 1) * TILE, (x1 + 2) * TILE, (y0 - 1) * TILE, (y1 + 2) * TILE
      for k, v in pairs(keep) do
        if v then
          local kx = floor(k / UK)
          local bx, by = kx * tf, (k - kx * UK) * tf
          if bx < px1 and bx + tf > px0 and by < py1 and by + tf > py0 then b[#b + 1] = { v, bx, by, sc } end
        end
      end
    end
    backs = #b > 0 and b or nil
    swapZ, swapAt = z, os.clock()
  end
  cz = z
  if k0 == nil then k0, k1, k2, k3 = x0 - 1, y0 - 1, x1 + 1, y1 + 1 end
  local same = w0 == z and w1 == x0 and w2 == y0 and w3 == x1 and w4 == y1
               and wk0 == k0 and wk1 == k1 and wk2 == k2 and wk3 == k3
  if same and not qNew then return end
  w0, w1, w2, w3, w4, qNew = z, x0, y0, x1, y1, false
  wk0, wk1, wk2, wk3 = k0, k1, k2, k3
  if same then order(queue, cxT, cyT) return end   -- only new tiles queued: nothing to drop
  local removed = 0
  for k in pairs(cache) do
    local kx = floor(k / UK)
    local ky = k - kx * UK
    if kx < k0 or kx > k2 or ky < k1 or ky > k3 then
      cache[k] = nil
      removed = removed + 1
    end
  end
  count = count - removed   -- (lost in 1.0.1h: the count only grew)
  local q = {}
  for _, e in ipairs(queue) do
    if e[1] == z and e[2] >= x0 - 1 and e[2] <= x1 + 1 and e[3] >= y0 - 1 and e[3] <= y1 + 1 then q[#q + 1] = e
    else queued[e[4]] = nil end
  end
  order(q, cxT, cyT)
  queue = q
end

-- load ahead (1.1.0g): once every tile on screen has loaded, the ring of one tile around the
-- screen loads too (view() already keeps that ring), so a new row or column scrolling in is there
-- before it shows instead of filling in at the edge. Its own list, not the queue: the queue
-- emptying still means "the screen is complete" (zoom swap), and the screen always goes first.
-- Built once per window (a0..a4); a tile missing on the card is tried once per window.
local function loadAhead(n)
  if w0 == nil or w0 ~= cz then return 0 end
  if a0 ~= w0 or a1 ~= w1 or a2 ~= w2 or a3 ~= w3 or a4 ~= w4 then
    a0, a1, a2, a3, a4 = w0, w1, w2, w3, w4
    local m = 0
    for tx = w1 - 1, w3 + 1 do
      m = m + 1 ahead[m] = tx * UK + (w2 - 1)
      m = m + 1 ahead[m] = tx * UK + (w4 + 1)
    end
    for ty = w2, w4 do
      m = m + 1 ahead[m] = (w1 - 1) * UK + ty
      m = m + 1 ahead[m] = (w3 + 1) * UK + ty
    end
    for i = m + 1, #ahead do ahead[i] = nil end
    aI = 1
  end
  local done = 0
  while done < n and aI <= #ahead do
    local k = ahead[aI]
    aI = aI + 1
    if cache[k] == nil then
      local kx = floor(k / UK)
      cache[k] = loadTile(cz, kx, k - kx * UK)
      count = count + 1
      done = done + 1
    end
  end
  return done
end

-- wakeup(): load at most n tiles (2-3 per wakeup measured best on the X20S)
function TL.process(n)
  if set == nil then return 0 end
  if needGC then
    collectgarbage()
    collectgarbage()   -- second pass frees userdata with finalisers
    needGC = false
  end
  if #queue == 0 then backs, swapZ = nil, nil return loadAhead(n or 2) end
  local done = 0
  while done < (n or 2) and #queue > 0 do
    local e = table.remove(queue, 1)
    queued[e[4]] = nil
    if cache[e[4]] == nil then
      cache[e[4]] = loadTile(e[1], e[2], e[3])
      count = count + 1
      done = done + 1
    end
  end
  if #queue == 0 then backs, swapZ = nil, nil end   -- the new zoom is complete: the stretched tiles go
  return done
end

-- the kept zoom's tiles to draw under the current one while it loads (nil: none)
function TL.backs() return backs end
-- the zoom swap (see SWAP_MAX_S): on while the new zoom's tiles on screen are still loading
function TL.swapping()
  if swapZ == nil then return false end
  if swapZ ~= cz or os.clock() - swapAt > SWAP_MAX_S then swapZ, backs = nil, nil return false end
  return true
end

function TL.pending() return #queue end
function TL.cached() return count end

return TL
