OmniDeck flight controller script (stock ArduPilot 4.7 or later, ELRS / Crossfire)

Lets OmniDeck work over ExpressLRS / Crossfire on stock ArduPilot, without the Stratos firmware:
the PARAMS page (read and save), the TOOLS page (Baro / airspeed zero, Compass N, Reboot), the
mission download and the mission editor's Send. Not needed with Stratos, over S.Port / F.Port, or
over mLRS with Tx Ser Port = cbridge.

REQUIREMENTS
- ArduPilot 4.7 or later (Plane, Copter, Rover). 4.6 and older can't add a CRSF menu from a script.
- A firmware with Lua scripting and ArduPilot's OSD parameter menu built in: H7 / F7 boards with
  2 MB flash. 1 MB F405 boards leave them out ("OmniDeck params: no CRSF scripting in this
  firmware").
- An SD card, or on a board without a card slot the onboard flash ArduPilot uses as its card.
- ExpressLRS in Link Mode Normal (not MAVLink), or Crossfire at 150 Hz. The usual CRSF telemetry
  setup (RC_OPTIONS bit 8, CRSF passthrough).
- OmniDeck 1.1.0 or later on the radio (or the OmniDeck Param Editor 1.0.0).

INSTALL
1. Copy APM/scripts/omnideck_params.lua to the flight controller, folder APM/scripts/ (make it if
   there is none): card reader, or Mission Planner > Config > MAVFtp (the only way on a board with
   onboard storage).
2. Set SCR_ENABLE = 1, write, reboot the flight controller.
3. Its messages show "OmniDeck params: CRSF mailbox NN". OmniDeck then uses it by itself: the
   first PARAMS read waits a few seconds, then about 0.2 s a parameter.

NOTES
- No message after the reboot: check SCR_ENABLE and the folder (APM/scripts), reboot once more.
- "CRSF menu failed" / "CRSF entry failed": ArduPilot refused the script's CRSF menu; check that
  the receiver is set up as CRSF on that serial port.
- While disarmed, ArduPilot pauses its telemetry for 5 s after each parameter answer: the radio's
  values can stand still that long. OmniDeck doesn't count it as a lost link.
- Level / Accel / Gyro calibration can't run from a script: use Stratos or mLRS cbridge.

https://github.com/erwinquilloy/OmniDeck#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script
