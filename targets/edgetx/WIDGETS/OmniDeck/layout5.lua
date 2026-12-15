-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV), as ui.lua
local _ENV = OD_ENV or _ENV
--[[
  OmniDeck main page, Layout 5 "LRS" (OmniDeck Setup "Main page layout"). Loaded by ui.lua the
  first time LRS is shown, so the other layouts carry none of it.

  The OG top bar and message line. Top left the OG attitude indicator (its speed ladder: airspeed
  with the GS box under it, or groundspeed without an airspeed sensor), with WS (wind speed and
  direction, ArduPilot) bottom left, MSL under the altitude pointer and VARIO bottom centre. Top
  right the OG top-right panel. Under them four columns:
    RSSI / LQ / TPWR | HOME / DIST (flown) | CURRENT / EFF | GPS position, battery, capacity left
  with FLIGHT TIME across the bottom of columns 2 and 3.

  The fixed layer (panels, labels, bar outlines) is one bitmap per screen size,
  fixed/l5_WxH.png, made by tools/sim_edgetx.py --etx-panels from L.drawFixed. No file for this
  size: drawn live. Values are made into text only when they change (EdgeTX's Lua limit).
]]

local L = {}
local X   -- ui.lua's helpers (L.init)
local I = math.floor
local function R(v) v = math.floor(v + 0.5) if v ~= v or v == math.huge or v == -math.huge then return 0 end return v end

local APP = lcd.RGB(8, 8, 8)          -- between the panels
local BG = lcd.RGB(30, 30, 30)         -- panels
local EDGE = lcd.RGB(90, 90, 90)       -- panel borders
local LABEL = lcd.RGB(170, 170, 170)
local TXT = lcd.RGB(255, 255, 255)
local BAR_BG = lcd.RGB(0, 0, 0)
local OUTLINE = lcd.RGB(255, 255, 255)
local BOX = lcd.RGB(0, 0, 0)
local GREEN = lcd.RGB(80, 230, 110)
local AMBER = lcd.RGB(255, 185, 40)
local BLUE = lcd.RGB(80, 200, 255)
local FILL_OK, FILL_WARN, FILL_BAD = lcd.RGB(35, 140, 60), lcd.RGB(190, 130, 10), lcd.RGB(190, 40, 40)
local GAP = 3

function L.init(ctx) X = ctx end

local function textSize(font, t)
  lcd.font(font)
  return lcd.getTextSize(t)
end

-- cells: 1..3 column 1, 4..5 column 2, 6..7 column 3
local LABELS = { "RSSI", "LQ", "TPWR", "HOME", "DIST", "CURR", "EFF" }
local COLS = { 1, 1, 1, 2, 2, 3, 3 }
local ROW = { 1, 2, 3, 1, 2, 1, 2 }
local SAMPLE = { "-110", "12.45", "123.4" }   -- the widest reading of each column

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
  local _, fLbl = X.blockFonts(H, true)
  g.fLbl = fLbl
  g.fUnit = H >= 400 and FONT_XS or FONT_XXS
  g.pad = H >= 400 and 8 or 4
  g.cp = H >= 400 and 4 or 3      -- inside the sensor cells: tight, so the readings can be larger
  local _, lh = textSize(fLbl, "A")
  local _, uh = textSize(g.fUnit, "A")
  g.lh, g.uh = lh, uh

  -- columns under the HUD: 1, 2, 3 end with it, and the battery panel starts where the top-right
  -- panel does (no strip between them)
  g.ty = g.bodyY + g.hudH + GAP
  local e1, e2, e3 = R(W * 0.195), R(W * 0.42), g.hudW
  g.colX = { 0, e1 + GAP, e2 + GAP }
  g.colR = { e1, e2, e3 }
  g.x4 = e3 + GAP
  local rowH = (g.bottom - g.ty) / 3
  -- on the smaller screens the second-row units (Wh/km) ran close to the bottom border of the HOME / DIST
  -- and CURR / EFF panels: they end a little lower and FLIGHT TIME is that much shorter (the cells stay put)
  g.ext = H >= 400 and 0 or I(rowH * 0.25)
  g.timeY = I(g.ty + 2 * rowH) + g.ext
  g.timeH = g.bottom - g.timeY
  g.py = g.bodyY + g.mapH + GAP
  g.ph = g.bottom - g.py

  -- one font for every reading: the largest that fits all three columns
  local need = { 0, 0, 0 }
  for i = 1, 7 do
    local c = COLS[i]
    need[c] = math.max(need[c], (textSize(fLbl, LABELS[i])))
  end
  need[3] = math.max(need[3], (textSize(g.fUnit, "mAh/km")))
  local fonts = { FONT_XL, FONT_L, FONT_STD, FONT_S }
  local fv = fonts[#fonts]
  for i = 1, #fonts - 1 do
    local vw, vh = textSize(fonts[i], "0")
    local ok = vh <= rowH + 6
    for c = 1, 3 do
      if (textSize(fonts[i], SAMPLE[c])) > g.colR[c] - g.colX[c] - need[c] - 2 * g.cp - 2 then ok = false end
    end
    if ok then fv = fonts[i] break end
  end
  g.fVal = fv
  local _, vh = textSize(fv, "0")
  g.vh = vh

  g.cell = {}
  for i = 1, 7 do
    local c = COLS[i]
    local cy = g.ty + (ROW[i] - 0.5) * rowH
    g.cell[i] = { x = g.colX[c] + g.cp, right = g.colR[c] - g.cp, valY = I(cy - vh / 2),
                  lblY = I(cy - (lh + uh) / 2), unitY = I(cy - (lh + uh) / 2) + lh }
  end
  local tcy = g.timeY + g.timeH / 2
  g.time = { x = g.colX[2] + g.cp, right = g.colR[3] - g.cp, valY = I(tcy - vh / 2), lblY = I(tcy - lh / 2) }

  -- battery panel: bar on the left, reading on the right with its unit under it. The bar's size
  -- comes from the screen alone: its frame is in fixed/l5_WxH.png, made by the sim, and a width
  -- worked out from text sizes came out wider on the radio than in that picture (MK2)
  g.bx = g.x4 + g.pad + R(W * 0.0175) - 1   -- the bars and LAT / LON start a little in from the edge
  g.bright = W - g.pad
  g.bw = R(W * 0.16)
  -- the position on top of it: LAT and LON
  -- one small size on every screen (the fit by measuring came out larger on the MK2 than on the
  -- MK3 and X20S, whose fonts measure differently): the position is a side note, not a reading
  local gf = FONT_S
  g.fGps = gf
  local _, gh = textSize(gf, "0")
  g.gps = { y1 = g.py + 4, y2 = g.py + 4 + gh + 2, lblDy = I((gh - uh) / 2) }
  g.gpsLine = g.py + 4 + 2 * gh + 6
  local top = g.gpsLine + 3
  local brow = (g.bottom - top - 2) / 2
  g.bh = math.min(R(H * 0.085), I(brow) - 6)
  g.bar = {}
  for i = 1, 2 do
    local cy = top + (i - 0.5) * brow
    g.bar[i] = { y = I(cy - g.bh / 2), valY = I(cy - (vh + uh) / 2), subY = I(cy - (vh + uh) / 2) + vh - 1 }
  end

  -- the HUD's value boxes, placed round its speed / altitude pointers (hud.lua hudLayout for the
  -- reference size: heading strip, tape, pointer box)
  local med, big = g.bodyH >= 240, g.bodyH >= 350
  local headH = math.max(18, math.floor(g.bodyH * 0.08))
  local varW = med and 8 or 6
  local _, pth = textSize(big and FONT_XL or (med and FONT_L or FONT_STD), "000")
  local ph = pth + 6
  local cy = g.bodyY + headH + 16 + (g.hudH - headH - 22) / 2
  g.tagH = H >= 400 and 32 or 19
  g.fTag = H >= 400 and FONT_L or FONT_S
  g.fTagL = g.fUnit
  local _, tvh = textSize(g.fTag, "0")
  g.tagVY, g.tagLY = I((g.tagH - tvh) / 2), I((g.tagH - uh) / 2)
  local function tag(x, y, label, sample, extra)
    local w = (textSize(g.fTagL, label)) + (textSize(g.fTag, sample)) + 16 + (extra or 0)
    return { x = x, y = I(y), w = w, label = label }
  end
  local low = g.bodyY + g.hudH - g.tagH - 3
  g.arrow = H >= 400 and 11 or 7
  g.tWS = tag(1, low, "WS", "000", 2 * g.arrow + 6)
  -- a little lower and flatter than the others: the GS box under the speed ends just above it
  g.tWS.h, g.tWS.y = g.tagH - 2, g.tWS.y + (H >= 400 and 4 or 2)
  g.arrowX = g.tWS.x + (textSize(g.fTagL, "WS")) + 10 + g.arrow
  g.tMSL = tag(0, math.min(low, cy + ph / 2 + 4), "MSL", "0000")
  g.tMSL.x = g.hudW - varW - 2 - g.tMSL.w
  g.tVS = tag(0, low, "VARIO", "+00.0")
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
  -- column 1 full height; 2 and 3 above the flight time; the battery panel from under the map
  panel(g.colX[1], g.ty, g.colR[1] - g.colX[1], g.bottom - g.ty)
  panel(g.colX[2], g.ty, g.colR[2] - g.colX[2], g.timeY - g.ty - GAP)
  panel(g.colX[3], g.ty, g.colR[3] - g.colX[3], g.timeY - g.ty - GAP)
  panel(g.colX[2], g.timeY, g.colR[3] - g.colX[2], g.timeH)
  panel(g.x4, g.py, W - g.x4, g.ph)
  lcd.font(g.fLbl)
  lcd.color(LABEL)
  for i = 1, 7 do lcd.drawText(g.cell[i].x, g.cell[i].lblY, LABELS[i]) end
  lcd.drawText(g.time.x, g.time.lblY, "FLIGHT TIME")
  lcd.font(g.fUnit)
  lcd.drawText(g.bx, g.gps.y1 + g.gps.lblDy, "LAT")
  lcd.drawText(g.bx, g.gps.y2 + g.gps.lblDy, "LON")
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

local fixedBmps = {}
local function fixedBitmap(W, H)
  local key = W .. "x" .. H
  local b = fixedBmps[key]
  if b == nil then
    local ok, bmp = pcall(lcd.loadBitmap, (OD_ROOT or "") .. "fixed/l5_" .. key .. ".png")
    b = (ok and bmp) or false
    fixedBmps[key] = b
  end
  return b or nil
end

-- text cache: remade only when the raw value changes
local cache = {}
for i = 1, 7 do cache[i] = { raw = false, v = "--", u = "" } end
local tags = {}
for i = 1, 3 do tags[i] = { raw = false, v = "--" } end
local barC = { { raw = false }, { raw = false } }   -- false: the first nil reading still makes its text

-- "1.24km" -> "1.24", "km"
local function split(t)
  local n, u = string.match(t, "^(%-?[%d%.]+)(.*)$")
  if n then return n, u end
  return t, ""
end
local function clamp(v) if v < 0 then return 0 elseif v > 1 then return 1 end return v end
local function fillCol(f) return f > 0.5 and FILL_OK or (f > 0.25 and FILL_WARN or FILL_BAD) end

-- one reading: the value on the right, its unit under the label
local function cell(g, i)
  local r, c = g.cell[i], cache[i]
  if c.u ~= "" then
    lcd.font(g.fUnit)
    lcd.color(LABEL)
    lcd.drawText(r.x, r.unitY, c.u)
  end
  lcd.font(g.fVal)
  lcd.color(TXT)
  lcd.drawText(r.right, r.valY, c.v, RIGHT)
end

local function tag(g, t, v, col)
  lcd.color(BOX)
  local h = t.h or g.tagH
  local dy = I((h - g.tagH) / 2)
  lcd.drawFilledRectangle(t.x, t.y, t.w, h)
  lcd.color(col)
  lcd.drawRectangle(t.x, t.y, t.w, h)
  lcd.font(g.fTagL)
  lcd.drawText(t.x + 4, t.y + g.tagLY + dy, t.label)
  lcd.font(g.fTag)
  lcd.drawText(t.x + t.w - 4, t.y + g.tagVY + dy, v, RIGHT)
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

-- the boxes on the HUD; one without its value is not shown
local function hudTags(g, s, u)
  local c, v = tags[1], s.windSpd and R(u.spd(s.windSpd))
  if v then
    if v ~= c.raw then c.raw = v c.v = string.format("%d", v) end
    tag(g, g.tWS, c.v, BLUE)
    if s.windDir then
      windArrow(g.arrowX, g.tWS.y + I(g.tWS.h / 2), g.arrow, (s.windDir + 180 - (s.yaw or 0)) % 360)
    end
  end
  c, v = tags[2], s.altMSL and R(u.alt(s.altMSL))
  if v then
    if v ~= c.raw then c.raw = v c.v = string.format("%d", v) end
    tag(g, g.tMSL, c.v, AMBER)
  end
  c, v = tags[3], s.vspd and math.floor(u.alt(s.vspd) * 10 + 0.5) / 10
  if v then
    if v ~= c.raw then c.raw = v c.v = string.format("%+.1f", v) end
    tag(g, g.tVS, c.v, GREEN)
  end
end

local extra = { at = -1, pwr = nil }
local gps = { lat = false, lon = false, latT = "--", lonT = "--" }
local clock = { sec = false, txt = "--:--" }

-- a battery row: bar, reading, unit line
local function barRow(g, i, f, val, sub, col)
  local b = g.bar[i]
  if f then
    lcd.color(col)
    lcd.drawFilledRectangle(g.bx + 1, b.y + 1, I((g.bw - 2) * f), g.bh - 2)
  end
  lcd.font(g.fVal)
  lcd.color(TXT)
  lcd.drawText(g.bright, b.valY, val, RIGHT)
  lcd.font(g.fUnit)
  lcd.color(LABEL)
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
  -- flight time
  local ft = X.FS.timer(t)
  local sec = ft and math.floor(ft) or nil
  if sec ~= clock.sec then
    clock.sec = sec
    clock.txt = not sec and "--:--" or (sec >= 3600
      and string.format("%d:%02d:%02d", math.floor(sec / 3600), math.floor(sec / 60) % 60, sec % 60)
      or string.format("%02d:%02d", math.floor(sec / 60), sec % 60))
  end
  lcd.font(g.fVal)
  lcd.color(TXT)
  lcd.drawText(g.time.right, g.time.valY, clock.txt, RIGHT)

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
  -- capacity left: mAh with the percent under it, or (Setup "Capacity shows") the percent with
  -- the mAh under it; without a pack size, mAh used
  b, v = barC[2], s.mah
  local left = X.battLeft(s)
  local pct = u.capMode == 1
  if v ~= b.raw or s.cap ~= b.cap or left ~= b.left or pct ~= b.pct then
    b.raw, b.cap, b.left, b.pct = v, s.cap, left, pct
    if left and s.cap then
      if pct then b.val, b.sub = string.format("%d%%", R(left * 100)), string.format("%d mAh", R(s.cap - v))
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
end

function L.draw(w, W, H, s, u)
  local g = geometry(W, H)
  local safe = X.safe
  -- the top-right panel first: on EdgeTX a map tile can hang over its edge, what follows covers it
  safe("panel", X.topRight, w, g.rx, g.bodyY, g.rw, g.mapH, s, u)
  local bmp = fixedBitmap(W, H)
  if bmp then lcd.drawBitmap(0, I(g.py), bmp) else safe("l5fixed", drawFixed, W, H) end
  lcd.color(X.COL.panel)
  lcd.drawFilledRectangle(g.hudW, g.bodyY, GAP, g.py - g.bodyY)
  lcd.drawFilledRectangle(g.rx, g.bodyY + g.mapH, g.rw, GAP)
  lcd.drawFilledRectangle(0, g.bodyY + g.hudH, g.hudW + GAP, GAP)
  safe("bar", X.topBar, w, 0, 0, W, g.barH, s, u, H)
  -- the OG HUD with its fonts and tape widths in this box, the home H on the heading strip
  safe("hud", X.HUD.draw, 0, g.bodyY, g.hudW, g.hudH, s, u, nil, g.refW, g.bodyH, true)
  safe("l5tags", hudTags, g, s, u)
  if s.armed == false and X.T.alive() then safe("arm", X.HUD.armStatus, 0, g.bodyY, g.hudW, g.hudH, s) end
  safe("l5live", live, g, s, u)
  safe("msg", X.msgLine, 0, g.bottom, W, g.msgH, s, g.fMsg)
end

-- tools/sim_edgetx.py --etx-panels: the fixed layer (returns its area), and the HUD box.
function L.exportFixed(W, H)
  local g = geometry(W, H)
  drawFixed(W, H)
  return 0, g.py, W, g.bottom - g.py
end
function L.hudBox(W, H)
  local g = geometry(W, H)
  return 0, g.bodyY, g.hudW, g.hudH
end

return L
