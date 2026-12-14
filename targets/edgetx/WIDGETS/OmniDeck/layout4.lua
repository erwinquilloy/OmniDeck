-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV), as ui.lua
local _ENV = OD_ENV or _ENV
--[[
  OmniDeck main page, Layout 4 "LR" (OmniDeck Setup "Main page layout"). Loaded by ui.lua the
  first time LR is shown, so the other layouts carry none of it.

  Long range: the OG top bar and message line; under the top bar the OG attitude indicator
  (left) and the top-right panel (minimap / home arrow / radar / logo, its own setting) side by
  side, and under them 8 big blocks in 4 columns x 2 rows:
    LQ | RSSI | RSNR | TX PWR
    HOME | BATT | REMAIN | CURRENT
  LQ, RSSI, RSNR, BATT (per cell, with the cell count known) and REMAIN have a bar, green /
  amber / red. RSNR and TX PWR are CRSF sensors (ELRS / Crossfire): "--" on other links.

  The fixed layer (block background, dividers, labels, bar outlines) is one bitmap per screen
  size, fixed/l4_WxH.png, made by tools/sim_edgetx.py --etx-panels from L.drawFixed; one
  drawBitmap instead of about 30 drawing calls. No file for this size: drawn live.
  Values are made into text only when they change (EdgeTX's Lua limit, as ui.lua's blocks).
]]

local L = {}
local X   -- ui.lua's helpers (L.init)
local I = math.floor
local function R(v) v = math.floor(v + 0.5) if v ~= v or v == math.huge or v == -math.huge then return 0 end return v end

local BG = lcd.RGB(10, 26, 56)         -- the blocks' navy
local DIV = lcd.RGB(48, 70, 110)       -- dividers
local LABEL = lcd.RGB(170, 190, 225)
local UNIT = lcd.RGB(200, 210, 230)
local OUTLINE = lcd.RGB(120, 135, 165) -- bar outlines
local TXT = lcd.RGB(240, 240, 240)
local ARROW = lcd.RGB(255, 214, 0)     -- HOME block arrow
-- bar fills, as Blitz's
local FILL_OK, FILL_WARN, FILL_BAD = lcd.RGB(35, 140, 60), lcd.RGB(190, 130, 10), lcd.RGB(190, 40, 40)
local GAP = 3

function L.init(ctx) X = ctx end

-- CRSF extras (SNR, TX power), straight from the radio's sensors as Blitz reads them; looked up
-- once, again only after a model change (the widget is made again then)
local crsfSrc = nil
local function crsfVal(name)
  if crsfSrc == nil then
    crsfSrc = {}
    for _, n in ipairs({ "RSNR", "TPWR" }) do
      local ok, fi = pcall(getFieldInfo, n)
      crsfSrc[n] = (ok and fi and fi.id) or false
    end
  end
  local id = crsfSrc[name]
  if not id then return nil end
  local v = getValue(id)
  if type(v) ~= "number" then return nil end
  return v
end

local LABELS = { "LQ", "RSSI", "RSNR", "TX PWR", "HOME", "BATT", "REMAIN", "CURRENT" }
local HAS_BAR = { true, true, true, false, false, true, true, false }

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
  g.topH = R(g.bodyH * 0.49)
  g.hudW = R(W * 0.53)
  g.rx = g.hudW + GAP
  g.rw = W - g.rx
  g.by = g.bodyY + g.topH + GAP
  g.bH = g.bodyH - g.topH - GAP
  g.bw = (W - 3 * GAP) / 4
  g.bh = (g.bH - GAP) / 2
  g.fVal, g.fLbl = X.blockFonts(H, true)
  local _, fMid = X.fontFor(H)
  g.fMsg = fMid
  g.pad = H >= 400 and 8 or 4
  g.barTh = H >= 400 and 12 or 7
  lcd.font(g.fLbl)
  local _, lh = lcd.getTextSize("A")
  lcd.font(g.fVal)
  local _, vh = lcd.getTextSize("0")
  g.lh, g.vh = lh, vh
  g.blk = {}
  for i = 1, 8 do
    local c, r = (i - 1) % 4, math.floor((i - 1) / 4)
    local b = { x = c * (g.bw + GAP), y = g.by + r * (g.bh + GAP), w = g.bw, h = g.bh }
    b.x1 = b.x + b.w
    lcd.font(g.fLbl)
    b.lblW = lcd.getTextSize(LABELS[i])
    if HAS_BAR[i] then
      b.barX, b.barY, b.barW = b.x + g.pad, b.y + b.h - g.pad - g.barTh, b.w - 2 * g.pad
      -- the value centred between the label line and the bar
      b.valY = b.y + lh + (b.barY - b.y - lh - vh) / 2
    else
      b.valY = b.y + lh + (b.h - lh - vh) / 2
    end
    g.blk[i] = b
  end
  geo[key] = g
  return g
end

local function drawFixed(W, H)
  local g = geometry(W, H)
  lcd.color(BG)
  lcd.drawFilledRectangle(0, I(g.by - GAP), W, I(g.bH + GAP))
  lcd.color(DIV)
  for c = 1, 3 do lcd.drawFilledRectangle(I(c * (g.bw + GAP) - 2), I(g.by + 4), 1, I(g.bH - 8)) end
  lcd.drawFilledRectangle(4, I(g.by + g.bh + 1), W - 8, 1)
  lcd.font(g.fLbl)
  lcd.color(LABEL)
  for i, b in ipairs(g.blk) do
    lcd.drawText(I(b.x + g.pad), I(b.y + 2), LABELS[i])
    if b.barX then
      lcd.color(OUTLINE)
      lcd.drawRectangle(I(b.barX), I(b.barY), I(b.barW), g.barTh)
      lcd.color(LABEL)
    end
  end
end
L.drawFixed = drawFixed

local fixedBmps = {}
local function fixedBitmap(W, H)
  local key = W .. "x" .. H
  local b = fixedBmps[key]
  if b == nil then
    local ok, bmp = pcall(lcd.loadBitmap, (OD_ROOT or "") .. "fixed/l4_" .. key .. ".png")
    b = (ok and bmp) or false
    fixedBmps[key] = b
  end
  return b or nil
end

-- text cache per block: value and unit remade only when the raw value changes
local cache = {}
for i = 1, 8 do cache[i] = { raw = false, v = "--", u = "", n = nil } end
-- text widths, measured once per text (units and notes change rarely); keyed by the text
-- alone: units and notes are always in the label font
local textW = {}
local function labelWidth(f, t)
  local v = textW[t]
  if v == nil then lcd.font(f) v = lcd.getTextSize(t) textW[t] = v end
  return v
end

local extra = { at = -1, snr = nil, pwr = nil }   -- CRSF extras, read 5 times a second
local function clamp(v) if v < 0 then return 0 elseif v > 1 then return 1 end return v end
local function fillCol(f) return f > 0.5 and FILL_OK or (f > 0.25 and FILL_WARN or FILL_BAD) end

-- one block's live part: value (right, unit smaller after it), note (label line, right), bar
local function value(g, b, c, col)
  local uw = (c.u ~= "") and labelWidth(g.fLbl, c.u) or 0
  local right = b.x1 - g.pad
  if uw > 0 then
    lcd.font(g.fLbl)
    lcd.color(UNIT)
    lcd.drawText(I(right - uw), I(b.valY + g.vh - g.lh - 2), c.u)
    right = right - uw - 3
  end
  lcd.font(g.fVal)
  lcd.color(col or TXT)
  lcd.drawText(I(right), I(b.valY), c.v, RIGHT)
  -- the note is extra: left out where it would run into the label (narrow screens)
  if c.n and b.lblW + labelWidth(g.fLbl, c.n) + 8 <= b.w - 2 * g.pad then
    lcd.font(g.fLbl)
    lcd.color(LABEL)
    lcd.drawText(I(b.x1 - g.pad), I(b.y + 2), c.n, RIGHT)
  end
end
local function bar(g, b, f)
  if not f then return end
  lcd.color(fillCol(f))
  lcd.drawFilledRectangle(I(b.barX + 2), I(b.barY + 2), I((b.barW - 4) * f), g.barTh - 4)
end

-- "1.24km" -> "1.24", "km"
local function split(t)
  local n, u = string.match(t, "^(%-?[%d%.]+)(.*)$")
  if n then return n, u end
  return t, ""
end

local function live(w, g, s, u)
  local f = X.FS.live()
  local blk = g.blk
  -- LQ
  local c, v = cache[1], s.lq
  if v ~= c.raw then c.raw = v c.v = v and string.format("%d", v) or "--" c.u = v and "%" or "" end
  value(g, blk[1], c)
  if v then bar(g, blk[1], clamp(v / 100)) end
  -- RSSI: CRSF in dBm (negative), FrSky on its own 0-100 scale
  c, v = cache[2], s.rssi
  if v ~= c.raw then c.raw = v c.v = v and string.format("%d", v) or "--" c.u = v and (v < 0 and "dBm" or "dB") or "" end
  value(g, blk[2], c)
  if v then bar(g, blk[2], v < 0 and clamp((v + 120) / 70) or clamp(v / 100)) end
  -- RSNR, TX PWR (CRSF)
  local crsf = s.link ~= "S.Port"
  local t = os.clock()
  if t - extra.at >= 0.2 then
    extra.at = t
    extra.snr, extra.pwr = crsf and crsfVal("RSNR") or nil, crsf and crsfVal("TPWR") or nil
  end
  c, v = cache[3], extra.snr
  if v ~= c.raw then c.raw = v c.v = v and string.format("%d", v) or "--" c.u = v and "dB" or "" end
  value(g, blk[3], c)
  if v then bar(g, blk[3], clamp((v + 5) / 15)) end
  c, v = cache[4], extra.pwr
  if v ~= c.raw then c.raw = v c.v = v and string.format("%d", v) or "--" c.u = v and "mW" or "" end
  value(g, blk[4], c)
  -- HOME, total flown as the note, an arrow to home (relative to the nose) at the left
  c, v = cache[5], s.homeDist
  local tot = f and f.dist or nil
  if v ~= c.raw or tot ~= c.tot then
    c.raw, c.tot = v, tot
    c.v, c.u = split(u.distF(v))
    c.n = tot and ("TOT " .. u.distF(tot)) or nil
  end
  local b = blk[5]
  value(g, b, c)
  if s.homeBrg and s.yaw and v and v > 0 then
    local k = math.min(g.vh, b.w * 0.2) * 0.45 / 26
    local ax, ay = b.x + g.pad + 26 * k, b.valY + g.vh / 2
    local a = math.rad(s.homeBrg - s.yaw)
    local sa, ca = math.sin(a) * k, math.cos(a) * k
    lcd.color(ARROW)
    lcd.drawFilledTriangle(I(ax + sa * 25), I(ay - ca * 25), I(ax - sa * 25 - ca * 18), I(ay + ca * 25 - sa * 18),
      I(ax - sa * 14), I(ay + ca * 14))
    lcd.drawFilledTriangle(I(ax + sa * 25), I(ay - ca * 25), I(ax - sa * 14), I(ay + ca * 14),
      I(ax - sa * 25 + ca * 18), I(ay + ca * 25 + sa * 18))
  end
  -- BATT: pack voltage, or the average cell (Setup "Battery block shows"); the other as the note.
  -- Bar: the average cell from 3.3 to 4.2 V, with the cell count known
  c, v = cache[6], s.volt
  local cells, cm = u.cells or 0, u.battMain == 1
  if v ~= c.raw or cells ~= c.cells or cm ~= c.cm then
    c.raw, c.cells, c.cm = v, cells, cm
    if v and cells > 0 then
      local pack, cell = string.format("%.1f", v), string.format("%.2f", v / cells)
      if cm then c.v, c.n = cell, pack .. "V" else c.v, c.n = pack, cell .. "V/c" end
      c.f = clamp((v / cells - 3.3) / 0.9)
    else
      c.v, c.n, c.f = v and string.format("%.1f", v) or "--", nil, nil
    end
    c.u = v and "V" or ""
  end
  value(g, blk[6], c, (u.alarmV == 2 and X.COL.bad) or (u.alarmV == 1 and X.COL.warn) or nil)
  bar(g, blk[6], c.f)
  -- REMAIN: capacity left in mAh (pack size: ArduPilot's, else Setup "Battery mAh"); without a
  -- size, mAh used with the note USED
  c, v = cache[7], s.mah
  local left = X.battLeft(s)
  if v ~= c.raw or s.cap ~= c.cap then
    c.raw, c.cap = v, s.cap
    if left and s.cap then c.v, c.n = string.format("%d", R(s.cap - v)), nil
    else c.v, c.n = v and string.format("%d", R(v)) or "--", v and "USED" or nil end
    c.u = v and "mAh" or ""
  end
  value(g, blk[7], c, (left and left < 0.2) and X.COL.warn or nil)
  bar(g, blk[7], left)
  -- CURRENT, the flight's highest as the note
  c, v = cache[8], s.curr
  local mx = f and f.maxCurr or nil
  if v ~= c.raw or mx ~= c.mx then
    c.raw, c.mx = v, mx
    c.v, c.u = v and string.format("%.1f", v) or "--", v and "A" or ""
    c.n = mx and string.format("MAX %.1fA", mx) or nil
  end
  value(g, blk[8], c)
end

function L.draw(w, W, H, s, u)
  local g = geometry(W, H)
  local safe = X.safe
  -- the top-right panel first: on EdgeTX a map tile can hang over its edge, what follows covers it
  safe("panel", X.topRight, w, g.rx, g.bodyY, g.rw, g.topH, s, u)
  lcd.color(X.COL.panel)
  lcd.drawFilledRectangle(g.hudW, g.bodyY, GAP, g.topH)
  local bmp = fixedBitmap(W, H)
  if bmp then lcd.drawBitmap(0, I(g.by - GAP), bmp) else safe("l4fixed", drawFixed, W, H) end
  safe("bar", X.topBar, w, 0, 0, W, g.barH, s, u, H)
  -- the OG HUD's fonts, tape widths and heading strip, drawn in the shorter box (as Neo)
  safe("hud", X.HUD.draw, 0, g.bodyY, g.hudW, g.topH, s, u, nil, R(W * 0.56), g.bodyH, true)
  if s.armed == false and X.T.alive() then safe("arm", X.HUD.armStatus, 0, g.bodyY, g.hudW, g.topH, s) end
  safe("l4live", live, w, g, s, u)
  safe("msg", X.msgLine, 0, H - g.msgH, W, g.msgH, s, g.fMsg)
end

-- tools/sim_edgetx.py --etx-panels: the fixed layer (returns its area), and the HUD box
function L.exportFixed(W, H)
  local g = geometry(W, H)
  drawFixed(W, H)
  return 0, g.by - GAP, W, g.bH + GAP
end
function L.hudBox(W, H)
  local g = geometry(W, H)
  return 0, g.bodyY, g.hudW, g.topH
end

return L
