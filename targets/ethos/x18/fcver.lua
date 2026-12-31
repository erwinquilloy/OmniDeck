-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV). EdgeTX 2.9 breaks loadScript's
-- env argument (_ENV nil), so the module sets it itself; on Ethos OD_ENV is nil and nothing changes.
local _ENV = OD_ENV or _ENV
--[[
  The flight controller's firmware version for the Sensor check page ("fc INAV 8.0.1"). Loaded when that page
  is first opened; asks only while it is open and only until it is answered (user, 2026-12-23). Also asked, 4 times and
  then every 30 s, when a flight mode text STAB needs it (telem.lua crsfMode; user, 2026-12-27).

  INAV, Betaflight   MSP_FC_VARIANT (2), then MSP_FC_VERSION (3): over ELRS / Crossfire in CRSF frames, over
                     S.Port / F.Port in S.Port frames, over mLRS through its bridge (Tx Ser Port = cbridge)
  ArduPilot          over ELRS / Crossfire: a CRSF device ping, answered with "ArduPlane V4.6.3" (it doesn't pause
                     the telemetry as the parameter requests do); over the mLRS bridge: AUTOPILOT_VERSION, PX4 too
  Betaflight 2026.6+ over mLRS MAVLink / mavlinkX: AUTOPILOT_VERSION as well (1.1.1w)
  No way to ask      ArduPilot over S.Port / F.Port, PX4 over ELRS, INAV and older Betaflight over MAVLink, mLRS
                     without the bridge: the name only

  Betaflight over CRSF is also asked whether it has a barometer, a GPS or a rangefinder (T.sensWant in telem.lua; user,
  2026-12-31): MSP_STATUS (101), its sensors; with none of the three MSP_FEATURE_CONFIG (36) too: the GPS switched on (one that
  is silent or still starting is not among the sensors)
]]
local V = { at = -100, tries = 0, seq = 0, crc = { [2] = 138, [3] = 207, [36] = 72, [101] = 202 } }   -- crc: of the MSP version 2 request
local T, sp = nil, nil
local floor = math.floor

-- the first three bytes of an MSP answer's data: name (INA, BTF), or major, minor, patch
-- (e: the fifth byte, the sensors in MSP_STATUS: bit 1 barometer, 3 GPS, 4 rangefinder; a, bit 7: the GPS feature)
local function answer(a, b, c, e)
  if V.cmd == 101 then
    if not e then return end
    if floor(e / 2) % 2 + floor(e / 8) % 4 == 0 then V.cmd, V.tries, V.at = 36, 0, -100
    else T.s.noAlt, V.cmd = false, nil end
  elseif V.cmd == 36 then T.s.noAlt, V.cmd = floor(a / 128) % 2 == 0, nil
  elseif V.cmd == 2 then
    local k = string.char(a, b, c)
    V.name = k == "INA" and "INAV" or k == "BTF" and "Betaflight" or k
    V.cmd, V.tries, V.at = 3, 0, -100
  else
    if V.name == "Betaflight" and a >= 20 then a = a + 2000 end   -- (2025.12 and later: the year since 2000)
    T.s.fw, V.cmd = string.format("%s %d.%d.%d", V.name, a, b, c), nil
  end
end
-- (1.1.1v) the answer's size: the name 4 bytes, the version 3. Betaflight 2025.12 and later send the version once
-- more as text after the 3; taken only when the answer names its command (named), or a late name could pass for it
local function fits(n, named)
  if V.cmd > 3 then return named and (V.cmd == 36 and n == 4 or V.cmd == 101 and n >= 6) end
  return n == (V.cmd == 2 and 4 or 3) or (named and V.cmd == 3 and n > 3)
end
-- status, size, (command,) data from d[o + 1] on. INAV 7 / 8: 0x1n, no command; INAV 9+, Betaflight: 0x3n
local function msp(d, o)
  local st = floor((d[o + 1] or 0) / 16)
  local p = o + (st == 1 and 2 or 3)
  if not V.cmd or (st ~= 1 and st ~= 3) or not d[p + 3] or not fits(d[o + 2], st == 3)
     or (st == 3 and d[o + 3] ~= V.cmd) then return false end
  answer(d[p + 1], d[p + 2], d[p + 3], d[p + 5])
  return true
end
-- a frame of the mLRS bridge
local function env(d, off)
  local i, last = off + 3, off + 2 + (d[off + 2] or 0)
  if last > #d then last = #d end
  if V.way == "ap" then
    -- AUTOPILOT_VERSION (148), its flight_sw_version: type, patch, minor, major (mLRS starts a frame with every message)
    if d[i] == 0xFD and d[i + 7] == 148 and d[i + 8] == 0 and d[i + 9] == 0 and i + 29 <= last then
      local k, a = d[i + 26], d[i + 29]
      if a >= 20 then   -- Betaflight (the year since 2000, no type), also before its HEARTBEAT has told who it is
        T.s.fw = string.format("Betaflight %d.%d.%d", 2000 + a, d[i + 28], d[i + 27])
        return
      end
      T.s.fw = string.format("%s %d.%d.%d%s", T.s.px4 and "PX4" or "ArduPilot", a, d[i + 28], d[i + 27],
        k == 255 and "" or k >= 192 and "-rc" or k >= 128 and "-beta" or k >= 64 and "-alpha" or "-dev")
    end
  elseif V.cmd then
    for k = i, last - 10 do   -- $X> flag, command, size, data
      if d[k] == 36 and d[k + 1] == 88 and d[k + 2] == 62 and d[k + 4] == V.cmd and d[k + 5] == 0
         and fits(d[k + 6], true) and d[k + 7] == 0 then
        T.MS.path = "bridge"
        return answer(d[k + 8], d[k + 9], d[k + 10], k + 12 <= last and d[k + 12])
      end
    end
  end
end
-- telem.lua hands over the frames it gets while the page is open; true: an MSP answer to this request
function V.rx(kind, d, off)
  if kind == "msp" then
    if V.way ~= "msp" or not msp(d, 2) then return false end
    T.MS.path = "CRSF"
    return true
  elseif kind == "env" then env(d, off)
  elseif V.way == "ap" and d[1] == 0xEA and d[2] == 0xC8 then   -- (ELRS's module and receiver have other addresses)
    local n = {}
    for i = 3, math.min(#d, 34) do
      if d[i] < 32 or d[i] > 126 then break end
      n[#n + 1] = string.char(d[i])
    end
    if #n > 0 then T.s.fw = table.concat(n) end
  end
  return false
end

local function pick(s)
  if s.px4crsf or s.elrsMav or s.mavFc == "INAV" then return nil end
  if s.fc == "INAV/BF" then return s.link == "S.Port" and "sport" or "msp" end
  if s.fc ~= "ArduPilot" or s.link ~= "CRSF" then return nil end
  return "ap"
end
local function push(cmd, d)
  local ok, sent = pcall(T.crsfPush, cmd, d)
  return ok and sent ~= false   -- (false: the radio is still sending something)
end
local function send(way)
  V.seq = (V.seq + 1) % 16
  if way == "ap" then
    -- the mLRS bridge when it is there, or a PX4 (only mLRS makes passthrough of one). Else a ping, and every third
    -- time the bridge all the same: it stays silent until the radio has sent it something, and ELRS ignores the frame
    if not (T.s.px4 or T.s.mavFc or T.bridgeAt and os.clock() - T.bridgeAt < 5 or V.tries % 3 == 2) then
      return push(0x28, { 0xC8, 0xEA })
    end
    local p = {}   -- COMMAND_LONG 512 (request a message), param1 = 148 as a float
    for i = 1, 33 do p[i] = 0 end
    p[3], p[4], p[30], p[31], p[32] = 0x14, 0x43, 2, 1, 1
    return push(0x81, T.mavEnv(76, 152, p))
  end
  if way == "sport" then   -- status, size 0, command, checksum (= the command)
    local ok, sent = pcall(sp.pushFrame, sp, { physId = 0x0D, primId = 0x30, appId = 0x30 + V.seq, value = V.cmd * 257 })
    return ok and sent ~= false
  end
  local br = T.MS.path == "bridge"
  if (not V.quiet or V.cmd > 3) and (not T.MS.path or V.tries >= 4) then br = V.tries % 2 == 1 end
  if br then return push(0x81, { 0x66, 0, 9, 36, 88, 60, 0, V.cmd, 0, 0, 0, V.crc[V.cmd] }) end
  return push(0x7A, { 0xC8, 0xEA, 0x30 + V.seq, 0, V.cmd, V.cmd })   -- (the checksum last: INAV 7 / 8 want it)
end
local function readSport()
  for _ = 1, 8 do
    local ok, f = pcall(sp.popFrame, sp)
    if not ok or not f then return end
    if f:primId() == 0x32 then
      local a, v = f:appId(), f:value() % 4294967296
      if msp({ a % 256, floor(a / 256) % 256, v % 256, floor(v / 256) % 256, floor(v / 65536) % 256,
               floor(v / 16777216) % 256 }, 0) then return end
    end
  end
end

-- each update while the page is open; quiet: another page, for the flight mode
function V.tick(tel, quiet)
  T, V.quiet = tel, quiet
  local s, t = T.s, os.clock()
  if T.fwRx ~= V.rx then T.fwRx, V.way = V.rx, nil end   -- just opened
  local ver, sens = not s.fw and (not quiet or T.fwWant), T.sensWant()
  if not (ver or sens) or not T.alive() then V.way = nil return end
  local way = pick(s)
  if way ~= V.way then V.way, V.cmd, V.tries, V.at = way, nil, 0, -100 end
  if not way then return end
  if way == "sport" then
    if sp == nil then
      local ok, x = pcall(function() return sport.getSensor({ primId = 0x32 }) end)
      sp = ok and x or false
    end
    if not sp then return end
    if V.cmd then readSport() end
    if s.fw then return end
  end
  if V.cmd and not (V.cmd > 3 and sens or V.cmd < 4 and ver) then V.cmd, V.tries = nil, 0 end
  if t - V.at < (V.tries < 4 and 1.5 or quiet and 30 or 5) or t - T.MS.at < 0.6 then return end   -- (MS.at: the MSL request, one at a time)
  if way == "msp" or way == "sport" then V.cmd = V.cmd or ver and 2 or 101 end
  if send(way) then V.at, V.tries = t, V.tries + 1 end
end

return V
