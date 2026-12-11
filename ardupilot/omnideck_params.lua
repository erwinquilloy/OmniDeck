--[[
  OmniDeck parameters over CRSF (ELRS / Crossfire normal mode) on stock ArduPilot 4.7+.

  Lets OmniDeck's PARAMS page read and change parameters, its TOOLS page zero the baro / airspeed,
  calibrate the compass with the nose north and reboot, and its map download and its mission
  editor send the mission over ELRS / Crossfire on ArduPilot without the Stratos firmware. Copy this file to the SD card's APM/scripts/, set SCR_ENABLE 1 and
  reboot: the Messages tab then shows "OmniDeck params: CRSF mailbox NN".

  How: ArduPilot 4.7 lets a script own CRSF menu entries. This script makes one menu, "OmniDeck",
  with one STRING entry used as a mailbox. The radio WRITES a request into it (CRSF 0x2D to the
  flight controller); ArduPilot hands the write to this script, and the script's answer goes back
  in ArduPilot's 0x2D reply (crsf:send_write_response, up to 57 bytes). One uplink frame, one
  downlink frame per parameter.

  The requests and answers are MAVlite messages (len, msgid, payload), as ArduPilot's own MAVlite
  handler (AP_Frsky_MAVliteMsgHandler) speaks them over FrSky passthrough:
    PARAM_REQUEST_READ (20): name                 -> PARAM_VALUE (22): float32 LE, name
    PARAM_SET (23): float32 LE, name (set, saved) -> PARAM_VALUE (22) with the value now set
    COMMAND_LONG (76): command u16, param count (low 3 bits), float32 params
                                                  -> COMMAND_ACK (77): command u16, result u8
      only the TOOLS page's commands (CMDS below), and none of them while armed. They run through
      ArduPilot's own command handler (gcs:run_command_int), as from a ground station.
    MISSION_REQUEST_LIST (43)                     -> MISSION_COUNT (44): count u16, stamp u32
    MISSION_REQUEST_INT (51): seq u16             -> MISSION_ITEM_INT (73): seq u16, command u16,
      frame u8, x i32, y i32, z, param1, param3, param2 (float32), or MISSION_ACK (47): seq u16,
      13 (invalid sequence).
    MISSION_CLEAR_ALL (45)                        -> MISSION_ACK (47): 0xFFFF, result
    MISSION_ITEM_INT (73), the compact item above (25 bytes: no param2), seq 1..
                                                  -> MISSION_ACK (47): seq, result
      OmniDeck's mission editor: an item replaces item seq, or is added after the last one. Not
      while armed (14). The radio reads the mission back afterwards to check it.
  The stamp tells the radio the mission changed: ArduPilot's last change time is not offered to
  scripts, so it is a checksum of the items, worked out a few items at a time in the background.
  A parameter that doesn't exist: "Param read failed (NAME)" in the messages, as ArduPilot's
  handler says, and an empty answer (len 0, msgid 0).
  Also the bench test's form: "R"..name / "W"..float32..name -> "V"..float32..name / "E"..name.

  Needs a board whose firmware has scripting and the OSD compiled in (AP_CRSF_SCRIPTING_ENABLED):
  H7 / F7 boards with 2 MB flash; not 1 MB F405 boards.
]]

local PARAMETER_WRITE = 2
local STRING = 10
local FAST_MS, IDLE_MS = 5, 50
local MAV_ERROR, MAV_WARNING, MAV_INFO = 3, 4, 6

if not crsf then
  gcs:send_text(MAV_ERROR, "OmniDeck params: no CRSF scripting in this firmware")
  return
end

local menu = crsf:add_menu("OmniDeck")
if not menu then
  gcs:send_text(MAV_ERROR, "OmniDeck params: CRSF menu failed")
  return
end
-- type, name, value, max length
local box = menu:add_parameter(string.pack(">BzzB", STRING, "OD PARAMS", "", 32))
if not box then
  gcs:send_text(MAV_ERROR, "OmniDeck params: CRSF entry failed")
  return
end
local BOX = box:id()
gcs:send_text(MAV_INFO, string.format("OmniDeck params: CRSF mailbox %d", BOX))

local NONE = string.char(0, 0)

local function finite(v)
  return v == v and v ~= math.huge and v ~= -math.huge
end
local quietUntil = 0

-- the TOOLS page's commands: PREFLIGHT_CALIBRATION (baro / airspeed only), FIXED_MAG_CAL_YAW
-- (compass with the nose north), PREFLIGHT_REBOOT_SHUTDOWN. Nothing else is run.
-- Not level, accel or gyro calibration: gcs:run_command_int holds the main loop's lock while the
-- command runs, and those wait for IMU samples only the main loop makes (SITL 4.7.3: locked up for
-- good). They answer UNSUPPORTED: Stratos firmware or mLRS cbridge for them.
local CMDS = { [241] = true, [42006] = true, [246] = true }
local MAV_RESULT_DENIED, MAV_RESULT_UNSUPPORTED, MAV_RESULT_FAILED = 2, 3, 4

local function ack(cmd, res)
  return string.char(3, 77) .. string.pack("<HB", cmd, res)
end

local function command(pl)
  local cmd, opt = string.unpack("<HB", pl)
  local n = opt & 7
  if #pl < 3 + 4 * n then return NONE end
  if not CMDS[cmd] then return ack(cmd, MAV_RESULT_UNSUPPORTED) end
  if arming:is_armed() then
    gcs:send_text(MAV_WARNING, "OmniDeck: disarm first")
    return ack(cmd, MAV_RESULT_DENIED)
  end
  local p = {}
  for i = 1, 7 do p[i] = i <= n and string.unpack("<f", pl, 4 + 4 * (i - 1)) or 0 end
  if cmd == 241 and not (p[3] == 1 and p[1] == 0 and p[2] == 0 and p[4] == 0 and p[5] == 0 and p[6] == 0 and p[7] == 0) then
    return ack(cmd, MAV_RESULT_UNSUPPORTED)
  end
  if not (finite(p[1]) and finite(p[2]) and finite(p[3]) and finite(p[4]) and finite(p[5]) and finite(p[6]) and finite(p[7])) then
    return ack(cmd, MAV_RESULT_FAILED)
  end
  local res = gcs:run_command_int(cmd, { p1 = p[1], p2 = p[2], p3 = p[3], p4 = p[4],
                                          x = math.floor(p[5]), y = math.floor(p[6]), z = p[7] })
  return ack(cmd, res or MAV_RESULT_FAILED)
end

-- the mission's checksum, a few items per update; MS.stamp is the last complete one
local MS = { stamp = 0, h = 0, i = 0 }
local MS_STEP = 8
local function fbits(v) return string.unpack("<I4", string.pack("<f", v)) end
local function missionHash()
  if not mission then return end
  local n = mission:num_commands()
  for _ = 1, MS_STEP do
    if MS.i >= n then
      MS.stamp, MS.h, MS.i = (MS.h ~ n) & 0xFFFFFFFF, 0, 0
      return
    end
    local it = mission:get_item(MS.i)
    if it then
      for _, v in ipairs({ it:command(), it:frame(), it:x() & 0xFFFFFFFF, it:y() & 0xFFFFFFFF,
                           fbits(it:z()), fbits(it:param1()), fbits(it:param2()), fbits(it:param3()), fbits(it:param4()) }) do
        MS.h = ((MS.h ~ v) * 16777619) & 0xFFFFFFFF
      end
    end
    MS.i = MS.i + 1
  end
end

local function missionCount()
  local n = mission and mission:num_commands() or 0
  return string.char(6, 44) .. string.pack("<HI4", n, MS.stamp)
end

local MISSION_ACCEPTED, MISSION_ERROR, MISSION_INVALID_SEQUENCE, MISSION_DENIED = 0, 1, 13, 14
local function missionAck(seq, res)
  return string.char(3, 47) .. string.pack("<HB", seq, res)
end

local function missionClear()
  if not mission then return missionAck(0xFFFF, MISSION_ERROR) end
  if arming:is_armed() then return missionAck(0xFFFF, MISSION_DENIED) end
  return missionAck(0xFFFF, mission:clear() and MISSION_ACCEPTED or MISSION_ERROR)
end

local function missionWrite(pl)
  local seq, cmd, frame, x, y, z, p1, p3 = string.unpack("<HHBiifff", pl)
  local p2 = #pl >= 29 and string.unpack("<f", pl, 26) or 0
  if not mission then return missionAck(seq, MISSION_ERROR) end
  if arming:is_armed() then return missionAck(seq, MISSION_DENIED) end
  local n = mission:num_commands()
  if seq == 0 or seq > math.max(n, 1) then return missionAck(seq, MISSION_INVALID_SEQUENCE) end
  if not (finite(z) and finite(p1) and finite(p2) and finite(p3)) then return missionAck(seq, MISSION_ERROR) end
  local it = mavlink_mission_item_int_t()
  it:seq(seq) it:command(cmd) it:frame(frame) it:x(x) it:y(y) it:z(z)
  it:param1(p1) it:param2(p2) it:param3(p3) it:param4(0)
  -- after a clear the mission is empty: home first (set_item 0 writes it), as a GCS upload has
  if n == 0 and not mission:set_item(0, it) then return missionAck(seq, MISSION_ERROR) end
  return missionAck(seq, mission:set_item(seq, it) and MISSION_ACCEPTED or MISSION_ERROR)
end

local function missionItem(pl)
  local seq = string.unpack("<H", pl)
  local it = mission and seq < mission:num_commands() and mission:get_item(seq)
  if not it then return missionAck(seq, MISSION_INVALID_SEQUENCE) end
  local b = string.pack("<HHBiiffff", seq, it:command(), it:frame(), it:x(), it:y(),
                        it:z(), it:param1(), it:param3(), it:param2())
  return string.char(#b, 73) .. b
end

-- MAVlite PARAM_VALUE: len, 22, float32 LE, name
local function paramValue(name)
  local v = param:get(name)
  if v == nil then
    gcs:send_text(MAV_WARNING, string.format("Param read failed (%s)", name))
    return NONE
  end
  local pl = string.pack("<f", v) .. name
  return string.char(#pl, 22) .. pl
end

local function mavlite(req)
  local len, msgid = string.byte(req, 1, 2)
  local pl = string.sub(req, 3, 2 + len)
  if #pl < len then return NONE end
  if msgid == 20 then
    return paramValue(pl)
  elseif msgid == 23 and len > 4 then
    local v = string.unpack("<f", pl)
    local name = string.sub(pl, 5)
    if param:get(name) == nil or not finite(v) then return NONE end
    if not param:set_and_save(name, v) then
      gcs:send_text(MAV_WARNING, string.format("Param write failed (%s)", name))
    end
    return paramValue(name)
  elseif msgid == 76 and len >= 3 then
    return command(pl)
  elseif msgid == 43 then
    return missionCount()
  elseif msgid == 51 and len >= 2 then
    return missionItem(pl)
  elseif msgid == 45 then
    return missionClear()
  elseif msgid == 73 and len >= 25 then
    return missionWrite(pl)
  end
  return NONE
end

-- the bench test's form
local function bench(req)
  local op = string.sub(req, 1, 1)
  local z = string.find(req, "\0", op == "W" and 6 or 2, true)
  if z then req = string.sub(req, 1, z - 1) end
  local function v_of(name)
    local v = param:get(name)
    if v == nil then return "E" .. name end
    return "V" .. string.pack("<f", v) .. name
  end
  if op == "R" then return v_of(string.sub(req, 2)) end
  if op == "W" and #req >= 6 then
    local v = string.unpack("<f", req, 2)
    local name = string.sub(req, 6)
    if param:get(name) == nil or not finite(v) or not param:set_and_save(name, v) then return "E" .. name end
    return v_of(name)
  end
  return "E"
end

local function answer(req)
  if #req < 2 then return NONE end
  local b = string.byte(req, 1)
  if b == 0x52 or b == 0x57 then return bench(req) end   -- "R" / "W" (a MAVlite len is never that big)
  return mavlite(req)
end

local function update()
  local busy = false
  for _ = 1, 4 do
    -- WRITE events come to us; reads of the entry are answered by ArduPilot itself
    local id, payload, events = crsf:get_menu_event(PARAMETER_WRITE)
    if events == 0 then break end
    busy = true
    if id == BOX and (events & PARAMETER_WRITE) ~= 0 then
      crsf:send_write_response(answer(payload))
    else
      crsf:send_write_response(payload)   -- not ours: echo, as ArduPilot would
    end
  end
  missionHash()
  local now = millis():toint()
  if busy then quietUntil = now + 2000 end
  return update, (now < quietUntil) and FAST_MS or IDLE_MS
end

return update()
