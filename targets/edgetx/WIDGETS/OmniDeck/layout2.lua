-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV), as ui.lua
local _ENV = OD_ENV or _ENV
--[[
  OmniDeck main page, Layout 2 (OmniDeck Setup "Main page layout"). Loaded by ui.lua the first
  time Layout 2 is shown, so Layout 1 carries none of it.

  No minimap: four columns under the top bar, the message line at the bottom.
    LINK   - link quality and RSSI as bars; CRSF: SNR and TX power under them
    HUD    - the same attitude indicator as Layout 1, narrower; airspeed and groundspeed as
             horizontal bars under it
    FLIGHT - flight time; altitude, vertical speed, home distance (+ total flown), efficiency
    BATT   - average cell (or pack) voltage, battery left and current as bars, used, pack
  Bars are solid, as Layout 1's battery: a white outline, the fill 2 px inside it. The flight's
  highest current and speeds, and its lowest cell voltage, are a red line across their bars.

  The fixed layer (page background, boxes, bar outlines, labels, dividers) is one bitmap per
  screen size, fixed/l2_WxH.png, made by tools/sim_edgetx.py --etx-panels from L.drawFixed; one
  drawBitmap instead of about 50 drawing calls. No file for this size: drawn live as before.
  Values are made into text only when they change (EdgeTX's Lua limit, as ui.lua's blocks).
]]

local L = {}
local X   -- ui.lua's helpers (L.init)
local I = math.floor
local function R(v) v = math.floor(v + 0.5) if v ~= v or v == math.huge or v == -math.huge then return 0 end return v end

-- boxed look: framed boxes on a dark slate page
local BG = lcd.RGB(12, 17, 24)
local BOX = lcd.RGB(24, 33, 45)
local EDGE = lcd.RGB(72, 104, 136)
local DARK = lcd.RGB(44, 56, 70)       -- dividers
local LABEL = lcd.RGB(150, 172, 196)
local OUTLINE = lcd.RGB(240, 240, 240) -- bar outlines (Layout 1's battery)
local GAP = 3                          -- between boxes
-- bar fills: darker than the status colours, as Layout 1's battery fill
local FILL_OK, FILL_WARN, FILL_BAD = lcd.RGB(35, 140, 60), lcd.RGB(190, 130, 10), lcd.RGB(190, 40, 40)
local FILL_CURR, FILL_AS, FILL_GS = lcd.RGB(30, 110, 170), lcd.RGB(30, 110, 170), lcd.RGB(30, 130, 110)
local MAXLINE = lcd.RGB(255, 60, 60)

function L.init(ctx) X = ctx end

-- CRSF extras (SNR, TX power) are read straight from the radio's sensors; looked up once,
-- again only after a model change (the widget is made again then)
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

-- text cache: remade only when the value changes
local tx = {}
local function fmt(key, v, f, ...)
  local c = tx[key]
  if c == nil then c = {} tx[key] = c end
  if c.v ~= v or c.t == nil then
    c.v = v
    c.t = (v == nil) and "--" or string.format(f, v, ...)
  end
  return c.t
end

local function lqCol(lq)
  if not lq then return X.COL.dim end
  return lq >= 70 and X.COL.ok or (lq >= 40 and X.COL.warn or X.COL.bad)
end
local function lqFill(lq)
  return (lq and lq < 40) and FILL_BAD or ((lq and lq < 70) and FILL_WARN or FILL_OK)
end
local function clamp(v) return math.max(0, math.min(1, v)) end

-- ---------------------------------------------------------------- geometry
-- every box, bar and text row, worked out once per screen size; L.drawFixed and L.draw share it
local geo = {}
local function geometry(W, H)
  local key = W .. "x" .. H
  local g = geo[key]
  if g then return g end
  g = {}
  -- one size up from the shared fonts (outdoor reading); the message line keeps the shared one
  local _, msgFont = X.fontFor(H)
  -- navigation box: fVal its big values (ALT, HOME, EFF), fVal2 one size down for a value too
  -- wide for the box (a distance in km / mi); fRow the VS row
  local fBig, fMid, fSmall = FONT_L, FONT_L, FONT_XS
  if H >= 400 then fBig, fMid, fSmall = FONT_L, FONT_L, FONT_STD end
  g.fBig, g.fMid, g.fSmall, g.fMsg = fBig, fMid, fSmall, msgFont
  g.fVal, g.fVal2, g.fRow = FONT_XL, FONT_L, FONT_STD
  lcd.font(g.fVal)
  local _, vh = lcd.getTextSize("0")
  lcd.font(g.fVal2)
  local _, vh2 = lcd.getTextSize("0")
  lcd.font(g.fRow)
  local _, rh = lcd.getTextSize("0")
  g.vh, g.vh2 = vh, vh2
  lcd.font(fSmall)
  local _, sh = lcd.getTextSize("A")
  lcd.font(fBig)
  local _, bh = lcd.getTextSize("0")
  lcd.font(fMid)
  local _, mh = lcd.getTextSize("0")
  g.sh = sh
  local barH = R(H * 0.09)
  local msgH = R(H * 0.075)
  local bodyY, bodyH = barH + GAP, H - barH - msgH - 2 * GAP
  g.barH, g.msgH, g.bodyY, g.bodyH = barH, msgH, bodyY, bodyH
  local lx = GAP
  local lw = R(W * 0.18) - GAP
  local hw = R(W * 0.42)
  local fw = R(W * 0.20)
  local hx = lx + lw + GAP
  local fx = hx + hw + GAP
  local bx = fx + fw + GAP
  local bw = W - GAP - bx
  local head = sh + bh - 2              -- a box's label + big value
  local vbw = math.max(8, I(lw * 0.26))

  -- LINK: header, two vertical bars, their labels / values, SNR / PWR rows (always kept)
  local L_ = { x = lx, y = bodyY, w = lw, h = bodyH, cx = lx + lw / 2 }
  L_.extraY = bodyY + bodyH - (2 * sh + 4) - 1
  L_.barTop = bodyY + 2 + head + 2
  L_.barBot = L_.extraY - 2 * sh - 5
  local gp = I((lw - 2 * vbw) / 3)
  L_.b1, L_.b2, L_.bw = lx + gp, lx + 2 * gp + vbw, vbw
  L_.ly = L_.barBot + 3
  g.link = L_

  -- HUD with the speed box under it: AS and GS, each a row of label, bar, value
  local spH = 2 * (sh + 4) + 4
  g.hud = { x = hx, y = bodyY, w = hw, h = bodyH - spH - GAP }
  local SP = { x = hx, y = bodyY + bodyH - spH, w = hw, h = spH }
  lcd.font(fSmall)
  local labW = lcd.getTextSize("GS") + 8
  local valW = lcd.getTextSize("888 km/h") + 8
  SP.barX, SP.barW = hx + labW, hw - labW - valW
  SP.row1, SP.row2 = SP.y + 3, SP.y + 3 + sh + 4
  SP.rowH = sh + 1
  g.spd = SP

  -- FLIGHT: time box, then the navigation box
  local F = { x = fx, w = fw, cx = fx + fw / 2, y = bodyY, tH = head + 2 }
  F.ny = bodyY + F.tH + GAP
  F.nh = bodyY + bodyH - F.ny
  -- ALT (label, big value), the VS row; HOME (label, big value, TOT); EFF (label with its
  -- unit, big number) centred in what is left. No GPS rows (the top bar has the fix and
  -- satellites) and no position.
  -- rows step by about 75-80 % of EdgeTX's line height (its glyphs; the rest is spacing)
  -- the spare height is shared evenly above and below the three sections
  local sl, vl, rl, tl = R(sh * 0.75), R(vh * 0.8), R(rh * 0.8), R(sh * 0.8)
  local pad = math.max(0, (F.nh - 8 - (sl + vl + rl) - (sl + vl + tl) - (sl + vl)) / 6)
  local y = F.ny + 2 + pad
  F.alt = y
  F.altV = y + sl
  F.vs = F.altV + vl
  F.div1 = F.vs + rl + pad
  y = F.div1 + 3 + pad
  F.home = y
  F.homeV = y + sl
  F.tot = F.homeV + vl
  F.div2 = F.tot + tl + pad
  F.eff = F.div2 + 3 + pad
  F.effV = F.eff + sl
  -- EFF's number one size down when the box has no spare height for three big values (480x272)
  F.effSmall = pad < 4
  F.fit = fw - 4                         -- widest big value (2 px each side)
  g.flight = F

  -- BATT: main box (voltage, two vertical bars), the USED / PACK box under it
  local B = { x = bx, y = bodyY, w = bw, cx = bx + bw / 2 }
  B.botH = 2 * sh + 6
  B.mainH = bodyH - B.botH - GAP
  B.barTop = bodyY + 2 + head + 2
  B.barBot = bodyY + B.mainH - 2 * sh - 6
  local bbw = math.max(8, I(bw * 0.26))
  local bg = I((bw - 2 * bbw) / 3)
  -- bars centred at a quarter and three quarters of the box: room for LEFT / CURR under them
  B.b1, B.b2, B.bw = I(bx + bw / 4 - bbw / 2), I(bx + 3 * bw / 4 - bbw / 2), bbw
  B.ly = B.barBot + 3
  B.ey = bodyY + bodyH - B.botH + 3
  g.batt = B
  geo[key] = g
  return g
end

-- ---------------------------------------------------------------- fixed layer
local function panel(x, y, w, h)
  lcd.color(BOX)
  lcd.drawFilledRectangle(I(x), I(y), I(w), I(h))
  lcd.color(EDGE)
  lcd.drawRectangle(I(x), I(y), I(w), I(h))
end
local function label(x, y, t, flags)
  lcd.drawText(I(x), I(y), t, flags)
end
local function outline(x, y, w, h)
  lcd.drawRectangle(I(x), I(y), I(w), I(h))
end

-- everything that does not change: the page background, boxes, bar outlines, labels, dividers
function L.drawFixed(W, H)
  local g = geometry(W, H)
  local sh = g.sh
  lcd.color(BG)
  lcd.drawFilledRectangle(0, g.barH, W, H - g.barH - g.msgH)
  local l, f, b, sp, hd = g.link, g.flight, g.batt, g.spd, g.hud
  panel(l.x, l.y, l.w, l.h)
  panel(f.x, f.y, f.w, f.tH)
  panel(f.x, f.ny, f.w, f.nh)
  panel(b.x, b.y, b.w, b.mainH)
  panel(b.x, b.y + g.bodyH - b.botH, b.w, b.botH)
  panel(sp.x, sp.y, sp.w, sp.h)
  lcd.color(EDGE)
  lcd.drawRectangle(I(hd.x), I(hd.y), I(hd.w), I(hd.h))
  -- bar outlines
  lcd.color(OUTLINE)
  if l.barBot - l.barTop > 20 then
    outline(l.b1, l.barTop, l.bw, l.barBot - l.barTop)
    outline(l.b2, l.barTop, l.bw, l.barBot - l.barTop)
  end
  if b.barBot - b.barTop > 20 then
    outline(b.b1, b.barTop, b.bw, b.barBot - b.barTop)
    outline(b.b2, b.barTop, b.bw, b.barBot - b.barTop)
  end
  outline(sp.barX, sp.row1, sp.barW, sp.rowH)
  outline(sp.barX, sp.row2, sp.barW, sp.rowH)
  -- dividers
  lcd.color(DARK)
  lcd.drawFilledRectangle(I(f.x + 4), I(f.div1), I(f.w - 8), 1)
  lcd.drawFilledRectangle(I(f.x + 4), I(f.div2), I(f.w - 8), 1)
  -- labels
  lcd.font(g.fSmall)
  lcd.color(LABEL)
  label(l.cx, l.y + 2, "LINK", CENTERED)
  label(l.b1 + l.bw / 2, l.ly, "LQ", CENTERED)
  label(l.b2 + l.bw / 2, l.ly, "RSSI", CENTERED)
  label(sp.x + 4, sp.row1, "AS")
  label(sp.x + 4, sp.row2, "GS")
  label(f.cx, f.y + 2, "FLIGHT TIME", CENTERED)
  label(f.cx, f.alt, "ALT", CENTERED)
  label(f.cx, f.home, "HOME", CENTERED)
  lcd.font(g.fRow)
  label(f.x + 4, f.vs, "VS")
  -- LEFT / CURR only where both fit side by side (not at 480x272: the values' % and A say it)
  if lcd.getTextSize("LEFT") + lcd.getTextSize("CURR") + 8 <= b.w then
    label(b.b1 + b.bw / 2, b.ly, "LEFT", CENTERED)
    label(b.b2 + b.bw / 2, b.ly, "CURR", CENTERED)
  end
  label(b.x + 4, b.ey, "mAh")
end

local fixedBmps = {}
local function fixedBitmap(W, H)
  local key = W .. "x" .. H
  local b = fixedBmps[key]
  if b == nil then
    local ok, bmp = pcall(lcd.loadBitmap, (OD_ROOT or "") .. "fixed/l2_" .. key .. ".png")
    b = (ok and bmp) or false
    fixedBmps[key] = b
  end
  return b or nil
end

-- ---------------------------------------------------------------- live layer
-- solid fills inside the outlines (2 px in); mx: the flight's highest as a red line
local function vfill(x, y, w, h, frac, col, mx)
  if frac and frac > 0 then
    local fh = (h - 4) * clamp(frac)
    lcd.color(col)
    lcd.drawFilledRectangle(I(x + 2), I(y + h - 2 - fh), I(w - 4), I(math.max(1, fh)))
  end
  if mx and mx > 0 then
    lcd.color(MAXLINE)
    lcd.drawFilledRectangle(I(x + 1), I(y + h - 2 - (h - 4) * clamp(mx) - 1), I(w - 2), 2)
  end
end
local function hfill(x, y, w, h, frac, col, mx)
  if frac and frac > 0 then
    lcd.color(col)
    lcd.drawFilledRectangle(I(x + 2), I(y + 2), I(math.max(1, (w - 4) * clamp(frac))), I(h - 4))
  end
  if mx and mx > 0 then
    lcd.color(MAXLINE)
    lcd.drawFilledRectangle(I(x + 2 + (w - 4) * clamp(mx) - 1), I(y + 1), 2, I(h - 2))
  end
end

local function bigValue(cx, y, sh, value, col, fBig)
  lcd.font(fBig)
  lcd.color(col or X.COL.txt)
  lcd.drawText(I(cx), I(y + sh), value, CENTERED)
end

local function linkLive(g, s)
  local l, sh = g.link, g.sh
  local lq = s.lq and math.floor(s.lq)
  bigValue(l.cx, l.y, sh, lq and fmt("lq", lq, "%d%%") or "--", lqCol(lq), g.fBig)
  -- RSSI: CRSF dBm (about -120 weak .. -50 strong), S.Port 0..100
  local rs = s.rssi
  local rsFrac = nil
  if rs then rsFrac = rs < 0 and clamp((rs + 120) / 70) or clamp(rs / 100) end
  if l.barBot - l.barTop > 20 then
    vfill(l.b1, l.barTop, l.bw, l.barBot - l.barTop, lq and lq / 100, lqFill(lq))
    vfill(l.b2, l.barTop, l.bw, l.barBot - l.barTop, rsFrac, FILL_OK)
  end
  lcd.font(g.fSmall)
  lcd.color(X.COL.txt)
  lcd.drawText(I(l.b1 + l.bw / 2), I(l.ly + sh - 1), lq and fmt("lq2", lq, "%d") or "--", CENTERED)
  lcd.drawText(I(l.b2 + l.bw / 2), I(l.ly + sh - 1), rs and fmt("rs", math.floor(rs), "%d") or "--", CENTERED)
  -- CRSF only: SNR and TX power (their labels too: the rows stay empty on other links)
  if s.link == "CRSF" then
    local snr, pwr = crsfVal("RSNR"), crsfVal("TPWR")
    if snr or pwr then
      local ey = l.extraY
      lcd.color(LABEL)
      lcd.drawText(I(l.x + 4), I(ey), "SNR")
      lcd.drawText(I(l.x + 4), I(ey + sh + 2), "PWR")
      lcd.color(X.COL.txt)
      lcd.drawText(I(l.x + l.w - 4), I(ey), snr and fmt("snr", snr, "%ddB") or "--", RIGHT)
      lcd.drawText(I(l.x + l.w - 4), I(ey + sh + 2), pwr and fmt("pwr", pwr, "%dmW") or "--", RIGHT)
    end
  end
end

-- airspeed and groundspeed on one scale: the larger of 25 m/s or 1.25 x the flight's highest
local function speedLive(g, s, u, f)
  local sp = g.spd
  local mA, mG = f and f.maxAspd, f and f.maxGspd
  local smax = math.max(25, math.max(mA or 0, mG or 0) * 1.25)
  hfill(sp.barX, sp.row1, sp.barW, sp.rowH, s.aspd and s.aspd / smax, FILL_AS, mA and mA / smax)
  hfill(sp.barX, sp.row2, sp.barW, sp.rowH, s.gspd and s.gspd / smax, FILL_GS, mG and mG / smax)
  lcd.font(g.fSmall)
  lcd.color(X.COL.txt)
  local vx = sp.x + sp.w - 4
  lcd.drawText(I(vx), I(sp.row1), s.aspd and fmt("as" .. u.spdLbl, R(u.spd(s.aspd)), "%d " .. u.spdLbl) or "--", RIGHT)
  lcd.drawText(I(vx), I(sp.row2), s.gspd and fmt("gs" .. u.spdLbl, R(u.spd(s.gspd)), "%d " .. u.spdLbl) or "--", RIGHT)
end

-- a big value in the navigation box; one size down when too wide for it (a distance in km / mi),
-- bottom-aligned with where the big one would sit
local function navValue(g, cx, y, t)
  lcd.font(g.fVal)
  if lcd.getTextSize(t) > g.flight.fit then
    lcd.font(g.fVal2)
    y = y + g.vh - g.vh2
  end
  lcd.color(X.COL.txt)
  lcd.drawText(I(cx), I(y), t, CENTERED)
end

local clock = { sec = nil, txt = "--" }
local function flightLive(g, s, u, f)
  local F, sh = g.flight, g.sh
  -- flight time: running white, the last flight's dimmed until the next arming (as Layout 1)
  local ft, running = X.FS.timer(os.clock())
  local fts = "--"
  if ft then
    local sec = math.floor(ft)
    if sec ~= clock.sec then
      clock.sec = sec
      clock.txt = sec >= 3600
        and string.format("%d:%02d:%02d", math.floor(sec / 3600), math.floor(sec / 60) % 60, sec % 60)
        or string.format("%02d:%02d", math.floor(sec / 60), sec % 60)
    end
    fts = clock.txt
  end
  bigValue(F.cx, F.y, sh, fts, (ft and not running) and X.COL.dim or X.COL.txt, g.fBig)
  -- ALT: whole metres / feet, never km (as Layout 1's ALT block and the HUD tape)
  local rx = F.x + F.w - 4
  navValue(g, F.cx, F.altV, s.alt and fmt("alt" .. u.altLbl, R(u.alt(s.alt)), "%d" .. u.altLbl) or "--")
  lcd.font(g.fRow)
  lcd.color(X.COL.txt)
  local vs = s.vspd and math.floor(u.alt(s.vspd) * 10 + 0.5) / 10
  lcd.drawText(I(rx), I(F.vs), vs and fmt("vs" .. u.altLbl, vs, "%+.1f " .. u.altLbl .. "/s") or "--", RIGHT)
  -- home distance, total flown under it
  navValue(g, F.cx, F.homeV, u.distF(s.homeDist))
  if f and f.dist then
    lcd.font(g.fSmall)
    lcd.color(LABEL)
    lcd.drawText(I(F.cx), I(F.tot), "TOT " .. u.distF(f.dist), CENTERED)
  end
  -- efficiency: the unit on the label, the number big
  lcd.font(g.fSmall)
  lcd.color(LABEL)
  lcd.drawText(I(F.cx), I(F.eff), "EFF " .. u.effLbl, CENTERED)
  if F.effSmall then
    lcd.font(g.fVal2)
    lcd.color(X.COL.txt)
    lcd.drawText(I(F.cx), I(F.effV), u.effNum(f), CENTERED)
  else
    navValue(g, F.cx, F.effV, u.effNum(f))
  end
end

local function battLive(g, s, u, f)
  local B, sh = g.batt, g.sh
  -- the big figure as Layout 1's battery block: average cell or pack voltage (Setup)
  local cells = u.cells or 0
  local lbl, val = "BATT", s.volt and fmt("v", s.volt, "%.1fV") or "--"
  if s.volt and cells > 0 and u.battMain ~= 1 then lbl, val = "AVE CELL", fmt("cell", s.volt / cells, "%.2fV") end
  lcd.font(g.fSmall)
  lcd.color(LABEL)
  lcd.drawText(I(B.cx), I(B.y + 2), lbl, CENTERED)
  local vcol = (u.alarmV == 2 and X.COL.bad) or (u.alarmV == 1 and X.COL.warn) or X.COL.txt
  bigValue(B.cx, B.y, sh, val, vcol, g.fBig)
  -- bars: battery left (needs the capacity); current against the larger of 20 A or 1.25 x the
  -- flight's highest, which is the red line
  local left = X.battLeft(s)
  local mC = f and f.maxCurr
  local cmax = math.max(20, (mC or 0) * 1.25)
  if B.barBot - B.barTop > 20 then
    local bh = B.barBot - B.barTop
    -- the red line: the flight's lowest cell voltage on a 3.3 - 4.2 V scale (cell count known)
    local mV = (f and f.minVolt and cells > 0) and math.max(0.005, (f.minVolt / cells - 3.3) / 0.9) or nil
    vfill(B.b1, B.barTop, B.bw, bh, left,
      (s.battFs or (left and left < 0.15)) and FILL_BAD or ((left and left < 0.3) and FILL_WARN or FILL_OK), mV)
    vfill(B.b2, B.barTop, B.bw, bh, s.curr and s.curr / cmax, FILL_CURR, mC and mC / cmax)
  end
  lcd.font(g.fSmall)
  lcd.color(X.COL.txt)
  lcd.drawText(I(B.b1 + B.bw / 2), I(B.ly + sh - 1), left and fmt("left", R(left * 100), "%d%%") or "--", CENTERED)
  lcd.drawText(I(B.b2 + B.bw / 2), I(B.ly + sh - 1), s.curr and fmt("curr", s.curr, "%.1fA") or "--", CENTERED)
  -- used, and the other voltage (bottom box)
  local rx = B.x + B.w - 4
  lcd.color(LABEL)
  lcd.drawText(I(B.x + 4), I(B.ey + sh), (cells > 0 and u.battMain ~= 1) and "PACK" or "CELL")
  lcd.color((s.cap and s.cap > 0 and s.mah and s.mah > 0.8 * s.cap) and X.COL.warn or X.COL.txt)
  lcd.drawText(I(rx), I(B.ey), s.mah and fmt("mah", R(s.mah), "%d") or "--", RIGHT)
  lcd.color(X.COL.txt)
  local other = "--"
  if s.volt and cells > 0 then
    other = (u.battMain ~= 1) and fmt("v2", s.volt, "%.1fV") or fmt("cell2", s.volt / cells, "%.2fV")
  end
  lcd.drawText(I(rx), I(B.ey + sh), other, RIGHT)
end

local function liveAll(g, s, u)
  local f = X.FS.live()
  linkLive(g, s)
  speedLive(g, s, u, f)
  flightLive(g, s, u, f)
  battLive(g, s, u, f)
end

function L.draw(w, W, H, s, u)
  local g = geometry(W, H)
  local safe = X.safe
  local bmp = fixedBitmap(W, H)
  if bmp then lcd.drawBitmap(0, g.barH, bmp) else safe("l2fixed", L.drawFixed, W, H) end
  safe("bar", X.topBar, w, 0, 0, W, g.barH, s, u, H)
  local hd = g.hud
  safe("hud", X.HUD.draw, hd.x + 1, hd.y + 1, hd.w - 2, hd.h - 2, s, u, true)
  if s.armed == false and X.T.alive() then safe("arm", X.HUD.armStatus, hd.x + 1, hd.y + 1, hd.w - 2, hd.h - 2, s) end
  safe("l2live", liveAll, g, s, u)
  safe("msg", X.msgLine, 0, H - g.msgH, W, g.msgH, s, g.fMsg)
end

-- tools/sim_edgetx.py --etx-panels: the fixed layer's area, and the HUD box (its overlay bitmap)
function L.exportFixed(W, H)
  local g = geometry(W, H)
  L.drawFixed(W, H)
  return 0, g.barH, W, H - g.barH - g.msgH
end
function L.hudBox(W, H)
  local hd = geometry(W, H).hud
  return hd.x + 1, hd.y + 1, hd.w - 2, hd.h - 2
end

return L
