-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV). EdgeTX 2.9 breaks loadScript's
-- env argument (_ENV nil), so the module sets it itself; on Ethos OD_ENV is nil and nothing changes.
local _ENV = OD_ENV or _ENV
--[[
  TOOLS page: one tap does what a stick gesture or a GCS button does (Marcin 2026-12-05).
  The flight controller is detected, never chosen: INAV and Betaflight by MSP_FC_VARIANT,
  ArduPilot by its telemetry (PX4 by its heartbeat / mode text: no tools).
  Commands go over the PARAMS module's link (params.lua P.TL): MSP for INAV / Betaflight,
  COMMAND_LONG for ArduPilot (MAVlite over S.Port / F.Port and, Stratos firmware, ELRS / Crossfire;
  MAVLink over mLRS cbridge). Every command is refused while armed.

  INAV:       calibrate acc / mag, profile 1-3, battery profile 1-3 (both saved by INAV), save, reboot
  Betaflight: calibrate acc / mag, PID profile 1-4, rate profile 1-4, acc trim (as the stick trims,
              one step a tap), save, reboot; profile and trim changes are stored after the disarm
  ArduPilot:  reboot, baro + airspeed zero (any MAVlite), level, simple accel, gyro, compass with
              the nose north (Stratos firmware with tools, or mLRS cbridge)
]]
local M = {}
local floor = math.floor
local cur = 0             -- wheel cursor (0 = none: ENTER turns the page)
local boxes = {}
local confirm, confirmAt = nil, 0   -- a button that needs a second tap (reboot, compass)

local CONFIRM_S = 3
local AP_EXT = "needs Stratos firmware with tools, or mLRS cbridge"

-- the buttons of this flight controller: rows of { caption, { button, ... } }
local function inavRows(IN)
  local prof, bat = {}, {}
  for i = 1, 3 do
    prof[i] = { label = tostring(i), cmd = 210, pl = { i - 1 }, ok = "Profile " .. i .. " active and saved", on = IN.tprof == i - 1, name = "Profile " .. i }
    bat[i] = { label = tostring(i), cmd = 0x2018, pl = { i - 1 }, ok = "Battery profile " .. i .. " active and saved", on = IN.tbat == i - 1, name = "Battery " .. i }
  end
  return {
    { "Calibrate", { { label = "Acc", name = "Acc calibration", cmd = 205, ok = "Acc calibration: keep the model level and still" },
                     { label = "Mag", name = "Mag calibration", cmd = 206, ok = "Mag calibration: turn the model on every axis for 30 s" } } },
    { "Profile", prof },
    { "Battery", bat },
    { "Settings", { { label = "Save", name = "Save", cmd = 250, k = "save", ok = "Settings saved" },
                    { label = "Reboot", name = "Reboot", cmd = 68, k = "reboot", ok = "Rebooting...", sure = true } } },
  }
end

local function bfRows(IN, TL)
  local pid, rate = {}, {}
  for i = 1, 4 do
    pid[i] = { label = tostring(i), cmd = 210, pl = { i - 1 }, k = "bfprof", ok = "PID profile " .. i .. " active (stored after disarm)", on = IN.profile == i - 1, name = "PID profile " .. i }
    rate[i] = { label = tostring(i), cmd = 210, pl = { 128 + i - 1 }, k = "bfprof", ok = "Rate profile " .. i .. " active (stored after disarm)", on = IN.rprof == i - 1, name = "Rate profile " .. i }
  end
  local tr = TL.trim
  local trimOk = tr and string.format("Acc trim pitch %d  roll %d (stored after disarm)", tr[1], tr[2]) or nil
  local function trim(lbl, dp, dr)
    return { label = lbl, name = "Acc trim", cmd = 240, k = "trimread", dp = dp, dr = dr, okFn = true }
  end
  return {
    { "Calibrate", { { label = "Acc", name = "Acc calibration", cmd = 205, ok = "Acc calibration: keep the model level and still" },
                     { label = "Mag", name = "Mag calibration", cmd = 206, ok = "Mag calibration: turn the model on every axis for 30 s" } } },
    { "PID prof", pid },
    { "Rate prof", rate },
    { "Acc trim", { trim("Pitch +", 1, 0), trim("Pitch -", -1, 0), trim("Roll -", 0, -1), trim("Roll +", 0, 1) }, trimOk },
    { "Settings", { { label = "Save", name = "Save", cmd = 250, k = "save", ok = "Settings saved" },
                    { label = "Reboot", name = "Reboot", cmd = 68, k = "reboot", ok = "Rebooting...", sure = true } } },
  }
end

local function apRows()
  local function cal(label, name, p, ok)
    return { label = label, name = name, ap = true, cmd = 241, p = p, wait = 8, ok = ok, fail = "failed (" .. AP_EXT .. ", or see messages)" }
  end
  return {
    { "Calibrate", { cal("Level", "Level", { 0, 0, 0, 0, 2 }, "Level set from the model's attitude now"),
                     cal("Accel", "Simple accel", { 0, 0, 0, 0, 4 }, "Accel calibrated (model level)"),
                     cal("Gyro", "Gyro", { 1 }, "Gyros calibrated") } },
    { "Sensors", { cal("Baro/ASPD", "Baro + airspeed", { 0, 0, 1 }, "Baro (and airspeed) zeroed"),
                   { label = "Compass N", name = "Compass (nose north)", ap = true, cmd = 42006, p = { 0, 0, 0, 0 }, wait = 5,
                     ok = "Compass calibrated with the nose north", sure = true, fail = "failed (needs a GPS fix and the nose north; see messages)" } } },
    { "System", { { label = "Reboot", name = "Reboot", ap = true, cmd = 246, p = { 1, 0 }, wait = 3, k = "reboot", ok = "Rebooting...", sure = true } } },
  }
end

-- what is connected: "INAV", "BTFL", "AP", "PX4" or nil (not known yet), plus the rows
local function current(P, s)
  if s.fc == "INAV/BF" then
    local v = P.inav.variant
    if v == "INAV" then return "INAV", inavRows(P.inav) end
    if v == "BTFL" then return "BTFL", bfRows(P.inav, P.TL) end
    return nil, nil
  end
  if s.fc == "ArduPilot" then
    if s.mavFc then return "MAV", nil end   -- Betaflight / INAV over mLRS MAVLink (telem.lua)
    if s.px4 or (P.mav and P.mav.ap == 12) then return "PX4", nil end
    return "AP", apRows()
  end
  return nil, nil
end

local function flat(rows)
  local L = {}
  for _, r in ipairs(rows or {}) do for _, b in ipairs(r[2]) do L[#L + 1] = b end end
  return L
end

-- one button pressed
local function press(P, b)
  local TL = P.TL
  if P.armedNow then TL.done("Disarm first", "bad") return end
  if not TL.ready() then TL.done("Not connected yet", "warn") return end
  if TL.busy() then TL.done("Waiting for the last command", "warn") return end
  local now = os.clock()
  if b.sure and not (confirm == b.name and now - confirmAt <= CONFIRM_S) then
    confirm, confirmAt = b.name, now
    TL.done("Tap " .. b.label .. " again to confirm", "warn")
    return
  end
  confirm = nil
  local a = { cmd = b.cmd, pl = b.pl, p = b.p, label = b.name or b.label, k = b.k, ok = b.ok,
              dp = b.dp, dr = b.dr, wait = b.wait, fail = b.fail }
  if b.okFn then a.ok = "Acc trim changed (stored after disarm)" end
  TL.run(a)
end

function M.wakeup(P, s) P.toolsWakeup(s) end

function M.paint(P, w, W, H, s, u, ctx)
  local C = ctx.COL
  local _, fMid, fSmall = ctx.fontFor(H)
  boxes = {}
  local barH = floor(H * 0.09)
  ctx.topBar(w, 0, 0, W, barH, s, u, H)
  lcd.color(C.panel)
  lcd.drawFilledRectangle(0, barH, W, H - barH)
  local TL = P.TL
  local kind, rows = current(P, s)
  local why, more = TL.blocked(s)
  local msg = nil
  if kind == "PX4" then why, more = "No tools for PX4", "Calibrate in QGroundControl."
  elseif kind == "MAV" then why, more = "No tools over MAVLink", s.mavFc .. " over mLRS MAVLink: use its Configurator."
  elseif why then why = (string.gsub(why, "^Parameters", "Tools"))
  elseif not kind or not TL.ready() then
    msg = (P.inav.state == "reboot") and "Rebooting..." or "Connecting to the flight controller..."
  end
  if why or msg then
    lcd.font(fMid)
    lcd.color(why and C.warn or C.dim)
    lcd.drawText(W / 2, floor(H * 0.42), why or msg, CENTERED)
    if more and more ~= "" then
      lcd.font(fSmall)
      lcd.color(C.dim)
      local _, lh = lcd.getTextSize("A")
      local y = floor(H * 0.56)
      for part in string.gmatch(more .. "\n", "(.-)\n") do
        lcd.drawText(W / 2, y, part, CENTERED)
        y = y + lh + 2
      end
    end
    return
  end

  lcd.font(fSmall)
  local _, sh = lcd.getTextSize("A")
  -- top line: what is connected and its state
  local head
  if kind == "AP" then
    local l = TL.link()
    head = "ArduPilot  " .. (l == "MAVLINK" and "MAVLink (mLRS)" or "MAVlite (" .. tostring(s.link) .. ")")
  elseif kind == "INAV" then
    local IN = P.inav
    head = string.format("INAV %s  profile %s  battery %s", IN.ver or "?",
      IN.tprof and tostring(IN.tprof + 1) or "?", IN.tbat and tostring(IN.tbat + 1) or "?")
  else
    head = P.inavLine() or ""
  end
  local armed = P.armedNow
  lcd.color(C.dim)
  lcd.drawText(6, barH + 3, head)
  lcd.color(armed and C.bad or C.ok)
  local st = armed and "ARMED: tools locked" or "DISARMED"
  local stw = lcd.getTextSize(st)
  lcd.drawText(W - stw - 6, barH + 3, st)

  -- result line at the bottom
  local resH = sh + 8
  local ry = H - resH
  if TL.res and TL.res ~= "" then
    lcd.color(C[TL.resCol or "dim"] or C.dim)
    lcd.drawText(6, ry + 4, TL.res)
  elseif kind == "AP" and TL.link() ~= "MAVLINK" then
    lcd.color(C.dim)
    lcd.drawText(6, ry + 4, "Level / Accel / Gyro / Compass: " .. AP_EXT)
  end

  -- the rows: a caption column, then the buttons side by side
  local y0, y1 = barH + sh + 8, ry - 2
  local n = #rows
  local rowH = math.min(floor((y1 - y0) / n), floor(H * 0.16))
  local capW = floor(W * 0.18)
  local L = flat(rows)
  if cur > #L then cur = 0 end
  local idx = 0
  lcd.font(fMid)
  local _, th = lcd.getTextSize("A")
  for ri, r in ipairs(rows) do
    local y = y0 + (ri - 1) * rowH
    lcd.font(fSmall)
    lcd.color(C.dim)
    lcd.drawText(6, y + floor((rowH - sh) / 2), r[1])
    lcd.font(fMid)
    local bs = r[2]
    local gap = 6
    local bw = floor((W - capW - 6 - gap * (#bs - 1)) / #bs)
    for bi, b in ipairs(bs) do
      idx = idx + 1
      local x = capW + (bi - 1) * (bw + gap)
      local bh = rowH - 6
      lcd.color(C.tile)
      lcd.drawFilledRectangle(x, y + 2, bw, bh)
      local edge = (idx == cur and C.home) or (b.on and C.ok) or (armed and C.dim) or C.dim
      lcd.color(edge)
      lcd.drawRectangle(x, y + 2, bw, bh)
      if idx == cur then lcd.drawRectangle(x + 1, y + 3, bw - 2, bh - 2) end
      lcd.color(armed and C.dim or (b.on and C.ok) or (confirm == b.name and C.warn) or C.txt)
      local tw = lcd.getTextSize(b.label)
      lcd.drawText(x + floor((bw - tw) / 2), y + 2 + floor((bh - th) / 2), b.label)
      boxes[#boxes + 1] = { x = x, y = y + 2, w = bw, h = bh, b = b }
    end
  end
  -- Betaflight trim values, once read
  for _, r in ipairs(rows) do
    if r[3] and not (TL.res and TL.res ~= "") then
      lcd.font(fSmall)
      lcd.color(C.dim)
      lcd.drawText(6, ry + 4, r[3])
    end
  end
end

-- touch: a button, or "next" (anything else turns the page, as on the other pages)
function M.tap(P, s, x, y)
  for _, bx in ipairs(boxes) do
    if x >= bx.x and x <= bx.x + bx.w and y >= bx.y and y <= bx.y + bx.h then
      press(P, bx.b)
      return true
    end
  end
  return "next"
end

-- keys: the wheel walks the buttons, ENTER presses (with none picked: next page), RTN lets go / next page
function M.key(P, s, k)
  local _, rows = current(P, s)
  local L = flat(rows)
  if k == "right" then cur = (#L > 0) and (cur % #L + 1) or 0 return true end
  if k == "left" then cur = (#L > 0) and ((cur - 2) % #L + 1) or 0 return true end
  if k == "enter" then
    if cur == 0 or not L[cur] then return "next" end
    press(P, L[cur])
    return true
  end
  if k == "back" then
    if cur ~= 0 then cur = 0 return true end
    return "next"
  end
  return false
end

M._cur = function() return cur end
M._boxes = function() return boxes end
return M
