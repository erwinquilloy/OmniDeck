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
              one step a tap), save, erase the blackbox flash chip, reboot; profile and trim changes
              are stored after the disarm
  ArduPilot:  reboot, baro + airspeed zero (any MAVlite), level, simple accel, gyro, compass with
              the nose north (Stratos firmware with tools, or mLRS cbridge)

  Calibration progress (INAV / Betaflight): neither says when a calibration is done, so the page reads it.
  INAV:       MSP_CALIBRATION_DATA 14 (fc_msp.c): acc position flags u8 (0x3F = calibrated), acc zero
              3 x s16, acc gain 3 x s16, mag zero 3 x s16. The acc calibration takes 6 sides, one tap
              each, and starts again at "level" (acceleration.c); the mag calibration zeroes the offsets,
              collects for mag_calibration_time (30 s) and writes the new ones. Both save themselves.
  Betaflight: the CALIBRATING arming disable flag (bit 12) of MSP_STATUS_EX, set while the acc or mag
              calibration runs (core.c isCalibrating). Mag: it waits up to 15 s for movement, then
              calibrates 30 s and saves; with no movement it stops at 15 s and saves nothing (compass.c).
  ArduPilot answers each calibration when it is done (COMMAND_ACK): nothing to watch.

  Blackbox erase (Betaflight, MSP_DATAFLASH_ERASE 72, GitHub issue #4; 4.5.2 / 2025.12.5 / 2026.6.2 / 2026.12.2):
  answered at once, the chip then takes seconds to minutes (W25Q128: 40 s, 200 s at most). "Used" reads 0
  from the start: only the ready flag of MSP_DATAFLASH_SUMMARY 70 says when it is done. Sent once and
  never again by itself: a second erase makes Betaflight wait in its main loop until the first is through.
  With the blackbox on another device (SD card, serial) Betaflight answers and erases nothing.
]]
local M = {}
local floor = math.floor
local cur = 0             -- wheel cursor (0 = none: ENTER turns the page)
local boxes = {}
local confirm, confirmAt = nil, 0   -- a button that needs a second tap (reboot, compass, erase)

local CONFIRM_S = 3
local AP_EXT = "needs Stratos firmware with tools, or mLRS cbridge"

local cal = nil          -- the calibration (or erase) being watched { fc, what = "acc" | "mag" | "bb", t0, judge, f0, n0, run }
local cd = nil           -- INAV's last calibration data { f = position flags, mz = mag zero, sent = }
local bb = nil           -- Betaflight's last blackbox summary { ready, chip, size, used = bytes, sent =, at = }
local bbFrom = 0         -- the last erase: what was read before it is no longer true
local pollAt = -10
local home = false       -- Reboot pressed: the main page once it has gone out
local wokeAt = 0         -- last wakeup of this page
-- INAV position flag bit -> side, in the order they are named (getPrimaryAxisIndex + the Configurator
-- bit map in acceleration.c; X up = nose up, Y up = right side down, from the imu.c / osd.c signs)
local SIDES = { { 0, "level" }, { 1, "upside down" }, { 3, "nose up" }, { 5, "nose down" },
                { 4, "left down" }, { 2, "right down" } }

local function bit(v, i) return floor(v / 2 ^ i) % 2 == 1 end
local function s16(b, o) local v = (b[o] or 0) + (b[o + 1] or 0) * 256 return v >= 32768 and v - 65536 or v end
local function mb(b, o) return ((b[o] or 0) + (b[o + 1] or 0) * 256 + (b[o + 2] or 0) * 65536 + (b[o + 3] or 0) * 16777216) / 1048576 end
-- sides done, and the ones still to do
local function accSides(f)
  local n, miss = 0, {}
  for _, sd in ipairs(SIDES) do
    if bit(f, sd[1]) then n = n + 1 else miss[#miss + 1] = sd[2] end
  end
  return n, table.concat(miss, ", ")
end
local function say(TL, text, col) if TL.res ~= text or TL.resCol ~= col then TL.done(text, col) end end

-- INAV: read MSP_CALIBRATION_DATA (a poll: a tap goes before it)
local function pollInav(P)
  if not P.TL.free() then return end
  local sent = os.clock()
  pollAt = sent
  P.TL.q = { cmd = 14, poll = true, label = "Calibration data", hook = function(b, err)
    if b and not err and #b >= 19 then cd = { f = b[1] or 0, mz = { s16(b, 14), s16(b, 16), s16(b, 18) }, sent = sent } end
  end }
end

-- Betaflight: read MSP_DATAFLASH_SUMMARY -> flags u8 (bit 0 ready, bit 1 a chip is there), sectors u32,
-- size u32, used u32 (a poll, as above)
local function pollBb(P)
  if not P.TL.free() then return end
  local sent = os.clock()
  pollAt = sent
  P.TL.q = { cmd = 70, poll = true, label = "Blackbox", hook = function(b, err)
    if b and not err and #b >= 13 then
      bb = { ready = bit(b[1], 0), chip = bit(b[1], 1), size = mb(b, 6), used = mb(b, 10), sent = sent, at = os.clock() }
    end
  end }
end
local function bbNow() return bb ~= nil and bb.sent > bbFrom and os.clock() - bb.at < 10 and bb or nil end   -- not an old answer

-- the blackbox erase: one step per wakeup
local function watchBb(P, c)
  local TL, now = P.TL, os.clock()
  if now - pollAt >= 2 then pollBb(P) end
  local z = bb and bb.sent >= c.judge and bb or nil
  if now - math.max(z and z.at or c.t0, c.back or 0) > 60 then   -- (some chips keep Betaflight from answering while they erase)
    cal = nil
    say(TL, "Blackbox: no answer from Betaflight, check it in the Configurator", "bad")
  elseif not z then
    say(TL, c.lost and "Erase: no answer yet, reading the blackbox" or "Erasing the blackbox...", "warn")
  elseif not z.ready then
    c.run = true
    say(TL, string.format("Erasing the blackbox: %d s (can take minutes)", floor(now - c.t0)), "warn")
  elseif z.used == 0 and (c.run or not c.lost or c.u0 > 0) then
    cal = nil
    say(TL, string.format("Blackbox erased (%.1f MB free)", z.size), "ok")
  elseif not c.again then
    c.again, c.judge = true, now   -- can be a late answer to a read from before the erase: a fresh one has to agree
  else
    cal = nil
    say(TL, c.lost and "Not erased: no answer from Betaflight, try again"
      or "Not erased: Betaflight's blackbox isn't set to the flash chip", "bad")
  end
end

-- the calibration being watched: one step per wakeup
local function watch(P)
  local TL, IN, now, c = P.TL, P.inav, os.clock(), cal
  if c.what == "bb" then watchBb(P, c) return end
  if c.fc == "INAV" then
    if now - pollAt >= (c.what == "mag" and 2 or 1) then pollInav(P) end
    if not cd or cd.sent < c.judge then
      if now - c.t0 > 8 then cal = nil say(TL, "Calibration: INAV doesn't answer the progress read", "warn") end
      return
    end
    if c.what == "acc" then
      local f = cd.f
      -- no change can be a late answer to a read from before the tap (over mLRS a slow request is
      -- sent again and INAV answers each copy): only a second, fresh read that agrees counts
      if f == c.f0 and not c.again then c.again, c.judge = true, now + 1.5 return end
      cal = nil
      if f == 63 then
        -- 0x3F before the tap too: calibrated, and a side other than level is not taken
        if c.f0 and c.f0 ~= 63 then say(TL, "Acc calibrated and saved (6 of 6 sides)", "ok")
        else say(TL, "Not taken: INAV is calibrated, start again with the model level", "warn") end
        return
      end
      if f == 0 and c.n0 == 5 then say(TL, "Acc calibration failed: start again with the model level", "bad") return end
      local n, miss = accSides(f)
      if f == c.f0 then say(TL, string.format("Acc %d/6: nothing new taken, hold it flat and still", n), "warn") return end
      say(TL, string.format("Acc %d/6 done. Next: %s", n, miss), "ok")
      return
    end
    -- mag: the offsets read 0 while INAV collects, the new ones once it has saved
    local z = cd.mz
    if z[1] == 0 and z[2] == 0 and z[3] == 0 then
      c.run = true
      say(TL, string.format("Mag: keep turning the model on every axis (%d s)", floor(now - c.t0)), "warn")
      if now - c.t0 > 130 then cal = nil say(TL, "Mag: no result after 2 minutes", "bad") end
    elseif c.run then
      cal = nil
      say(TL, string.format("Mag calibrated and saved (offsets %d %d %d)", z[1], z[2], z[3]), "ok")
    elseif now - c.t0 > 6 then
      cal = nil
      say(TL, "Mag: INAV didn't start the calibration", "bad")
    end
    return
  end
  -- Betaflight: its status every second; armedAt = when the last status answer came
  if now - (IN.statusAt or 0) >= 1 then IN.statusAt = -10 end
  if (IN.armedAt or -10) < c.judge then
    if now - c.t0 > 8 then cal = nil say(TL, "Calibration: no status from Betaflight", "warn") end
    return
  end
  if IN.adf == nil then cal = nil return end   -- a reply without the arming flags: the start message stays
  local on = bit(IN.adf, 12)                   -- ARMING_DISABLED_CALIBRATING
  if c.what == "acc" then
    if on and now - c.t0 < 10 then say(TL, "Acc calibrating: keep the model level and still", "warn") return end
    cal = nil
    if on then say(TL, "Acc: still calibrating after 10 s", "bad") else say(TL, "Acc calibrated and saved", "ok") end
    return
  end
  if on then
    c.run = true
    say(TL, string.format("Mag: turn the model on every axis (%d s)", floor(now - c.t0)), "warn")
    if now - c.t0 > 60 then cal = nil say(TL, "Mag: still calibrating after 60 s", "bad") end
    return
  end
  cal = nil
  if not c.run then say(TL, "Mag: Betaflight didn't start the calibration", "bad")
  elseif IN.armedAt - c.t0 >= 25 then say(TL, "Mag calibrated and saved", "ok")
  else say(TL, "Mag: no movement within 15 s, nothing saved. Try again", "bad") end
end

-- the buttons of this flight controller: rows of { caption, { button, ... } }
local function inavRows(IN)
  local prof, bat = {}, {}
  for i = 1, 3 do
    prof[i] = { label = tostring(i), cmd = 210, pl = { i - 1 }, ok = "Profile " .. i .. " active and saved", on = IN.tprof == i - 1, name = "Profile " .. i }
    bat[i] = { label = tostring(i), cmd = 0x2018, pl = { i - 1 }, ok = "Battery profile " .. i .. " active and saved", on = IN.tbat == i - 1, name = "Battery " .. i }
  end
  return {
    { "Calibrate", { { label = "Acc", name = "Acc calibration", cmd = 205, cw = "acc", ok = "Acc: hold the model still on this side" },
                     { label = "Mag", name = "Mag calibration", cmd = 206, cw = "mag", ok = "Mag: turn the model on every axis for about 30 s" } },
      "Acc: 6 sides, one tap each, level first. Mag: 30 s of turning" },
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
  local z, bbInfo = bbNow(), nil
  if z and z.chip then bbInfo = z.ready and string.format("Blackbox %.1f of %.1f MB used", z.used, z.size) or "Blackbox: erasing" end
  local function trim(lbl, dp, dr)
    return { label = lbl, name = "Acc trim", cmd = 240, k = "trimread", dp = dp, dr = dr, okFn = true }
  end
  return {
    { "Calibrate", { { label = "Acc", name = "Acc calibration", cmd = 205, cw = "acc", ok = "Acc calibrating: keep the model level and still" },
                     { label = "Mag", name = "Mag calibration", cmd = 206, cw = "mag", ok = "Mag: move the model, then turn it on every axis for 30 s" } } },
    { "PID prof", pid },
    { "Rate prof", rate },
    { "Acc trim", { trim("Pitch +", 1, 0), trim("Pitch -", -1, 0), trim("Roll -", 0, -1), trim("Roll +", 0, 1) }, trimOk },
    { "Settings", { { label = "Save", name = "Save", cmd = 250, k = "save", ok = "Settings saved" },
                    { label = "Erase log", name = "Erase blackbox", cmd = 72, cw = "bb", ok = "Erasing the blackbox...", sure = true, once = true,
                      ask = z and string.format("Tap Erase log again to delete all logs (%.1f MB)", z.used) },
                    { label = "Reboot", name = "Reboot", cmd = 68, k = "reboot", ok = "Rebooting...", sure = true } }, bbInfo },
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
  if s.px4crsf then return "PX4", nil end   -- (PX4 over ELRS / Crossfire, telem.lua)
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
  if b.cw == "bb" then   -- before the question: what is there to erase
    local z = bbNow()
    if cal and cal.what == "bb" or z and z.chip and not z.ready then TL.done("The blackbox is being erased, wait", "warn") return end
    if not z then TL.done("Blackbox not read yet, try again", "warn") return end
    if not z.chip then TL.done("No blackbox flash chip found (logs on an SD card can't be erased here)", "warn") return end
  end
  if b.sure and not (confirm == b.name and now - confirmAt <= CONFIRM_S) then
    confirm, confirmAt = b.name, now
    TL.done(b.ask or ("Tap " .. b.label .. " again to confirm"), "warn")
    return
  end
  confirm = nil
  if b.cw == "mag" and P.inav.sens and not bit(P.inav.sens, 2) then TL.done("No compass found on the flight controller", "warn") return end
  local a = { cmd = b.cmd, pl = b.pl, p = b.p, label = b.name or b.label, k = b.k, ok = b.ok,
              dp = b.dp, dr = b.dr, wait = b.wait, fail = b.fail, once = b.once }
  if b.okFn then a.ok = "Acc trim changed (stored after disarm)" end
  if b.cw then
    -- a calibration: taken -> watched until the flight controller has finished (watch)
    local fc = P.inav.variant
    local u0 = b.cw == "bb" and bb.used or nil
    if u0 then bbFrom = now end
    a.hook = function(_, err)
      -- an erase with no answer may still have started: the blackbox itself tells
      local lost = b.cw == "bb" and err == "timeout"
      if err and not lost then TL.done(a.label .. (err == "timeout" and ": no answer" or ": refused"), "bad") return end
      local t = os.clock()
      if u0 then bbFrom = t end
      cal = { fc = fc, what = b.cw, t0 = t, judge = t + 0.8, f0 = cd and cd.f, n0 = cd and accSides(cd.f), u0 = u0, lost = lost }
      TL.done(a.ok, "ok")
    end
  end
  home = TL.run(a) and b.k == "reboot"
  if home then wokeAt = now end
end

function M.wakeup(P, s)
  local t = os.clock()
  -- the page was left before the reboot was through: not kept, and no jump to the main page now
  if home and t - wokeAt > 2 then home = false P.TL.drop() end
  if cal and t - wokeAt > 2 then cal.back = t end   -- back on the page: an erase is asked about again first
  wokeAt = t
  P.toolsWakeup(s)
  if home and not P.TL.busy() then
    home = false
    -- refused: stays, the reason on screen; sent: clear it, so the page is fresh after the restart
    if P.TL.resCol == "ok" then P.TL.done(nil, nil) return "home" end
  end
  if cal then watch(P)
  elseif s.fc == "INAV/BF" and P.TL.ready() and os.clock() - pollAt >= 4 then
    if P.inav.variant == "INAV" then pollInav(P)   -- the sides already taken, before the next tap
    elseif P.inav.variant == "BTFL" then pollBb(P) end   -- how full the blackbox is
  end
end

function M.paint(P, w, W, H, s, u, ctx)
  local C = ctx.COL
  local _, fMid = ctx.fontFor(H)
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
  elseif kind == "MAV" then why, more = "No tools over MAVLink", s.mavFc .. " over MAVLink: use its Configurator."
  elseif why then why = (string.gsub(why, "^Parameters", "Tools"))
  elseif not kind or not TL.ready() then
    msg = (P.inav.state == "reboot") and "Rebooting..." or "Connecting to the flight controller..."
  end
  if why or msg then
    lcd.font(fMid)
    lcd.color(why and C.warn or C.dim)
    lcd.drawText(W / 2, floor(H * 0.42), why or msg, CENTERED)
    if more and more ~= "" then
      lcd.font((H >= 400) and FONT_S or FONT_XS)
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

  -- text font: one step above the screen's small font (that one is too small to read on the X20,
  -- X18, TX16S MK2, TX15 and X-Lite); on a TX16S MK3 both are the same size
  local fText = (H >= 400) and FONT_S or FONT_XS
  lcd.font(fText)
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
  local hw = lcd.getTextSize(head)
  if hw + stw + 18 > W then st = armed and "ARMED" or "" stw = lcd.getTextSize(st) end
  lcd.drawText(W - stw - 6, barH + 3, st)

  -- result line at the bottom, on two lines when it doesn't fit on one
  local res, resC = nil, C.dim
  if TL.res and TL.res ~= "" then res, resC = TL.res, C[TL.resCol or "dim"] or C.dim
  elseif kind == "AP" and TL.link() ~= "MAVLINK" then res = "Level / Accel / Gyro / Compass: " .. AP_EXT
  else
    -- INAV: how to calibrate; Betaflight: trim values, once read, and the blackbox
    for _, r in ipairs(rows) do if r[3] then res = res and (res .. ". " .. r[3]) or r[3] end end
  end
  local lines = {}
  if res then
    if lcd.getTextSize(res) <= W - 12 then lines[1] = res
    else
      local line = ""
      for wd in string.gmatch(res, "%S+") do
        local tw = line == "" and wd or line .. " " .. wd
        if line ~= "" and lcd.getTextSize(tw) > W - 12 then lines[#lines + 1] = line line = wd else line = tw end
      end
      lines[#lines + 1] = line
    end
  end
  local resH = 2 * (sh + 2) + 6
  local ry = H - resH
  lcd.color(resC)
  for i = 1, math.min(2, #lines) do lcd.drawText(6, ry + 3 + (i - 1) * (sh + 2), lines[i]) end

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
    lcd.font(fText)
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

-- keys: the wheel walks the buttons, ENTER presses (with none picked: next page), RTN lets go / previous page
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
    return "prev"   -- RTN: the page before, as on every other page but PARAMS (2026-12-12)
  end
  return false
end

M._cur = function() return cur end
M._boxes = function() return boxes end
return M
