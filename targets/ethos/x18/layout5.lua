--[[
  OmniDeck main page, Layout 5 "LRS" (OmniDeck Setup "Main page layout"). Loaded by ui.lua the
  first time LRS is shown, so the other layouts carry none of it.

  The OG top bar and message line. Top left the OG attitude indicator (its speed ladder: airspeed,
  or groundspeed without an airspeed sensor). Under the speed pointer the GS and WS boxes (WS: wind
  speed and direction, ArduPilot), under the altitude pointer MSL, VARIO bottom centre: one size
  for all four, filling the space down to the HUD's edge, in a font smaller than the pointers'.
  Top right the OG top-right panel. Under them four columns:
    RSSI / LQ / PWR | HOME / DIST (flown) / REM | CURRENT / EFF / TIME | GPS position, battery,
    capacity left
  REM: flight time left before the reserve (Setup "REM reserve"), at this flight's average burn
  (mAh used / flight time); with GPS, less what flying home takes at this flight's average ground
  speed. TIME: flight time. Both minutes:seconds (123:45 past 99 minutes).

  Ethos: the fixed layer (panels, labels, bar outlines) is drawn live each update (EdgeTX uses
  a bitmap). Values are made into text only when they change.
]]

local L = {}
local X   -- ui.lua's helpers (L.init)
local I = math.floor
local function R(v) v = math.floor(v + 0.5) if v ~= v or v == math.huge or v == -math.huge then return 0 end return v end

local APP = lcd.RGB(8, 8, 8)          -- between the panels
local BG = lcd.RGB(30, 30, 30)         -- panels
-- labels, units and frames well below the readings' white (MomoBrut, TX16S 2026-12-16)
local EDGE = lcd.RGB(62, 62, 62)       -- panel borders
local LABEL = lcd.RGB(135, 135, 135)
local UNIT = lcd.RGB(180, 180, 180)    -- units, box tags, battery notes: a step up from the labels
local TXT = lcd.RGB(255, 255, 255)
local BAR_BG = lcd.RGB(0, 0, 0)
local OUTLINE = lcd.RGB(255, 255, 255)
local BOX = lcd.RGB(0, 0, 0)
local GREEN = lcd.RGB(80, 230, 110)
local AMBER = lcd.RGB(255, 185, 40)
local BLUE = lcd.RGB(80, 200, 255)
local RED = lcd.RGB(255, 80, 80)
local FILL_OK, FILL_WARN, FILL_BAD = lcd.RGB(35, 140, 60), lcd.RGB(190, 130, 10), lcd.RGB(190, 40, 40)
local GAP = 3

function L.init(ctx) X = ctx end

local function textSize(font, t)
  lcd.font(font)
  return lcd.getTextSize(t)
end

-- cells: 1..3 column 1, 4..5 + 8 (REM) column 2, 6..7 + 9 (TIME) column 3
local LABELS = { "RSSI", "LQ", "PWR", "HOME", "DIST", "CURR", "EFF", "REM", "TIME" }
local COLS = { 1, 1, 1, 2, 2, 3, 3, 2, 3 }
local ROW = { 1, 2, 3, 1, 2, 1, 2, 3, 3 }
local UNITS = { "dBm", "%", "mW", "km", "km", "A", "mAh/km", "", "" }   -- each cell's widest unit
local SAMPLE = { "-99", "9.99", "99.9" }      -- a typical reading of each column (wider ones step down)
-- Ethos's fonts, smallest first (its font ids are not in size order); FONT_XXL where the firmware
-- has it. Readings go no smaller than FONT_S (the third), stepping down by this list.
local ALL = {}
for _, f in ipairs({ FONT_XXS, FONT_XS, FONT_S, FONT_STD, FONT_L, FONT_XL, FONT_XXL }) do
  if f then ALL[#ALL + 1] = f end
end
local RANK = {}
for i, f in ipairs(ALL) do RANK[f] = i end
local SIZES = {}
for i = 3, #ALL do SIZES[#SIZES + 1] = ALL[i] end
local function smaller(f) local r = RANK[f] return r and r > 3 and ALL[r - 1] or nil end
-- Ethos's text height is close to the glyphs (EdgeTX's line box is about twice the digits)
local DIG = 0.68
local function digitH(font) local _, h = textSize(font, "0") return h * DIG end
-- hud.lua's tight pointer box for a text height: the digits and about 5 px above and below, as EdgeTX
local function tightH(th) return math.floor(th * DIG) + 11 end
-- EdgeTX's sizes on the same screen: each part gets the Ethos font whose digits, measured on this
-- radio, come nearest to EdgeTX's digit height (px at 320 and 480 lines high, in between by the
-- height), so the LRS screen looks the same on both (2026-12-17: Ethos had fixed font classes,
-- 28 % smaller readings than the MK3 at 800x480 and larger than the TX15 at 480x320)
local function want(H, at320, at480)
  return at320 + (at480 - at320) * (math.min(480, math.max(320, H)) - 320) / 160
end
local function nearest(px, ok)
  local best, bd
  for _, f in ipairs(ALL) do
    if not ok or ok(f) then
      local d = math.abs(digitH(f) - px)
      if not bd or d < bd - 0.01 then best, bd = f, d end   -- a tie keeps the smaller
    end
  end
  return best
end

-- geometry, once per screen size
local geo = {}
local function geometry(W, H)
  local key = W * 10000 + H
  local g = geo[key]
  if g then return g end
  g = {}
  g.barH, g.msgH = R(H * 0.09), R(H * 0.075)
  g.bodyY = g.barH
  g.bodyH = H - g.barH - g.msgH
  g.hudW = R(W * 0.65)
  g.hudH = R(g.bodyH * 0.60)
  g.rx = g.hudW + GAP
  g.rw = W - g.rx
  g.mapH = R(g.bodyH * 0.475)
  g.refW = R(W * 0.56)
  g.bottom = H - g.msgH
  local _, fMid = X.fontFor(H)
  g.fMsg = fMid
  local fLbl = nearest(want(H, 9, 13))
  g.fLbl = fLbl
  g.fUnit = nearest(want(H, 7, 13))
  g.pad = H >= 400 and 8 or 4
  g.cp = H >= 400 and 4 or 3      -- inside the sensor cells: tight, so the readings can be larger
  local _, lh = textSize(fLbl, "A")
  local _, uh = textSize(g.fUnit, "A")
  g.lh, g.uh = lh, uh
  -- the unit sits under its label: on the smaller screens the measured line height is well past the
  -- glyphs (MK2: a gap of about a label's height, and Wh/km ran onto the panel's border), so the
  -- unit comes up by part of it and the pair is centred as one
  g.ov = H >= 400 and 0 or I(lh * 0.38)

  -- columns under the HUD: 1, 2, 3 end with it, and the battery panel starts where the top-right
  -- panel does (no strip between them)
  g.ty = g.bodyY + g.hudH + GAP
  local e1, e2, e3 = R(W * 0.195), R(W * 0.42), g.hudW
  g.colX = { 0, e1 + GAP, e2 + GAP }
  g.colR = { e1, e2, e3 }
  g.x4 = e3 + GAP
  local rowH = (g.bottom - g.ty) / 3
  g.py = g.bodyY + g.mapH + GAP
  g.ph = g.bottom - g.py

  -- one font for the readings (and the HUD's speed / altitude pointers): the largest whose digits
  -- fit a row and whose typical reading fits beside the column's label on this radio's own fonts
  -- (measured here: the simulator's stand-in fonts are narrower). A reading wider than its cell
  -- (-110 dBm, 12.45 km) steps down a size by itself (cellFont).
  local need = { 0, 0, 0 }
  for i = 1, 9 do
    local c = COLS[i]
    need[c] = math.max(need[c], (textSize(fLbl, LABELS[i])))
  end
  need[3] = math.max(need[3], (textSize(g.fUnit, "mAh/km")))
  local fv = nearest(want(H, 17, 32), function(f)
    if RANK[f] < 3 or digitH(f) > rowH - 6 then return false end
    for c = 1, 3 do
      if (textSize(f, SAMPLE[c])) > g.colR[c] - g.colX[c] - need[c] - 2 * g.cp - 4 then return false end
    end
    return true
  end) or FONT_S
  g.fVal = fv
  local _, vh = textSize(fv, "0")
  g.vh = vh
  g.lineH = {}
  for _, f in ipairs(SIZES) do local _, h = textSize(f, "0") g.lineH[f] = h end

  g.cell = {}
  for i = 1, 9 do
    local c = COLS[i]
    local cy = g.ty + (ROW[i] - 0.5) * rowH
    g.cell[i] = { x = g.colX[c] + g.cp, right = g.colR[c] - g.cp, cy = cy, valY = I(cy - vh / 2),
                  maxW = g.colR[c] - g.colX[c] - math.max((textSize(fLbl, LABELS[i])), (textSize(g.fUnit, UNITS[i]))) - 2 * g.cp - 4,
                  lblY = I(cy - (lh + uh - g.ov) / 2), unitY = I(cy - (lh + uh - g.ov) / 2) + lh - g.ov }
    if i >= 8 then g.cell[i].lblY = I(cy - lh / 2) end   -- no unit line
  end

  -- battery panel: bar on the left, reading on the right with its unit under it. The bar's size
  -- comes from the screen alone (EdgeTX: its frame is in a bitmap made by the sim, and a width
  -- worked out from text sizes came out wider on the radio than in that picture, MK2)
  -- the bars and LAT / LON start at the panel's padding; the bar leaves a gap before the readings
  -- (MK3 2026-12-16: 3.75V at XL touched the bar when they started further in). A reading still too
  -- wide for the space right of the bar steps down a size (barRow)
  g.bx = g.x4 + g.pad
  g.bright = W - g.pad
  g.bw = R(W * 0.16)
  g.bvalW = g.bright - (g.bx + g.bw) - (H >= 400 and 10 or 6)
  -- the position on top of it: LAT and LON
  -- a side note, not a reading: the labels' size
  local gf = nearest(want(H, 9, 13))
  g.fGps = gf
  local _, gh = textSize(gf, "0")
  -- LAT / LON take the same share of the panel on every screen (27 %, as on the 800x480 MK3, where
  -- the fixed two lines fitted); the rows are spaced by their digits, not EdgeTX's taller line box,
  -- and the battery rows get the rest (MK2 2026-12-16: the bars were cramped at 480x272)
  local gpsH = R(g.ph * 0.27)
  g.gps = { y1 = I(g.py + gpsH * 0.30 - gh / 2), y2 = I(g.py + gpsH * 0.72 - gh / 2), lblDy = I((gh - uh) / 2) }
  g.gpsLine = g.py + gpsH
  -- the home arrow, left of LAT / LON: as large as the cell allows. It turns, so it is sized to the
  -- largest circle that fits between the panel's top, the line under the position and the labels'
  -- space (sized by the widest longitude), with the same margin all round; LAT / LON sit centred
  -- between it and the numbers; nothing else moves or changes size. Too little room: no arrow.
  local m = H >= 400 and 5 or 3   -- clear of the panel's border and the line, at any heading
  local valW = math.max((textSize(gf, "S 00.000000")), (textSize(gf, "W 000.000000")))
  local lblW = (textSize(g.fUnit, "LAT"))
  local room = g.bright - valW - lblW - 6 - g.bx
  local d = math.min(gpsH - 2 - 2 * m, room - m)   -- inside the 1 px border and the line
  g.lx = g.bx
  g.house = nil
  if d >= 12 then
    -- a house icon left of the arrow, 0.6 of the arrow's size: the arrow keeps its size and moves right,
    -- the house takes its width from the space beside LAT / LON (at least 4 px / 8 px left each side);
    -- too little room: no house
    local gap, minG = H >= 400 and 5 or 3, H >= 400 and 8 or 4
    local numL = g.bright - valW
    local hs = math.min(I(d * 0.6), I(numL - (g.bx + d) - lblW - gap - 2 * minG))
    local ax = g.bx
    if hs >= 8 then
      g.house = { x = g.bx, y = I(g.py + gpsH / 2 - hs / 2), s = hs, w = H >= 400 and 2 or 1 }
      ax = g.bx + hs + gap
    end
    g.home = { cx = ax + d / 2, cy = g.py + gpsH / 2, r = d / 2 }
    -- LAT / LON centred between the arrow's circle and the widest position, the same gap each side
    local arrowR = ax + d
    g.lx = I(arrowR + (numL - arrowR - lblW) / 2)
  end
  local top = g.gpsLine + 3
  local brow = (g.bottom - top - 2) / 2
  g.bh = math.min(R(H * 0.085), I(brow) - 6)
  g.bar = {}
  for i = 1, 2 do
    local cy = top + (i - 0.5) * brow
    g.bar[i] = { y = I(cy - g.bh / 2), valY = I(cy - (vh + uh) / 2), subY = I(cy - (vh + uh) / 2) + vh - 1 }
  end

  -- the HUD's boxes: GS and WS stacked under the speed pointer, MSL under the altitude pointer,
  -- VARIO bottom centre; one size for all, from the space between the pointer's bottom and the
  -- HUD's bottom edge. The pointer's place is worked out as hud.lua does (hudLayout, vtape) for
  -- the reference height passed to it (g.refH). Their font: the largest below the pointer's whose
  -- digits fit the box; the box as wide as its widest text (GS 188, WS + arrow + 99, MSL 2340).
  g.refH = g.bodyH
  local med = g.refH >= 240
  local headH = math.max(18, math.floor(g.refH * 0.08))
  local varW = med and 8 or 6
  local boxFont = g.fVal                     -- the pointers: the readings' size (hud.lua boxF)
  local _, pbh = textSize(boxFont, "000")
  pbh = tightH(pbh) - 6                      -- + 6 below: hud.lua's tight box
  local hudTop, hudBot = g.bodyY, g.bodyY + g.hudH
  local tapeH = g.hudH - headH - 22
  local pBottom = hudTop + headH + 16 + tapeH / 2 + (pbh + 6) / 2
  local top = I(pBottom) + 2
  g.tagH = math.max(10, I((hudBot - 2 - top - 2) / 2))
  g.slot = { top, top + g.tagH + 2 }
  g.fTagL = g.fUnit
  local fTag = nearest(want(H, 12, 24), function(f)
    return RANK[f] >= 3 and RANK[f] < RANK[boxFont] and digitH(f) <= g.tagH - 4
  end) or FONT_S
  g.fTag = fTag
  local _, tvh = textSize(fTag, "0")
  local _, tlh = textSize(g.fTagL, "A")
  g.tagVY, g.tagLY = I((g.tagH - tvh) / 2), I((g.tagH - tlh) / 2)
  g.arrow = math.max(4, I(g.tagH * 0.32))
  local function need(label, sample, extra)
    return (textSize(g.fTagL, label)) + (textSize(fTag, sample)) + 14 + (extra or 0)
  end
  g.tagW = math.max(need("GS", "188"), need("WS", "99", 2 * g.arrow + 6), need("M", "2340"))
  g.arrowDX = (textSize(g.fTagL, "WS")) + 8 + g.arrow
  g.mslX = g.hudW - varW - 1 - g.tagW      -- right edge on the altitude pointer's
  g.tVS = { w = need("V", "+00.0"), y = g.slot[2], label = "V" }
  g.tVS.x = I((g.hudW - g.tVS.w) / 2)
  geo[key] = g
  return g
end

local function panel(x, y, w, h)
  lcd.color(EDGE)
  lcd.drawFilledRectangle(x, y, w, h)
  lcd.color(BG)
  lcd.drawFilledRectangle(x + 1, y + 1, w - 2, h - 2)
end

local function drawFixed(W, H)
  local g = geometry(W, H)
  lcd.color(APP)
  lcd.drawFilledRectangle(0, I(g.py), W, I(g.ph))
  -- three full-height columns; the battery panel from under the map
  for c = 1, 3 do panel(g.colX[c], g.ty, g.colR[c] - g.colX[c], g.bottom - g.ty) end
  panel(g.x4, g.py, W - g.x4, g.ph)
  lcd.font(g.fLbl)
  lcd.color(LABEL)
  for i = 1, 9 do lcd.drawText(g.cell[i].x, g.cell[i].lblY, LABELS[i]) end
  lcd.font(g.fUnit)
  lcd.drawText(g.lx, g.gps.y1 + g.gps.lblDy, "LAT")
  lcd.drawText(g.lx, g.gps.y2 + g.gps.lblDy, "LON")
  lcd.color(EDGE)
  lcd.drawFilledRectangle(g.x4 + 3, g.gpsLine, W - g.x4 - 6, 1)
  for i = 1, 2 do
    local b = g.bar[i]
    lcd.color(BAR_BG)
    lcd.drawFilledRectangle(g.bx, b.y, g.bw, g.bh)
    lcd.color(OUTLINE)
    lcd.drawRectangle(g.bx, b.y, g.bw, g.bh)
  end
end
L.drawFixed = drawFixed

local function fixedBitmap(W, H) return nil end

-- text cache: remade only when the raw value changes
local cache = {}
for i = 1, 9 do cache[i] = { raw = false, v = "--", u = "" } end
local tags = {}
for i = 1, 4 do tags[i] = { raw = false, v = "--" } end
local barC = { { raw = false }, { raw = false } }   -- false: the first nil reading still makes its text

-- "1.24km" -> "1.24", "km"
local function split(t)
  local n, u = string.match(t, "^(%-?[%d%.]+)(.*)$")
  if n then return n, u end
  return t, ""
end
local function clamp(v) if v < 0 then return 0 elseif v > 1 then return 1 end return v end
local function fillCol(f) return f > 0.5 and FILL_OK or (f > 0.25 and FILL_WARN or FILL_BAD) end

-- one reading: the value on the right, its unit under the label. The readings' font, or (text too
-- wide for the cell) the largest smaller one that fits; worked out when the text changes
local function cell(g, i, col)
  local r, c = g.cell[i], cache[i]
  if c.u ~= "" then
    lcd.font(g.fUnit)
    lcd.color(UNIT)
    lcd.drawText(r.x, r.unitY, c.u)
  end
  if c.fv ~= c.v or c.g ~= g then
    c.fv, c.g = c.v, g
    local f = g.fVal
    while smaller(f) and (textSize(f, c.v)) > r.maxW do f = smaller(f) end
    c.f, c.y = f, I(r.cy - g.lineH[f] / 2)
  end
  lcd.font(c.f)
  lcd.color(col or TXT)
  lcd.drawText(r.right, c.y, c.v, RIGHT)
end

local function tag(g, x, y, w, label, v, col)
  lcd.color(BOX)
  lcd.drawFilledRectangle(x, y, w, g.tagH)
  lcd.color(col)
  lcd.drawRectangle(x, y, w, g.tagH)
  lcd.color(UNIT)
  lcd.font(g.fTagL)
  lcd.drawText(x + 4, y + g.tagLY, label)
  lcd.color(col == AMBER and AMBER or TXT)
  lcd.font(g.fTag)
  lcd.drawText(x + w - 5, y + g.tagVY, v, RIGHT)
end

-- the wind arrow: where the wind blows to, against the nose (down the screen: a headwind)
local function windArrow(cx, cy, size, ang)
  local a = math.rad(ang)
  local sn, cs = math.sin(a), math.cos(a)
  local function pt(x, y) return I(cx + x * cs - y * sn), I(cy + x * sn + y * cs) end
  local tx, ty = pt(0, -size)
  local lx, ly = pt(-size * 0.75, 0)
  local rx, ry = pt(size * 0.75, 0)
  lcd.color(BLUE)
  lcd.drawFilledTriangle(tx, ty, lx, ly, rx, ry)
  local ax, ay = pt(-size * 0.25, -1)
  local bx, by = pt(size * 0.25, -1)
  local qx, qy = pt(size * 0.25, size)
  local wx, wy = pt(-size * 0.25, size)
  lcd.drawFilledTriangle(ax, ay, bx, by, qx, qy)
  lcd.drawFilledTriangle(ax, ay, qx, qy, wx, wy)
end

-- the home arrow: where home is against the nose (straight up: home ahead). Two triangles, a few
-- sines per frame; not drawn without a home bearing and a heading
-- the house left of the home arrow: roof, walls and door in white lines (2 px on the large screens)
local function houseIcon(h)
  local x0, y0, s = h.x, h.y, h.s
  local x1, y1 = x0 + s - 1, y0 + s - 1
  local roof, wl, wr = I(s * 0.45), x0 + I(s * 0.15), x1 - I(s * 0.15)
  local dw, dh = math.max(2, I(s * 0.22)), I(s * 0.38)
  local dx = I(x0 + s / 2 - dw / 2)
  lcd.color(TXT)
  for k = 0, h.w - 1 do
    lcd.drawLine(x0, y0 + roof + k, I(x0 + s / 2), y0 + k)
    lcd.drawLine(I(x0 + s / 2), y0 + k, x1, y0 + roof + k)
    lcd.drawLine(wl + k, y0 + roof, wl + k, y1)
    lcd.drawLine(wr - k, y0 + roof, wr - k, y1)
    lcd.drawLine(wl, y1 - k, wr, y1 - k)
    lcd.drawLine(dx + k, y1 - dh, dx + k, y1)
    lcd.drawLine(dx + dw - k, y1 - dh, dx + dw - k, y1)
    lcd.drawLine(dx, y1 - dh + k, dx + dw, y1 - dh + k)
  end
end

local function homeArrow(h, ang)
  local a = math.rad(ang)
  local sn, cs, r = math.sin(a), math.cos(a), h.r
  local function pt(x, y) return I(h.cx + (x * cs - y * sn) * r), I(h.cy + (x * sn + y * cs) * r) end
  local tx, ty = pt(0, -1)
  local rx, ry = pt(0.68, 0.73)
  local nx, ny = pt(0, 0.31)
  local lx, ly = pt(-0.68, 0.73)
  lcd.color(BLUE)
  lcd.drawFilledTriangle(tx, ty, rx, ry, nx, ny)
  lcd.drawFilledTriangle(tx, ty, nx, ny, lx, ly)
end

-- the boxes on the HUD; one without its value is not shown. GS only with an airspeed sensor (without
-- one the speed pointer is the groundspeed). WS always sits in the bottom slot, on the AHI's lower
-- border level with VARIO, so its place does not change with the GS box
local function hudTags(g, s, u)
  local c, v = tags[4], s.aspd and s.gspd and R(u.spd(s.gspd))
  if v then
    if v ~= c.raw then c.raw = v c.v = string.format("%d", v) end
    tag(g, 1, g.slot[1], g.tagW, "GS", c.v, GREEN)
  end
  c, v = tags[1], s.windSpd and R(u.spd(s.windSpd))
  if v then
    if v ~= c.raw then c.raw = v c.v = string.format("%d", v) end
    local y = g.slot[2]
    tag(g, 1, y, g.tagW, "WS", c.v, BLUE)
    if s.windDir then
      windArrow(1 + g.arrowDX, y + I(g.tagH / 2), g.arrow, (s.windDir + 180 - (s.yaw or 0)) % 360)
    end
  end
  c, v = tags[2], s.altMSL and R(u.alt(s.altMSL))
  if v then
    if v ~= c.raw then c.raw = v c.v = string.format("%d", v) end
    tag(g, g.mslX, g.slot[1], g.tagW, "M", c.v, AMBER)
  end
  c, v = tags[3], s.vspd and math.floor(u.alt(s.vspd) * 10 + 0.5) / 10
  if v then
    if v ~= c.raw then c.raw = v c.v = string.format("%+.1f", v) end
    tag(g, g.tVS.x, g.tVS.y, g.tVS.w, "V", c.v, GREEN)
  end
end

local extra = { at = -1, pwr = nil }
local gps = { lat = false, lon = false, latT = "--", lonT = "--" }
local clock = { sec = false, txt = "--:--" }
local rem = { sec = false, txt = "--:--" }

-- minutes:seconds, minutes past 99 as they come (123:45)
local function mmss(sec) return string.format("%02d:%02d", math.floor(sec / 60), sec % 60) end

-- flight time left before the reserve, in seconds, or nil. Only while armed, from 30 s of flight
-- time, with a pack size and some mAh used this flight.
--   burn  = mAh used since arming / time since arming (this flight's average: steady, no current
--           spikes; on ArduPilot the flight time counts only flying, the mAh count from arming,
--           so the burn takes the time armed)
--   left  = pack x (1 - reserve) - mAh used on the pack
--   home  = with a home distance and 100 m flown: home distance / average ground speed (distance
--           flown / flight time) x burn, kept back from left
--   REM   = left / burn
-- INAV / Betaflight over S.Port: none. Their FUEL sensor may be mAh or percent (INAV
-- smartport_fuel_unit; Betaflight with a capacity set), and nothing says which: percent read as
-- mAh would show a full pack all flight (held, user 2026-12-16)
local function remaining(s, f, ft, res, now)
  if s.link == "S.Port" and s.fc ~= "ArduPilot" then return nil end
  if not (s.armed == true and ft and ft >= 30 and f and f.used and f.used > 0 and s.cap and s.cap > 0 and s.mah) then return nil end
  local armedFor = (f.startT and now and now - f.startT > ft) and (now - f.startT) or ft
  local burn = f.used / armedFor
  local left = s.cap * (1 - (res or 20) / 100) - s.mah
  if s.homeDist and f.dist and f.dist > 100 then
    local gs = f.dist / ft
    if gs > 1 then left = left - s.homeDist / gs * burn end
  end
  return math.max(0, left / burn)
end
L.remaining = remaining   -- tools/sim_edgetx.py checks the arithmetic and the fit
L.geo = function(W, H) return geometry(W, H) end

-- a battery row: bar, reading, unit line
local function barRow(g, i, f, val, sub, col)
  local b = g.bar[i]
  if f then
    lcd.color(col)
    lcd.drawFilledRectangle(g.bx + 1, b.y + 1, I((g.bw - 2) * f), g.bh - 2)
  end
  local c = barC[i]
  if c.fval ~= val or c.g ~= g then
    c.fval, c.g = val, g
    local fnt = g.fVal
    while smaller(fnt) and (textSize(fnt, val)) > g.bvalW do fnt = smaller(fnt) end
    c.font, c.dy = fnt, I((g.lineH[g.fVal] - g.lineH[fnt]) / 2)
  end
  lcd.font(c.font)
  lcd.color(TXT)
  lcd.drawText(g.bright, b.valY + c.dy, val, RIGHT)
  lcd.font(g.fUnit)
  lcd.color(UNIT)
  lcd.drawText(g.bright, b.subY, sub, RIGHT)
end

local function live(g, s, u)
  local f = X.FS.live()
  local t = os.clock()
  -- RSSI (CRSF dBm, FrSky 0-100), LQ, TX power (CRSF)
  local c, v = cache[1], s.rssi
  if v ~= c.raw then c.raw = v c.v = v and string.format("%d", v) or "--" c.u = (v and v >= 0) and "dB" or "dBm" end
  cell(g, 1)
  c, v = cache[2], s.lq
  if v ~= c.raw then c.raw = v c.v = v and string.format("%d", v) or "--" c.u = "%" end
  cell(g, 2)
  if t - extra.at >= 0.2 then
    extra.at = t
    extra.pwr = s.link ~= "S.Port" and X.T.crsfExtra("tpwr") or nil
  end
  c, v = cache[3], extra.pwr
  if v ~= c.raw then c.raw = v c.v = v and string.format("%d", v) or "--" c.u = "mW" end
  cell(g, 3)
  -- HOME and the distance flown this flight
  c, v = cache[4], s.homeDist
  if v ~= c.raw or u.altLbl ~= c.al then c.raw, c.al = v, u.altLbl c.v, c.u = split(u.distF(v)) end
  cell(g, 4)
  c, v = cache[5], f and f.dist or nil
  if v ~= c.raw or u.altLbl ~= c.al then c.raw, c.al = v, u.altLbl c.v, c.u = split(u.distF(v)) end
  cell(g, 5)
  -- current and efficiency
  c, v = cache[6], s.curr
  if v ~= c.raw then c.raw = v c.v = v and string.format("%.1f", v) or "--" c.u = "A" end
  cell(g, 6)
  c = cache[7]
  if t - (c.at or -1) >= 0.5 then c.at, c.v, c.u = t, u.effNum(f), u.effLbl end
  cell(g, 7)
  -- TIME and REM
  local ft = X.FS.timer(t)
  local sec = ft and math.floor(ft) or nil
  if sec ~= clock.sec then
    clock.sec = sec
    clock.txt = sec and mmss(sec) or "--:--"
  end
  local r = remaining(s, f, ft, u.remRes, t)
  local rs = r and math.floor(r) or nil
  if rs ~= rem.sec then
    rem.sec = rs
    rem.txt = rs and mmss(rs) or "--:--"
  end
  cache[9].v = clock.txt
  cell(g, 9)
  cache[8].v = rem.txt
  cell(g, 8, (rs and rs <= 0 and RED) or (rs and rs < 120 and AMBER) or nil)

  -- battery: pack voltage with the average cell under it, or (Setup "Battery block shows" = average
  -- cell) the cell voltage with the pack under it; bar from 3.3 to 4.2 V per cell
  local b, cells = barC[1], u.cells or 0
  local cm = u.battMain == 1
  v = s.volt
  if v ~= b.raw or cells ~= b.cells or cm ~= b.cm then
    b.raw, b.cells, b.cm = v, cells, cm
    b.val = v and string.format("%.1fV", v) or "--"
    if v and cells > 0 then
      local cv = string.format("%.2fV", v / cells)
      if cm then b.val, b.sub = cv, b.val .. " pack" else b.sub = cv .. " cell" end
      b.f = clamp((v / cells - 3.3) / 0.9)
    else
      b.sub, b.f = "", nil
    end
  end
  local col = (u.alarmV == 2 and FILL_BAD) or (u.alarmV == 1 and FILL_WARN) or (b.f and fillCol(b.f))
  barRow(g, 1, (u.alarmV and u.alarmV > 0 and not b.f) and 1 or b.f, b.val, b.sub, col)
  -- capacity left: mAh with the percent under it, or (Setup "Capacity shows") mAh used, or the percent with
  -- the mAh under it; without a pack size, mAh used
  b, v = barC[2], s.mah
  local left = X.battLeft(s)
  local pct = u.capMode
  if v ~= b.raw or s.cap ~= b.cap or left ~= b.left or pct ~= b.pct then
    b.raw, b.cap, b.left, b.pct = v, s.cap, left, pct
    if left and s.cap and pct ~= 2 then
      if pct == 1 then b.val, b.sub = string.format("%d%%", R(left * 100)), string.format("%d mAh", R(s.cap - v))
      else b.val, b.sub = string.format("%d", R(s.cap - v)), string.format("mAh  %d%%", R(left * 100)) end
    else
      b.val, b.sub = v and string.format("%d", R(v)) or "--", "mAh used"
    end
  end
  barRow(g, 2, left, b.val, b.sub, left and fillCol(left))
  -- position, in degrees; the text is made only when a value changes
  lcd.font(g.fGps)
  lcd.color(TXT)
  local la, lo = s.lat, s.lon
  if la ~= gps.lat then gps.lat = la gps.latT = la and string.format("%s %.6f", la < 0 and "S" or "N", math.abs(la)) or "--" end
  if lo ~= gps.lon then gps.lon = lo gps.lonT = lo and string.format("%s %.6f", lo < 0 and "W" or "E", math.abs(lo)) or "--" end
  lcd.drawText(g.bright, g.gps.y1, gps.latT, RIGHT)
  lcd.drawText(g.bright, g.gps.y2, gps.lonT, RIGHT)
  if g.house then houseIcon(g.house) end
  if g.home and s.homeBrg and s.yaw then homeArrow(g.home, (s.homeBrg - s.yaw) % 360) end
end

function L.draw(w, W, H, s, u)
  local g = geometry(W, H)
  local safe = X.safe
  -- the top-right panel first: a map tile can hang over its edge, what follows covers it
  safe("panel", X.topRight, w, g.rx, g.bodyY, g.rw, g.mapH, s, u)
  local bmp = fixedBitmap(W, H)
  if bmp then lcd.drawBitmap(0, I(g.py), bmp) else safe("l5fixed", drawFixed, W, H) end
  lcd.color(X.COL.panel)
  lcd.drawFilledRectangle(g.hudW, g.bodyY, GAP, g.py - g.bodyY)
  lcd.drawFilledRectangle(g.rx, g.bodyY + g.mapH, g.rw, GAP)
  lcd.drawFilledRectangle(0, g.bodyY + g.hudH, g.hudW + GAP, GAP)
  safe("bar", X.topBar, w, 0, 0, W, g.barH, s, u, H)
  -- the OG HUD with its fonts and tape widths in this box, the home H on the heading strip
  safe("hud", X.HUD.draw, 0, g.bodyY, g.hudW, g.hudH, s, u, nil, g.refW, g.refH, true, true, g.fVal, g.fTag)
  safe("l5tags", hudTags, g, s, u)
  if s.armed == false and X.T.alive() then safe("arm", X.HUD.armStatus, 0, g.bodyY, g.hudW, g.hudH, s) end
  safe("l5live", live, g, s, u)
  safe("msg", X.msgLine, 0, g.bottom, W, g.msgH, s, g.fMsg)
end


return L
