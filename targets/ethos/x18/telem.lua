-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV). EdgeTX 2.9 breaks loadScript's
-- env argument (_ENV nil), so the module sets it itself; on Ethos OD_ENV is nil and nothing changes.
local _ENV = OD_ENV or _ENV
--[[
  OmniDeck telemetry layer.

  Every flight stack and link ends up in one state table (T.s), so the HUD and
  the map never care where a value came from:

    ArduPilot  - FrSky passthrough packets (0x5000-0x500D + 0x0800 lat/lon),
                 carried by CRSF/ELRS (custom frame 0x80/0x7F), by S.Port/F.Port/
                 FBUS, and by mLRS (its Tx module converts MAVLink to the same
                 CRSF passthrough frames).
    INAV, BF   - the radio's own telemetry sensors (CRSF or S.Port), read with
                 system.getSource(). ArduPilot without passthrough also lands here.

  Passthrough bit layouts follow libraries/AP_Frsky_Telem/AP_Frsky_SPort_Passthrough.cpp.
]]

local T = {}

local LINK_AUTO, LINK_CRSF, LINK_SPORT = 0, 1, 2
T.LINK_AUTO, T.LINK_CRSF, T.LINK_SPORT = LINK_AUTO, LINK_CRSF, LINK_SPORT

-- The state of a newly selected model (fresh() again on a model switch, see T.wakeup)
local function fresh() return {
  fc = nil,        -- "ArduPilot" | "INAV/BF" | nil (nothing heard yet)
  link = nil,      -- "CRSF" | "S.Port"
  lat = nil, lon = nil, fix = 0, sats = 0, hdop = nil, altMSL = nil,
  alt = nil,       -- m above home
  vspd = nil,      -- m/s, up positive
  gspd = nil,      -- m/s
  aspd = nil,      -- m/s (ArduPilot with an airspeed estimate)
  yaw = nil,       -- deg 0-360
  roll = 0, pitch = 0,
  volt = nil, curr = nil, mah = nil, cap = nil, thr = nil,
  mode = nil, armed = nil, flying = nil, failsafe = false, ekfBad = false, battFs = false,
  homeLat = nil, homeLon = nil, homeDist = nil, homeBrg = nil,
  wpNum = nil, wpDist = nil, wpBrg = nil,
  windDir = nil, windSpd = nil,
  lq = nil, rssi = nil,
  rpm1 = nil, rpm2 = nil, rpmAt = nil,   -- 0x500A RPM sensors 1 and 2 (rpm), os.clock() of the last
  frame = nil,     -- ArduPilot MAV_TYPE (0x5007 param 1)
  msgs = {},       -- { {text=, sev=, t=}, ... } newest last
  lastRx = -100,   -- os.clock() of the last decoded value
  lastPt = -100,   -- os.clock() of the last passthrough packet
} end
local s = fresh()
T.s = s

local SPEED_STALE_S = 5
-- ArduPilot over TBS Crossfire in its 50 Hz RF mode (forced, or Dynamic at range) sends passthrough
-- as one packed frame every 3 s (AP_CRSF_Telem's low-rate table: PASSTHROUGH 500, 3000). The 3 s
-- windows below then ran out just before each frame: the NO TELEMETRY frame flashed, the native
-- read cut in (and restarted the ready-to-arm wait), and a speed sent on alternate frames went
-- blank (X18 + Crossfire + ArduPilot, 2026-11-11). While ArduPilot reports a TBS link below 150 Hz
-- (slowPt) the windows are wider. A real loss still shows at once where the radio says so (Ethos's
-- telemetry flag, or link quality 0), see T.alive.
local SLOW_PT_S, SPEED_STALE_SLOW_S = 7, 10
-- Only when ArduPilot has said so: it names its CRSF link and rate on every change ("CRSFv3: Link
-- rate 50Hz, Telemetry rate 50Hz", "ELRS: Link rate 500Hz, ..."), and falls back to the 3 s
-- passthrough schedule only on a non-ELRS link below 150 Hz (AP_CRSF_Telem is_high_speed_telemetry).
-- ELRS, mLRS on MAVLink, S.Port, and TBS at 150 Hz keep the 3 s windows they always had; with the
-- message missed (radio switched on after the aircraft, or RC_OPTIONS bit 9) nothing changes either.
-- Guard: ArduPilot can name the link before the receiver has told it what it is, so an ELRS link
-- may be announced once as "CRSFv2: Link rate 50Hz" right after power-up. The wider windows also
-- need one real passthrough gap of 1.5 s to SLOW_PT_S that ended with data again (s.crsfGap,
-- noteGap): ELRS never pauses that long, a TBS link at 50 Hz does on its first burst.
local function slowPt() return s.crsfSlow == true and s.crsfGap == true and s.fc == "ArduPilot" and s.link == "CRSF" end
local function noteGap(t)
  if t - s.lastRx > 8 then s.fw = nil end   -- another flight controller, maybe (fcver.lua)
  if t - s.lastRx > 60 then s.stratos, s.try26, s.no26 = nil, nil, nil end   -- (plane26; not after a short loss in flight)
  if s.crsfSlow and s.link == "CRSF" then
    local g = t - s.lastPt
    if g > 1.5 and g < SLOW_PT_S then s.crsfGap = true end
  end
end
local function ptWindow() return slowPt() and SLOW_PT_S or 3 end
-- ArduPilot repeats its PreArm failures every 30 s and has no "ready" flag in telemetry,
-- so ready means disarmed for this long with no PreArm message heard
local PREARM_HOLD_S = 40   -- repeats every 30 s, plus slack for delays on the way

local function now() return os.clock() end
-- bit field of an unsigned 32-bit value; plain arithmetic, so it runs on Lua 5.2 (EdgeTX) and 5.4 (Ethos)
local P2 = {}
for i = 0, 32 do P2[i] = math.floor(2 ^ i) end
-- A passthrough value is 32 bits, kept as two 16-bit halves (lo = bits 0-15, hi = bits 16-31).
-- Never as one number: the TX16S MK2 tester's EdgeTX keeps Lua numbers as 32-bit floats (24-bit
-- mantissa), so a whole value lost its low 6-7 bits there - status text fell apart into 3-letter
-- pieces ("PreA" -> "Pre", "1: B" -> "1: @") and the flight mode (bits 0-4) was gone, 2026-11-03.
-- Halves fit any Lua number exactly. ext() takes len bits from bit start.
-- EdgeTX (Lua 5.2) has bit32, which runs in C: about a third of the Lua instructions per value,
-- and still exact on 16-bit halves. Ethos (Lua 5.4) has none and keeps the arithmetic.
-- Only where the EdgeTX / OpenTX adapter runs (OD_LITE): on Ethos the arithmetic below is used, as
-- in test10, the last version an X18 tester's R9 + ArduPilot worked with. Since test28 a bit32 found
-- on the radio was used on Ethos too, and the X18 (32-bit Lua) has been broken since about then.
local bx = OD_LITE and bit32 and bit32.extract or nil
local function ext(lo, hi, start, len)
  if bx then
    if start >= 16 then return bx(hi, start - 16, len) end
    if start + len <= 16 then return bx(lo, start, len) end
    local lowBits = 16 - start
    return bx(lo, start, lowBits) + bx(hi, 0, len - lowBits) * P2[lowBits]
  end
  if start >= 16 then return math.floor(hi / P2[start - 16]) % P2[len] end
  if start + len <= 16 then return math.floor(lo / P2[start]) % P2[len] end
  local lowBits = 16 - start          -- the field spans both halves
  return math.floor(lo / P2[start]) + (hi % P2[len - lowBits]) * P2[lowBits]
end
local atan2 = math.atan2 or math.atan

-- ---------------------------------------------------------------- geo
local R_EARTH = 6371000
function T.distBrg(lat1, lon1, lat2, lon2)
  local p1, p2 = math.rad(lat1), math.rad(lat2)
  local dp, dl = p2 - p1, math.rad(lon2 - lon1)
  local a = math.sin(dp / 2) ^ 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ^ 2
  local d = 2 * R_EARTH * math.asin(math.min(1, math.sqrt(a)))
  local y = math.sin(dl) * math.cos(p2)
  local x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
  return d, (math.deg(atan2(y, x)) + 360) % 360
end
function T.project(lat, lon, dist, brg)
  local d, b, p1, l1 = dist / R_EARTH, math.rad(brg), math.rad(lat), math.rad(lon)
  local p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
  local l2 = l1 + atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
  return math.deg(p2), math.deg(l2)
end

-- ---------------------------------------------------------------- mode names
local PLANE = {
  [0] = "MANUAL", [1] = "CIRCLE", [2] = "STABILIZE", [3] = "TRAINING", [4] = "ACRO",
  [5] = "FBWA", [6] = "FBWB", [7] = "CRUISE", [8] = "AUTOTUNE", [10] = "AUTO",
  [11] = "RTL", [12] = "LOITER", [13] = "TAKEOFF", [14] = "AVOID ADSB", [15] = "GUIDED",
  [16] = "INIT", [17] = "QSTABILIZE", [18] = "QHOVER", [19] = "QLOITER", [20] = "QLAND",
  [21] = "QRTL", [22] = "QAUTOTUNE", [23] = "QACRO", [24] = "THERMAL",
  [25] = "LOITER QLAND", [26] = "COURSE HOLD", [27] = "AUTO TRIM",
}
local COPTER = {
  [0] = "STABILIZE", [1] = "ACRO", [2] = "ALT HOLD", [3] = "AUTO", [4] = "GUIDED",
  [5] = "LOITER", [6] = "RTL", [7] = "CIRCLE", [9] = "LAND", [11] = "DRIFT",
  [13] = "SPORT", [14] = "FLIP", [15] = "AUTOTUNE", [16] = "POSHOLD", [17] = "BRAKE",
  [18] = "THROW", [19] = "AVOID ADSB", [20] = "GUIDED NOGPS", [21] = "SMART RTL",
  [22] = "FLOWHOLD", [23] = "FOLLOW", [24] = "ZIGZAG", [25] = "SYSTEMID",
  [26] = "AUTOROTATE", [27] = "AUTO RTL", [28] = "TURTLE",
}
-- MAV_TYPE values that run ArduCopter (quad, coax, heli, hexa, octo, tri, dodeca, deca)
local COPTER_TYPES = { [2] = true, [3] = true, [4] = true, [13] = true, [14] = true, [15] = true, [29] = true, [35] = true }

-- Copter speeds (MomoBrut, ArduCopter over mLRS MAVLink, no pitot, 2026-12-19): show GS only.
-- - AS: ELRS MAVLink mode (4.x) marks VFR_HUD airspeed as airspeed with no sensor check, and on a
--   copter that is the EKF's ground velocity; mLRS needs a healthy pitot but a damaged frame can still
--   carry the airspeed bit. A copter's AS is dropped on every link; the speed tape shows GS.
-- - WS: Copter sends WIND whenever EKF3 is GPS-aided, but it learns wind only with drag fusion
--   (EK3_DRAG_BCOEF_X / _Y, EK3_DRAG_MCOEF), in flight; otherwise it is exactly 0 (also with a
--   pitot), which mLRS forwards as 0x500C. Shown only once it has been non-zero this session.
-- Plane, VTOL, Rover, INAV and Betaflight are unchanged.
local function isCopter() return s.frame ~= nil and COPTER_TYPES[s.frame] == true end

-- Rover and boats (MAV_TYPE 10 / 11): Rover 4.7.3 mode.h
local ROVER = {
  [0] = "MANUAL", [1] = "ACRO", [3] = "STEERING", [4] = "HOLD", [5] = "LOITER", [6] = "FOLLOW",
  [7] = "SIMPLE", [8] = "DOCK", [9] = "CIRCLE", [10] = "AUTO", [11] = "RTL", [12] = "SMART RTL",
  [15] = "GUIDED", [16] = "INIT",
}

-- (1.1.2) Plane mode 26: COURSE HOLD on Stratos, AUTOLAND on any other ArduPilot (user, 2026-12-29). s.stratos: true,
-- false, nil = not known. What tells: the mode text CRSH (ELRS / Crossfire; mLRS makes its own from the number, ALND for
-- both, and ELRS MAVLink mode has none for 26); the version message; the message "Course Hold" with the mode change
-- (Stratos v2.3.2 on, any link); RTL_ALT_HOME, a parameter only Stratos has, asked over the mLRS bridge
-- (RT.tick26) or S.Port / F.Port (s.askS, params.lua). "--" while it is being found out, 6 s at most, then AUTOLAND
local PARAM26 = "RTL_ALT_HOME"
function T.plane26()
  if s.stratos then return "COURSE HOLD" end
  local txt = s.link == "CRSF" and T.modeText() or nil
  txt = type(txt) == "string" and string.sub(txt, 1, 4) or nil
  if txt == "CRSH" then s.stratos = true return "COURSE HOLD" end
  s.at26 = s.at26 or now()
  local t = now() - s.at26
  if s.stratos == nil and t < 6 then
    if s.link == "S.Port" then s.askS = true return nil end
    -- (the message comes with the mode: 2 s for it, once a connection)
    if txt ~= "ALND" and not s.elrsMav or T.open26() or t < 2 and not s.no26 then return nil end
    s.no26 = true
  elseif s.askS then s.stratos, s.askS = false, nil end   -- (asked once: no answer that way)
  return "AUTOLAND"
end

-- (1.1.2) The numbers mean another mode on each vehicle, and ArduPilot's vehicle type (0x5007 id 1) comes seconds
-- after the first of them, later still while it starts: until then a copter in Acro (1) was CIRCLE, a plane's 1
-- (MomoBrut, ArduCopter starting). Now the mode text tells whose number it is (ACRO*: CRSF links), else no name yet
-- ("--"). After TYPE_WAIT_S without a type: a plane's names, as before
local TYPE_WAIT_S = 45
local function startName(n)
  local txt = s.link == "CRSF" and T.modeText() or nil
  if type(txt) ~= "string" then return nil end
  if n == 26 then   -- a plane's CRSH / ALND, a copter's AROT
    local c = string.sub(txt, 1, 2)
    return c == "AR" and COPTER[n] or (c == "CR" or c == "AL") and T.plane26() or nil
  end
  -- one letter does (0 MANU / STAB, 5 FBWA / LOIT), but for 6 FBWB / FOLL, 7 CRUS / CIRC and 27 (two AUTO ...: neither)
  local k = (n == 6 or n == 7 or n == 27) and 2 or 1
  txt = string.sub(txt, 1, k)
  for i = 1, 3 do
    local name = (i == 1 and PLANE or i == 2 and COPTER or ROVER)[n]
    if name and string.sub(name, 1, k) == txt then return name end
  end
  return nil
end

local function apModeName(n)
  if n ~= 26 then s.at26, s.askS, s.askAt = nil, nil, nil end
  if s.frame == nil then
    s.typeAt = s.typeAt or now()
    if now() - s.typeAt < TYPE_WAIT_S then return startName(n) end
  end
  local tbl = (s.frame and COPTER_TYPES[s.frame]) and COPTER or ((s.frame == 10 or s.frame == 11) and ROVER) or PLANE
  if n == 26 and tbl == PLANE then return T.plane26() end
  return tbl[n] or ("MODE " .. n)
end

-- PX4 over mLRS: mLRS fills the passthrough mode (0x5001) with HEARTBEAT custom_mode + 1, which
-- fits ArduPilot only. PX4 keeps its mode in bytes 2-3 of custom_mode, so 0x5001 always says mode
-- 0 and the screen stayed on STABILIZE / MANUAL (Yaapu shows the same; mLRS issue #561). mLRS
-- 1.5.01+ writes PX4's mode as text into the CRSF flight mode sensor (px4_protocol.h), and for
-- ArduPilot mode 0 always "STAB" (copter, sub) or "MANU" (plane, rover). So: 0x5001 on mode 0
-- while that text names another PX4 mode for PX4_LATCH_S = PX4, and the text gives the mode.
-- Any other 0x5001 mode ends it. The wait keeps an ArduPilot mode change, whose text can come
-- before its 0x5001, from counting.
-- the names QGroundControl shows for them (src/FirmwarePlugin/PX4/PX4FirmwarePlugin.cc), so the
-- radio and the ground station say the same; DESC and PARK have no QGC name: PX4's own words
local PX4_MODES = { MANU = "Manual", ALTH = "Altitude", POSI = "Position", ORBT = "Orbit",
  SLOW = "Position Slow", RDY = "Ready", TKOF = "Takeoff", LOIT = "Hold", MISS = "Mission",
  RTL = "Return", LAND = "Land", FOLL = "Follow Me", PLND = "Precision Land",
  VTKO = "VTOL Takeoff", GUID = "Guided Course", DESC = "Descend", ACRO = "Acro", OFFB = "Offboard",
  STAB = "Stabilized", RATT = "Rattitude", SIMP = "Simple", TERM = "Termination",
  CRUS = "Altitude Cruise", PARK = "Parking" }
local PX4_LATCH_S = 2
local px4Since = nil
local function px4FromText(raw)
  -- Betaflight's Acro is mode 0 too: never PX4, and its mode name comes from the number
  if type(raw) ~= "string" or s.mavFc then return end
  local name = string.gsub(raw, "[%*!%?]+$", "")      -- mLRS adds "*" while disarmed
  name = string.match(name, "^%s*(.-)%s*$")            -- "RTL " / "RDY " are padded to 4
  local m = PX4_MODES[name]
  -- the names QGroundControl shows, for every vehicle type: a plane's Position stays "Position" and
  -- its Hold "Hold" (Orbit and Altitude Cruise are modes of their own; user 2026-12-07)
  if s.px4 then
    if m then s.mode = m end
    return
  end
  -- not before the frame type (0x5007 id 1, sent by ArduPilot and mLRS): until then a copter's
  -- STABILIZE ("STAB") was taken for PX4 Stabilized and latched PX4 (stock ArduPilot copter over
  -- ELRS, PARAMS showed the PX4 page, 2026-12-12)
  if not s.frame then px4Since = nil return end
  local zero = (COPTER_TYPES[s.frame] or s.frame == 12) and "STAB" or "MANU"
  if m and s.ptMode0 and name ~= zero then
    px4Since = px4Since or now()
    if now() - px4Since >= PX4_LATCH_S then s.px4, s.mode = true, m end
  else
    px4Since = nil
  end
end

-- ---------------------------------------------------------------- status text
local msgBuf, msgLastLo, msgLastHi = "", nil, nil
local MSG_MAX = 60
-- INAV 10's mode text, shortened to the INAV_PL / INAV_CP names (below)
local INAV_SAY = { ["ALTITUDE HOLD"] = "ALT HOLD", ["POSITION HOLD"] = "POS HOLD", ["MISSION"] = "WP", ["COURSE HOLD"] = "CRS HOLD", ["ACRO AIR"] = "ACRO" }
local capsAt = nil   -- the last all-caps text that looked like INAV's (see pushMsg)
local function pushMsg(text, sev)
  if text == "" then return end
  -- Stratos or not (T.plane26): the version message (a GCS connecting makes ArduPilot send it), and another ArduPilot's
  -- answer to OmniDeck's own question, which isn't for the pilot
  if string.sub(text, 1, 11) == "ArduPlane V" then
    if string.find(text, " Stratos ", 1, true) or string.find(text, "Custom v", 1, true) then s.stratos = true
    elseif string.find(text, "^ArduPlane V[%w%.%-]+ %(%x+%)") then s.stratos = false end
  elseif text == "Param read failed (" .. PARAM26 .. ")" then s.stratos = false return
  elseif text == "Course Hold" then s.stratos = true return end   -- (the mode's name is on the screen already)
  local proto, rate = string.match(text, "^(%w+): Link rate (%d+)Hz")
  if proto then
    s.crsfSlow = proto ~= "ELRS" and (tonumber(rate) or 999) < 150
    if not s.crsfSlow then s.crsfGap = false end
  end
  local m = s.msgs
  sev = sev or 6
  -- the same message again (ArduPilot repeats PreArm failures, e.g. on every arm attempt):
  -- one line with a count, like Yaapu, not a screen full of copies (TX16S + TBS 2026-11-04).
  -- Not only the last line: PreArm checks come round in a cycle (compass, GPS, battery, compass
  -- ...), so a match among the last 10 lines and 2 minutes counts too, and that line moves to
  -- the bottom (Marcin 2026-12-05). An older one (another flight, an hour later) gets a new line.
  local t0, hit = now(), nil
  for i = #m, math.max(1, #m - 9), -1 do
    local e = m[i]
    if t0 - e.t > 120 then break end
    if e.base == text and e.sev == sev then hit = i break end
  end
  if hit then
    local last = m[hit]
    last.n = last.n + 1
    last.text, last.t = string.format("%s (x%d)", text, last.n), t0
    -- a repeat is still a message: it beeps (audio follows msgSeq, not the line count)
    s.msgSeq = (s.msgSeq or 0) + 1
    last.seq = s.msgSeq
    if hit < #m then table.remove(m, hit) m[#m + 1] = last end
  else
    s.msgSeq = (s.msgSeq or 0) + 1
    m[#m + 1] = { text = text, base = text, n = 1, sev = sev, t = now(), seq = s.msgSeq }
    s.msgTotal = (s.msgTotal or 0) + 1   -- running count of lines, so a scrolled view can stay put
    if #m > MSG_MAX then table.remove(m, 1) end
  end
  -- ArduPilot sends every PreArm (and Arm:) failure at CRITICAL (AP_Arming::check_failed). The
  -- severity rides in the last chunk, so it still counts when a lost chunk took the "PreArm:"
  -- prefix with it (Ethos + F.Port bench 2026-11-04: "Bad Health" shown, then READY TO ARM).
  if string.find(text, "PreArm", 1, true) or sev <= 2 then s.prearmAt = now() end
  -- Betaflight 2026.6+ over ELRS in MAVLink mode (or mLRS without cbridge): the ELRS Tx turns its
  -- MAVLink into ArduPilot passthrough and drops the HEARTBEAT's autopilot, so it looked like
  -- ArduPilot (tester 2026-12-06: ArduPilot modes, not-ready and PARAMS list). Its arming text gives
  -- it away, "Arming disabled: RXLOSS CALIB ..." (sent when the flags change; ArduPilot says
  -- "PreArm:"). An ArduPilot text later (another aircraft on the same model) undoes it.
  -- (found near the start, not at it: the first 4-letter chunk can be lost, "ng disabled: ...")
  -- INAV gives itself away the same way: it sends its OSD system message as the text, in capitals
  -- ("AIRCRAFT IS NOT LEVEL", "WAITING FOR GPS FIX"; telemetry/mavlink.c), which ArduPilot never does.
  -- Only on passthrough (s.fc ArduPilot), never on INAV's own CRSF / S.Port telemetry.
  -- INAV 10 sends "Arming disabled: ..." too, and also "Notice: INAV: Entering ANGLE" on each mode
  -- change: an INAV sign overrides a Betaflight taken from that text alone (never the HEARTBEAT's).
  local at = string.find(text, "disabled: ", 1, true)
  local inavSay = string.find(text, "INAV: ", 1, true)
  -- An all-caps text alone is weak: a status text hit by dropped packets can lose its lower case,
  -- and one such text flipped an ArduPilot FC to "INAV" / "Betaflight" mode names (Manual shown as
  -- ACRO, FBWA as ANGLE for a few seconds; ELRS + mLRS, X20, 2026-12-15). INAV repeats its OSD
  -- message every second or so: a second one within 20 s counts. "INAV: " counts at once.
  local capsInav = false
  if not inavSay and #text >= 5 and not string.find(text, "%l") and string.find(text, "%u%u%u") then
    local tn = now()
    if capsAt and tn - capsAt <= 20 then capsInav = true else capsAt = tn end
  end
  if inavSay or capsInav then
    if s.fc == "ArduPilot" and (not s.mavFc or (s.mavFc == "Betaflight" and s.bfText and not s.bfHb)) then
      s.mavFc, s.bfText, s.px4 = "INAV", true, nil
    end
    if s.mavFc == "INAV" then s.genGuess = nil end   -- INAV for sure now
    local name = inavSay and string.match(text, "INAV: Entering (.+)$")
    if name and s.mavFc == "INAV" then
      s.inavName, s.inavNameFor = INAV_SAY[name] or name, nil
    end
  elseif at and at <= 8 then
    if (not s.mavFc or s.genGuess) and s.fc == "ArduPilot" then s.mavFc, s.bfText, s.px4, s.genGuess = "Betaflight", true, nil, nil end
  elseif s.bfText and (string.find(text, "PreArm", 1, true) or string.sub(text, 1, 4) == "Arm:" or string.sub(text, 1, 4) == "Ardu") then
    s.mavFc, s.bfText = nil, nil
  end
end
T.pushMsg = pushMsg

-- Over CRSF ArduPilot also sends each status text whole, in its own frame (0xF1). Once one
-- has arrived the 4-characters-a-packet passthrough copy (0x5000) is ignored: it is slower,
-- loses messages under load, and would show every message twice.
local textViaCrsf = false
local function decodeText(lo, hi)
  if textViaCrsf then return end
  -- each chunk is repeated up to 3 times; a new chunk always differs from the last one
  if lo == msgLastLo and hi == msgLastHi then return end
  msgLastLo, msgLastHi = lo, hi
  local done = false
  for sh = 24, 0, -8 do
    local c = ext(lo, hi, sh, 7)
    if c == 0 then done = true break end
    msgBuf = msgBuf .. string.char(c)
  end
  if done or #msgBuf >= 50 then
    local sev = ext(lo, hi, 23, 1) * 4 + ext(lo, hi, 15, 1) * 2 + ext(lo, hi, 7, 1)
    pushMsg(msgBuf, sev)
    msgBuf = ""
  end
end

-- ---------------------------------------------------------------- ArduPilot home
-- 0x5004 gives distance and bearing to home, quantised (1 m below 1 km, 10 m to
-- 10 km; bearing in 3 deg steps). The fix taken closest to home is the most
-- accurate, so it is kept until a better one arrives or home has clearly moved.
local homeBestDist = nil
local homeAt = -100
local function apHomeUpdate()
  if not (s.lat and s.homeDist and s.homeBrg) then return end
  local hlat, hlon = T.project(s.lat, s.lon, s.homeDist, s.homeBrg)
  local errNew = s.homeDist * 0.027 + (s.homeDist >= 1000 and 5 or 1)  -- 1.5 deg + half a step
  if s.homeLat == nil or homeBestDist == nil or s.homeDist < homeBestDist then
    s.homeLat, s.homeLon, homeBestDist = hlat, hlon, s.homeDist
    return
  end
  local d = T.distBrg(s.homeLat, s.homeLon, hlat, hlon)
  local errOld = homeBestDist * 0.027 + (homeBestDist >= 1000 and 5 or 1)
  if d > 3 * (errNew + errOld) + 20 then   -- home was reset (re-arm somewhere else)
    s.homeLat, s.homeLon, homeBestDist = hlat, hlon, s.homeDist
  end
end

-- ---------------------------------------------------------------- passthrough decode
-- 0x0800 brings latitude and longitude in separate packets; a latitude waits for its
-- longitude, so s.lat is never set without s.lon (the map needs both)
local latPending = nil
-- last raw 0x5000 (text) and 0x5001 (status) values, for the sensor check page
local rawText, rawStatus = nil, nil
-- Betaflight 2026.6+ HEARTBEAT custom_mode (bfMavMode_e), for its passthrough without the HEARTBEAT
-- itself (s.bfText: ELRS MAVLink mode). 2025.12 numbers differently but sends no arming text.
-- INAV over MAVLink: the ArduPlane / ArduCopter number INAV maps each of its modes to, and back
-- (Horizon and Angle Hold share Stabilize on a plane, Angle and Horizon on a copter; no mapping = 23 / 22)
local INAV_PL = { [0] = "MANUAL", [2] = "HORIZON", [4] = "ACRO", [5] = "ANGLE", [6] = "ALT HOLD", [7] = "CRUISE",
  [10] = "WP", [11] = "RTH", [12] = "POS HOLD", [13] = "LAUNCH", [15] = "POS HOLD", [26] = "LAND" }
local INAV_CP = { [0] = "ANGLE", [1] = "ACRO", [2] = "ALT HOLD", [3] = "WP", [4] = "POS HOLD", [6] = "RTH",
  [9] = "LAND", [16] = "POS HOLD", [18] = "LAUNCH" }
local BF_PT = { [0] = "ACRO", "ANGLE", "HORIZON", "ALT HOLD", "POS HOLD", "AUTOPILOT", "RESCUE", "FAILSAFE" }
local modePend = nil   -- a mode seen once, waiting for its second packet (0x5001)
local function pt(appId, lo, hi)
  local t = now()
  if appId == 0x5000 then rawText = { lo, hi } elseif appId == 0x5001 then rawStatus = { lo, hi } end
  -- 0x0800 is the standard FrSky GPS ID: INAV and Betaflight send their position with it too
  -- (an R9 with INAV, X18 tester 2026-11-03). Taken as ArduPilot it stopped every native
  -- sensor read. It only proves the link is up; the 0x50xx frames say ArduPilot.
  s.lastRx = t
  if appId ~= 0x0800 then noteGap(t) s.lastPt, s.fc = t, "ArduPilot" end
  if appId == 0x0800 then
    local raw = ext(lo, hi, 0, 30)
    local deg
    if raw > 108000000 then
      -- over 180 deg: mLRS (1.4.x) negates the coordinate before packing it, so it sends
      -- (2^32 - |deg x 1e7|) / 50 x 3. Undo that (about 0.5 mm off); ArduPilot never gets here.
      deg = (4294967296 - raw / 3 * 50) / 10000000
    else
      deg = raw / 600000
    end
    if ext(lo, hi, 30, 1) == 1 then deg = -deg end
    if ext(lo, hi, 31, 1) == 1 then
      if latPending then
        -- ArduPilot sends 0,0 until its GPS has had a fix: that is no position, not a place
        -- and a GPS without a 3D fix (0x5002, or INAV's satellite count) can send anything: Marcin's
        -- X18 (1.1.0h) showed the aircraft jumping around the world and froze on the map page
        if (latPending == 0 and deg == 0) or (s.fix ~= nil and s.fix < 3) then s.lat, s.lon = nil, nil
        else s.lat, s.lon, s.posAt = latPending, deg, now() end
        latPending = nil
      end
    else
      latPending = deg
    end
  elseif appId == 0x5000 then
    decodeText(lo, hi)
  elseif appId == 0x5001 then
    local prevMode = s.mode
    local m = ext(lo, hi, 0, 5) - 1          -- sent as custom_mode + 1
    s.ptMode0 = m == 0
    if m ~= 0 then s.px4 = nil end            -- a real ArduPilot mode: not PX4 (see px4FromText)
    -- Betaflight over mLRS (RT.hbGot): its own mode names, from the HEARTBEAT
    if s.mavFc == "Betaflight" then
      if s.bfText and not s.bfHb then s.bfMode = BF_PT[m] or ("MODE " .. m) end
      s.mode = s.bfMode
    elseif s.mavFc == "INAV" then
      -- INAV sends its modes as the nearest ArduPilot mode (telemetry/mavlink.c): its own names back
      -- INAV 10's "Entering ..." text names the mode exactly (Horizon and Angle Hold share a number):
      -- kept while the number it came with stays
      if s.inavName and (s.inavNameFor == nil or s.inavNameFor == m) then
        s.inavNameFor, s.mode = m, s.inavName
      else
        s.inavName = nil
        -- INAV 9.1 sends every mode it can't map (Course Hold; Manual on a copter) as 23 / 22, the
        -- same number as a failsafe; a failsafe also sets the status's failsafe flag (system_status
        -- CRITICAL). A failsafe landing is AUTO on a plane: LAND with the flag.
        local cp = s.frame and COPTER_TYPES[s.frame]
        local fs = ext(lo, hi, 12, 1) == 1
        if m == (cp and 22 or 23) then s.mode = fs and "FAILSAFE" or (cp and "--" or "CRS HOLD")
        elseif fs and not cp and m == 10 then s.mode = "LAND"
        else s.mode = (cp and INAV_CP or INAV_PL)[m] or ("MODE " .. m) end
      end
    elseif not s.px4 then s.mode = m >= 0 and apModeName(m) or nil end
    -- A mode other than the one shown is taken only when two packets in a row say so: one wrong
    -- 0x5001 (ELRS and mLRS, ArduPilot and INAV: ACRO / WP shown for a few seconds under FBWA, until
    -- the next packet; tester 2026-12-15) never gets there. A failsafe is shown at once.
    local newMode = s.mode
    if prevMode ~= nil and newMode ~= prevMode and newMode ~= "FAILSAFE" then
      if modePend == newMode then modePend = nil else modePend, s.mode = newMode, prevMode end
    else
      modePend = nil
    end
    s.flying = ext(lo, hi, 7, 1) == 1
    s.armed = ext(lo, hi, 8, 1) == 1
    s.battFs = ext(lo, hi, 9, 1) == 1
    s.ekfBad = ext(lo, hi, 10, 1) == 1
    s.failsafe = ext(lo, hi, 12, 1) == 1
    local raw = ext(lo, hi, 19, 6)
    s.thr = (raw > 0 and math.min(100, math.floor(0.5 + (raw + 0.5) / 0.63)) or 0) * (ext(lo, hi, 25, 1) == 1 and -1 or 1)
  elseif appId == 0x5002 then
    -- 4 bits: ArduPilot sends at most 15 (GPS_SATS_LIMIT), more satellites also arrive as 15. Over
    -- CRSF the standard GPS frame has the real count (read in T.wakeup, satsNative); without it the
    -- top bar shows "15+" (S.Port / F.Port: passthrough is the only source)
    local n = ext(lo, hi, 0, 4)
    s.satsCapped = n == 15
    local native = n == 15 and s.satsNativeAt and now() - s.satsNativeAt < 3
    s.sats = native and math.max(15, s.satsNative) or n
    s.satsPlus = n == 15 and not native
    s.fix = ext(lo, hi, 4, 2) + ext(lo, hi, 14, 2)
    s.hdop = ext(lo, hi, 7, 7) * (10 ^ ext(lo, hi, 6, 1)) / 10
    local a = ext(lo, hi, 24, 7) * (10 ^ ext(lo, hi, 22, 2)) / 10
    if ext(lo, hi, 31, 1) == 1 then a = -a end
    s.mslAt = t
    if s.mavFc == "Betaflight" then s.mslPt = a   -- (Betaflight: see MS.bf)
    else s.altMSL = s.fix >= 3 and a or nil end   -- (sent without a fix too: -17 m from a u-blox, MomoBrut 2026-12-27)
  elseif appId == 0x5003 then
    s.volt = ext(lo, hi, 0, 9) / 10
    s.curr = ext(lo, hi, 10, 7) * (10 ^ ext(lo, hi, 9, 1)) / 10
    s.mah = ext(lo, hi, 17, 15)
  elseif appId == 0x5004 then
    s.homeDist = ext(lo, hi, 2, 10) * (10 ^ ext(lo, hi, 0, 2))
    local a = ext(lo, hi, 14, 10) * (10 ^ ext(lo, hi, 12, 2)) / 10
    if ext(lo, hi, 24, 1) == 1 then a = -a end
    s.hgtAt = t
    if s.mavFc == "Betaflight" then s.altFc, s.altNew = a, true else s.alt = a end
    s.homeBrg = ext(lo, hi, 25, 7) * 3
    if s.homeDist == 0 and s.homeBrg == 0 then s.homeBrg = nil end   -- no home yet
    -- pair with a position no older than 0.3 s, so motion between packets stays small
    -- EdgeTX / OpenTX: at most twice a second (it refines a home estimate; S.Port sends 0x5004
    -- often, and the trig behind it was a tenth of OpenTX's S.Port budget)
    local pAt = s.posAt
    if s.nativePosAt and (pAt == nil or s.nativePosAt > pAt) then pAt = s.nativePosAt end
    if s.lat and pAt and now() - pAt <= 0.3 and (not OD_LITE or now() - homeAt >= 0.5) then
      homeAt = now()
      apHomeUpdate()
    end
  elseif appId == 0x5005 then
    local vs = ext(lo, hi, 1, 7) * (10 ^ ext(lo, hi, 0, 1)) / 10
    -- Betaflight up to 2026.12 sends climb 0 over MAVLink whatever it does: see climbFromAlt
    if vs ~= 0 then s.climbSeen, s.climbCalc = true, nil end
    if not s.climbCalc then s.vspd = ext(lo, hi, 8, 1) == 1 and -vs or vs end
    local hs = ext(lo, hi, 10, 7) * (10 ^ ext(lo, hi, 9, 1)) / 10
    if ext(lo, hi, 28, 1) == 0 then s.gspd, s.gspdAt = hs, t
    elseif not isCopter() then s.aspd, s.aspdAt = hs, t end
    s.yaw = ext(lo, hi, 17, 11) * 0.2
  elseif appId == 0x5006 then
    s.roll = (math.min(ext(lo, hi, 0, 11), 1800) - 900) * 0.2
    s.pitch = (math.min(ext(lo, hi, 11, 10), 900) - 450) * 0.2
  elseif appId == 0x5007 then
    local id, val = ext(lo, hi, 24, 8), ext(lo, hi, 0, 24)
    if id == 1 then
      s.frame = val
      if isCopter() then
        s.aspd = nil
        if not s.windSeen then s.windDir, s.windSpd = nil, nil end
      end
    elseif id == 4 then s.cap = val end
    -- ELRS MAVLink mode: the ELRS TX module turns the flight controller's MAVLink into passthrough
    -- itself (ExpressLRS src/lib/MAVLink/MAVLink.cpp) and sends 0x5007 for the frame type only
    -- (id 1, with each HEARTBEAT). ArduPilot's own passthrough cycles ids 1, 4, (5), 6 (calc_param)
    -- and mLRS four ids, so id 1 never comes 4 times in a row. That module takes MAVLink from its
    -- USB / backpack only, never from the radio: no parameters or tools, and PX4 looks like
    -- ArduPilot (its mode is lost). params.lua blocks; the sensor check says so.
    -- Counted only 3 s or less apart: ELRS sends id 1 with every HEARTBEAT (1 s), mLRS with every
    -- 4th (4 s), and only id 1 when it has no BATT_CAPACITY (PX4, or ArduPilot with 0), which read as
    -- ELRS MAVLink mode and hid PARAMS' "PX4 parameters need mLRS cbridge" (2026-12-12).
    if id == 1 then
      local t = now()
      if s.pid1At and t - s.pid1At > 3 then s.pid1 = 0 end
      s.pid1At = t
      s.pid1 = (s.pid1 or 0) + 1
      if s.pid1 >= 4 then s.elrsMav = true end
    else
      s.pid1, s.elrsMav = 0, nil
    end
  elseif appId == 0x500A then
    -- RPM sensors 1 and 2: rpm x 0.1 as signed 16 bits each (AP_Frsky_SPort_Passthrough calc_rpm);
    -- a sensor ArduPilot doesn't have is sent as 0
    local r1, r2 = lo, hi
    if r1 >= 32768 then r1 = r1 - 65536 end
    if r2 >= 32768 then r2 = r2 - 65536 end
    s.rpm1, s.rpm2, s.rpmAt = r1 * 10, r2 * 10, now()
  elseif appId == 0x500C then
    local ws = ext(lo, hi, 8, 7) * (10 ^ ext(lo, hi, 7, 1)) / 10
    if ws > 0 then s.windSeen = true end
    if s.windSeen or not isCopter() then s.windDir, s.windSpd = ext(lo, hi, 0, 7) * 3, ws end
  elseif appId == 0x500D then
    s.wpNum = ext(lo, hi, 0, 11)
    s.wpDist = ext(lo, hi, 13, 10) * (10 ^ ext(lo, hi, 11, 2))
    s.wpBrg = ext(lo, hi, 23, 7) * 3
  end
end
-- for the test harness: one 32-bit value
T.decodePassthrough = function(appId, v) pt(appId, v % 65536, math.floor(v / 65536)) end

-- ---------------------------------------------------------------- CRSF frames
local crsfSensor = nil
-- EdgeTX (OD_LITE): values are collected, newest per kind, and decoded once per screen update
-- (flushPt). A TX16S MK2 updates the widget about 8 times a second while ArduPilot over ELRS
-- sends about 22 passthrough frames a second; decoding every value of every frame costs about
-- 7 % of EdgeTX's per-call Lua limit per frame, so the main page fell about 3 s behind
-- (page-5 link stats, 2026-11-03). Status values are pure state: only the newest counts.
-- Kept apart: text chunks (decoded at once, in order), 0x5005 airspeed vs groundspeed (bit 28),
-- 0x5007 per parameter id, 0x0800 latitude and longitude (bit 31; latitude decoded first).
local pendA, pendL, pendH, pendKeys, pendN = {}, {}, {}, {}, 0
local gpsLat, gpsLon = nil, nil
local function collectPt(appId, lo, hi)
  if appId == 0x5000 then pt(appId, lo, hi) return end
  if appId == 0x0800 then
    if hi >= 32768 then gpsLon = { lo, hi } else gpsLat = { lo, hi } end
    return
  end
  local key = appId
  if appId == 0x5005 then key = appId * 2 + math.floor(hi / 4096) % 2
  elseif appId == 0x5007 then key = appId * 256 + math.floor(hi / 256) end
  if pendA[key] == nil then pendN = pendN + 1 pendKeys[pendN] = key end
  pendA[key], pendL[key], pendH[key] = appId, lo, hi
end
-- attitude, speed + heading and status every update; the slower kinds (GPS status, battery,
-- home, wind, waypoint, parameters) at most maxSlow per update. The ones left wait, newest kept,
-- and go first next time.
local FAST = { [0x5006] = true, [0x5001] = true, [0x5005 * 2] = true, [0x5005 * 2 + 1] = true }
local function flushPt(maxSlow)
  if gpsLat then pt(0x0800, gpsLat[1], gpsLat[2]) gpsLat = nil end
  if gpsLon then pt(0x0800, gpsLon[1], gpsLon[2]) gpsLon = nil end
  maxSlow = maxSlow or 1000
  local slow, keep = 0, 0
  for i = 1, pendN do
    local k = pendKeys[i]
    if FAST[k] or slow < maxSlow then
      if not FAST[k] then slow = slow + 1 end
      pt(pendA[k], pendL[k], pendH[k])
      pendA[k] = nil
    else
      keep = keep + 1
      pendKeys[keep] = k
    end
  end
  for i = keep + 1, pendN do pendKeys[i] = nil end
  pendN = keep
end
T.flushPt = flushPt

-- the one CRSF sensor of this module, made on first use
local function crsfOpen()
  if crsfSensor == nil then
    if crsf == nil then return false end
    if crsf.getSensor then
      local ok, sn = pcall(crsf.getSensor)
      crsfSensor = ok and sn or false
    else
      crsfSensor = { popFrame = function() return crsf.popFrame() end }
    end
  end
  return crsfSensor
end

-- PARAMS page (params.lua): its requests go out through this same sensor. A second
-- crsf.getSensor() object is never made: on Ethos it may take part of the incoming frames
-- (X20S + ELRS: telemetry dropped in and out with the CRSF params build, 2026-11-13)
function T.crsfPush(cmd, data)
  local sn = crsfOpen()
  if not sn or not sn.pushFrame then return false end
  return sn:pushFrame(cmd, data)
end

-- mLRS "cbridge" (mLRS setting Tx Ser Port = cbridge): the aircraft's MAVLink stream in mLRS "mb"
-- envelope frames 0x82 (0x66, seq, size, up to 57 bytes), or in CRSF MAVLink envelopes 0xAA (chunk,
-- size, up to 58). OmniDeck sends 0x81 (params.lua), and mLRS answers in the type it last got:
-- mLRS 1.5.00 builds its 0xAA frames wrong (size taken from a byte no longer written, the data one
-- byte off), so 0xAA is never sent; 0x81 / 0x82 work on 1.4.04 and 1.5.00 alike.
-- Passed to params.lua (T.onMavEnv) as (chunk, size, data...), which speaks MAVLink through it for
-- the PARAMS page and the ArduPilot mission; nothing else reads it.
-- T.bridgeAt: when the last one came (os.clock), so params.lua knows the bridge is on.
-- mLRS bridge diagnostics (sensor check page): bytes and frames per second over the last 5 s or more;
-- EdgeTX also counts the frames its queue of 16 had to drop (OD_ENVDROP, etx.lua)
T.BD = { t0 = nil, b0 = 0, n0 = 0, bps = nil, fps = nil }
function T.bridgeDiag()
  local B, t = T.BD, now()
  if not B.t0 then B.t0, B.b0, B.n0 = t, T.bridgeBytes or 0, T.bridgeN or 0 end
  if t - B.t0 >= 5 then
    B.bps = ((T.bridgeBytes or 0) - B.b0) / (t - B.t0)
    B.fps = ((T.bridgeN or 0) - B.n0) / (t - B.t0)
    B.t0, B.b0, B.n0 = t, T.bridgeBytes or 0, T.bridgeN or 0
  end
  local drop = OD_ENVDROP and OD_ENVDROP() or nil
  return string.format("mLRS bridge in: %s  %s%s", B.bps and string.format("%.0f B/s", B.bps) or "measuring (5 s)",
    B.fps and string.format("%.1f frames/s", B.fps) or "", drop and ("  dropped " .. drop) or "")
end
T.bridgeAt, T.bridgeN = nil, 0
local RT   -- (PX4 return type, below)
-- MSL with INAV over CRSF (MomoBrut, INAV 8 over ELRS, 2026-12-23: M showed the AGL). INAV 7 - 9 send the
-- height above the start as the CRSF "GPS altitude" (mLRS mspX: the baro height), about 0 on the ground;
-- Betaflight sends the sea level there, at least while disarmed. So INAV is asked for it: MSP_RAW_GPS
-- (106) has the GPS altitude in metres above sea level. MS.gnd, the ground's: the answer - the height shown
-- (0 while disarmed). MSL = that + the height, as on Betaflight 4.5 (Momo's rule). The sensor itself is not
-- used while disarmed: it is INAV's height estimate, which wanders around 0 (the M box went negative).
-- Asked every 10 s while disarmed, so the last one before the arm counts; in flight only while nothing is known. Radio started in flight: INAV or Betaflight can't be told apart yet, so
-- both are asked and the sensor is shown as before until the answer. PX4 sends the sea level: not asked.
-- Two ways, as params.lua: CRSF MSP frames (ELRS, Crossfire), or raw MSP over the mLRS bridge (Tx Ser
-- Port = cbridge); the one that answers is kept. INAV 7 / 8 (msp_shared.c) take only MSP version 1, with
-- its checksum (size ^ command), and answer without version bits and command: 0x1n, size, data,
-- checksum. INAV 9+: 0x3n, size, command, data (the request's checksum byte is not looked at)
local MS = { at = -100, wait = 0, tries = 0, seq = 0, n = 0, asked = 0, answers = 0,
             head = { 36, 88, 62, 0, 106, 0, 18, 0 },                        -- $X> flag, command, size
             ask81 = { 0x66, 0, 9, 36, 88, 60, 0, 106, 0, 0, 0, 147 } }       -- $X< in an mLRS envelope
-- d[o + 1]: fix (2 = 3D), satellites, latitude, longitude (1e-7 deg, 4 bytes each), altitude (m, 2 bytes)
function MS.got(d, o)
  local function deg(k)
    local v = d[o + k] + d[o + k + 1] * 256 + d[o + k + 2] * 65536 + d[o + k + 3] * 16777216
    return (v >= 2147483648 and v - 4294967296 or v) / 1e7
  end
  -- INAV 7 / 8 name no command in their answers: it must be about the position on the map
  if not s.lat or not MS.raw or math.abs(deg(3) - s.lat) > 0.1 or math.abs(deg(7) - s.lon) > 0.1 then return end
  MS.tries, MS.wait = 0, math.max(10, (now() - MS.at) * 10)   -- a slow link is asked less often
  if d[o + 1] ~= 2 then return end
  local a = d[o + 11] + d[o + 12] * 256
  if a >= 32768 then a = a - 65536 end
  MS.gnd, MS.answers = a - (s.alt or 0), MS.answers + 1
end
-- a CRSF MSP answer (0x7B: two addresses, then the status byte); true = it was for this
function MS.chunk(d)
  if T.fwRx and T.fwRx("msp", d) then return true end   -- (Sensor check page: fcver.lua)
  if now() - MS.at > 60 or #d < 22 or d[4] ~= 18 then return false end
  local st = math.floor(d[3] / 16)
  if st == 1 then MS.path = "CRSF" MS.got(d, 4) return true end
  if st == 3 and d[5] == 106 and #d >= 23 then MS.path = "CRSF" MS.got(d, 5) return true end
  return false
end
-- a bridge frame: $X> answers come mixed with others and can be cut anywhere
function MS.feed(d, off)
  local last = off + 2 + (d[off + 2] or 0)
  if last > #d then last = #d end
  for i = off + 3, last do
    local x, n = d[i], MS.n
    if n >= 8 then
      MS.b[n - 7], MS.n = x, n + 1
      if n == 25 then MS.n, MS.path = 0, "bridge" MS.got(MS.b, 0) end
    elseif n == 3 or x == MS.head[n + 1] then
      MS.n = n + 1
      if n == 7 then MS.b = {} end
    else MS.n = x == 36 and 1 or 0 end
  end
end
-- each read of the CRSF sensors (readNative); T.mslOn: ui.lua (LRS layout, no PARAMS / TOOLS page)
function MS.tick()
  local t = now()
  if not T.mslOn or s.fix ~= 3 or t - MS.at < MS.wait or (s.armed ~= false and MS.gnd) then return end
  -- not known yet which way: CRSF twice, then the bridge and CRSF in turn (a bridge frame just heard: the
  -- bridge first); each pair of tries later than the one before
  local n = MS.tries
  if n >= 6 then MS.path = nil end
  local br = MS.path == "bridge"
  if not MS.path then br = n % 2 == 0 and (n > 0 or (T.bridgeAt ~= nil and t - T.bridgeAt < 10)) end
  local ok, sent
  if br then ok, sent = pcall(T.crsfPush, 0x81, MS.ask81)
  else
    MS.seq = (MS.seq + 1) % 16
    ok, sent = pcall(T.crsfPush, 0x7A, { 0xC8, 0xEA, 0x30 + MS.seq, 0, 106, 106 })
  end
  if not ok or sent == false then return end   -- the radio was still sending something: next time
  MS.at, MS.tries, MS.asked = t, n + 1, MS.asked + 1
  MS.wait = (n == 0 or n % 2 == 1) and 3 or math.min(57, 3 * 2 ^ (n / 2))   -- 3, 3, 6, 3, 12, 3, 24 ... s without an answer
end
-- Betaflight without a barometer, a GPS and a rangefinder: its height and climb are 0 for ever, so neither is shown (user,
-- 2026-12-31). A 0 alone says nothing (a barometer on the ground), so it is asked, while disarmed (fcver.lua). s.noAlt:
-- true = it has none of them, false = one or more, nil = not known yet, or no answer: shown. A height or a satellite seen: shown
-- at once and not asked. MS.fresh: the link is back, maybe with another craft (that one is disarmed first)
function MS.none(armed, alt, baro, sats)
  if MS.fresh and armed == false then MS.fresh, s.noAlt = nil, nil end
  MS.some = (alt or 0) ~= 0 or (baro or 0) ~= 0 or (tonumber(sats) or 0) > 0
  if s.noAlt and (MS.some or MS.inav ~= false or s.px4crsf) then s.noAlt = nil end
  if s.noAlt then s.alt, s.altMSL, s.vspd = nil, nil, nil end
end
function T.sensWant()
  return s.noAlt == nil and MS.some == false and s.armed == false and MS.inav == false and s.fc == "INAV/BF"
         and s.link == "CRSF" and not s.px4crsf
end
-- Betaflight over CRSF, armed without a fix (noGnd) or the fix lost in flight. The height: the barometer's (its
-- sensor + off; Betaflight 2025.12 and later send it). Without that sensor: 4.5 sends the height as its GPS altitude
-- (h: it starts near 0 and never jumps); else it is known only from the first fix on.
-- M: the ground + the height; without a ground altitude the GPS's own, once there is a fix. Up to 2025.12 that sensor
-- is the height, so it stays close to the barometer's: no sea level then.
function MS.noFix(alt, baro, good, rel, home)
  if baro then
    MS.off = MS.off or (s.alt or 0) - baro
    s.alt = baro + MS.off
  elseif not MS.noGnd then
    if rel then s.alt = alt elseif home and math.abs(alt + 17) >= 0.6 then s.alt = alt - home end   -- (else the last one stays)
  else
    if MS.h == nil then MS.h = alt >= 0 and alt < 3 end
    if MS.h and MS.last and math.abs(alt - MS.last) > 10 then MS.h, MS.base = false, alt - (s.alt or 0) end
    MS.last = alt
    if MS.h then s.alt = alt
    elseif good then MS.base = MS.base or alt s.alt = alt - MS.base
    else s.alt = nil end
  end
  if not MS.noGnd then s.altMSL = home and s.alt and home + s.alt or nil return end
  if not baro then MS.sea = MS.h == false
  elseif not good or math.abs(alt - s.alt) < 10 then MS.seaAt = nil
  else
    MS.seaAt = MS.seaAt or now()
    if now() - MS.seaAt >= 3 then MS.sea = true end
  end
  s.altMSL = (MS.sea and good) and alt or nil
end
-- Betaflight armed: does the GPS altitude sensor hold the height (up to 2025.12) or still the sea level (2026.6 on)?
-- Up to 4.5 (MS.old): the height, from the first reading after the arm on: nearer to 0 than to the ground's sea level,
-- or not the last one before the arm (with slow telemetry it comes seconds after the text).
-- Later: whichever is nearer to the barometer's height, summed up over the readings, so
-- a GPS altitude that jumps or a fix lost at the arm can't decide it; on a field below 30 m, where the two are close,
-- only in the first 10 s. No barometer: a drop towards 0 in the first 5 s
function MS.rel(alt, baro, good, rel, home, t)
  if MS.old then
    local d = MS.a0 and math.abs(alt - MS.a0) or 9
    return rel or math.abs(alt) < math.abs(alt - home) or d > (t > 1.5 and 0.5 or 2.5)
  end
  if not good then return rel end
  if baro and MS.b0 then
    MS.voteAt = MS.voteAt or now()
    if math.abs(home) >= 30 or now() - MS.voteAt < 10 then
      local h = baro - MS.b0   -- (below the arming point Betaflight up to 2025.12 sends 0, not less)
      MS.vote = math.max(-30, math.min(30, (MS.vote or 0) + math.abs(alt - home - h) - math.abs(alt - math.max(h, 0))))
    end
    return MS.vote > 0
  end
  return rel or (t < 5 and math.abs(alt) < math.min(math.abs(home) - 10, math.abs(home) / 2))
end
-- The altitude goes up at once by about the field's own (g), from under 10 m: the sea level again, before the disarmed
-- text. Fields under 15 m: not told from a climb
function MS.up(d, was, g) return d >= 15 and was < 10 and math.abs(d - g) <= 10 end
-- It shows for a moment, but it stayed in the flight summary as MAX ALT (655 m field, flown to 24 m: 655). There it counts
-- only when it lasts 4 s (s.altSea)
function MS.land(alt, home)
  local was, t = MS.hv or alt, now()
  if MS.up(alt - was, was, home) and t - (MS.hvAt or t) < 4 then MS.hvAt = MS.hvAt or t return true end
  MS.hv, MS.hvAt = alt, nil
end
function MS.reset()
  s.hgtAt, s.mslAt = nil, nil
  MS.old, MS.b0, MS.vote, MS.voteAt = nil, nil, nil, nil
  MS.still = {}
  MS.off, MS.noGnd, MS.sea, MS.seaAt, MS.base, MS.h, MS.last, MS.zeroAt = nil, nil, nil, nil, nil, nil, nil, nil
  MS.at, MS.wait, MS.tries, MS.n, MS.asked, MS.answers = -100, 0, 0, 0, 0, 0
  MS.gnd, MS.raw, MS.inav, MS.path = nil, nil, nil, nil
  s.noAlt, MS.some, MS.fresh = nil, nil, nil
  MS.d, MS.k, MS.on, MS.armAt = nil, 0, nil, nil
  MS.swOn, MS.swA, MS.swB, MS.swAt, MS.swT, MS.fixAt, MS.vs0 = nil, nil, nil, nil, nil, nil, nil
  MS.a0, MS.hv, MS.hvAt, s.altSea, MS.c = nil, nil, nil, nil, nil
end
function T.envFrame(cmd, data)
  -- 0x82 frames start with 0x66: the bridge bytes follow one byte later. Read in place (off), not
  -- copied into a new table per frame (X20S 2026-12-03: less Lua garbage at mLRS rates)
  local off = 0
  if cmd == 0x82 then
    if data[1] ~= 0x66 then return end   -- mLRS's own Lua replies, not the bridge
    off = 1
  elseif cmd ~= 0xAA then return end
  T.bridgeAt, T.bridgeN = now(), T.bridgeN + 1
  s.pid1, s.elrsMav = 0, nil   -- mLRS, so not ELRS MAVLink mode (Betaflight: 2 heartbeats a second, see 0x5007)
  T.bridgeBytes = (T.bridgeBytes or 0) + #data - off
  if RT.listenTo and now() < RT.listenTo then RT.feed(data, off) end
  RT.hb(data, off)
  if MS.tries > 0 and MS.path ~= "CRSF" and now() - MS.at < 10 then MS.feed(data, off) end
  if T.fwRx then T.fwRx("env", data, off) end
  if T.onMavEnv then T.onMavEnv(data, off) end
end
T.MS = MS
-- PX4 Return over mLRS: where it goes depends on PX4's RTL_TYPE, which the telemetry doesn't carry.
-- It is asked for with one PARAM_REQUEST_READ through the bridge (Tx Ser Port = cbridge) when the
-- PX4 is first seen and each time Return starts (up to 4 tries, 1.5 s apart, each answer looked for
-- in the next 3 s), so it works with the PARAMS page off. The top bar shows T.RTL_SHORT (ui.lua);
-- the voice stays "Return". Names: PX4's return types
-- (docs.px4.io flight_modes/return), shortened to fit every top bar (user, 2026-12-03).
T.RTL_SHORT = { [0] = "Return Home", [1] = "Return Land", [2] = "Return Path", [3] = "Return Near",
                [4] = "Return Short", [5] = "Return Rally", [6] = "Return Batt" }
RT = { seq = 0, tries = 0, skip = 0 }
if bit32 then
  local bx, ba, bl, br = bit32.bxor, bit32.band, bit32.lshift, bit32.rshift
  RT.crc = function(b, c)
    local t = bx(b, ba(c, 0xFF))
    t = bx(t, ba(bl(t, 4), 0xFF))
    return ba(bx(br(c, 8), bl(t, 8), bl(t, 3), br(t, 4)), 0xFFFF)
  end
else
  RT.crc = load("return function(b, c) local t = b ~ (c & 0xFF) t = t ~ ((t << 4) & 0xFF) " ..
                "return ((c >> 8) ~ (t << 8) ~ (t << 3) ~ (t >> 4)) & 0xFFFF end")()
end
-- one MAVLink 2 message (we are a GCS, 255 / 25 as the PARAMS page) in an mLRS 0x81 envelope
function RT.env(msgid, extra, pl)
  local p = { 0xFD, #pl, 0, 0, RT.seq, 255, 25, msgid, 0, 0 }
  RT.seq = (RT.seq + 1) % 256
  for i = 1, #pl do p[#p + 1] = pl[i] end
  local c = 0xFFFF
  for i = 2, #p do c = RT.crc(p[i], c) end
  c = RT.crc(extra, c)
  p[#p + 1], p[#p + 2] = c % 256, math.floor(c / 256)
  local e = { 0x66, 0, #p }
  for i = 1, #p do e[i + 3] = p[i] end
  return e
end
T.mavEnv = RT.env   -- (fcver.lua)
RT.q = "RTL_TYPE"   -- the parameter asked for
function RT.send()
  if not T.crsfPush then return end
  -- a GCS HEARTBEAT first: mLRS sends nothing over the bridge until the radio has sent it something
  pcall(T.crsfPush, 0x81, RT.env(0, 50, { 0, 0, 0, 0, 6, 8, 0, 0, 3 }))
  local pl = { 0xFF, 0xFF, RT.sys or 1, 1 }   -- param_index -1 (by name), target system / component 1
  for i = 1, 16 do pl[4 + i] = string.byte(RT.q, i) or 0 end
  pcall(T.crsfPush, 0x81, RT.env(20, 214, pl))
  RT.buf, RT.skip = nil, 0
end
-- one bridge frame while an answer is awaited: MAVLink 2 packets, PARAM_VALUE (22) kept, others skipped
function RT.feed(data, off)
  local last = off + 2 + (data[off + 2] or 0)
  if last > #data then last = #data end
  local i = off + 3
  while i <= last do
    if RT.skip > 0 then                  -- the rest of a packet not wanted: jumped over, not read
      local k = last - i + 1
      if k > RT.skip then k = RT.skip end
      RT.skip, i = RT.skip - k, i + k
    else
      local b = data[i]
      i = i + 1
      if not RT.buf then
        if b == 0xFD and i + 8 <= last and (data[i + 6] ~= 22 or data[i + 7] ~= 0 or data[i + 8] ~= 0) then
          -- the whole header is in this frame and it is another message: over it at one look, as RT.hb
          RT.skip, i = data[i] + 2 + (data[i + 1] % 2 == 1 and 13 or 0), i + 9
        elseif b == 0xFD then RT.buf, RT.n = { b }, 1 end
      else
        local n = RT.n + 1
        RT.buf[n], RT.n = b, n
        if n == 3 then RT.need = 12 + RT.buf[2] + (b % 2 == 1 and 13 or 0) end
        if n == 10 and (RT.buf[8] ~= 22 or RT.buf[9] ~= 0 or b ~= 0) then
          RT.skip, RT.buf = RT.need - 10, nil
        elseif n >= 10 and n == RT.need then
          RT.value(RT.buf)
          RT.buf = nil
        end
      end
    end
  end
end
-- PARAM_VALUE: value (4 bytes), count, index, param_id (16), type; MAVLink 2 drops trailing zeros
function RT.value(buf)
  local len = buf[2]
  local function p(k) return k <= len and buf[10 + k] or 0 end
  local name = RT.q
  for j = 1, #name do if p(8 + j) ~= string.byte(name, j) then return end end
  if p(9 + #name) ~= 0 then return end
  if name == PARAM26 then s.stratos, RT.listenTo = true, nil return end
  local v = p(1) + p(2) * 256 + p(3) * 65536 + p(4) * 16777216   -- INT32, sent as its bytes
  if v >= 2147483648 then v = v - 4294967296 end
  s.rtlType, RT.want, RT.listenTo = v, false, nil
end
-- Who sends the MAVLink (1.0.1h; tester 2026-12-05: Betaflight over mLRS showed "fc ArduPilot").
-- mLRS builds its passthrough from any autopilot's MAVLink, so the 0x50xx frames don't prove
-- ArduPilot. The HEARTBEAT does, and only the bridge (mLRS Tx Ser Port = cbridge) carries it:
-- autopilot 3 ArduPilot, 12 PX4, 0 (generic) INAV or Betaflight. INAV sets base_mode bit 0 (custom
-- mode; its modes in ArduPilot numbers), Betaflight never does and numbers its modes its own way
-- (4.5 / 2025.12: 1 Acro, 0 Angle or Horizon; 2026.6: 0 Acro, 1 Angle, 2 Horizon ...); in both,
-- base_mode's stabilize flag (16) is clear only in Acro. s.mavFc = "Betaflight" / "INAV"; nil for
-- ArduPilot, PX4 or not known (no cbridge: as before)
RT.BF = { [0] = "ANGLE", "ANGLE", "HORIZON", "ALT HOLD", "POS HOLD", "AUTOPILOT", "RESCUE", "FAILSAFE" }
RT.hn, RT.hskip, RT.htries = 0, 0, 0
function RT.hbGot(b, h)   -- the HEARTBEAT packet, its header length
  local ap, base, cm = b[h + 6] or 0, b[h + 7] or 0, b[h + 1] or 0
  if ap == 8 then return end   -- a GCS or another component
  RT.hbAt, RT.ap, RT.sys = now(), ap, h == 10 and b[6] or b[4]
  if ap == 3 then s.mavFc = nil return end
  if ap == 12 then s.mavFc, s.px4 = nil, true return end
  if base % 2 == 1 then s.mavFc = "INAV" return end
  s.mavFc, s.bfHb = "Betaflight", true
  s.bfMode = (math.floor(base / 16) % 2 == 0) and "ACRO" or (RT.BF[cm] or ("MODE " .. cm))
  s.mode = s.bfMode
end
-- Betaflight without a GPS module sends no GLOBAL_POSITION_INT, the only message mLRS takes the height from:
-- no 0x5004, so no height at all (MomoBrut, 2026-12-26). Its VFR_HUD (74) has the same height with any
-- setup, and the bridge brings it. The same when the GPS module drops out in flight
function MS.noPos() return s.mavFc == "Betaflight" and now() - (s.hgtAt or -10) > 3 end
function MS.hud(b, h)   -- the VFR_HUD packet, its header length. Altitude: a float in bytes 9 to 12, zeros at the end not sent
  local function at(k) return k <= b[2] and b[h + k] or 0 end
  local c, d = at(11), at(12)
  local e = d % 128 * 2 + math.floor(c / 128)
  if e > 143 then return end   -- (over 65 km: no height)
  local a = e == 0 and 0 or (1 + (at(9) + at(10) * 256 + c % 128 * 65536) / 8388608) * 2 ^ (e - 127)
  s.altFc, s.altNew = math.floor((d > 127 and -a or a) * 10 + 0.5) / 10, true
end
-- one bridge frame: MAVLink 1 or 2 packets; only a 9-byte message 0 from component 1 is read (and message 74 for
-- MS.hud), the rest jumped over. Read until the autopilot is known, then only for Betaflight (its mode)
function RT.hb(data, off)
  if not s.mavFc and now() - (RT.hbAt or -10) < 5 then RT.hn, RT.hskip = 0, 0 return end
  local last = off + 2 + (data[off + 2] or 0)
  if last > #data then last = #data end
  local i = off + 3
  while i <= last do
    if RT.hskip > 0 then
      local k = last - i + 1
      if k > RT.hskip then k = RT.hskip end
      RT.hskip, i = RT.hskip - k, i + k
    else
      local c = data[i]
      i = i + 1
      local n = RT.hn
      if n == 0 then
        if c == 0xFD or c == 0xFE then RT.hbuf, RT.hn = { c }, 1 end
      else
        local b = RT.hbuf
        n = n + 1
        b[n], RT.hn = c, n
        local v2 = b[1] == 0xFD
        local h = v2 and 10 or 6
        if n == h then
          local len = b[2]
          local total = v2 and (12 + len + (b[3] % 2 == 1 and 13 or 0)) or (8 + len)
          local id = v2 and (b[8] + b[9] * 256 + c * 65536) or c
          if (v2 and b[7] or b[5]) ~= 1 or not (id == 0 and len == 9 or id == 74 and len <= 20 and MS.noPos()) then
            RT.hskip, RT.hn = total - h, 0
          else RT.htot, RT.hid = total, id end
        elseif n == h + b[2] + 2 then
          -- the autopilot is believed only when the packet's CRC (HEARTBEAT: extra byte 50) is right:
          -- bytes that only looked like a HEARTBEAT (a dropped byte puts a 0xFD / 0xFE in the wrong
          -- place) made an ArduPilot FC read as Betaflight / INAV for a second or two
          local crc = 0xFFFF
          for k = 2, n - 2 do crc = RT.crc(b[k], crc) end
          crc = RT.crc(RT.hid == 0 and 50 or 20, crc)
          if crc % 256 == b[n - 1] and math.floor(crc / 256) == b[n] then
            if RT.hid == 0 then RT.hbGot(b, h) else MS.hud(b, h) end
          end
          RT.hskip, RT.hn = RT.htot - n, 0
        end
      end
    end
  end
end
-- each update (CRSF, passthrough coming in): no HEARTBEAT for 3 s = wake the bridge with a GCS
-- HEARTBEAT every 2 s, 5 at most until bridge frames arrive (ELRS / TBS ignore the frame type)
function RT.hbTick()
  local t = now()
  if s.link ~= "CRSF" or not T.crsfPush or t - s.lastPt > 3 or t - (RT.hbAt or -10) < 3 then return end
  if T.bridgeAt and t - T.bridgeAt < 3 then RT.htries = 0 return end
  if RT.htries >= 5 or t - (RT.hsent or -10) < 2 then return end
  RT.htries, RT.hsent = RT.htries + 1, t
  pcall(T.crsfPush, 0x81, RT.env(0, 50, { 0, 0, 0, 0, 6, 8, 0, 0, 3 }))
end
-- Stratos or not (T.plane26), over the mLRS bridge: asked when a plane or VTOL is first seen, 6 tries, 1.5 s apart
function T.open26()   -- not answered yet, and still being asked
  return s.stratos == nil and T.bridgeAt ~= nil and now() - T.bridgeAt < 5
end
function RT.tick26()
  local f, t = s.frame, now()   -- MAV_TYPE 1, 19 to 25
  if s.stratos ~= nil or RT.ap ~= 3 or s.fc ~= "ArduPilot" or not f or not (f == 1 or f >= 19 and f <= 25)
     or not T.open26() or t - (RT.at or -10) < 1.5 then return end
  local n = s.try26 or 0
  if n >= 6 then s.stratos = false return end   -- (another ArduPilot has no such parameter: no answer)
  s.try26, RT.at, RT.listenTo, RT.q = n + 1, t, t + 3, PARAM26
  RT.send()
end
-- each update (CRSF): ask when a PX4 is first seen and when Return starts
function RT.tick()
  if not s.px4 and not s.mavFc then RT.tick26() end
  if not s.px4 or s.px4crsf then   -- (PX4 over ELRS / Crossfire: no MAVLink to ask)
    if RT.seen then RT.seen, RT.want, RT.mode, s.rtlType = false, false, nil, nil end
    return
  end
  local t = now()
  if not RT.seen then RT.seen, RT.want, RT.tries = true, true, 0 end
  if s.mode == "Return" and RT.mode ~= "Return" then RT.want, RT.tries = true, 0 end
  RT.mode = s.mode
  if RT.want and t - (RT.at or -10) >= 1.5 then
    if RT.tries >= 4 then
      RT.want = false
    else
      RT.tries, RT.at, RT.listenTo, RT.q = RT.tries + 1, t, t + 3, "RTL_TYPE"
      RT.send()
    end
  end
end
-- Ethos: a reader of its own, as mspclient.lua has. Each crsf.getSensor() object gets every frame,
-- and a pop with a type range drops the frames outside it on the way: the passthrough reader above
-- (0x7F-0x80) would eat these 0xAA frames first (mLRS + X20S 2026-11-14: the PARAMS page got none)
local bridgeSensor = nil
local function bridgePop()
  if bridgeSensor == nil then
    bridgeSensor = false
    if crsf and crsf.getSensor then
      local ok, sn = pcall(crsf.getSensor)
      if ok and sn then bridgeSensor = sn end
    end
  end
  if not bridgeSensor then T.bridgeInfo = "no reader" return end
  -- test build diagnostic (mLRS 2026-11-14: no 0xAA reached OmniDeck): every 2 s one frame of
  -- any type from this reader, counted by type, shown on the Sensor check page
  local t = now()
  if t - (T.bridgePeekAt or -10) >= 2 then
    T.bridgePeekAt = t
    local ok, cmd, data = pcall(bridgeSensor.popFrame, bridgeSensor)
    local k = ok and (cmd and string.format("%02X", cmd) or "none") or "err"
    T.bridgeSeen = T.bridgeSeen or {}
    T.bridgeSeen[k] = (T.bridgeSeen[k] or 0) + 1
    local parts = {}
    for key, n in pairs(T.bridgeSeen) do parts[#parts + 1] = key .. ":" .. n end
    table.sort(parts)
    T.bridgeInfo = "peek " .. table.concat(parts, " ")
    if ok and cmd and data then T.envFrame(cmd, data) end
  end
  -- while the PARAMS page or a mission uses the bridge (params.lua sets T.mavUsedAt) every frame
  -- matters: the replies are mixed into the aircraft's whole stream (50 Hz mLRS at the recommended
  -- rates: ~2.2 kB/s, 40+ frames a second, more than 3 per update keeps up with); else 3 is plenty
  -- (Marcin, X18 + mLRS 2.4 GHz 50 Hz 2026-11-14: saves slow after raising the stream rates)
  local busy = T.mavUsedAt and os.clock() - T.mavUsedAt < 2
  for _ = 1, busy and 12 or 3 do
    -- 0x82-0xAA: this reader is the bridge's own, so nothing else is lost by the wider range
    local ok, cmd, data = pcall(bridgeSensor.popFrame, bridgeSensor, 0x82, 0xAA)
    if not ok or cmd == nil or data == nil then return end
    T.envFrame(cmd, data)
  end
end

local function crsfPop()
  if not crsfOpen() then return false end
  -- only the passthrough frame types; MSP replies (0x7B) are left for mspclient.lua
  -- 0x29-0x80: also the CRSF parameter frames (0x2B / 0x2D: the OmniDeck script's mailbox); a pop
  -- with a range drops the frames outside it for this reader, and the native telemetry frames are
  -- all below 0x29 (read elsewhere). Other types in the range (MSP 0x7B: mspclient.lua) are skipped
  local ok, cmd, data = pcall(crsfSensor.popFrame, crsfSensor, 0x29, 0x80)   -- no closure per pop
  if not ok or cmd == nil or data == nil then return false end
  if cmd == 0x29 then   -- a CRSF device's name (fcver.lua asks the flight controller for it)
    if T.fwRx then T.fwRx("dev", data) end
    return true
  end
  if cmd == 0x2B or cmd == 0x2D then
    -- ArduPilot 4.7 stops its telemetry for 5 s after each CRSF parameter answer while disarmed
    -- (AP_CRSF_Telem params mode): T.alive() counts that pause as a live link (no red edges)
    if s.fc == "ArduPilot" and data[1] == 0xEA then s.mbAt = now() end
    if T.onCrsfParam then T.onCrsfParam(cmd, data) end
    return true
  end
  if cmd == 0x7B then MS.chunk(data) return true end   -- (mspclient / params have readers of their own)
  if (cmd == 0x80 or cmd == 0x7F) and data[1] == 0xF4 then
    -- MAVlite reply (ArduPlane Stratos over ELRS / Crossfire) for the PARAMS page (params.lua)
    if T.onMavlite then T.onMavlite(data) end
    return true
  end
  if (cmd == 0x80 or cmd == 0x7F) and data[1] == 0xF1 and #data >= 3 then
    -- ArduPilot status text: severity, then the text up to a 0
    s.link = "CRSF"
    local t = now()
    noteGap(t)
    s.lastPt, s.lastRx, s.fc = t, t, "ArduPilot"
    -- the whole frame in one C call, then cut at the 0: a byte at a time (string.char per byte
    -- and a join) made the update that brings a message the heaviest of all on OpenTX
    local txt = string.char((table.unpack or unpack)(data, 3, #data))
    local z = string.find(txt, "\0", 1, true)
    if z then txt = string.sub(txt, 1, z - 1) end
    textViaCrsf = true
    pushMsg(txt, data[2])
  elseif (cmd == 0x80 or cmd == 0x7F) and #data >= 7 then
    s.link = "CRSF"
    local put = OD_LITE and collectPt or pt
    if data[1] == 0xF0 then
      put(data[3] * 256 + data[2], data[5] * 256 + data[4], data[7] * 256 + data[6])
    elseif data[1] == 0xF2 and #data >= 8 then
      for i = 0, math.min(data[2] - 1, 9) do
        local b = 3 + 6 * i
        if data[b + 5] == nil then break end
        put(data[b + 1] * 256 + data[b], data[b + 3] * 256 + data[b + 2], data[b + 5] * 256 + data[b + 4])
      end
    end
  end
  return true
end

-- ---------------------------------------------------------------- S.Port frames
-- A passthrough value (32 bits) -> its 16-bit halves. The X18 tester's Ethos runs Lua with 32-bit
-- numbers (page 5 "32-bit LOST"): integers are int32, floats float32. There the frame's value is
-- an exact int32 (negative from bit 31 on), and "value % 4294967296" made it a float32 first (the
-- constant is too big for an int32), losing its low 7-8 bits: every ArduPilot field came out wrong
-- (mode -1, frozen horizon) while Yaapu, which reads it with & and >>, was fine (X18 + R9 F.Port,
-- test36, 2026-11-05). So integers are split with & and >> as Yaapu does. EdgeTX's Lua 5.2 can't
-- even parse those operators: the function is compiled from a string, only where Lua has them.
local splitInt = math.type and load("return function(v) return v & 0xFFFF, (v >> 16) & 0xFFFF end")
splitInt = splitInt and splitInt() or nil
local function split32(v)
  if splitInt and math.type(v) == "integer" then return splitInt(v) end
  v = v % 4294967296
  return v % 65536, math.floor(v / 65536)
end
T.split32 = split32
local sportAll, sportTried = {}, false
local function sportInit()
  sportTried = true
  if sport == nil or sport.getSensor == nil then return end
  -- Two readers, both read all the time: the default one and the external module's (module = 1).
  -- Radios differ in how they hand frames to them. The X20S bench (Archer, F.Port) gave BOTH every
  -- frame, so with two readers text chunks were spliced out of order (2026-11-04; test29 kept one
  -- reader). The X18 tester's R9 + ArduPilot worked with two readers up to test28 and has been
  -- broken since test29 with one (horizon still, no battery, NoFix) while status and text arrived:
  -- frames that come on the other reader were lost. So both are read, and a frame that is an exact
  -- copy (same app ID, same value) of one the OTHER reader brought just before is dropped. Dropping
  -- an exact copy loses nothing, wherever the frames come from (sportDup).
  for _, arg in ipairs({ { appIdStart = 0x0800, appIdEnd = 0x51FF },
                         { module = 1, appIdStart = 0x0800, appIdEnd = 0x51FF } }) do
    local ok, sn = pcall(sport.getSensor, arg)
    if ok and sn then
      sportAll[#sportAll + 1] = sn
      -- EdgeTX / OpenTX adapter: one telemetry queue, so one reader
      if sn.popRaw then break end
    end
  end
  if #sportAll == 0 then
    local ok, sn = pcall(sport.getSensor)
    if ok and sn then sportAll[1] = sn end
  end
end

-- copies across readers: key "appId/value" -> { reader, count still unmatched, time }
local seen, seenN = {}, 0
local DUP_S = 2
local function sportDup(i, id, v)
  local k = id .. "/" .. v
  local e = seen[k]
  local t = now()
  if e and e[1] ~= i and t - e[3] < DUP_S then
    e[2] = e[2] - 1
    if e[2] <= 0 then seen[k] = nil seenN = seenN - 1 end
    return true
  end
  if e and e[1] == i then e[2], e[3] = e[2] + 1, t return false end
  if seenN > 96 then seen, seenN = {}, 0 end
  if not e then seenN = seenN + 1 end
  seen[k] = { i, 1, t }
  return false
end

-- page 5 diagnostics: passthrough frames per reader and per app ID, copies dropped, value type
local DIAG_IDS = { 0x0800, 0x5000, 0x5001, 0x5002, 0x5003, 0x5004, 0x5005, 0x5006 }
local diag = { n = { 0, 0 }, dup = 0, vt = "-", ids = { {}, {} } }
-- two lines: frames per reader (default / external), copies dropped, value type; then per app ID
-- "def/ext" counts (GPS = 0x0800, 00..06 = 0x5000..0x5006)
function T.sportDiag()
  if #sportAll == 0 then return "S.Port readers: none", nil end
  local parts = {}
  for _, id in ipairs(DIAG_IDS) do
    parts[#parts + 1] = string.format("%s %d/%d", id == 0x0800 and "GPS" or string.format("%02X", id % 256),
      diag.ids[1][id] or 0, diag.ids[2][id] or 0)
  end
  return string.format("S.Port rd %d  def %d  ext %d  dup %d  val %s%s  bit32 %s%s  roll %s", #sportAll, diag.n[1],
    diag.n[2], diag.dup, diag.vt, splitInt and " &>>" or "", bit32 and "yes" or "no", bx and " (used)" or "",
    s.roll and string.format("%.1f", s.roll) or "-"), table.concat(parts, "  ")
end

local function sportPop()
  if #sportAll == 0 then
    if sportTried then return false end
    sportInit()
    if #sportAll == 0 then return false end
  end
  local any = false
  for i, r in ipairs(sportAll) do
    -- EdgeTX / OpenTX adapter: the four values straight, no frame object or method calls
    if r.popRaw then
      local physId, primId, id, value = r:popRaw()
      if physId == nil then return any end
      any = true
      if primId == 0x10 and (id == 0x0800 or (id >= 0x5000 and id <= 0x50FF)) then
        s.link = "S.Port"
        pt(id, split32(value))
      end
      return any
    end
    -- the call exactly as test10 made it (the last version an X18 + R9 worked with)
    local ok, f = pcall(function() return r:popFrame() end)
    if ok and f then
      any = true
      if f:primId() == 0x10 then
        local id = f:appId()
        -- only the passthrough window: plain FrSky sensors are read as sources
        if id == 0x0800 or (id >= 0x5000 and id <= 0x50FF) then
          local v = f:value()
          diag.n[i] = diag.n[i] + 1
          diag.ids[i][id] = (diag.ids[i][id] or 0) + 1
          diag.vt = math.type and math.type(v) or type(v)
          if #sportAll > 1 and sportDup(i, id, v) then
            diag.dup = diag.dup + 1
          else
            s.link = "S.Port"
            -- S.Port hands the value over as one number: an integer on Ethos (split exactly, also
            -- with 32-bit Lua); on a float-number EdgeTX the radio has rounded it already
            pt(id, split32(v))
          end
        end
      end
    end
  end
  return any
end

-- ---------------------------------------------------------------- derived vertical speed
-- No vertical-speed sensor on the radio (Betaflight sends none the radio can read although its OSD
-- has a vario: MomoBrut, TX16S MK2, ELRS, 2026-12-20): worked out from the altitude: the slope over
-- about the last 0.8 s (VS_WIN_S) of the moments it changed. Until 1.1.1 it was smoothed over about
-- 3 s, "really slow" (MomoBrut, 2026-12-23); now 90 % of a climb shows after 0.9-1.8 s and it is
-- back near 0 as fast. The first change after standing still counts as begun VS_WIN_S ago (twice
-- that in whole metres, passthrough above 100 m); no change when one was due takes the rate down to
-- 0. A jump no aircraft makes (Betaflight 4.5 switches its GPS altitude to a height at the arm)
-- starts again. A vario that works, when there is one, is always used instead.
-- win: 0.5 s for Betaflight up to 4.5 over CRSF, "too slow" (MomoBrut, 2026-12-27). It sends whole metres only, once per
-- telemetry round: at 0.6 s a round 80 % of a climb after about 1.4 s, not 2, and a little less steady
local VS_WIN_S = 0.8
local vsT, vsA, vsGap, vsAt = {}, {}, VS_WIN_S, -100
local function derivedVspd(a, win)
  local first, least = 2 * VS_WIN_S, 0.5
  if win then first, least = 1.2, 0.4 else win = VS_WIN_S end
  local t = now()
  if a == nil or t - vsAt > 3 then vsT, vsA, vsGap = {}, {}, win end   -- (not asked for a while)
  vsAt = t
  if a == nil then return nil end
  local n = #vsT
  if n == 0 then vsT[1], vsA[1] = t, a return nil end
  local last, still = vsA[n], t - vsT[n]
  local due = math.max(1.5 * vsGap + 0.1, 0.4)   -- it was changing every vsGap seconds
  if a ~= last then
    if math.abs(a - last) > 50 * math.max(vsGap, 0.2) then
      vsT, vsA, vsGap = { t }, { a }, win
      return 0
    end
    if still > due then
      local w = (a % 1 == 0 and last % 1 == 0) and first or win
      vsT, vsA, vsGap, n = { math.max(vsT[n], t - w) }, { last }, win, 1
    else vsGap = still end
    n = n + 1
    vsT[n], vsA[n] = t, a
    -- the oldest kept is the newest one at least win old (a barometer sends 10 a second at most)
    while n > 2 and vsT[2] <= t - win + 0.001 do
      table.remove(vsT, 1) table.remove(vsA, 1)
      n = n - 1
    end
    return (a - vsA[1]) / math.max(t - vsT[1], least)
  end
  if n < 2 then return 0 end
  local k = still > due and 1 - (still - due) / win or 1
  if k <= 0 then vsT, vsA = { vsT[n] }, { last } return 0 end
  return (last - vsA[1]) / math.max(vsT[n] - vsT[1], least) * k
end

-- (1.1.1r) the radio's Altitude sensor over mLRS (0.1 m steps, Betaflight: 2 a second): the last
-- change over the usual time between changes, learned: measured times jump (radio link, widget
-- updates), so a short average of them was unsteady (checked on a radio with EdgeTX). Faster
-- altitudes: as many changes as make 0.45 s.
-- A change after a rest counts as begun one usual time ago; a late one while moving is a lost packet
-- and is spread over the time it took. 0.3 s past due the rate is 0. (derivedVspd: whole metres.)
local AV = { at = -100 }
function AV.vspd(a, a0)
  local t = now()
  if t - AV.at > 3 then AV.h, AV.t, AV.v, AV.g, AV.n, AV.m, AV.w, AV.f = { a0 or a }, t - 6, 0, 0.5, 1, 0, 0, 0 end
  AV.at = t
  local h, gap, g = AV.h, t - AV.t, AV.g
  local last = h[#h]
  if a ~= last then
    local d, k = a - last, 1
    if gap <= 1.5 * g + 0.1 then
      AV.f = gap < 0.6 * g and AV.f + 1 or 0
      if AV.f == 0 or AV.f >= 2 then       -- (a single short one follows a late packet: not learned)
        AV.n = AV.f >= 2 and 2 or math.min(AV.n + 1, 10)   -- twice: they come faster, learn it quickly
        g = g + (math.max(gap, 0.1) - g) / AV.n
      end
      AV.g, AV.m, AV.w = g, 0, 0
    else
      if math.abs(AV.v) > 0.3 then
        AV.m, AV.w = AV.m + 1, AV.w + gap
        if AV.m >= 3 then   -- late three times in a row while moving: they come slower now
          g = math.min(AV.w / AV.m, 1)
          AV.g, AV.n, AV.m, AV.w = g, 2, 0, 0
        end
        -- late or lost: the step tells, one usual time's worth of it or more
        k = math.max(1, math.min(math.floor(gap / g + 0.5), math.floor(d / (AV.v * g) + 0.5)))
      else AV.m, AV.w = 0, 0 end
      h = { last }
    end
    h[#h + 1], AV.h, AV.t = a, h, t
    if math.abs(d) > 50 * math.max(k * g, 0.2) then AV.h, AV.v = { a }, 0 return 0 end   -- (no aircraft: a jump)
    while #h > 2 and (#h - 2) * g > 0.4 do table.remove(h, 1) end
    -- few changes yet: spread over 0.4 s at least
    AV.v = (a - h[1]) / math.max((#h - 2 + k) * g, 0.4)
    return AV.v
  end
  if gap > 5 * g + 0.1 then AV.v = 0 end
  return AV.v * math.min(1, math.max(0, 1 - (gap - 1.3 * g - 0.05) / 0.3))
end

-- A sensor the radio kept from another firmware reads 0 for ever on EdgeTX (its last value until the radio is
-- restarted): after 2026.6 on the same model Betaflight 4.5, which sends no climb rate, had no vario (MomoBrut,
-- 2026-12-26). True while v stands still although the altitude a is 2 m from where v would have it (rate: v is a
-- climb rate); the first change of v clears it
function MS.dead(key, v, a, rate)
  if v == nil then return true end
  MS.still = MS.still or {}
  local k = MS.still[key]
  if k == nil or k.v ~= v then MS.still[key] = { v = v, a = a, t = now() } return false end
  k.dead = k.dead or math.abs(a - k.a - (rate and v * (now() - k.t) or 0)) >= 2
  return k.dead
end

-- Betaflight up to 2025.12 sends the sea level while disarmed and the height above the arming point armed: the altitude
-- jumps by the field's own at the arm, the disarm and the first fix, and a vario worked out from it read a false sink for
-- 2 s (27 m field: -17, 2026-12-26; over 40 m the jump was seen as one). True for 1.2 s after each and after the armed
-- state changes: start again. The two come apart, by seconds with slow telemetry: armed, a drop to under half the field's
-- altitude g in the first 4 s is the height come late, MS.up the sea level come early. k: where a is kept, one for each
-- source (over mLRS the radio's Altitude sensor and 0x5004 jump apart). Disarmed it jumps only with a fix (from 4
-- satellites) or one just lost; without, it is a real move, lost until 1.1.1z2 when fast. Only over CRSF, where one
-- frame has the altitude and the satellites: over mLRS the altitude can come first, and it read as a climb
function MS.sw(a, k, g)
  local t, on, was = now(), s.armed, MS[k] or a
  local d = a - was
  if s.mavFc or (s.fix or 0) >= 3 or (s.sats or 0) >= 4 then MS.fixAt = t end
  if on ~= MS.swOn then MS.swOn, MS.swAt, MS.swT = on, t, t
  elseif on == false then
    if math.abs(d) >= 2.5 and t - (MS.fixAt or -10) < 5 then MS.swAt = t end
  elseif d <= -2.5 and a < math.max(2.5, (g or 0) / 2) and t - (MS.swT or -10) < 4 or g and MS.up(d, was, g) then
    MS.swAt = t
  end
  MS[k] = a
  return t - (MS.swAt or -10) < 1.2
end

-- ---------------------------------------------------------------- native sensors
-- Used when no passthrough has been heard for 3 s (INAV, Betaflight, ArduPilot without
-- passthrough). Each list starts with the INAV ETHOS dashboard's own queries, in its order
-- (iNavFlight/ETHOS-Telemetry-Dashboard sensors/telemetry.lua, which works on the X18 tester's
-- TBS Crossfire and R9); anything after those is an OmniDeck fallback. Looked up the same way
-- the dashboard does: plain system.getSource(query), first hit kept.
local TS = CATEGORY_TELEMETRY_SENSOR     -- nil on EdgeTX, where the field is then left out
local NATIVE = {
  lat   = { crsf = { { name = "GPS", options = OPTION_LATITUDE } },  sport = { { name = "GPS", options = OPTION_LATITUDE } } },
  lon   = { crsf = { { name = "GPS", options = OPTION_LONGITUDE } }, sport = { { name = "GPS", options = OPTION_LONGITUDE } } },
  alt   = { crsf = { "GPS alt", "Altitude" },
            sport = { { category = TS, appId = 0x0100 }, { category = TS, appId = 0x0820 } } },
  vspd  = { crsf = { "VSpeed" },      sport = { { category = TS, appId = 0x0110 } } },
  balt  = { crsf = { "Altitude" },    sport = { { category = TS, appId = 0x0100 } } },   -- barometer (for the derived vario)
  gspd  = { crsf = { "GPS speed" },   sport = { { category = TS, appId = 0x0830, subId = 0 } } },
  hdg   = { crsf = { "GPS Heading", "GPS heading", "Yaw" }, sport = { { category = TS, appId = 0x0840 } } },
  yaw   = { crsf = { "Yaw" } },
  sats  = { crsf = { "GPS Satellites", "GPS satellites" },
            sport = { { category = TS, appId = 0x0480, subId = 0 }, { category = TS, appId = 0x0410, subId = 0 } } },
  roll  = { crsf = { "Roll" },  sport = { { category = TS, appId = 0x0440, subId = 0, physId = 0x1B },
                                          { category = TS, appId = 0x0730, subId = 0 }, { category = TS, appId = 0x0440 } } },
  pitch = { crsf = { "Pitch" }, sport = { { category = TS, appId = 0x0430, subId = 0, physId = 0x1B },
                                          { category = TS, appId = 0x0730, subId = 1 }, { category = TS, appId = 0x0430 } } },
  volt  = { crsf = { "Rx Batt", "Batt" },
            sport = { { appId = 0x0B50, subId = 0 }, { appId = 0x0210, subId = 0 }, { appId = 0xF103, subId = 0 }, { appId = 0xF103, subId = 1 } } },
  curr  = { crsf = { "Rx Current", "Current" }, sport = { { appId = 0x0B50, subId = 1 }, { appId = 0x0200, subId = 0 } } },
  mah   = { crsf = { "Rx Cons", "Consumption" }, sport = { { category = TS, appId = 0x0600 } } },
  -- INAV sends airspeed only with a pitot (real or virtual); Betaflight never does
  aspd  = { crsf = { "Airspeed", "Air speed", "ASpd", { crsfId = 0x0A, subIdStart = 0, subIdEnd = 1 } }, sport = { { appId = 0x0A00 } } },
  -- Betaflight over S.Port sends its mode in T1 (0x0400)
  mode  = { crsf = { "Flight mode" }, sport = { { category = TS, appId = 0x0470, subId = 0 }, { category = TS, appId = 0x0400 } } },
  -- link sensors. CRSF RSSI is in dBm (negative). FrSky RSSI (0xF101) is FrSky's own "dB",
  -- 0-100ish; FrSky VFR (0xF010) is the % of frames received, its counterpart of CRSF's LQ.
  -- Ethos uses VFR as LQ and scales RSSI 0-100 (linkFigs below); EdgeTX/OpenTX (OD_LITE) keep
  -- no FrSky LQ and VFR as a stand-in RSSI, as before.
  -- S.Port RSSI by app ID only, as the dashboard: a sensor merely NAMED "RSSI" read -1 on the
  -- X18 tester's R9 model (2026-11-03) and was taken as a dead link.
  lq    = { crsf = { "Rx Quality", "RQly" },
            sport = (not OD_LITE) and { { appId = 0xF010, subId = 0 } } or nil },
  -- CRSF extras for the LR layout's blocks (ELRS / Crossfire): RX SNR in dB, TX power in mW
  rsnr  = { crsf = { "Rx SNR", "RSNR" } },
  tpwr  = { crsf = { "Tx Power", "TPWR" } },
  rssi1 = { crsf = { "Rx RSSI1", "1RSS" } },
  rssi2 = { crsf = { "Rx RSSI2", "2RSS" } },
  rssi  = { crsf = { "Rx RSSI1", "1RSS", "Rx RSSI2", "2RSS" },
            sport = (not OD_LITE) and { { appId = 0xF101, subId = 0 } }
                    or { { appId = 0xF101, subId = 0 }, { appId = 0xF010, subId = 0 } } },
}
local srcCache, srcMissAt, srcQuery = {}, {}, {}

-- The model's discovered sensors (Model > Telemetry): lower-case name -> member, read again at
-- most every 5 s. Only used when a by-name lookup hands back a sensor of another name.
local sensorList, sensorListAt = nil, -100
local function sensorMember(name)
  if CATEGORY_TELEMETRY_SENSOR == nil then return nil end
  if not sensorList or now() - sensorListAt >= 5 then
    sensorListAt = now()
    sensorList = {}
    for i = 0, 99 do
      local ok, src = pcall(system.getSource, { category = CATEGORY_TELEMETRY_SENSOR, member = i })
      if ok and src then
        local okN, n = pcall(function() return src:name() end)
        if okN and type(n) == "string" and sensorList[string.lower(n)] == nil then sensorList[string.lower(n)] = i end
      end
    end
  end
  return sensorList[string.lower(name)]
end

-- One guard on top of the dashboard's plain lookup: a by-name hit must carry that name. On the
-- X18 tester's TBS model getSource("Flight mode") once returned the GPS (test6). A wrong hit is
-- looked up again in the model's sensor list by its exact name, else it is a miss (tried again
-- 2 s later). Queries by app ID / crsfId / GPS options are taken as the dashboard takes them.
local function lookup(q)
  local src = system.getSource(q)
  if src and type(q) == "string" then
    local ok, n = pcall(function() return src:name() end)
    if ok and type(n) == "string" and string.lower(n) ~= string.lower(q) then
      local m = sensorMember(q)
      return m and system.getSource({ category = CATEGORY_TELEMETRY_SENSOR, member = m }) or nil
    end
  end
  return src
end

-- INAV over S.Port (R9, ACCST/ACCESS): Ethos doesn't discover INAV's mode, attitude and
-- satellites sensors by itself, so they are created in the model, as the INAV dashboard does
-- (same names, units and IDs). Only on S.Port, once the receiver's voltage sensor (0x0210)
-- is there to copy physId and band from, one sensor per CREATE_GAP_S, after CREATE_AFTER_S.
local CREATE = {
  mode  = { name = "Flight Mode", appId = 0x0470, decimals = 0 },
  roll  = { name = "Roll",        appId = 0x0440, decimals = 1, deg = true },
  pitch = { name = "Pitch",       appId = 0x0430, decimals = 1, deg = true },
  sats  = { name = "Satellites",  appId = 0x0480, decimals = 0 },
}
local CREATE_AFTER_S, CREATE_GAP_S = 5, 5
local createTried, createdAt = {}, -100
-- tries per sensor this session: a creation that failed (or that Ethos dropped) is tried again,
-- CREATE_GAP_S apart, up to CREATE_TRIES times, while the sensor is still missing
local createTries, CREATE_TRIES = {}, 3
local function createSport(key)
  local c = CREATE[key]
  if not c or createTried[key] or not (model and model.createSensor) then return end
  local t = now()
  if t < CREATE_AFTER_S or t - createdAt < CREATE_GAP_S then return end
  -- the sensor is there already (a valueless one: findSource also gets here then): never a duplicate
  local okE, have = pcall(system.getSource, { appId = c.appId, subId = 0 })
  if okE and have then createTried[key] = true return end
  if (createTries[key] or 0) >= CREATE_TRIES then createTried[key] = true return end
  local okV, volt = pcall(system.getSource, { appId = 0x0210 })
  if not okV or not volt then return end
  local okVV, vv = pcall(volt.value, volt)
  if not okVV or vv == nil then return end   -- no live telemetry yet: nothing to create it for
  local okP, physId = pcall(function() return volt:physId() end)
  local okB, band = pcall(function() return volt:band() end)
  if not (okP and physId and okB and band) then return end
  createTries[key], createdAt = (createTries[key] or 0) + 1, t
  pcall(function()
    local sn = model.createSensor({ type = SENSOR_TYPE_DIY })
    sn:name(c.name)
    sn:unit(c.deg and UNIT_DEGREE or UNIT_RAW)
    sn:decimals(c.decimals)
    sn:protocolDecimals(c.decimals)
    sn:physId(physId)
    sn:band(band)
    sn:minimum(-1000000000)
    sn:maximum(2147483647)
    sn:appId(c.appId)
    sn:subId(0)
  end)
end

-- A hit is kept for SRC_REFRESH_S, then looked up again. The INAV dashboard keeps sources in a
-- weak table, so Ethos's handles are dropped and fetched again now and then; a lookup made
-- before Ethos had discovered the sensor (and that found something else, as "Flight mode"
-- did on the X18 tester's TBS) then mends itself. Kept forever, it never did.
local SRC_REFRESH_S = 5
local srcAt = {}
-- Lookups per wakeup are budgeted on EdgeTX (OD_LITE): all sources at once - at start-up, or
-- re-fetched together every 5 s - pushed that screen update to 89-90 % of EdgeTX's Lua limit.
-- An expired source is kept a call or two longer; a new one shows up a few updates later.
local LOOKUPS_PER_WAKEUP = OD_LITE and 4 or 1000
local lookupBudget = LOOKUPS_PER_WAKEUP
local function findSource(key, kind)
  local ck = kind .. key
  local c = srcCache[ck]
  if c and (now() - srcAt[ck] < SRC_REFRESH_S or lookupBudget <= 0) then return c end
  if lookupBudget <= 0 then return nil end
  lookupBudget = lookupBudget - 1
  srcCache[ck] = nil
  if srcMissAt[ck] and now() - srcMissAt[ck] < 2 then return nil end
  -- A sensor that exists but has no value is only a fallback: the next query may find the live one.
  -- (INAV over F.Port, X20S Ethos 26, 2026-12-18: on some boots Ethos had not discovered INAV's roll
  -- 0x0440, and "Roll" at 0x0730, a receiver gyro sensor with no data, was taken; roll stayed blank,
  -- and since something was found the real one was never created. The INAV dashboard does the same.)
  local fb, fbq
  for _, q in ipairs(NATIVE[key][kind] or {}) do
    local ok, src = pcall(lookup, q)
    if ok and src then
      local okV, v = pcall(src.value, src)
      if okV and v ~= nil then srcCache[ck], srcQuery[ck], srcAt[ck] = src, q, now() return src end
      if not fb then fb, fbq = src, q end
    end
  end
  if kind == "sport" then createSport(key) end
  if fb then srcCache[ck], srcQuery[ck], srcAt[ck] = fb, fbq, now() return fb end
  srcMissAt[ck] = now()
  return nil
end

-- a sensor's unit does not change: asked once per source object (weak keys, so sources
-- dropped by findSource's refresh go with it). Methods are called without a wrapper
-- function each time - on EdgeTX every instruction counts against the per-update limit.
local srcUnits = setmetatable({}, { __mode = "k" })
local function srcVal(key, kind)
  local src = findSource(key, kind)
  if not src then return nil end
  local ok, v = pcall(src.value, src)
  if not ok then return nil end
  local u = srcUnits[src]
  if u == nil then
    local okU, uu = pcall(src.unit, src)
    u = (okU and uu ~= nil) and uu or false
    srcUnits[src] = u
  end
  return v, u or nil
end

-- Betaflight over CRSF: its GPS heading is the way it moves (no fix: 0 or stuck; hovering: any), Yaw is where
-- the nose points, by the compass if there is one (MomoBrut, 4.5.2, 2026-12-27). INAV and the others as before
function T.headKey(kind)
  return kind == "crsf" and MS.inav == false and not s.px4crsf and findSource("yaw", kind) and "yaw" or "hdg"
end

-- CRSF RSSI: the better antenna. Diversity receivers report both, and which one is the main
-- antenna is the pilot's choice (MomoBrut 2026-12-14: 2RSS is ELRS's usual main one, and he
-- polarises for it), so the higher of 1RSS / 2RSS is shown; 0 or out of range = no antenna.
-- mLRS is the exception: its Tx module puts its MAVLink link quality into 2RSS and sends RSNR as
-- "unknown" (255, read as -1 dB; mLRS crsf_interface_tx.h), so RSNR stuck at exactly -1 for 3 s
-- marks such a link: 1RSS only, RSNR shown as --, and TPWR (which mLRS sends under one name in mW
-- and in dBm) as the larger of the last 2 s, the mW one.
local snrM1At, noSnr = nil, false
local function linkRssi(kind)
  if kind ~= "crsf" then return srcVal("rssi", kind) end
  local snr = srcVal("rsnr", kind)
  if snr == -1 then
    snrM1At = snrM1At or now()
    noSnr = now() - snrM1At >= 3
  else
    snrM1At, noSnr = nil, false
  end
  local r1, r2 = srcVal("rssi1", kind), srcVal("rssi2", kind)
  if type(r1) ~= "number" or r1 >= 0 or r1 < -140 then r1 = nil end
  if noSnr or type(r2) ~= "number" or r2 >= 0 or r2 < -140 then r2 = nil end
  if r1 and r2 then return math.max(r1, r2) end
  return r1 or r2 or srcVal("rssi", kind)
end

-- Link figures: LQ and RSSI as shown, plus the raw RSSI for the link-lost test.
-- FrSky links on Ethos only (kind "sport", not OD_LITE): RSSI on the 0-100 scale the flight controller's
-- own OSD shows for F.Port. INAV and Betaflight scale the receiver's value as 0-100 (rx/fport.c),
-- ArduPilot as 0-50 (AP_RCProtocol_FPort.cpp, "fport rssi 0-50"), so x2 there, capped at 100.
-- CRSF / ELRS / mLRS and every EdgeTX/OpenTX link: the sensor values, unchanged.
-- (test40 change, X20 since test41b, X18 since test42)
local FRSKY_PCT = not OD_LITE
local function linkFigs(kind)
  local lq, rssi = srcVal("lq", kind), linkRssi(kind)
  if kind ~= "sport" or not FRSKY_PCT or type(rssi) ~= "number" then return lq, rssi, rssi end
  local pct = (s.fc == "ArduPilot") and rssi * 2 or rssi
  if pct > 100 then pct = 100 elseif pct < 0 then pct = 0 end
  return lq, pct, rssi
end

local function toMS(v, u)
  if v == nil then return nil end
  if u == UNIT_KILOMETER_PER_HOUR then return v / 3.6 end
  if u == UNIT_KNOT then return v * 0.514444 end
  if u == UNIT_MILE_PER_HOUR then return v * 0.44704 end
  if u == UNIT_FOOT_PER_SECOND then return v * 0.3048 end
  if u == UNIT_CENTIMETER_PER_SECOND then return v / 100 end
  if u == UNIT_METER_PER_MINUTE then return v / 60 end
  if u == UNIT_FOOT_PER_MINUTE then return v * 0.3048 / 60 end
  return v
end
local function toM(v, u)
  if v == nil then return nil end
  if u == UNIT_FOOT then return v * 0.3048 end
  if u == UNIT_CENTIMETER then return v / 100 end
  if u == UNIT_KILOMETER then return v * 1000 end
  return v
end
-- The radio's VSpeed sensor in m/s. CRSF brings the climb rate in two frames: 0x07 (cm/s, two bytes) and as ONE byte at
-- the end of the altitude's, 0x09 (Betaflight 2026.6 and later, ArduPilot, mLRS 1.5). Ethos takes two bytes there too, and
-- the second is the frame's checksum: a quad standing still showed +1.8 (the user's X20S, 2026-12-31: no barometer, no GPS,
-- so altitude 0.0 and climb 0: checksum 179 = 1.79 m/s). EdgeTX reads it right. The checksum follows from the altitude and
-- the byte, so such a value is known for what it is, and its byte is the real climb rate. But 1 right value in 128 looks
-- like one by chance, so nothing is touched before it is sure that this radio misreads the frame (c.on): 6 and more, 15 %
-- of the last 50; or one after a jump of 15 m/s; or one that stands for 3 s, and the altitude too. Disarmed the
-- first one counts (standing on the ground). INAV sends no climb in 0x09: left alone.
-- pt: beside passthrough, where a byte of 0 is left out (nil, true): mLRS always sends 0, a real 0 comes in 0x07 too
function MS.sum09(d, b)   -- the frame's checksum (crc8 dvb-s2) for altitude d, as it is sent, and climb byte b
  local c = 0
  for _, x in ipairs({ 9, d // 256, d % 256, b % 256 }) do
    c = c ~ x
    for _ = 1, 8 do c = c >= 128 and ((c << 1) ~ 0xD5) & 0xFF or c << 1 end
  end
  return c
end
function MS.byte09(v, a, one)   -- v (m/s) as such a value at altitude a (m): its climb byte, or nil. one: never more than one decimal seen
  if a == nil or a < -1000 or a > 32000 then return nil end
  local d = math.floor(a * 10 + 0.5) + 10000
  if d >= 0x8000 then d = math.floor(a + 0.5) + 0x8000 end
  local raw = v * 100
  local tol = one and 5.1 or 0.6
  local n = math.floor((raw + 0.5) / 256)
  for b = math.max(n - 1, -128), math.min(n + 1, 127) do
    if math.abs(raw - b * 256 - MS.sum09(d, b)) <= tol then return b end
  end
  return nil
end
function MS.climb(kind, pt)
  local v, u = srcVal("vspd", kind)
  v = type(v) == "number" and toMS(v, u) or nil
  if v == nil or v ~= v or kind ~= "crsf" or MS.inav then MS.c = nil return v end
  local a, au = srcVal("balt", kind)   -- (after the climb: this altitude or the one before belongs to it)
  a = type(a) == "number" and toM(a, au) or nil
  local c, t = MS.c, now()
  if c == nil then c = { r = 0, n = 0, a = a, still = t } MS.c = c end
  local new, moved = v ~= c.v, a ~= c.a
  c.ever = c.ever or moved
  if new or moved then c.still, c.tried = t, nil end
  if new or (moved and not c.with and c.b == nil and t - c.at < 0.3) then
    if new then
      c.was, c.v, c.at, c.b, c.with = c.v, v, t, nil, false
      c.two = c.two or math.abs(v * 10 - math.floor(v * 10 + 0.5)) > 0.001
    end
    c.b = v ~= 0 and (MS.byte09(v, a, not c.two) or new and moved and MS.byte09(v, c.a, not c.two)) or nil
    -- c.r: the share of such values, of all so far, then of about the last 50. 0 tells nothing, nor does the same one
    -- again in a steady climb
    if v ~= 0 and not (c.b and v == c.m and c.was ~= 0) then
      if new then
        c.n = math.min(c.n + 1, 50)
        c.r = c.r * (1 - 1 / c.n)
      end
      if c.b then
        c.m, c.r = v, c.r + 1 / c.n
        if c.r >= 0.15 and c.r * c.n > 5.9 or math.abs(v) >= 20 and math.abs(v - (c.was or 0)) >= 15 then c.on = true end
      elseif c.r < 0.04 and c.n >= 25 then c.on = nil end
    end
  elseif not c.on and a and t - c.still >= 3 and math.abs(v) >= 0.7 then
    if c.b == nil and not c.tried then   -- (the altitude came later than the climb)
      c.b, c.tried = MS.byte09(v, a, not c.two), true
      if c.b then c.m, c.r = v, c.r + 1 / math.max(c.n, 1) end
    end
    if c.b and (c.r >= 0.15 or s.armed == false) then c.on = true end   -- (armed: not on a radio that read it right before, after a telemetry loss)
  end
  c.with, c.a = c.with or moved, a
  if not c.on and not (c.b and s.armed == false) then c.out = nil return v end
  local real, b = v, c.b
  if b then
    real = math.exp(math.abs(b) * 0.026) - 1
    if b < 0 then real = -real end
    -- a right value that looks like one by chance: nearer to the last one than its byte is, and no new altitude came with
    -- it (GPS only: the altitude in the frame is always 0.0 and tells nothing, a byte of 0 is taken)
    if c.out and not c.with and (c.ever or b ~= 0) and math.abs(v - c.out) < math.abs(real - c.out) then real, b = v, nil
    elseif b == 0 and pt then return nil, true end
  end
  if b == nil then   -- (the climb there a moment before its altitude can't be told yet: a jump waits for the next read)
    if c.out and math.abs(v - c.out) > 1 and not c.held then c.held = true return c.out end
    c.held = nil
  end
  c.out = real
  return real
end
local function toDeg(v, u)
  if v == nil then return nil end
  if u == UNIT_RADIAN then return math.deg(v) end
  return v
end

-- INAV/Betaflight S.Port mode number: digits ABCDE (E: 1 ok, 2 prevented, 4 armed;
-- D: 1 angle, 2 horizon, 4 manual; C: 2 alt hold, 4 pos hold; B: 1 RTH, 2 WP, 8 cruise;
-- A: 4 failsafe). Same scheme as the INAV dashboard's flightmodes.lua.
local function has(d, bit) return (d % (bit * 2)) >= bit end
local function sportMode(n)
  n = math.floor(tonumber(n) or 0)
  local E, D, C, B, A = n % 10, math.floor(n / 10) % 10, math.floor(n / 100) % 10, math.floor(n / 1000) % 10, math.floor(n / 10000) % 10
  local armed = has(E, 4)
  local name
  if has(A, 4) then name = "FAILSAFE"
  elseif not armed then name = has(E, 2) and "NOT READY" or (has(E, 1) and "READY" or "DISARMED")
  elseif has(B, 1) then name = "RTH"
  elseif has(B, 2) then name = "WP"
  elseif has(B, 8) then name = has(C, 2) and "CRUISE" or "CRS HOLD"
  elseif has(C, 4) then name = "POS HOLD"
  elseif has(C, 2) then name = "ALT HOLD"
  elseif has(D, 4) then name = "MANUAL"
  elseif has(D, 2) then name = "HORIZON"
  elseif has(D, 1) then name = "ANGLE"
  else name = "ACRO" end
  return name, armed
end

local nativeHomeAlt = nil
-- Betaflight 4.5 sends CRSF "GPS alt" as GPS altitude above sea level while disarmed and as
-- height above the arming point once armed (flight/position.c), so the reading taken at the arm
-- was sea level and every later one came out ~field elevation too low (X18 + BF + TBS, MAX ALT
-- -278 m, 2026-11-08). A drop of more than 10 m toward 0 within 5 s of arming is that switch:
-- the value is then used as sent. INAV sends height above the arming point all along (~0 at the
-- arm), newer Betaflight sea level all along; both still go through the subtraction.
local homeAltAt, altRelative = nil, false
local groundAlt, groundLowAt = nil, nil   -- the last GPS altitude read while disarmed (sea level on every firmware)
-- CRSF flight mode text. Disarmed is shown by a mark after the name: "*" on ArduPilot and
-- Betaflight, and on Betaflight also "!" (arming disabled) or "?" (GPS rescue disabled).
-- INAV sends OK, WAIT or !ERR instead. !FS! says nothing about arming, so keep the last state.
-- PX4's own CRSF telemetry (drivers/rc/crsf_rc/CrsfRc.cpp, rc_input/crsf_telemetry.cpp) sends
-- these title-case names, which no INAV / Betaflight / ArduPilot text looks like, so they say PX4.
-- PX4 sends no disarmed mark and nothing else about arming over CRSF: the state is unknown (nil),
-- never ARMED (the top bar said ARMED from boot, PX4 + ELRS 2026-12-07). Hold, Takeoff, Land,
-- Follow Me, Precision Land and Descend all come as "Auto"; Position Slow, Orbit and VTOL Takeoff
-- as "Unknown": PX4's own table, so shown as sent (the real names need mLRS or MAVLink).
local PX4_CRSF = { Manual = true, Altitude = true, ["Altitude Cruise"] = true, ["Manual Parking"] = true,
  Position = true, Cruise = true, Return = true, Mission = true, Auto = true, Acro = true,
  Terminate = true, Offboard = true, Stabilized = true, Unknown = true, ["(unknown)"] = true }
local function crsfMode(raw)
  T.fwWant = nil
  if raw == "" then return s.mode, s.armed end
  if raw == "!FS!" then return "FAILSAFE", s.armed end
  if PX4_CRSF[raw] then
    s.px4, s.px4crsf = true, true
    return raw == "(unknown)" and "Unknown" or raw, nil
  end
  if s.px4crsf then s.px4, s.px4crsf = nil, nil end   -- another flight controller's text now
  if raw == "OK" or raw == "WAIT" or raw == "!ERR" then return raw, false end
  local name, mark = string.match(raw, "^(.-)([%*!%?]?)$")
  -- "AIR" (acro with airmode active, as INAV 6.x-8.0.x and Betaflight send it, also with airmode
  -- on permanently) is shown and spoken as AIR ("airmode"): showing ACRO hid that airmode was on
  -- (Betaflight, X20S and TX16S 2026-11-09). Over S.Port Betaflight has no airmode flag: ACRO.
  -- Betaflight 4.5 and older call angle mode STAB, which is also ArduPilot's Stabilize. ANGL only if the flight controller
  -- itself says "Betaflight 4.x" or older (user, 2026-12-27). It is asked at STAB, and at WAIT* (sent by these versions only)
  T.fwWant = (name == "STAB" or raw == "WAIT*") and s.fw == nil
  if name == "STAB" and s.fw and string.find(s.fw, "^Betaflight [1-4]%.") then name = "ANGL" end
  return name, mark == ""
end

-- Ready to arm, from the same text: returns ready (nil = unknown) and an optional note.
-- Betaflight's "?" only means GPS rescue is off; arming is still allowed.
-- Betaflight's mode names (telemetry/crsf.c). ArduPilot also ends its CRSF mode text with "*"
-- when disarmed ("RTL*"), where it only means disarmed, so a mark counts only after these.
-- (1.1.1r) Betaflight 4.5 and older end the text with "*" whenever disarmed, arming blocked or not:
-- ACRO* / AIR* / HOR* read READY TO ARM while it could not arm. "*" = ready, "!" and "?" came with
-- 2025.12, which also renamed STAB and MANU. So "*" counts only once a mark or a name that only the
-- newer ones send was seen (they send "!" while starting); forgotten after 5 s without telemetry
-- (another aircraft may come next) and at an old name. 2 = a new name, 1 = both have it.
local BF_MODES = { ACRO = 1, AIR = 1, HOR = 1, RTH = 1, ANGL = 2, PASS = 2, POSH = 2,
                   PHFL = 2, ALTH = 2, CHIR = 2 }
local function crsfReady(raw)
  local t = now()
  if t - (s.bfNewAt or t) > 5 then s.bfNew = nil end
  s.bfNewAt = t
  if raw == "" or raw == "!FS!" then return nil end
  if raw == "OK" then return true end
  if raw == "WAIT" then return false, "WAITING FOR GPS" end
  if raw == "!ERR" then return false end
  local name, mark = string.sub(raw, 1, -2), string.sub(raw, -1)
  local known = BF_MODES[name]
  if not known then
    if mark == "*" then s.bfNew = nil end   -- STAB*, MANU*, WAIT*, !ERR*: 4.5 or older
    return nil
  end
  if mark == "!" or mark == "?" or (mark == "*" and known == 2) then s.bfNew = true end
  if mark == "*" then return s.bfNew end    -- true, or nil: not known
  if mark == "!" then return false end
  if mark == "?" then return true, "NO GPS RESCUE" end
  return nil
end

local lastArmed = nil
-- Ethos: every RF module of the model switched off means no link at all
local moduleCheckAt, modulesOff = -100, false
-- Ethos's module API: model.getModule(i):enable(). EdgeTX has a model.getModule too, but it
-- returns a plain table (Type, protocol ...) without enable(): taken as Ethos, both modules read
-- as off and the link was never detected, so INAV/BF over TBS showed NO TELEM on a TX16S MK2
-- (EdgeTX 2.12, 2026-11-03). Only a module object with enable() counts.
local ethosModules = nil
local function hasEthosModules()
  if ethosModules ~= nil then return ethosModules end
  ethosModules = false
  if not (model and model.getModule) then return false end
  for i = 0, 1 do
    local ok, m = pcall(model.getModule, i)
    if ok and m ~= nil then
      local ok2, f = pcall(function() return m.enable end)
      if ok2 and f ~= nil then ethosModules = true end
    end
  end
  return ethosModules
end
local function rfOff()
  if not hasEthosModules() then return false end
  if now() - moduleCheckAt < 1 then return modulesOff end
  moduleCheckAt = now()
  local found, on = false, false
  for i = 0, 1 do
    local ok, m = pcall(model.getModule, i)
    if ok and m ~= nil then
      local ok2, en = pcall(function() return m:enable() end)
      if ok2 then found = true if en then on = true end end
    end
  end
  modulesOff = found and not on
  return modulesOff
end

-- Ethos's own "telemetry active" flag, the one behind its "telemetry lost" call: true while the
-- receiver's telemetry arrives, false a second or two after it stops. Sensors cannot tell this:
-- Ethos keeps every value, link quality included (LQ / RSSI stayed at 100 with the receiver
-- powered down on the X18 tester's TBS and R9, 2026-11-03). Read as dashx does
-- (CATEGORY_SYSTEM_EVENT / TELEMETRY_ACTIVE, :state()). nil where the radio has no such flag
-- (EdgeTX, older Ethos): then only the link checks below and the frame timeout apply.
local tlmSrc, tlmTriedAt = nil, -100
local hasTlmFlag = CATEGORY_SYSTEM_EVENT ~= nil and TELEMETRY_ACTIVE ~= nil   -- Ethos only: decided once
-- Ethos 26 with mLRS (INAV, MSPX; X20S tester, 2026-12-18) never raised the flag although every
-- sensor was live (the INAV dashboard, which never asks the flag, worked): OmniDeck took that "off"
-- for a lost link and drew NO TELEM. The flag is believed only once it has been seen ON since the
-- model loaded. Until then the link is judged from the data: passthrough frames arriving, or a
-- sensor reading (signal, battery, attitude) that changed in the last TLM_SIG_S seconds (readNative
-- keeps sigAt). Before the first link that is false, as the flag was; once the flag has been on,
-- it decides as before.
local tlmEverOn = false
local sigAt, lastSig = -100, nil
local TLM_SIG_S = 5
local function telemActive()
  if not hasTlmFlag then return nil end
  if tlmSrc == nil then
    if now() - tlmTriedAt < 5 then return nil end
    tlmTriedAt = now()
    local ok, src = pcall(system.getSource, { category = CATEGORY_SYSTEM_EVENT, member = TELEMETRY_ACTIVE })
    tlmSrc = ok and src or nil
    if tlmSrc == nil then return nil end
  end
  local ok, st = pcall(function() return tlmSrc:state() end)
  if ok and type(st) == "boolean" then
    if st then tlmEverOn = true return true end
    if tlmEverOn then return false end
    return now() - sigAt < TLM_SIG_S or now() - s.lastPt <= ptWindow()   -- ptWindow: TBS 50 Hz bursts every 3 s
  end
  return nil
end
T.telemActive = telemActive

local function readNative(kind)
  local t = now()
  local lat, lon = srcVal("lat", kind), srcVal("lon", kind)
  local mode = srcVal("mode", kind)
  -- CRSF: the mode is text ("ANGL", "WAIT", "OK*"). Anything else is not the mode sensor's
  -- value; its text form is tried, and a number is never taken as a mode (it would read armed).
  if kind == "crsf" and mode ~= nil and type(mode) ~= "string" then
    local src = findSource("mode", kind)
    local ok, sv = pcall(function() return src:stringValue() end)
    mode = (ok and type(sv) == "string" and sv ~= "" and tonumber(sv) == nil) and sv or nil
  end
  local roll = srcVal("roll", kind)
  local lq, rssi, rawRssi = linkFigs(kind)
  if not tlmEverOn then   -- see telemActive: the data itself says the link is alive
    local sig = tostring(roll) .. "|" .. tostring(rssi) .. "|" .. tostring(srcVal("volt", kind)) .. "|" .. tostring(srcVal("pitch", kind))
    if lastSig == nil then lastSig = sig          -- the first reading is only noted: a change is what counts
    elseif sig ~= lastSig then lastSig, sigAt = sig, t end
  end
  -- nothing at all from this link: no position, mode, attitude, signal or battery
  if lat == nil and mode == nil and roll == nil and rssi == nil and lq == nil
     and srcVal("volt", kind) == nil then return end
  -- link down: Ethos says telemetry is not active (the main test), or, where the radio has no
  -- such flag, CRSF link quality 0 / FrSky RSSI exactly 0. Ethos keeps every sensor's last
  -- value, so nothing here is fresh then: lastRx is left alone and the link shows as lost.
  -- (No "values not changing" test: a craft sitting still reads the same values for minutes.)
  if telemActive() == false
     or (kind == "crsf" and lq ~= nil and lq <= 0) or (kind == "sport" and rawRssi ~= nil and rawRssi == 0) then
    s.lq, s.rssi = lq, rssi
    return
  end
  if rfOff() then return end
  -- ArduPilot is read from passthrough; this runs only after 3 s without it, i.e. the link (or
  -- the flight controller) is gone. The radio's own sensors are then last values, and its
  -- flight mode text carries no disarmed "*" unless RC_OPTIONS CRSF_FM_DISARM_STAR is set, so
  -- "QHOV" read as ARMED and the drop that followed opened the flight summary (TX16S + ELRS,
  -- battery pulled on the bench, 2026-11-03). Link figures only; nothing marks it alive.
  if s.fc == "ArduPilot" then
    s.lq, s.rssi = lq, rssi
    return
  end
  s.fc = "INAV/BF"
  s.link = kind == "crsf" and "CRSF" or "S.Port"
  if t - s.lastRx > 3 then MS.wait, MS.tries, s.fw, MS.fresh = 0, 0, nil, true end   -- the link is back: maybe another battery, ask again
  s.lastRx = t
  -- a real fix only: NaN passes "~= 0", and one bad position breaks every map draw after it
  local posIn = false
  if type(lat) == "number" and type(lon) == "number" and lat == lat and lon == lon
     and math.abs(lat) <= 90 and math.abs(lon) <= 180 and (lat ~= 0 or lon ~= 0) then posIn = true end
  local v, u
  v, u = srcVal("sats", kind)
  if v then s.sats = kind == "sport" and (math.floor(v) % 100) or math.floor(v) end
  -- S.Port / F.Port: the thousands add up 1 = GPS fix, 2 = home set, 4 = home reset (INAV smartport.c)
  if v and kind == "sport" then s.homeSet = math.floor(v / 1000) % 4 >= 2 end
  -- under 5 satellites is taken as no fix (INAV / Betaflight send no fix type): no position then,
  -- as on ArduPilot (0x0800). Without a satellite sensor the position is taken as it comes.
  -- (1.1.1) so is a position of 0, 0 for 2 s: a restarted GPS can count more before it has a fix
  if lat ~= 0 or lon ~= 0 then MS.zeroAt = nil else MS.zeroAt = MS.zeroAt or t end
  if (s.sats ~= nil and s.sats < 5) or (MS.zeroAt and t - MS.zeroAt > 2) then s.lat, s.lon = nil, nil
  elseif posIn then s.lat, s.lon = lat, lon end
  s.fix = (s.lat and (s.sats or 0) >= 5) and 3 or 0
  v, u = srcVal("alt", kind);   local alt = toM(v, u)
  s.vspd = MS.climb(kind)
  v, u = srcVal("gspd", kind);  s.gspd = toMS(v, u)
  v, u = srcVal("aspd", kind);  if v then s.aspd = toMS(v, u) end
  v, u = srcVal(T.headKey(kind), kind);   if v then s.yaw = toDeg(v, u) % 360 end
  -- INAV sends roll right-wing-down positive (as used here) and pitch nose-down positive, so
  -- only pitch is flipped. Checked on an X20S with INAV (bench, 2026-11-02): flipping both,
  -- as the INAV dashboard does, reversed roll; flipping neither reversed pitch.
  v, u = srcVal("roll", kind);  if v then s.roll = toDeg(v, u) end
  v, u = srcVal("pitch", kind); if v then s.pitch = -toDeg(v, u) end
  s.volt = srcVal("volt", kind)
  s.curr = srcVal("curr", kind)
  s.mah = srcVal("mah", kind)
  s.lq, s.rssi = linkFigs(kind)

  local armed
  if mode ~= nil then
    if kind == "crsf" then
      local raw = tostring(mode)
      s.mode, armed = crsfMode(raw)
      s.armReady, s.armNote = crsfReady(raw)
      -- INAV's home position, for the voice (audio.lua): the text is WAIT until INAV has a GPS fix and
      -- home, then OK or !ERR (crsf.c 8.0.1, 9.1.0). WAIT never seen: not known (nil)
      if raw == "WAIT" then s.homeSet = false
      elseif s.homeSet == false and (raw == "OK" or raw == "!ERR") then s.homeSet = true end
      -- disarmed, INAV's texts are bare; Betaflight's end in * ! or ? (crsf.c of both; see MS)
      if raw == "OK" or raw == "WAIT" or raw == "!ERR" then MS.inav = true
      elseif armed == false or s.px4crsf then MS.inav = false end
      -- Betaflight up to 4.5 says WAIT* until its first arm with a fix; later versions end in ! or ? when not ready
      if raw == "WAIT*" or raw == "!ERR*" then MS.old = true
      elseif armed == false and string.find(raw, "[!?]$") then MS.old = nil end
    else
      s.mode, armed = sportMode(mode)
      s.armReady, s.armNote = nil, nil
      if s.mode == "READY" then s.armReady = true elseif s.mode == "NOT READY" then s.armReady = false end
    end
    s.armed = armed
    -- ArduPilot's own CRSF text only marks disarmed with "*"
    if s.fc == "ArduPilot" then s.armReady, s.armNote = nil, nil end
    s.failsafe = s.mode == "FAILSAFE"
  end

  -- home: where it was armed, or the first good fix if arming state is unknown
  if s.lat and s.fix == 3 then
    if (armed and not lastArmed) or (s.homeLat == nil and armed ~= false) then
      s.homeLat, s.homeLon, nativeHomeAlt = s.lat, s.lon, groundAlt or alt   -- the last disarmed reading: the sensor may already have switched
      homeAltAt, altRelative = now(), false
    end
  end
  lastArmed = armed
  local bfc = false
  if alt then
    -- CRSF "Altitude" is already relative to arming on INAV/BF; GPS alt is MSL
    local src = findSource("alt", kind)
    local isGpsAlt = false
    if src and kind == "crsf" then
      local okN, nm = pcall(function() return src:name() end)
      isGpsAlt = okN and nm == "GPS alt"
    end
    if armed == false then altRelative = false elseif armed then groundLowAt = nil end   -- disarmed, the sensor is sea level again
    -- Betaflight without a fix (MomoBrut, 2026-12-26): 2026.6 and later send the GPS's altitude all the same (a
    -- u-blox: -17 m), so it is no height and no sea level then. See MS.noFix
    local bf = isGpsAlt and MS.inav == false and not s.px4crsf
    bfc = bf
    local good = s.fix == 3 and not (bf and math.abs(alt + 17) < 0.6)
    local baro = nil
    if bf and not MS.old then v, u = srcVal("balt", kind) baro = toM(v, u) end
    if isGpsAlt and nativeHomeAlt and homeAltAt and armed ~= false then
      if bf then altRelative = MS.rel(alt, baro, good, altRelative, nativeHomeAlt, now() - homeAltAt)
      elseif not altRelative and now() - homeAltAt < 5 and math.abs(alt) < math.abs(nativeHomeAlt) - 10 then altRelative = true end
    end
    s.altSea = bf and altRelative and nativeHomeAlt and MS.land(alt, nativeHomeAlt) or nil
    if isGpsAlt and armed == false then
      -- disarmed: the height is 0 and MSL is the sensor, once there is a 3D fix
      -- the arm reaches the mode text a moment after the altitude frame has switched to the height
      -- above the arming point: a drop of over 10 m is not taken as the ground unless it lasts 10 s
      if good then
        if groundAlt == nil or (alt >= groundAlt - 10 and not (bf and alt < 2.5 and alt < groundAlt - 3)) then
          groundAlt, groundLowAt = alt, nil   -- (Betaflight on a low field: a drop to 0 is the height too)
        else
          groundLowAt = groundLowAt or now()
          if now() - groundLowAt > 10 then groundAlt, groundLowAt = alt, nil end
        end
      end
      s.alt = 0
      s.altMSL = (good and groundAlt) or nil
      MS.off, MS.noGnd = baro and -baro, not (good and groundAlt)
      MS.b0, MS.vote, MS.voteAt = baro, nil, nil
      MS.a0, MS.hv, MS.hvAt = alt, nil, nil
      MS.sea, MS.seaAt, MS.base, MS.h, MS.last = nil, nil, nil, nil, nil
    elseif bf and (MS.noGnd or not good) then MS.noFix(alt, baro, good, altRelative, nativeHomeAlt)
    else
    s.alt = (isGpsAlt and nativeHomeAlt and not altRelative) and (alt - nativeHomeAlt) or alt
    if isGpsAlt then
      -- Betaflight 4.5 turns the sensor into the height above the arming point at the arm (MomoBrut,
      -- 2026-12-20): the sea level is the reading taken at the arm plus that height
      s.altMSL = (altRelative and nativeHomeAlt) and (nativeHomeAlt + alt) or alt
      if bf then MS.off = baro and s.alt - baro
      elseif not MS.inav and s.fix ~= 3 and not nativeHomeAlt then s.altMSL = nil end   -- (armed since the radio was switched on, no fix yet)
    end
    end
    if isGpsAlt then
      -- INAV: the altitude asked for (see MS), or none; armed and never seen disarmed: once it is known
      MS.raw = alt
      if MS.inav or (MS.inav == nil and armed) then
        if MS.gnd then s.altMSL = (s.fix == 3 or armed) and MS.gnd + s.alt or nil
        elseif MS.inav then s.altMSL = nil end
        MS.tick()
      end
    end
  end
  if s.vspd == nil or bfc then
    local bv, bu = srcVal("balt", kind)
    bv = bv and toM(bv, bu)
    if bfc then   -- sensors left over from another version: not used (4.5 and older send neither)
      if MS.old or MS.dead("balt", bv, alt) then bv = nil end
      if MS.old or MS.dead("vspd", s.vspd, bv or alt, true) then s.vspd = nil end
    end
    if s.vspd == nil then
      local sw = bfc and not bv and MS.sw(alt, "swA", nativeHomeAlt)
      if sw then derivedVspd(nil) end
      s.vspd = derivedVspd(bv or alt, bfc and not bv and 0.5 or nil) or sw and 0 or nil
    end
  end
  if kind == "crsf" then
    v, u = srcVal("balt", kind)
    MS.none(s.armed, alt, toM(v, u), (srcVal("sats", kind)))
  end
  if s.lat and s.homeLat then s.homeDist, s.homeBrg = T.distBrg(s.lat, s.lon, s.homeLat, s.homeLon) end
end

-- CRSF link statistics (crsfId 0x14: LQ/RSSI) exist only on CRSF/ELRS links; S.Port has the
-- 0xF101 RSSI sensor instead. A model can keep both (a TBS session, then an R9), so the link
-- whose sensor is receiving (above 0) wins; with neither receiving the last one is kept.
-- With nothing chosen yet, the enabled module
-- decides, as in the INAV dashboard: internal = S.Port (ACCESS/ACCST), external = CRSF when
-- it has CRSF sensors, else S.Port (R9M). Without module info, whichever sensor exists.
local linkKind, linkCheckAt = nil, -100
local function moduleOn(i)
  local ok, on = pcall(function() local m = model.getModule(i) return m ~= nil and m:enable() end)
  return ok and on == true
end
local function liveVal(src)
  if not src then return false end
  local ok, v = pcall(function() return src:value() end)
  return ok and type(v) == "number" and v > 0
end
-- The link, as the INAV dashboard picks it: the internal module on -> S.Port; the external
-- module on -> CRSF if the CRSF link statistics sensor (crsfId 0x14) exists, else S.Port
-- (an R9M). Without Ethos's module API (EdgeTX) the live link sensor decides.
function T.detectLink()
  if now() - linkCheckAt < 2 then return linkKind end
  -- Telemetry lost: keep the link it was. Ethos stops returning the CRSF sensors then, which
  -- read as "no CRSF" and switched a lost TBS link to S.Port (X18 tester, BF + CRSF, 2026-11-03).
  if linkKind ~= nil and telemActive() == false then return linkKind end
  linkCheckAt = now()
  local okC, crsfSrc = pcall(system.getSource, { crsfId = 0x14, subIdStart = 0, subIdEnd = 1 })
  crsfSrc = okC and crsfSrc or nil
  if hasEthosModules() then
    if moduleOn(0) then linkKind = "sport"
    elseif moduleOn(1) then
      -- as the dashboard (CRSF if its link sensor exists), except a CRSF sensor left over from
      -- another link (it reads 0) while FrSky RSSI is live: an R9M on a model that once flew
      -- TBS. Neither live (link lost): the link stays as it was, so its own sensors show the loss.
      local okS, sportSrc = pcall(system.getSource, { appId = 0xF101 })
      sportSrc = okS and sportSrc or nil
      if not crsfSrc then linkKind = "sport"
      elseif liveVal(crsfSrc) then linkKind = "crsf"
      elseif liveVal(sportSrc) then linkKind = "sport"
      else linkKind = linkKind or "crsf" end
    else linkKind = linkKind end         -- both off: keep the last, rfOff() shows the loss
    return linkKind
  end
  local okS, sportSrc = pcall(system.getSource, { appId = 0xF101 })
  sportSrc = okS and sportSrc or nil
  if liveVal(crsfSrc) then linkKind = "crsf"
  elseif liveVal(sportSrc) then linkKind = "sport"
  elseif linkKind ~= nil then return linkKind
  elseif crsfSrc then linkKind = "crsf"
  elseif sportSrc then linkKind = "sport"
  else linkKind = nil end
  return linkKind
end

-- Sensor check (page 5): what every native sensor resolved to on this radio, so a tester's
-- photo shows exactly what the telemetry code reads. kind nil = the detected link.
-- ("balt": the barometer height; the vario over mLRS with Betaflight comes from it)
local CHECK_KEYS = { "lat", "lon", "mode", "roll", "pitch", "hdg", "alt", "balt", "vspd", "gspd", "aspd",
                     "sats", "volt", "curr", "mah", "lq", "rssi", "rssi1", "rssi2" }
local function qText(q)
  if type(q) == "string" then return '"' .. q .. '"' end
  if type(q) ~= "table" then return tostring(q) end
  if q.name then return q.name .. (q.options == OPTION_LATITUDE and ".lat" or (q.options == OPTION_LONGITUDE and ".lon" or "")) end
  if q.crsfId then return string.format("crsf %02X", q.crsfId) end
  local t = string.format("%04X", q.appId or 0)
  if q.subId then t = t .. "/" .. q.subId end
  if q.physId then t = t .. string.format(" p%02X", q.physId) end
  return t
end
function T.sensorCheck(kind)
  kind = kind or T.detectLink()
  local rows = {}
  local mod = {}
  for i = 0, 1 do mod[#mod + 1] = moduleOn(i) and "on" or "off" end
  local ta = telemActive()
  rows.header = string.format("link %s  int %s ext %s  pt %s  fc %s  tlm %s", tostring(kind), mod[1], mod[2],
    (now() - s.lastPt <= ptWindow()) and "yes" or "no", s.fw or s.mavFc and (s.mavFc .. ((s.link ~= "CRSF" or s.elrsMav or now() - (T.bridgeAt or -100) < 10) and " (MAVLink)" or " (MAVLink, no cbridge)")) or (s.elrsMav and "AP/PX4 (ELRS MAVLink mode)") or tostring(s.fc), ta == nil and "n/a" or (ta and "on" or "LOST"))
  if not kind then return rows end
  for _, key in ipairs(CHECK_KEYS) do
    local from = key == "hdg" and T.headKey(kind) or key
    local src = findSource(from, kind)
    local row = { key = key == "balt" and "baro" or key }
    if src then
      local okN, n = pcall(function() return src:name() end)
      local okV, v = pcall(function() return src:value() end)
      local okU, u = pcall(function() return src:unit() end)
      row.query = qText(srcQuery[kind .. from])
      row.name = okN and tostring(n) or "?"
      row.value = okV and (type(v) == "number" and string.format("%.6g", v) or tostring(v)) or "err"
      row.unit = okU and tostring(u) or "?"
    else
      row.query, row.name, row.value, row.unit = "-", "not found", "", ""
    end
    rows[#rows + 1] = row
  end
  return rows
end

-- ---------------------------------------------------------------- per-wakeup entry
local nativeReadAt = -100
local linkReadAt = -100   -- link quality sensors on the passthrough path (EdgeTX / OpenTX: 5 Hz)
-- EdgeTX reads the native sensors 5 times a second (OD_LITE); the attitude alone in between,
-- so the horizon follows the plane (it lagged at 5 Hz on a TX16S MK2 with TBS, 2026-11-03).
-- Only while the last full read was live: a lost link must not move the horizon.
local function readAttitude(kind)
  local v, u = srcVal("roll", kind);  if v then s.roll = toDeg(v, u) end
  v, u = srcVal("pitch", kind);       if v then s.pitch = -toDeg(v, u) end
  v, u = srcVal(T.headKey(kind), kind);         if v then s.yaw = toDeg(v, u) % 360 end
end

-- Ethos and EdgeTX load the widget script once, so this state outlived a model switch: the
-- X18 tester's Betaflight plane showed "fc ArduPilot" left over from his ArduPilot R9 plane.
-- A new model starts clean; sensor handles belong to the old model, so they go too. Checked when
-- a widget is created (both radios re-create a model's widgets when it is selected), not in
-- wakeup: EdgeTX's mission page already peaks at the 88 % margin of its Lua limit.
local function modelName()
  if not model then return nil end
  if model.name then
    local ok, n = pcall(model.name)
    if ok and type(n) == "string" then return n end
  end
  if model.getInfo then
    local ok, info = pcall(model.getInfo)
    if ok and type(info) == "table" and type(info.name) == "string" then return info.name end
  end
  return nil
end
local curModel = nil
function T.resetModel()
  for k in pairs(s) do s[k] = nil end
  for k, v in pairs(fresh()) do s[k] = v end
  textViaCrsf, homeBestDist, latPending, rawText, rawStatus = false, nil, nil, nil, nil
  msgBuf, msgLastLo, msgLastHi = "", nil, nil
  nativeHomeAlt, lastArmed = nil, nil
  homeAltAt, altRelative, groundAlt, groundLowAt = nil, false, nil, nil
  MS.reset()
  RT.htries, RT.hsent, RT.hbAt, RT.ap, RT.sys = 0, nil, nil, nil, nil   -- (an mLRS model after an ELRS one: its bridge is woken again)
  linkKind, linkCheckAt = nil, -100
  srcCache, srcMissAt, srcQuery, srcAt = {}, {}, {}, {}
  sensorList, sensorListAt = nil, -100
  createTried, createdAt, createTries = {}, -100, {}
  seen, seenN = {}, 0
  diag = { n = { 0, 0 }, dup = 0, vt = "-", ids = { {}, {} } }
end
function T.checkModel()
  local n = modelName()
  if n == nil then return false end
  local changed = curModel ~= nil and n ~= curModel
  if changed then T.resetModel() end
  curModel = n
  return changed
end
-- the selected model's name for the top bar (read when a widget is created, not every paint)
function T.modelName()
  if curModel == nil then curModel = modelName() end
  return curModel
end

-- EdgeTX: after the screen is drawn, read more queued CRSF frames while the update's Lua budget
-- allows (getUsage() = percent of EdgeTX's per-call limit used so far). The main page reads only
-- one frame before drawing; ArduPilot over ELRS sends more than that, so the queue grew and the
-- display fell behind ("sluggish", TX16S + ELRS + ArduPilot, 2026-11-03).
function T.drainCrsf(limitPct, maxN)
  -- S.Port (or nothing heard yet): no CRSF queue to read, and the call itself costs budget
  -- (the S.Port mission page sits at the 88 % margin)
  if not getUsage or s.link ~= "CRSF" then return 0 end
  local n = 0
  for _ = 1, maxN do
    if getUsage() >= limitPct then break end
    if not crsfPop() then break end
    n = n + 1
  end
  return n
end

-- ArduPilot over Crossfire in its 50 Hz RF mode: passthrough comes only every 3 s (see SLOW_PT_S),
-- but ArduPilot still sends the standard CRSF GPS frame every second and the battery frame every
-- 2 s (AP_CRSF_Telem's low-rate table). While passthrough is more than FILL_AFTER_S old, ground
-- speed, satellites, distance to home and the battery come from those sensors, so they move
-- between bursts (tester's Sensor check, X18 + TBS + ArduPilot: GPS speed, GPS Satellites,
-- Rx Batt, Rx Current, Rx Cons all present). At 150 Hz passthrough is never that old and this
-- never runs. Horizon, airspeed, altitude and flight mode stay on passthrough: CRSF has no
-- airspeed, and its GPS altitude and course are not ArduPilot's altitude above home and heading.
local FILL_AFTER_S, FILL_EVERY_S = 1.0, 0.2
local fillAt = -100
local function num(v) return type(v) == "number" and v == v and v >= 0 end
local function fillFromCrsf()
  local t = now()
  if t - fillAt < FILL_EVERY_S then return end
  fillAt = t
  local v, u = srcVal("gspd", "crsf")
  if num(v) then s.gspd, s.gspdAt = toMS(v, u), t end
  v = srcVal("sats", "crsf");  if num(v) then s.sats, s.satsPlus = math.floor(v), false end
  v = srcVal("volt", "crsf");  if num(v) and v > 0 then s.volt = v end
  v = srcVal("curr", "crsf");  if num(v) then s.curr = v end
  v = srcVal("mah", "crsf");   if num(v) then s.mah = v end
  -- the position above is read every update while 0x0800 is missing (always, over CRSF)
  if s.lat and s.homeLat and s.nativePosAt and t - s.nativePosAt < 1.5 then
    s.homeDist, s.homeBrg = T.distBrg(s.lat, s.lon, s.homeLat, s.homeLon)
  end
end

-- the real satellite count over CRSF while passthrough says 15 (its 4-bit limit), once a second
local satsReadAt = -100
local function readSats()
  if now() - satsReadAt < 1 then return end
  satsReadAt = now()
  local v = srcVal("sats", "crsf")
  if num(v) and v >= 15 then
    s.satsNative, s.satsNativeAt = math.floor(v), now()
    s.sats, s.satsPlus = s.satsNative, false
  end
end

-- the CRSF flight mode sensor as text (as readNative reads it), nil if there is none
-- mLRS fills the CRSF flight mode text for ArduPilot only (crsf_interface_tx.h): for any other
-- autopilot it stays empty. The sensor there and empty = not ArduPilot.
local function crsfModeEmpty()
  local src = findSource("mode", "crsf")
  if not src then return false end
  local v = srcVal("mode", "crsf")
  if type(v) == "string" then return v == "" end
  local ok, sv = pcall(function() return src:stringValue() end)
  return ok and sv == ""
end
-- Betaflight up to 2026.12 always sends climb 0 over MAVLink (mavlinkSendHUD), so over mLRS the vario
-- stayed at 0 (MomoBrut, 2026-12-23). While the climb has never been anything but 0, and it is
-- Betaflight or the altitude has moved 1 m, the vario comes from the altitude; the first climb that is
-- not 0 ends it (ArduPilot, a later Betaflight). Altitude: passthrough's, 0.1 m steps and 1 m above
-- 100 m, then the radio's Altitude sensor (0.1 m; mLRS 1.5 and later) from its first change on, moved to
-- the same height. One that stands still is left over from another link: not used.
local function climbFromAlt(kind)
  local a = s.mavFc == "Betaflight" and s.altFc or s.alt   -- (s.alt is 0 while disarmed, see MS.bf)
  if s.climbSeen or a == nil then return end
  s.climbAlt0 = s.climbAlt0 or a
  if not s.climbCalc then
    if s.mavFc ~= "Betaflight" and math.abs(a - s.climbAlt0) < 1 then return end
    s.climbCalc = true
  end
  local bf = s.mavFc == "Betaflight"
  local sw = bf and MS.sw(a, "swA", MS.d)
  if sw then AV.at = -100 derivedVspd(nil) end
  if MS.noPos() then s.vspd = AV.vspd(a, not sw and s.climbAlt0) return end   -- (the radio's Altitude sensor stands still then)
  if kind == "crsf" then
    local v, u = srcVal("balt", kind)
    if type(v) == "number" then
      v = toM(v, u)
      if s.climbSens0 == nil then s.climbSens0 = v
      elseif s.climbOff == nil and v ~= s.climbSens0 then s.climbOff = a - v end
      if bf and MS.sw(v, "swB", MS.d) and not sw then sw, AV.at = true, -100 end
      if s.climbOff then s.vspd = AV.vspd(v, not sw and s.climbSens0) return end
    end
  end
  s.vspd = derivedVspd(a) or 0
end
-- ArduPilot over ELRS sends 0x5005, with the climb, every 0.6 to 1 s even on a fast link, so a short lift fell in
-- between (MomoBrut, 333 Hz 1:2, 2026-12-27). 4.6 and later send it twice a second more, as CRSF vario frames: the
-- radio's VSpd sensor. The newer of the two counts: the sensor's when it changes (an old one stands still)
local function climbFromSensor(kind)
  if kind ~= "crsf" or s.fc ~= "ArduPilot" or s.mavFc or s.px4 or now() - (MS.vsAt or -10) < 0.095 then return end
  MS.vsAt = now()
  local v, out = MS.climb(kind, true)
  if out then return end
  if v and MS.vs0 and v ~= MS.vs0 then
    if v ~= 0 then s.climbSeen, s.climbCalc = true, nil end
    if not s.climbCalc then s.vspd = v end
  end
  MS.vs0 = v
end
-- Betaflight over MAVLink (mLRS mavlinkX), once per 0x5004 (without a GPS module: MS.hud): height and MSL as over ELRS (readNative; user
-- 2026-12-25). Disarmed: height 0, MSL = the GPS altitude, with a 3D fix. Armed: Betaflight's height, MSL = the
-- last GPS altitude before the arm (MS.d) + the height. 0x5002 has the GPS altitude in 10 m steps from 100 m on,
-- 100 m from 1000 m; mLRS also sends it in 1 m steps in the CRSF GPS frame ("GPS alt" / GAlt sensor, metres or
-- feet), used while the two agree. Radio switched on in flight: MS.d = GPS altitude - height, the first 30 averaged.
-- The arm flag comes once a second, before or after the height is set to 0 at the arm (up to 2025.12 it is the sea
-- level while disarmed): 0 for the first second, and a height that is the sea level is not taken as one
function MS.bf(kind)
  s.altNew = false
  local alt, a, on, step = s.altFc, s.mslPt, s.armed, 1
  if a and s.fix >= 3 and not (MS.noPos() and now() - (s.mslAt or -10) > 3) then   -- (GPS module gone: an old one)
    step = math.abs(a)
    step = step < 100 and 1 or (step < 1000 and 10 or 100)
    local v = kind == "crsf" and srcVal("alt", kind)
    local okN, nm = pcall(function() return v and findSource("alt", kind):name() end)
    if type(v) == "number" and okN and nm == "GPS alt" then
      if math.abs(v - a) > step + 3 then v = v * 0.3048 end
      if math.abs(v - a) <= step + 3 then a, step = v, 1 end
    end
  else a = nil end
  if on == false then
    s.alt, s.altMSL, MS.d, MS.k, MS.on = 0, a, a, a and 30 or 0, false
    return
  end
  if on and MS.on == false then MS.armAt = now() end
  MS.on = on
  if MS.armAt and now() - MS.armAt < 1 then alt = 0
  elseif a then
    local d, tol = a - alt, 2 + step + math.abs(alt) * 0.01
    local k = MS.k or 0
    if k < 30 then
      MS.k = k + 1
      MS.d = (not MS.d or math.abs(d - MS.d) > 5 + step) and d or MS.d + (d - MS.d) / MS.k
    elseif math.abs(d) <= tol and math.abs(MS.d) > 3 * tol then alt = a - MS.d end
  end
  s.alt, s.altMSL = alt, MS.d and MS.d + alt
end
local function crsfModeText()
  local mode = srcVal("mode", "crsf")
  if mode ~= nil and type(mode) ~= "string" then
    local src = findSource("mode", "crsf")
    local ok, sv = pcall(function() return src:stringValue() end)
    mode = (ok and type(sv) == "string" and sv ~= "" and tonumber(sv) == nil) and sv or nil
  end
  return mode
end
T.modeText = crsfModeText   -- (startName)

function T.wakeup(linkMode)
  local got = false
  lookupBudget = LOOKUPS_PER_WAKEUP
  if linkMode ~= LINK_SPORT then
    for _ = 1, OD_MAX_CRSF or 20 do if not crsfPop() then break end got = true end
    bridgePop()
    RT.tick()   -- (PX4 return type)
    RT.hbTick()   -- (who sends the MAVLink)
    -- with what the last update's drain collected (nothing pending on S.Port: skipped)
    if pendN > 0 or gpsLat or gpsLon then flushPt(2) end
  end
  if linkMode ~= LINK_CRSF then
    for _ = 1, OD_MAX_SPORT or 10 do if not sportPop() then break end got = true end
  end
  if now() - s.lastPt > ptWindow() then
    -- no passthrough: native sensors of the link in use. GPS and most other sensors
    -- exist on either link, so the link is told apart by a CRSF-only sensor.
    local kind = (linkMode == LINK_CRSF and "crsf") or (linkMode == LINK_SPORT and "sport") or T.detectLink()
    s.prearmSince = nil
    s.climbSeen, s.climbCalc, s.climbAlt0, s.climbSens0, s.climbOff = nil, nil, nil, nil, nil   -- (another aircraft may come next)
    -- EdgeTX (OD_LITE): 5 reads a second are plenty (the sensors themselves update about that
    -- often) and keep the screen updates inside EdgeTX's per-call Lua limit
    if kind and (not OD_LITE or now() - nativeReadAt >= 0.2) then
      nativeReadAt = now()
      readNative(kind)
    elseif kind and now() - s.lastRx < 1 then
      readAttitude(kind)
    end
  else
    local kind = s.link == "S.Port" and "sport" or "crsf"
    s.altSea = nil
    if s.altNew and s.mavFc == "Betaflight" then MS.bf(kind) end
    -- EdgeTX / OpenTX: the link sensors 5 times a second, as the native read above
    climbFromSensor(kind)
    if not OD_LITE or now() - linkReadAt >= 0.2 then
      linkReadAt = now()
      local lq, rssi = linkFigs(kind)
      if lq then s.lq = lq end
      if rssi then s.rssi = rssi end
      climbFromAlt(kind)
      -- ArduPilot over CRSF leaves 0x0800 out of passthrough (AP_CRSF_Telem disables GPS_LAT/
      -- GPS_LON) and sends the position only as the native CRSF GPS frame, so without this the
      -- map kept the saved last position (X20 + ELRS + ArduPilot, 2026-11-08). mLRS builds its
      -- own passthrough with 0x0800, which is still preferred while it arrives.
      if kind == "crsf" and (s.posAt == nil or now() - s.posAt > 1.5) and telemActive() ~= false
         and (lq == nil or lq > 0) then
        local lat, lon = srcVal("lat", kind), srcVal("lon", kind)
        if s.fix ~= nil and s.fix < 3 then s.lat, s.lon = nil, nil   -- no 3D fix: no position (0x0800)
        elseif type(lat) == "number" and type(lon) == "number" and lat == lat and lon == lon
           and math.abs(lat) <= 90 and math.abs(lon) <= 180 and (lat ~= 0 or lon ~= 0) then
          -- posAt is left alone so the next read still comes here; 0x5004 pairs with nativePosAt
          s.lat, s.lon, s.nativePosAt = lat, lon, now()
        end
      end
      if kind == "crsf" and slowPt() and now() - s.lastPt > FILL_AFTER_S and telemActive() ~= false
         and (lq == nil or lq > 0) then fillFromCrsf() end
      if kind == "crsf" and s.satsCapped and telemActive() ~= false and (lq == nil or lq > 0) then readSats() end
      -- PX4 over mLRS (see px4FromText): the flight mode text, while 0x5001 says mode 0
      if kind == "crsf" and (s.ptMode0 or s.px4) then px4FromText(crsfModeText()) end
      -- INAV / Betaflight over mLRS without cbridge and no text from them yet (user 2026-12-06:
      -- INAV Angle showed FBWA): passthrough with an empty mode text for 3 s, not on mode 0 (PX4
      -- over official mLRS looks the same, always mode 0). Taken for INAV: it sends no arming text
      -- before something blocks arming; Betaflight 2026.6 does at boot ("Arming disabled", which
      -- overrides this guess). A mode text appearing (ArduPilot) ends it.
      if kind == "crsf" and s.fc == "ArduPilot" and (not s.mavFc or s.genGuess) and not s.px4 then
        if crsfModeEmpty() then
          if not s.mavFc and not s.ptMode0 then
            s.genAt = s.genAt or now()
            if now() - s.genAt >= 3 then s.mavFc, s.bfText, s.genGuess = "INAV", true, true end
          end
        else
          s.genAt = nil
          if s.genGuess and crsfModeText() then s.mavFc, s.bfText, s.genGuess = nil, nil, nil end
        end
      end
    end
    -- ArduPilot sends no "ready to arm" flag. Not ready: a PreArm message in the last 35 s, or
    -- what telemetry shows directly (GPS without a 3D fix, EKF not happy, a failsafe). Ready only
    -- after 35 s disarmed with none of that, because PreArm failures repeat only every 30 s and a
    -- repeat can be lost. Fix 0 means no GPS fitted, which ArduPilot doesn't require.
    s.prearmSince = (not s.armed) and (s.prearmSince or now()) or nil
    local block = nil
    if s.prearmAt and now() - s.prearmAt <= PREARM_HOLD_S then block = ""
    elseif s.fix == 1 or s.fix == 2 then block = "NO GPS FIX"
    elseif s.ekfBad then block = "EKF"
    elseif s.failsafe then block = "FAILSAFE" end
    if s.armed then s.armReady, s.armNote = nil, nil
    elseif s.mavFc or s.px4 then
      -- (1.1.1r: PX4 too, it sends no PreArm messages: READY TO ARM came after 40 s whatever its state)
      -- Betaflight / INAV over MAVLink: ArduPilot's PreArm rules don't apply. Betaflight sends its
      -- arming text when the flags change, never again and nothing when they clear: neither "ready" nor
      -- "not ready" can be told. The reasons are on the messages page.
      s.armReady, s.armNote = nil, nil
    elseif block then s.armReady, s.armNote = false, (block ~= "" and ("NOT READY: " .. block) or nil)
    elseif s.prearmSince and now() - s.prearmSince >= PREARM_HOLD_S then s.armReady, s.armNote = true, nil
    else s.armReady, s.armNote = nil, nil end
    -- 0x5005 carries only one of the two if FRSKY_OPTIONS bit 0 is off: drop the one that stopped
    -- rather than show it frozen. This branch only runs while packets arrive, so a lost link keeps both.
    local stale = slowPt() and SPEED_STALE_SLOW_S or SPEED_STALE_S
    if s.aspdAt and now() - s.aspdAt > stale then s.aspd = nil end
    if s.gspdAt and now() - s.gspdAt > stale then s.gspd = nil end
    if s.lat and s.homeLat and s.homeDist == nil then s.homeDist, s.homeBrg = T.distBrg(s.lat, s.lon, s.homeLat, s.homeLon) end
  end
  return got
end

-- alive: data in the last 3 s, and Ethos not saying telemetry is lost (that is immediate, and
-- also stops a lost ArduPilot passthrough link being revived by the native sensors' old values)
-- check page: can this Lua hold a 32-bit value exactly (a float build cannot: text and modes break),
-- and the last text / status values as received, with what they decode to
function T.rawCheck()
  local big = 16777216
  local exact = (big + 1) - big == 1 and (4294967295 % 256) == 255
  if MS.raw and s.fc == "INAV/BF" then   -- where the MSL comes from (0x5000 / 0x5001 are ArduPilot's)
    return string.format("32-bit %s  GPS alt %.0f m  %s  MSL asked %d answered %d%s%s", exact and "OK" or "LOST", MS.raw,
      MS.inav and "INAV" or MS.inav == false and "not INAV" or "INAV?", MS.asked, MS.answers,
      MS.path and " " .. MS.path or "", MS.gnd and string.format("  ground %.0f m", MS.gnd) or "")
  end
  local function hex(v) return v and string.format("%04X%04X", v[2], v[1]) or "--" end
  local chars = ""
  if rawText then
    for sh = 24, 0, -8 do local c = ext(rawText[1], rawText[2], sh, 7) chars = chars .. (c >= 32 and c < 127 and string.char(c) or ".") end
  end
  return string.format("32-bit %s  5000 %s '%s'  5001 %s mode %s", exact and "OK" or "LOST", hex(rawText), chars,
    hex(rawStatus), rawStatus and tostring(ext(rawStatus[1], rawStatus[2], 0, 5) - 1) or "--")
end

-- ArduPilot over CRSF (see SLOW_PT_S): past the first 3 s the link still counts while the radio
-- does not report link quality 0, up to the wider window
-- LR / Blitz: a CRSF extra ("rsnr", "tpwr"), a number or nil (mLRS: see linkRssi)
local pwrMax, pwrMaxAt = nil, -100
function T.crsfExtra(key)
  local v = srcVal(key, "crsf")
  if type(v) ~= "number" or v ~= v then return nil end
  if noSnr then
    if key == "rsnr" then return nil end
    if key == "tpwr" then
      if pwrMax == nil or v >= pwrMax or now() - pwrMaxAt > 2 then pwrMax, pwrMaxAt = v, now() end
      return pwrMax
    end
  end
  return v
end

function T.alive()
  if telemActive() == false then return false end
  -- the 5 s telemetry pause after an answer of the OmniDeck script's mailbox (see crsfPop)
  if s.mbAt and now() - s.mbAt < 6.5 then return true end
  local age = now() - s.lastRx
  if age < 3 then return true end
  return slowPt() and age < SLOW_PT_S and not (s.lq ~= nil and s.lq <= 0)
end

return T
