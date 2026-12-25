-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV). EdgeTX 2.9 breaks loadScript's
-- env argument (_ENV nil), so the module sets it itself; on Ethos OD_ENV is nil and nothing changes.
local _ENV = OD_ENV or _ENV
--[[
  OmniDeck voice call-outs: flight modes, arm/disarm, battery, failsafes, GPS,
  telemetry link and the status messages worth hearing.

  A voice pack is a folder of .wav files in /scripts/omnideck/audio/<name>/. File
  names follow Yaapu's sounds, so a Yaapu language folder works as a pack.
  Clips play one at a time and urgent ones jump the queue, so a burst of events
  never turns into a long backlog of stale announcements.
]]

local A = {}

local BASE = OD_ROOT or "/scripts/omnideck/"   -- EdgeTX: /WIDGETS/OmniDeck/
local DIR = BASE .. "audio/"
local TONES = BASE .. "tones/"   -- message beeps; outside audio/ so they never show up as a voice
local BEEP_GAP_S = 2       -- a burst of messages gives one beep, unless a more serious one follows
local READY_HOLD_S = 2     -- ready / not ready must hold this long before it is spoken
local GAP_S = 0.8          -- Ethos queues clips itself; this only stops us flooding it
local QUEUE_MAX = 6
local MODE_HOLD_S = 0.4    -- a mode must hold this long, so a mode switch sweeping through isn't read out
local GPS_HOLD_S = 2       -- same for a fix that flickers
local BAT_STEPS = { 5, 10, 15, 20, 25, 30, 40, 50 }

-- mode names that don't match their file name once lowered and despaced; false stays silent.
-- The short names are the CRSF flight mode text from INAV's and Betaflight's telemetry/crsf.c.
local MODE_FILES = {
  FBWA = "flybywirea", FBWB = "flybywireb", INIT = "initializing",
  -- states, not modes (failsafe has its own call-out)
  OK = false, WAIT = false, ["!ERR"] = false, HRST = false, FAILSAFE = false,
  READY = false, ["NOT READY"] = false, DISARMED = false,
  -- INAV
  MANU = "manual", RTH = "rtl", WRTH = "rtl", LOTR = "loiter", HOLD = "poshold", CRUZ = "cruise",
  CRSH = "coursehold", ["CRS HOLD"] = "coursehold", WP = "waypoint", AH = "althold",
  ANGL = "angle", HOR = "horizon", ANGH = "anglehold", TURT = "turtle", GEO = "geozone",
  -- Betaflight
  PASS = "passthrough", POSH = "poshold", PHFL = "posholdfail", ALTH = "althold",
  CHIR = "chirp", AIR = "airmode",
}

-- PX4 (over mLRS; telem.lua's s.px4): its mode names (PX4_MODES in telem.lua) -> sound. Looked up
-- before MODE_FILES, whose INAV / Betaflight short names would give PX4's HOLD "position hold".
-- READY is PX4's armed-and-waiting state in a mission, not a mode: silent
local PX4_FILES = {
  Manual = "manual", Altitude = "altitude", Position = "position", ["Position Slow"] = "positionslow",
  Orbit = "orbit", Ready = false, Takeoff = "takeoff", Hold = "hold", Mission = "mission",
  Return = "return", Land = "land", ["Follow Me"] = "followme", ["Precision Land"] = "precland",
  ["VTOL Takeoff"] = "vtoltakeoff", ["Guided Course"] = "guided", Descend = "descend", Acro = "acro",
  Offboard = "offboard", Stabilized = "stabilized", Rattitude = "rattitude", Simple = "simple",
  Termination = "termination", ["Altitude Cruise"] = "altcruise", Parking = "parking",
  Cruise = "cruise",
  -- PX4 over ELRS / Crossfire (its own CRSF names, telem.lua PX4_CRSF): "Auto" is any of Hold,
  -- Takeoff, Land, Follow Me, Precision Land, Descend; "Unknown" (Position Slow, Orbit, VTOL
  -- Takeoff) says nothing useful: silent
  Auto = "auto", Unknown = false, Terminate = "termination", ["Manual Parking"] = "parking",
}

-- status text (start of the message, lower case) -> sound; first match wins
local MESSAGES = {
  { "gps glitch cleared", "8828501" }, { "gps glitch", "1061733" },
  { "ekf variance", "9811007" }, { "parachute: released", "7210780" },
  { "prearm: need 3d fix", "14472699" }, { "flight plan received", "14608272" },
  { "mission complete", "6634944" }, { "geofence triggered", "1050361" },
  { "flight mode change failed", "6908206" }, { "autotune: success", "9430632" },
  { "autotune: failed", "2131412" }, { "transition vtol done", "16455510" },
  { "transition done", "1541806" }, { "transition started", "7211373" },
  { "land descend started", "13236108" }, { "land final started", "14444224" },
  { "soaring: not climbing", "13366422" }, { "soaring: drifted too far", "13239693" },
  { "soaring enabled", "1934808" }, { "soaring disabled", "2074081" },
  { "soaring: reached upper", "2397669" }, { "soaring: reached lower", "2246114" },
  { "soaring: thermal weak", "2860491" }, { "reached command", "2262475" },
  { "reached waypoint", "3466823" }, { "passed waypoint", "4597275" },
  { "takeoff complete", "3843641" }, { "smart rtl deactivated", "1865209" },
  { "smart rtl unavailable", "13077757" },
  -- "GPS home acquired": the EKF took the GPS position after 10 s of good GPS, once per start of the
  -- flight controller. Not Yaapu's "is using GPS": that also needs the heading, which a plane without a
  -- compass only gets in flight (user 2026-12-24). Nor "AHRS: EKF3 active": again at each EKF / DCM change.
  { "ekf3 imu0 origin set", "4170928" }, { "ekf2 imu0 origin set", "4170928" },
  -- PX4 1.17 (its STATUSTEXT; the rest of its messages are MAVLink events, which mLRS doesn't pass)
  { "takeoff detected", "takeoffdet" }, { "landing detected", "landdetect" },
  { "failsafe activated", "failsafe" }, { "low battery", "lowbat" },
  { "critical battery", "critbat" }, { "emergency battery", "emergbat" },
  { "dangerously low battery", "batshutdown" },
  { "connection to ground station lost", "gcslost" }, { "gcs connection regained", "gcsok" },
  { "arming denied", "armdenied" }, { "preflight fail", "prefltfail" },
  { "pilot took over", "pilotover" }, { "landing at current position", "landhere" },
  { "mission start denied", "nomission" }, { "no valid mission", "nomission" },
  { "mission finished", "6634944" }, { "switching to ", "6908206" },
  { "terrain collision risk", "terrainstop" },
  -- 1.1.0c: ArduPilot warnings (4.7 texts). "Battery N is low" stays with the battery failsafe
  -- flag's call-out, so it isn't said twice.
  { "potential vtol thrust loss", "thrustloss" }, { "potential thrust loss", "thrustloss" },
  -- ArduPlane Stratos Q_MOT_CHK_RPM: "VTOL motor 2 (SERVO3) no RPM: VTOL aborted". The fixed-wing
  -- warning "VTOL motor 2 (SERVO3) no RPM" (nothing aborted) stays silent.
  { "*no rpm: vtol aborted", "vtolabort" },
  { "crash detected", "crash" }, { "crash: disarming", "crash" },
  { "battery 1 is critical", "critbat" }, { "battery 2 is critical", "critbat" },
  { "vibration compensation on", "vibecomp" }, { "land complete", "landcomplete" },
  { "fence breach cleared", "fenceok" },
  -- "*" matches anywhere: the fence names come first ("Max Alt fence breached", "Circle and Polygon fences breached")
  { "*fence breached", "fencebreach" }, { "*fences breached", "fencebreach" },
}

local HOME = "4170928"     -- "GPS home acquired"
local HOME_HOLD_S = 1      -- INAV's home flag must hold this long, still disarmed
-- these end with the number in the text, "Reached waypoint #3 dist 90m", in the radio's own voice
local NUMBERED = { ["3466823"] = true, ["4597275"] = true, ["2262475"] = true }
local NUM_GAP_S = 3        -- the same waypoint (or home) again within this is the same message received twice

local voice = nil
local beepMode = 1         -- 1 every message, 2 warnings and worse, 0 off
local lastBeep, lastBeepSev = -100, 7
local queue = {}
local lastPlay = -100
local st = nil     -- last state seen; nil until the first telemetry

function A.packs()
  local out = {}
  if not (system and system.listFiles) then return out end
  local ok, entries = pcall(system.listFiles, DIR)
  if not ok or type(entries) ~= "table" then return out end
  for _, n in ipairs(entries) do
    if type(n) == "string" then
      n = string.gsub(n, "/+$", "")
      if n ~= "" and not string.find(n, ".", 1, true) then out[#out + 1] = n end
    end
  end
  table.sort(out)
  return out
end

function A.setVoice(name)
  voice = (name ~= nil and name ~= "" and name ~= "off") and name or nil
  queue = {}
end

function A.setBeep(m) beepMode = m end

-- items are voice clip names, or full paths for the tones
local function enqueue(item, urgent)
  for _, q in ipairs(queue) do if q == item then return end end
  if #queue >= QUEUE_MAX then table.remove(queue) end
  if urgent then table.insert(queue, 1, item) else queue[#queue + 1] = item end
end

local function say(file, urgent)
  if voice then enqueue(file, urgent) end
end

-- MAVLink severity: 0-3 emergency to error, 4 warning, 5-7 notice, info, debug.
-- Works with the voice off; it has its own setting, like Yaapu's message beep.
local function beep(sev, now)
  if beepMode == 0 or (beepMode == 2 and sev >= 5) then return end
  -- the gap only holds back beeps that are no more serious than the last one
  if now - lastBeep < BEEP_GAP_S and sev >= lastBeepSev then return end
  lastBeep, lastBeepSev = now, sev
  enqueue(TONES .. (sev <= 3 and "crit" or (sev == 4 and "warn" or "info")) .. ".wav", sev <= 3)
end

function A.test() say("omniready") end
-- alarms raised by the screen logic (low voltage, terrain): urgent, so they jump the queue
function A.alert(file) say(file, true) end

local function modeFile(mode, px4, fc)
  if px4 then
    local f = PX4_FILES[mode]
    if f ~= nil then return f end
  end
  if fc == "ArduPilot" and mode == "HOLD" then return "hold" end   -- (a rover's; INAV's HOLD is position hold)
  local f = MODE_FILES[mode]
  if f ~= nil then return f end
  return (string.gsub(string.lower(mode), "[%s_]", ""))
end

-- MESSAGES by the first 3 letters of the phrase, the "*" ones apart. Until 1.1.1 a text with no
-- sound was compared with every phrase, 5 % of EdgeTX's Lua limit each, and an ArduCopter starting
-- over mLRS brings three or more in one update (sim, 2026-12-23). Now only with the few that can
-- match, 0.4 %; the first in the list still wins.
local BY3, ANYWHERE = {}, {}
for i, m in ipairs(MESSAGES) do
  local p = m[1]
  if string.sub(p, 1, 1) == "*" then
    ANYWHERE[#ANYWHERE + 1] = { i, string.sub(p, 2), m[2] }
  else
    local k = string.sub(p, 1, 3)
    local b = BY3[k]
    if not b then b = {} BY3[k] = b end
    b[#b + 1] = { i, p, m[2] }
  end
end
MESSAGES = nil
local function messageFile(text)
  local t = string.lower(text)
  local at, file = nil, nil
  for _, m in ipairs(BY3[string.sub(t, 1, 3)] or {}) do
    if string.find(t, m[2], 1, true) == 1 then at, file = m[1], m[3] break end
  end
  for _, m in ipairs(ANYWHERE) do
    if at and at < m[1] then break end
    if string.find(t, m[2], 1, true) then return m[3] end
  end
  return file
end

local function rising(s, key, file)
  local v = s[key] == true
  if v and not st[key] then say(file, true) end
  st[key] = v
end

local function battery(s)
  if not (s.cap and s.cap > 0 and s.mah) then return end
  local pct = math.max(0, 100 - 100 * s.mah / s.cap)
  if st.bat == nil or pct > st.bat + 5 then st.bat = pct return end   -- first reading, or a fresh pack
  for _, step in ipairs(BAT_STEPS) do
    if pct <= step then
      if st.bat > step then
        st.bat = step
        say("bat" .. step, step <= 15)
      end
      return
    end
  end
end

local function pump(now)
  if #queue == 0 or now - lastPlay < GAP_S then return end
  lastPlay = now
  local item = table.remove(queue, 1)
  if string.sub(item, 1, 1) == "/" then pcall(system.playFile, item)
  elseif voice then
    local clip, num = string.match(item, "^(.-)#(%d+)$")   -- "3466823#3": the clip, then the number
    pcall(system.playFile, DIR .. voice .. "/" .. (clip or item) .. ".wav")
    if num and system.playNumber then pcall(system.playNumber, tonumber(num)) end
  end
end

local greeted = false
-- another model selected: say the welcome again (Yaapu does too), so a switch is heard as a fresh start
function A.greetAgain() greeted = false end
-- EdgeTX: the welcome straight away, from the widget's create(), as Yaapu plays its own. EdgeTX
-- runs create() for every widget at power-on, but updates (and so A.update) only for the screen
-- on show: from A.update the welcome waited until OmniDeck's screen was opened.
function A.greetNow()
  if greeted or not voice then return end
  greeted = true
  pcall(system.playFile, DIR .. voice .. "/omniready.wav")
end

function A.update(s, alive, now)
  -- "Omni Deck telemetry ready" once when the widget starts (as Yaapu does), as soon as the
  -- saved voice is loaded; it does not wait for telemetry
  if not greeted and voice then
    greeted = true
    say("omniready")
  end
  if st == nil then
    if alive then
      st = { up = true, armed = s.armed, mode = s.mode, msgs = s.msgSeq or 0,
             failsafe = s.failsafe == true, ekfBad = s.ekfBad == true, battFs = s.battFs == true,
             fix = (s.fix or 0) >= 3 }
    end
    pump(now)
    return
  end

  if alive ~= st.up then
    st.up = alive
    st.home, st.homeT = nil, nil   -- the next battery finds its home again
    if st.armed then say(alive and "telemok" or "telemlost", true) end
  end
  if not alive then pump(now) return end    -- everything else in s is stale until the link returns

  if s.armed ~= nil and s.armed ~= st.armed then
    st.armed = s.armed
    say(s.armed and "armed" or "disarmed", true)
  end

  if s.mode ~= st.mode then
    if s.mode ~= st.modeNew then st.modeNew, st.modeT = s.mode, now end
    if s.mode and now - st.modeT >= MODE_HOLD_S then
      st.mode = s.mode
      local file = modeFile(s.mode, s.px4, s.fc)
      if file then say(file) end
    end
  else
    st.modeNew = nil
  end

  rising(s, "failsafe", "failsafe")
  rising(s, "ekfBad", "ekf")
  rising(s, "battFs", "lowbat")

  local fix = (s.fix or 0) >= 3
  if fix ~= st.fix then
    st.fixT = st.fixT or now
    if now - st.fixT >= GPS_HOLD_S then
      st.fix, st.fixT = fix, nil
      say(fix and "gpsfix" or "gpsnofix", not fix)
    end
  else
    st.fixT = nil
  end

  -- INAV: home set (s.homeSet, telem.lua), after the fix call-out and only when it was seen missing
  -- first. Not while armed: Betaflight sets its home at arming.
  if s.homeSet == false and st.home == nil then st.home = false end
  if s.homeSet and st.home == false and st.fix then
    if s.armed then st.home = true
    else
      st.homeT = st.homeT or now
      if now - st.homeT >= HOME_HOLD_S then st.home = true say(HOME) end
    end
  else
    st.homeT = nil
  end

  if s.armed then battery(s) end

  -- ready to arm: spoken when it changes while disarmed, like the INAV dashboard's
  -- "ready to arm" / "arming prevented"; arming forgets it, so it is said again after landing
  if s.armed then
    st.ready, st.readyNew = nil, nil
  elseif s.armReady ~= nil and s.armReady ~= st.ready then
    if s.armReady ~= st.readyNew then st.readyNew, st.readyT = s.armReady, now end
    if now - st.readyT >= READY_HOLD_S then
      st.ready, st.readyNew = s.armReady, nil
      say(st.ready and "readytoarm" or "notready")   -- "notready": EdgeTX limits sound paths to 45 characters
    end
  else
    st.readyNew = nil
  end

  -- msgSeq counts every message, repeats too: a repeat only raises the count on its line and
  -- moves it to the bottom, so the lines updated since the last look are the bottom ones with a
  -- newer seq. Each beeps; only a new line is spoken (a PreArm cycle isn't read out again).
  local seq = s.msgSeq or 0
  if seq > st.msgs then
    local worst, first = 7, #s.msgs + 1
    for i = #s.msgs, 1, -1 do
      local e = s.msgs[i]
      if (e.seq or 0) <= st.msgs then break end
      worst, first = math.min(worst, e.sev or 6), i
    end
    if first <= #s.msgs then beep(worst, now) end
    for i = first, #s.msgs do
      local e = s.msgs[i]
      -- a waypoint is spoken on every lap, not only when its line is new
      local num = string.match(e.base or e.text, "#(%d+)")
      -- nor is home: the flight controller restarted while its last "origin set" is still in the list
      if e.n == 1 or num or string.find(e.base or e.text, "IMU0 origin set", 1, true) then
        local file = messageFile(e.text)
        if file and NUMBERED[file] and num then
          file = file .. "#" .. num
          if file == st.wp and now - st.wpAt < NUM_GAP_S then file = nil else st.wp, st.wpAt = file, now end
        elseif file == HOME then
          -- not in flight, nor for an origin set by hand without a GPS fix
          if s.armed or (s.fix or 0) < 3 or now - (st.homeAt or -100) < NUM_GAP_S then file = nil else st.homeAt = now end
        elseif e.n > 1 then file = nil end
        if file then say(file) end
      end
    end
    st.msgs = seq
  end

  pump(now)
end

return A
