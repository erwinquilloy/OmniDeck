-- EdgeTX: run in the adapter's environment (etx.lua sets OD_ENV). EdgeTX 2.9 breaks loadScript's
-- env argument (_ENV nil), so the module sets it itself; on Ethos OD_ENV is nil and nothing changes.
local _ENV = OD_ENV or _ENV
--[[
  OmniDeck PARAMS page: the Rover parameters it shows, in this order (made by tools/gen_ap_lists.py
  from ArduPilot's parameter metadata at Rover-4.7.3). Loaded by params.lua only when the telemetry says
  the vehicle is a rover or boat (MAV_TYPE 10, 11). Same layout as plist.lua:
  { group, name, label, unit, min, max, step, decimals, options, kind }
    options  "a|b|c" = value 0, 1, 2 shown by name (nil: a number)
    kind     "bits" = ARMING_SKIPCHK check-by-check editor
    fl       may be changed in flight ("Params: edit in flight" = "Gains and trim")
  A parameter the flight controller doesn't have shows "n/a" and can't be edited.
]]
return {
  { "SPEED", "CRUISE_SPEED", "Cruise speed", "m/s", 0, 100, 0.1, 1 },
  { "SPEED", "CRUISE_THROTTLE", "Cruise throttle", "%", 0, 100, 1, 0 },
  { "SPEED", "WP_SPEED", "WP speed", "m/s", 0, 100, 0.1, 1 },
  { "SPEED", "SPEED_MAX", "Max speed", "m/s", 0, 30, 0.1, 1 },
  { "SPEED", "ATC_ACCEL_MAX", "Max accel", "m/s/s", 0, 10, 0.1, 1 },
  { "SPEED", "ATC_DECEL_MAX", "Max decel", "m/s/s", 0, 10, 0.1, 1 },
  { "STEERING", "ATC_STR_RAT_MAX", "Max turn rate", "deg/s", 0, 1000, 5, 0 },
  { "STEERING", "ACRO_TURN_RATE", "Acro turn rate", "deg/s", 0, 360, 5, 0 },
  { "STEERING", "TURN_RADIUS", "Turn radius", "m", 0, 10, 0.1, 1 },
  { "STEERING", "PILOT_STEER_TYPE", "Steering type", "", 0, 3, 1, 0, "Default|Two paddles|Reversed backing up|Same backing up" },
  { "NAV", "WP_RADIUS", "WP radius", "m", 0, 100, 0.1, 1 },
  { "NAV", "WP_PIVOT_ANGLE", "Pivot angle", "deg", 0, 360, 1, 0 },
  { "NAV", "LOIT_TYPE", "Loiter type", "", 0, 2, 1, 0, "Fwd or reverse|Face bow|Face stern" },
  { "NAV", "LOIT_RADIUS", "Loiter radius", "m", 0, 20, 1, 0 },
  { "NAV", "RTL_SPEED", "RTL speed", "m/s", 0, 100, 0.1, 1 },
  { "FAILSAFE", "FS_ACTION", "FS action", "", 0, 6, 1, 0, "Nothing|RTL|Hold|SmartRTL/RTL|SmartRTL/Hold|Terminate|Loiter/Hold" },
  { "FAILSAFE", "FS_TIMEOUT", "FS timeout", "s", 1, 100, 0.5, 1 },
  { "FAILSAFE", "FS_THR_ENABLE", "Radio FS", "", 0, 2, 1, 0, "Disabled|Enabled|Continue in Auto" },
  { "FAILSAFE", "FS_GCS_ENABLE", "GCS FS", "", 0, 2, 1, 0, "Disabled|Enabled|Continue in Auto" },
  { "FAILSAFE", "BATT_LOW_VOLT", "Low volt", "V", 0, 60, 0.1, 1 },
  { "FAILSAFE", "BATT_CRT_VOLT", "Critical volt", "V", 0, 60, 0.1, 1 },
  { "FAILSAFE", "BATT_FS_LOW_ACT", "Low batt action", "", 0, 6, 1, 0, "Warn only|RTL|Hold|SmartRTL|SmartRTL/Hold|Terminate|Loiter/Hold" },
  { "FAILSAFE", "BATT_FS_CRT_ACT", "Crit batt action", "", 0, 6, 1, 0, "Warn only|RTL|Hold|SmartRTL|SmartRTL/Hold|Terminate|Loiter/Hold" },
  { "ARMING", "ARMING_SKIPCHK", "Skip checks", "", -1, 1048575, 1, 0, nil, "bits" },
  { "ARMING", "ARMING_RUDDER", "Rudder arming", "", 0, 2, 1, 0, "Disabled|Arming only|Arm or disarm" },
  { "ARMING", "MOT_THR_MIN", "Min throttle", "%", 0, 20, 1, 0 },
  { "ARMING", "MOT_THR_MAX", "Max throttle", "%", 5, 100, 1, 0 },
  { "STEER PID", "ATC_STR_RAT_P", "Steer rate P", "", 0, 2, 0.005, 3, fl = true },
  { "STEER PID", "ATC_STR_RAT_I", "Steer rate I", "", 0, 2, 0.005, 3, fl = true },
  { "STEER PID", "ATC_STR_RAT_D", "Steer rate D", "", 0, 0.4, 0.001, 3, fl = true },
  { "STEER PID", "ATC_STR_RAT_FF", "Steer rate FF", "", 0, 3, 0.005, 3, fl = true },
  { "SPEED PID", "ATC_SPEED_P", "Speed P", "", 0.01, 2, 0.01, 2, fl = true },
  { "SPEED PID", "ATC_SPEED_I", "Speed I", "", 0, 2, 0.01, 2, fl = true },
  { "SPEED PID", "ATC_SPEED_D", "Speed D", "", 0, 0.4, 0.001, 3, fl = true },
  { "SPEED PID", "ATC_SPEED_FF", "Speed FF", "", 0, 0.5, 0.01, 2, fl = true },
}
