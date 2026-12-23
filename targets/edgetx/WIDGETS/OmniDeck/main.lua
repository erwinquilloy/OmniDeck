--[[
  OmniDeck for EdgeTX colour radios (RadioMaster TX16S MK2 480x272, MK3 800x480, ...).
  Avionics + moving map for ArduPilot (FrSky passthrough over CRSF/ELRS, S.Port,
  F.Port, mLRS), INAV and Betaflight (the radio's telemetry sensors).

  Same pages and telemetry as the Ethos widget: the shared files (ui.lua and the
  modules it loads) run on etx.lua, which gives them the Ethos-style calls.

  Use it full screen: add it to a one-zone layout, then long-press it and pick
  "Full screen". Tap or press ENTER to change page; the wheel zooms the map and
  scrolls the messages. Long-press RTN to leave full screen.

  EdgeTX stops a widget that runs more than about 20,000 Lua instructions in one
  call, so telemetry reading is capped per call and the work is spread out.
]]

local ROOT = "/WIDGETS/OmniDeck/"

-- Old compiled copies (1.1.1n). EdgeTX keeps a compiled .luac next to each .lua and uses it unless
-- the .lua's file date is newer (an equal date keeps the .luac); it never deletes one. After an
-- update whose files are not newer (going back to an older build, a copy that kept old dates) the
-- old code ran: "delete the .luac files after updating". Now a package carries build.txt (its build,
-- written by tools/build_edgetx.py, which also sets BUILD below and dates every file at the build),
-- and OmniDeck notes in compiled.txt which build its .luac files belong to. At the first start of
-- another build it deletes its .luac files (del(), EdgeTX 2.9 and later) and EdgeTX compiles the new
-- ones; every later start only reads the two short files. Strings via string.*: EdgeTX 2.9 strings
-- have no methods.
local BUILD = "dev"
local function readLine(path)
  local f = io.open(path, "r")
  if not f then return nil end
  local ok, s = pcall(io.read, f, 80)
  io.close(f)
  if not ok or type(s) ~= "string" then return nil end
  return string.match(s, "^[^\r\n]*")
end
-- the .luac files in a folder (only those starting with prefix, when given), keep excepted
local function delLuac(path, prefix, keep)
  for _, p in ipairs({ path, string.sub(path, 1, -2) }) do   -- dir() with and without the "/"
    local names = {}
    local ok = pcall(function() for name in dir(p) do names[#names + 1] = name end end)
    if ok and #names > 0 then
      local n = 0
      for _, name in ipairs(names) do
        if string.sub(name, -5) == ".luac" and name ~= keep
           and (prefix == nil or string.sub(name, 1, #prefix) == prefix) then
          if del(path .. name) == 0 then n = n + 1 end
        end
      end
      return n
    end
  end
  return 0
end
-- true: this main.lua is not the one shipped (an older compiled main ran), so a restart is needed
local function selfClean()
  if not (dir and del) then return false end                       -- EdgeTX 2.9 and later
  local shipped = readLine(ROOT .. "build.txt")
  if shipped == nil or shipped == "" then return false end        -- not from a package
  if readLine(ROOT .. "compiled.txt") == shipped then return false end   -- this build is clean
  -- this main.lua is the shipped one: EdgeTX has just compiled it from the new text, keep that
  local fresh = shipped == BUILD
  delLuac(ROOT, nil, fresh and "main.luac" or nil)
  delLuac("/SCRIPTS/TOOLS/", "OmniDeck", nil)
  local f = io.open(ROOT .. "compiled.txt", "w")
  if f then io.write(f, shipped) io.close(f) end
  return not fresh
end
if selfClean() then
  -- an older main.lua ran (its compiled copy was not older than the new text): all compiled files
  -- are gone now, so the next start runs the new build. Until then a note, not old code on new files
  return { name = "OmniDeck", options = { { "Page", VALUE, 0, 0, 7 } },
           create = function(zone) return { zone = zone } end, update = function() end,
           refresh = function() lcd.drawText(8, 8, "OmniDeck updated: restart the radio", 0) end }
end

local E = loadScript(ROOT .. "etx.lua", OD_DEBUGLOAD and "T" or "bt")()
local UI = E.loadfile("ui.lua")()

-- Settings come from SYS > Tools > OmniDeck Setup (cfg.lua, one file per model), by name;
-- widget options were bare numbers and only 5 before EdgeTX 2.11. No options here any more.
local CFG = loadScript(ROOT .. "cfg.lua")()
-- One option per widget instance (as Yaapu's screen option): the page this OmniDeck shows, so
-- several telemetry screens can each show a different one. Everything else is in OmniDeck Setup.
-- 0 = the Start page from OmniDeck Setup, 1 Main, 2 Map, 3 Messages, 4 Flight summary, 5 Sensor check,
-- 6 Params, 7 Tools
local options = { { "Page", VALUE, 0, 0, 7 } }
-- queued CRSF frames are read after drawing until this much of the Lua limit is used: one
-- frame costs a few percent, the simulator's 88 % margin must hold
local DRAIN_PCT = 75
-- mLRS bridge frames are read before drawing only if they leave room for it under this (see refresh)
local PRE_FIT_PCT = 85
-- past this much an update that carries a load of its own draws the background only (see refresh)
local SKIP_PCT = 65
local function fixedPage(opt)
  local p = opt and opt.Page
  return (type(p) == "number" and p >= 1 and p <= 7) and p or nil
end

local function apply(w, why)
  local v = CFG.read()
  for k, val in pairs(v) do
    if k ~= "voice" then w[k] = val end
  end
  -- voice: the pack named in the file ("" = off; no file = the first pack, see cfg.lua)
  w.voice = (v.voice ~= "" and v.voice) or "off"
  UI.AU.setVoice(w.voice)
  -- zoom control: an Ethos-style source (value()) over the radio's getValue()
  local zs = v.zoomSrc
  if zs ~= nil and zs ~= "" then
    w.zoomSource = { name = function() return zs end, value = function() return getValue(zs) end }
  else
    w.zoomSource = nil
  end
  UI.AU.setBeep(w.beep)
  -- map tiles (OmniDeck Setup): "*" = the first set found on the card, "" = off, else that set.
  -- The card is scanned at create() and update() (calls of their own, with their own Lua limit);
  -- the re-read inside a screen update (1.1.1l) takes the sets found then: the scan cost about 8 %
  -- of that update's limit, the update after a pause that already carries the most
  if v.tileSet == "*" then
    local sets = (why == "create" or why == "update") and UI.scanTiles() or UI.tileSetList()
    w.tileSet = sets[1] and sets[1].label or ""
  else
    w.tileSet = v.tileSet or ""
  end
end

local function create(zone, opt)
  local w = UI.create()
  w.zone = zone
  apply(w, "create")
  UI.AU.greetNow()   -- the welcome now, with the voice just loaded (see audio.lua)
  w.homePage = fixedPage(opt)   -- arming / the summary timeout return here (nil = main)
  w.page = w.homePage or w.startPage or 1
  w.lastRefresh = getTime()
  -- OpenTX: the start page once with drawing off (etx.lua L.warmup), so its first real update
  -- does not also measure every text
  if E.lcd.warmup then
    E.lcd.setWindow(LCD_W, LCD_H)
    E.lcd.warmup(function() UI.paint(w) end)
  end
  return w
end

local function update(w, opt)
  apply(w, "update")
  local p = fixedPage(opt)
  w.homePage = p
  if p then w.page = p end
end

local function background(w)
  E.tick()
  UI.wakeup(w)
end

-- EdgeTX events -> the Ethos-style events ui.lua expects
-- TX16S MK3 (2026-11-27): one short press on PARAMS - / + stepped twice and BACK went back twice.
-- A tap can arrive as FIRST, BREAK and then TAP; the TAP after the BREAK was taken as a second
-- press. A TAP within TAP_AFTER_BREAK ticks of a BREAK is now that same touch: it acts only when
-- nothing in that touch acted yet. The MK3's BREAK can look like a drag, so on the main and map
-- pages (which act on the lift) the TAP is the tap; on PARAMS (acts on the press) it is dropped.
-- A press within PRESS_GAP ticks of the previous one is a bounce: that whole touch is left out.
local TAP_AFTER_BREAK, PRESS_GAP = 50, 8   -- 10 ms ticks: a second press within 80 ms is a bounce
local function pressOk(w)
  local now = getTime()
  if w.pressAt and now - w.pressAt < PRESS_GAP then w.touchSkip = true return false end
  w.pressAt, w.touchSkip = now, false
  return true
end
local function event(w, evt, touch)
  if evt == nil or evt == 0 then return end
  if touch and EVT_TOUCH_FIRST and evt == EVT_TOUCH_FIRST then
    w.touchOpen, w.breakAt, w.tapN0, w.slid = true, nil, w.tapN or 0, false
    w.firstX, w.firstY = touch.x, touch.y
    if pressOk(w) then UI.event(w, E.EVT_TOUCH, E.TOUCH_START, touch.x, touch.y) end
  elseif touch and EVT_TOUCH_SLIDE and evt == EVT_TOUCH_SLIDE then
    -- a slide whose FIRST was lost opens the touch where the finger is now, so a drag stays a drag
    if not w.touchOpen then
      w.touchOpen, w.breakAt, w.tapN0, w.slid = true, nil, w.tapN or 0, false
      w.firstX, w.firstY = touch.x, touch.y
      if pressOk(w) then UI.event(w, E.EVT_TOUCH, E.TOUCH_START, touch.x, touch.y) end
      return
    end
    w.slid = true
    if not w.touchSkip then UI.event(w, E.EVT_TOUCH, E.TOUCH_MOVE, touch.x, touch.y) end
  elseif touch and EVT_TOUCH_BREAK and evt == EVT_TOUCH_BREAK then
    -- EdgeTX hands a widget one event per update, so on the heavy main and map pages the FIRST
    -- can be lost. A lift on its own is then the whole tap: a press a little long or not quite
    -- still ends with BREAK and no TAP, and was lost - the "tap twice" on the TX16S MK3 (user
    -- 2026-12-06). A TAP right after it is the same touch (breakAt / tapN0 below).
    if not w.touchOpen then
      w.tapN0, w.breakAt = w.tapN or 0, getTime()
      if pressOk(w) then
        UI.event(w, E.EVT_TOUCH, E.TOUCH_START, touch.x, touch.y)
        UI.event(w, E.EVT_TOUCH, E.TOUCH_END, touch.x, touch.y)
      end
      return
    end
    w.touchOpen, w.breakAt = false, getTime()
    -- no SLIDE since the FIRST: not a drag, whatever the lift's position says (the MK3's BREAK
    -- can land away from the press), so it lifts where it pressed
    local x, y = touch.x, touch.y
    if not w.slid and w.firstX then x, y = w.firstX, w.firstY end
    if not w.touchSkip then UI.event(w, E.EVT_TOUCH, E.TOUCH_END, x, y) end
  elseif touch and EVT_TOUCH_TAP and evt == EVT_TOUCH_TAP then
    -- a quick tap ends with TAP, not BREAK, on the radio (TX16S MK2 tester: pages did not change).
    -- After a FIRST already seen it is only the lift (pages that act on the press would act twice);
    -- right after a BREAK it is the same touch again (TX16S MK3): it acts only if nothing did yet
    if w.breakAt and getTime() - w.breakAt < TAP_AFTER_BREAK then
      w.breakAt = nil
      if w.touchSkip or (w.tapN or 0) ~= w.tapN0 then return end   -- this touch acted already
      UI.event(w, E.EVT_TOUCH, E.TOUCH_START, touch.x, touch.y)
      UI.event(w, E.EVT_TOUCH, E.TOUCH_END, touch.x, touch.y)
      return
    end
    local open = w.touchOpen
    w.touchOpen, w.breakAt = false, nil
    if not open and not pressOk(w) then return end
    if w.touchSkip then return end
    if not open then UI.event(w, E.EVT_TOUCH, E.TOUCH_START, touch.x, touch.y) end
    UI.event(w, E.EVT_TOUCH, E.TOUCH_END, touch.x, touch.y)
  elseif evt == EVT_VIRTUAL_ENTER then
    UI.event(w, E.EVT_KEY, E.KEY_ENTER_BREAK)
  elseif evt == EVT_VIRTUAL_NEXT then
    UI.event(w, E.EVT_KEY, E.KEY_ROTARY_RIGHT)
  elseif evt == EVT_VIRTUAL_PREV then
    UI.event(w, E.EVT_KEY, E.KEY_ROTARY_LEFT)
  elseif EVT_VIRTUAL_EXIT and evt == EVT_VIRTUAL_EXIT then
    -- short RTN (long RTN leaves full screen): the page before; PARAMS and TOOLS use it themselves
    UI.event(w, E.EVT_KEY, E.KEY_RTN_BREAK)
  end
end

-- Page switch (OmniDeck Setup): works outside full screen too, where EdgeTX sends no touch or
-- keys. "Next page": each move to the up position (or press of a momentary switch).
-- "Position picks page": up Main, middle Map, down Messages.
-- "Up previous, down next" (user 2026-11-27, 3-position switch): each flip to up goes one page
-- back, each flip to down one page on; the middle does nothing and the page stays where it is.
local function pageSwitch(w)
  local sw = w.pageSwitch
  if sw == nil or sw == "" then return end
  local v = getValue(sw)
  if type(v) ~= "number" then return end
  if w.pageSwMode == 2 then
    local pos = (v < -300 and 1) or (v > 300 and 3) or 2
    if w.swLast3 ~= nil and pos ~= w.swLast3 then
      if pos == 1 then UI.prevPage(w) elseif pos == 3 then UI.nextPage(w) end
    end
    w.swLast3 = pos
  elseif w.pageSwMode == 1 then
    local pos = (v < -300 and 1) or (v > 300 and 3) or 2
    if pos ~= w.swLastPos then w.swLastPos = pos w.page = pos end
  else
    local up = v > 300
    if w.swLastUp ~= nil and up and not w.swLastUp then UI.nextPage(w) end
    w.swLastUp = up
  end
end

local SUM_PAGE, SUM_ZONE_TICKS = 4, 1500   -- page 4 = flight summary; 1500 x 10 ms = 15 s

local function refresh(w, evt, touch)
  -- back on screen after a pause (e.g. from OmniDeck Setup): read the settings again
  local now = getTime()
  local reread = now - (w.lastRefresh or now) > 100
  if reread then apply(w, "re-read") end
  w.lastRefresh = now
  -- full screen gets events; in a layout zone it shows the minimap only
  local zw, zh = w.zone.w, w.zone.h
  if evt ~= nil then zw, zh = LCD_W, LCD_H end
  E.lcd.setWindow(zw, zh)
  E.tick()
  E.countUpdate()
  -- CRSF frames per update: their values are collected (newest per kind) and decoded once, so a
  -- frame costs little. A TX16S MK2 updates about 8 times a second and ArduPilot over ELRS sends
  -- about 22 frames a second (page-5 link stats, 2026-11-03): 3 per update to keep up, more to
  -- catch up. The main page is the heaviest to draw, so it takes fewer.
  -- OpenTX has half EdgeTX's budget and no catch-up after drawing (no getUsage): there one CRSF
  -- frame per update, from a queue that keeps only the newest few (etx.lua), so the values shown
  -- stay current instead of falling behind.
  E.OD_MAX_CRSF = E.OD_OTX and 1 or ((w.page == 1) and 2 or 10)
  -- S.Port: one value per frame, about 60 a second. OpenTX: 5 per update from a queue that keeps
  -- the newest 16 (etx.lua); each kind repeats, so a dropped old value is soon sent again
  E.OD_MAX_SPORT = E.OD_OTX and 5 or ((w.page == 1) and 6 or 10)
  -- the update after a pause (back from a menu or another screen, the first ones after a start):
  -- the telemetry queued meanwhile was read here, up to 10 frames before drawing, on top of the
  -- settings read; with the page drawn that update reached 112-117 % of EdgeTX's Lua limit (sim),
  -- "CPU limit" on the MK3 (measured there: 91 % with no map tiles). One frame before
  -- drawing then; the rest is read after drawing, within what is left (T.drainCrsf), and next update
  if reread and not E.OD_OTX then E.OD_MAX_CRSF, E.OD_MAX_SPORT = 1, 2 end
  -- (1.1.1o) mLRS bridge frames are read before drawing only up to here (telem.lua bridgePop): the
  -- limit less what drawing this page cost lately, and some room for the rest of the update
  E.OD_PRE_MAX = getUsage and not E.OD_OTX and math.max(15, PRE_FIT_PCT - ((w.drawCost or {})[w.page] or 0)) or nil
  -- OpenTX: an update that has just read the settings again, or the first one on a new page,
  -- skips this telemetry read: those updates carry extra work of their own (the settings file,
  -- the new page's first layout), and the values are a fraction of a second older for once
  local newPage = w.page ~= w.lastPage
  w.lastPage = w.page
  if not ((reread or newPage) and E.OD_OTX) then UI.wakeup(w) end
  -- outside full screen EdgeTX sends no touch or keys, so the flight summary (opened on disarm)
  -- could never be closed there: it goes back to the main page after SUM_ZONE_TICKS
  if evt == nil and w.page == SUM_PAGE then
    w.sumSince = w.sumSince or now
    if now - w.sumSince > SUM_ZONE_TICKS then w.page = w.homePage or 1 w.sumSince = nil end
  else
    w.sumSince = nil
  end
  pageSwitch(w)
  event(w, evt, touch)
  -- (1.1.1l) the update after a pause (back from a menu or another screen, the first ones after a
  -- start) and the one that finds another model draw nothing: they carry the settings read, the
  -- model reset and what queued meanwhile, and drawn as well they reached EdgeTX's Lua limit ("CPU
  -- limit": 91 % on the MK3 with no map tiles; sim up to 117 %). The next update draws, about a
  -- tenth of a second later
  -- ... and so does the update that loaded a large module (params.lua for the mission download or
  -- the PARAMS page, tools.lua, medit.lua): running the file took half of the limit (MK3)
  local loaded = UI.takeLoaded and UI.takeLoaded()
  local skip = (reread or w.skipPaint or loaded) and not E.OD_OTX
  w.skipPaint = nil
  -- (1.1.1p) they draw now as far as the limit allows (the page ends at 90 %, etx.lua STARVE_PCT): with
  -- nothing drawn EdgeTX's wallpaper flashed when the aircraft connected and when TOOLS was opened (TX16S)
  if skip and getUsage and getUsage() >= SKIP_PCT then
    UI.blank()
  else
    local before, p = getUsage and getUsage() or 0, w.page
    UI.paint(w)
    if getUsage and not E.OD_OTX then
      -- (1.1.1o) what drawing this page costs on this radio, for OD_PRE_MAX above: the most lately,
      -- one less with every update (not while the page is cut short: it would have cost more)
      local cost = w.drawCost or {}
      w.drawCost = cost
      cost[p] = math.max(getUsage() - before, (cost[p] or 0) - (E.lcd.starved() and 0 or 1))
    end
  end
  -- then catch up on queued telemetry with what is left of this update's Lua budget
  if w.linkMode ~= UI.T.LINK_SPORT then UI.T.drainCrsf(DRAIN_PCT, 12) end
end

return { name = "OmniDeck", options = options, create = create, update = update,
         background = background, refresh = refresh }
