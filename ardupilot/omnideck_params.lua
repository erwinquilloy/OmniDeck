--[[
  OmniDeck parameters over CRSF (ELRS / Crossfire normal mode) on stock ArduPilot 4.7+.

  Lets OmniDeck's PARAMS page read and change parameters over ELRS / Crossfire on ArduPilot
  without the Stratos firmware. Copy this file to the SD card's APM/scripts/, set SCR_ENABLE 1 and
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
local quietUntil = 0

local function finite(v)
  return v == v and v ~= math.huge and v ~= -math.huge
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
  local now = millis():toint()
  if busy then quietUntil = now + 2000 end
  return update, (now < quietUntil) and FAST_MS or IDLE_MS
end

return update()
