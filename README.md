<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/omnideck-logo-dark.png">
    <img src="docs/logo/omnideck-logo-light.png" alt="OmniDeck: ArduPilot, PX4, INAV and Betaflight" width="560">
  </picture>
</p>

**More than a telemetry script.** OmniDeck shows your aircraft on the radio, and lets you work on it from there too, without a laptop at the field. Free, for **ArduPilot, PX4, INAV and Betaflight**, on FrSky Ethos and EdgeTX colour radios, EdgeTX black-and-white radios ([OmniDeck Mono](#omnideck-mono-black-and-white-radios)), with OpenTX 2.3 in progress.

- **Telemetry:** a full-screen horizon and tapes, a moving map with satellite tiles, status messages, voice call-outs and a flight summary, the same on every flight controller and every radio link.
- **Parameter editor** ([PARAMS page](#params-page-parameter-editor)): read and change the flight controller's settings: ArduPlane, ArduCopter and Rover, [PX4](#px4-parameters) copters, planes and VTOLs, INAV (with EZ Tune) and Betaflight (with the tuning sliders), or only the rows you pick. Every save is read back.
- **Mission editor** ([details](#mission-editor)): download the ArduPilot mission onto the map, add or change waypoints on the radio and send it back. INAV missions download onto the map too.
- **Stick commands on buttons** ([TOOLS page](#tools-page)): calibrate the accelerometer and compass (with progress for INAV's six sides), switch PID, rate and battery profiles, trim the accelerometer, save, reboot. On ArduPilot: level, accel, gyro, baro / airspeed zero and compass, as a ground station's buttons do.

![Main page in flight (Neo layout)](docs/screens/main_neo.png)

**Status:** 1.1.1, from the [releases page](https://github.com/erwinquilloy/OmniDeck/releases). New since 1.1.0: on EdgeTX **smooth map tiles** again, no more **"CPU limit"** stops and **no more deleting `.luac` files** after an update; on every radio **PARAMS and TOOLS with INAV 7, 8 and 9.0 over mLRS**, the real **MSL altitude** on INAV and Betaflight, and new call-outs; see [What's new in 1.1.1](#whats-new-in-111).

**Chat:** questions, ideas and flight reports on the [Arduplane Stratos Discord](https://discord.gg/NrfaPSpEFp).

## Contents

- [What's new in 1.1.1](#whats-new-in-111)
- [What's new in 1.1.0](#whats-new-in-110)
- [What it does](#what-it-does)
- [Radios and links](#radios-and-links)
- [Parameters and missions: what you need](#parameters-and-missions-what-you-need)
- [Install](#install)
  - [Updating](#updating)
- [Flight controller setup](#flight-controller-setup)
- [PX4](#px4)
- [Main page and HUD](#main-page-and-hud)
- [Changing pages](#changing-pages)
- [Map](#map)
- [Messages](#messages)
- [Flight summary and stats](#flight-summary-and-stats)
- [Sensor check](#sensor-check)
- [TOOLS page](#tools-page)
- [PARAMS page (parameter editor)](#params-page-parameter-editor)
- [On EdgeTX](#on-edgetx)
- [Settings](#settings)
- [Map tiles](#map-tiles)
- [Missions](#missions)
- [Mission editor](#mission-editor)
- [Voice and alarms](#voice-and-alarms)
- [OmniDeck Mono (black-and-white radios)](#omnideck-mono-black-and-white-radios)
- [Reporting a problem](#reporting-a-problem)
- [Development](#development)
- [Credits](#credits)

## What's new in 1.1.1

Changes since 1.1.0, in short. The full list is in the [changelog](CHANGELOG.md).

**EdgeTX**

- **Map tiles slide smoothly again** ([Map tiles](#map-tiles)): the whole map no longer empties when the aircraft crosses a tile edge, or sits on one with the GPS drifting. The tiles around the screen are loaded ahead, the side you are flying towards first, and after a zoom change the new zoom fills in faster.
- **No more "CPU limit"** ([EdgeTX versions and the CPU limit](#edgetx-versions-and-the-cpu-limit)) at start-up, after leaving a menu, on a model change, when the mission download starts, or while the aircraft connects over mLRS with Tx Ser Port = cbridge.
- **Updating without deleting `.luac` files** ([Updating](#updating)): OmniDeck now removes the radio's old compiled files itself at the first start of a new version.
- **Telemetry link = Auto:** PARAMS and TOOLS no longer stop now and then with "The flight controller doesn't answer". Auto goes by the RF module that is switched on in the model.
- **Changing models with an ArduPilot still powered:** a Betaflight or INAV on the new model no longer stays without telemetry.

**Ethos and EdgeTX**

- **LRS is the default main page** ([Main page layouts](#main-page-layouts)), it was OG. A model whose settings were saved with 1.1.0 keeps its layout; the others show LRS after the update, also when coming from 1.0.x. To go back: **Main page layout** = OG.
- **PARAMS and TOOLS with INAV 7, 8 and 9.0 over mLRS** (Rx Ser Link Mode = mspX, Tx Ser Port = cbridge, mLRS 1.5.01 or later on the Tx; [what you need](#parameters-and-missions-what-you-need)). Over the other links they still need INAV 9.1, and both pages now say so.
- **TOOLS, Reboot on ArduPilot:** the page goes to the main page about 1 s after the flight controller has restarted. Over ExpressLRS / Crossfire it stayed at "Reboot: sending...".
- **M (MSL) on the LRS layout** ([Altitude on INAV and Betaflight](#altitude-on-inav-and-betaflight)) is now the real altitude above sea level on INAV and Betaflight, over ExpressLRS, Crossfire and mLRS.
- **Vertical speed on Betaflight and INAV:** worked out from the altitude when none is sent, as with Betaflight 4.5 and older over ExpressLRS / Crossfire, also when the model still has the sensors of a newer version. On Betaflight 4.5 and older it now follows a climb in about 1 s. Over mLRS, Betaflight's always read 0.
- **Vertical speed on ArduPilot 4.6 or later over ExpressLRS:** updates two to three times as often on a fast link, about every 0.3 s. It needs the radio's `VSpd` (EdgeTX) or `VSpeed` (Ethos) sensor: run **Discover new sensors** once.
- **Vertical speed bar** ([Callouts](#callouts)): red while sinking (it was orange), with a thin white frame.
- **Heading on Betaflight over ExpressLRS / Crossfire** ([Heading on Betaflight](#heading-on-betaflight)): the quad's own heading (compass), also without a GPS fix and while hovering. It was the GPS course.
- **MAX ALT in the flight summary** ([Altitude on INAV and Betaflight](#altitude-on-inav-and-betaflight)): no longer the field's own altitude instead of the highest height, on Betaflight up to 2025.12 over ExpressLRS / Crossfire.
- **Voice:** ArduPilot's waypoint call-outs say the number too, "GPS home acquired" on ArduPilot and INAV, and angle mode is spoken on Betaflight 4.5 and older ([Voice and alarms](#voice-and-alarms)).
- **Arming box and "ready to arm" voice** only where the flight controller tells it ([Arming states](#arming-states)).
- **mAh used on LRS:** a third choice for **Capacity shows (LRS)**, next to mAh left and percent ([Settings](#settings)).
- **Sensor check** ([Sensor check](#sensor-check)): the flight controller's firmware version, a row for each antenna (RSSI1, RSSI2) and a **baro** row.
- **Home-centred map** ([Map](#map)): no longer zooms in and out near the edge of the map. **Fixed map view:** home stays in place.
- **Betaflight or INAV over mLRS MAVLink, and ExpressLRS MAVLink mode:** no mission **EDIT** button and no mission download, as no mission can be sent there (as with PARAMS and TOOLS).

## What's new in 1.1.0

Changes since 1.0.1, in short. The full list is in the [changelog](CHANGELOG.md).

- **Four main page layouts** ([Main page layouts](#main-page-layouts)), set per model under **Main page layout**: **OG**, the main page as it was (the default until 1.1.1); **Neo**, with bigger figures for reading in sunlight; **Blitz**, with no minimap and bars for the link, speeds and battery; **LRS**, a big horizon with value boxes, the link and flight figures, **REM** (an estimate of the flight time left before you must turn home), a **home arrow** and battery bars (the layout comes from [MomoBrut](https://github.com/MomoBrut)'s design and his many ideas and testing). Your settings stay as they are.
- **RPM in the throttle block** ([RPM](#rpm-in-the-throttle-block)): on Neo and OG, **Throttle block shows** = RPM puts ArduPilot's RPM there (RPM1 and RPM2 averaged), with the throttle as the small line. Throttle stays the default.
- **Stock ArduPilot 4.7+ over ExpressLRS / Crossfire** ([the OmniDeck script](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script)): a small Lua script on the flight controller's SD card gives stock ArduPilot what Stratos has over CRSF: the PARAMS page, the TOOLS page's Baro / airspeed zero, Compass and Reboot, the mission download and the mission editor's Send. No Stratos firmware needed. H7 / F7 boards.
- **Betaflight SLIDERS** on the PARAMS page ([Betaflight settings](#betaflight-settings)): the Configurator's PID and filter sliders. A save makes Betaflight work out the PIDs and filters again, and the other groups are read again. Credit: [MomoBrut](https://github.com/MomoBrut).
- **INAV EZ TUNE** ([INAV settings](#inav-settings)): INAV's EZ Tune for multirotors, applied at once. Hidden on a plane; on a VTOL it can be changed in multirotor mode.
- **Voice:** ArduPilot warnings are spoken (VTOL thrust loss, crash, critical battery, vibration compensation, landing complete, fence breached and cleared, Stratos's VTOL motor check), more flight modes (INAV Launch, Betaflight Autopilot and GPS Rescue, Rover Dock and Steering), and three new voices: Ava (US), Liam (Canada), Ryan (UK).
- **Voice packs are a separate download** ([Install](#install)): extract them once at the card's root; OmniDeck updates leave them alone. The new call-outs need the voice packs from this release.
- **Your `params.txt` is never replaced** by an update: the zips carry `params_starter.txt`, and OmniDeck makes `params.txt` from it the first time Params page = User finds none.
- **Map tiles zoom without filling in tile by tile:** on Ethos, as in Yaapu, the whole screen of tiles loads at once after a zoom change, with **ZOOM n** over the map for a second; on EdgeTX the old zoom stays until the new one has loaded, and the tiles just past the screen's edge load ahead. **Home centred:** the map zooms out only when the aircraft nears its edge, so more of the screen is used.
- **PX4 over ExpressLRS / Crossfire** is recognised from PX4's own CRSF mode names: no false ARMED, and PARAMS and TOOLS say what they need. **ExpressLRS MAVLink mode** is recognised: PARAMS and TOOLS say to use Link Mode Normal or mLRS.
- **No red edges** while the PARAMS page or the mission download talks to stock ArduPilot over ExpressLRS (ArduPilot pauses its telemetry for 5 s after each parameter answer).
- **Map view Fixed** ([Map](#map)): as in Yaapu, the map stands still and the aircraft moves over it; near an edge the map moves on ahead. On EdgeTX the aircraft-centred map also slides between position updates instead of jumping.
- **No freeze without a GPS fix:** positions count only with a 3D fix (ArduPilot) or 5+ satellites (INAV, Betaflight), and the map shows **WAITING FOR GPS FIX** with the satellite count until then. Before, junk positions from a GPS without a fix could freeze the radio when zooming in.
- **RTN turns to the previous page**, ENTER to the next ([Changing pages](#changing-pages)). On EdgeTX a short RTN; a long RTN still leaves full screen. Credit: [Marcin J (jaroszmm)](https://github.com/jaroszmm).
- **PARAMS opens with nothing picked** ([Keys and touch](#keys-and-touch)): ENTER goes on to the next page and RTN back to the page before, as on TOOLS. Turn the wheel to pick a group; RTN steps back one level at a time. The button in the lower right reads **NEXT >** with nothing picked and **< BACK** in a group.
- **WAITING FOR GPS FIX is easier to read:** white on a black box, a quarter of the map below the centre so the aircraft and home stay in view, in a font sized to the screen. With a 3D fix but no position yet it reads **WAITING FOR POSITION**.
- **PX4 detection** (tested by [MomoBrut](https://github.com/MomoBrut)): stock ArduCopter over ELRS with the OmniDeck script is no longer taken for PX4 (its STABILIZE mode text looked like PX4's), and PX4 over mLRS without cbridge is no longer called ExpressLRS MAVLink mode.
- **No wrong mode for a moment:** a mode other than the one shown counts only when two packets in a row say so, and an all-caps status text hit by dropped packets no longer makes an ArduPilot flight controller read as INAV or Betaflight (Manual shown as ACRO, FBWA as ANGLE for a few seconds). Over mLRS the HEARTBEAT that names the autopilot is believed only with a correct CRC.
- **INAV PARAMS over F.Port:** a start-up read INAV doesn't answer no longer leaves the page empty, and on the X20 family INAV settings load faster over S.Port / F.Port.
- **INAV over mLRS** (mspX, Tx Ser Port = cbridge) needs **mLRS 1.5.01 or later on the Tx**: on 1.5.00 the radio gets no telemetry at all. See [mLRS versions](#mlrs-versions).
- **The version** shows at the top of the settings (Ethos) and in the OmniDeck Setup title (EdgeTX).
- **Your own lists:** setting names up to 40 characters (Betaflight's slider names).

## What it does

- **Avionics:** artificial horizon with pitch ladder and roll scale, speed and altitude tapes, heading tape with a home marker, vertical speed bar.
- **Map:** vector map with range rings, flight trail, home and waypoints, or satellite and street tiles from the SD card. Aircraft-centred, home-centred or fixed (as in Yaapu), north up or heading up.
- **Data blocks:** distance to home and total distance, flight time, altitude, airspeed and ground speed, battery gauge (pack or average cell voltage), mAh used, current, throttle and live efficiency.
- **Status messages** from ArduPilot and PX4 with severity colours and a beep. A repeated message shows once with a count.
- **Ready to arm** while disarmed, and voice call-outs for flight modes, arming, battery, failsafes and GPS.
- **Flight summary** on disarm, an optional live **Flight stats** page, and a **flight log** file per flight on the SD card.
- **PARAMS page:** read and change flight controller settings from the radio, in groups: 77 ArduPlane, 51 ArduCopter or 35 Rover parameters, PX4 (40 copter, 46 plane, both on a VTOL), 72 INAV settings with EZ Tune (INAV 9.1 or later; 7.0 or later over mLRS) or 71 Betaflight settings with the tuning sliders (4.5, 2025.12, 2026.6). Or only the rows you choose, from your own list. Every save is read back to check it.
- **TOOLS page:** calibrations, profiles, trims, save and reboot on buttons, for INAV, Betaflight and ArduPilot.
- **Missions:** the ArduPilot mission downloaded from the aircraft onto the map, a mission editor that makes or changes one and sends it to the aircraft, ArduPilot `.waypoints` files (Ethos) or waypoints learned from telemetry; INAV missions downloaded over the telemetry link.

## Radios and links

| Radio | System | Screen | Status |
|---|---|---|---|
| FrSky X20S (X20 family) | Ethos | 800 x 480 | Tested |
| FrSky X18 | Ethos | 480 x 320 | Tested |
| FrSky TWIN X-Lite RII | Ethos | 800 x 480 | Tested (tester) |
| FrSky X14 | Ethos | 640 x 360 | Simulator only |
| RadioMaster TX16S MK2 | EdgeTX | 480 x 272 | Tested |
| RadioMaster TX16S MK3 / MK3 Max | EdgeTX | 800 x 480 | Tested |
| RadioMaster TX15 | EdgeTX | 480 x 320 | Tested (tester) |
| Jumper T15 | EdgeTX | 480 x 320 | Tested (tester) |
| Jumper T18 | EdgeTX | 480 x 272 | Tested |
| RadioMaster TX12 MK2 | EdgeTX ([OmniDeck Mono](#omnideck-mono-black-and-white-radios)) | 128 x 64 | Tested (bench) |
| RadioMaster GX12 | EdgeTX (OmniDeck Mono) | 128 x 64 | Tested (tester) |
| RadioMaster Pocket, Boxer | EdgeTX (OmniDeck Mono) | 128 x 64 | Not tested |
| FrSky Taranis X9D, X9D+, X9E | EdgeTX (OmniDeck Mono 0.1.2) | 212 x 64 | Simulator only |
| OpenTX colour radios | OpenTX 2.3 | 480 x 272 | (in progress) |

ArduPilot sends FrSky passthrough telemetry (the same data Yaapu uses) over every link. INAV and Betaflight are read from the radio's own telemetry sensors.

| Link | Radio | ArduPilot | INAV | Betaflight | PX4 |
|---|---|---|---|---|---|
| TBS Crossfire (CRSF) | Ethos, EdgeTX | Tested | Tested | Tested | Not tested |
| ExpressLRS (CRSF) | Ethos, EdgeTX | Tested | Tested | Tested | Tested (limited, [why](#setup-with-expresslrs-or-crossfire)) |
| ExpressLRS MAVLink mode | Ethos, EdgeTX | Not tested | Tested | Tested | Not tested |
| mLRS (CRSF passthrough) | Ethos, EdgeTX | Tested | Tested | Tested (MAVLink) | Tested |
| FrSky F.Port (R9, Archer 2.4) | Ethos | Tested | Tested | Not tested | — |
| FrSky S.Port | Ethos | Not tested | Not tested | Not tested | — |

"Not tested" means the combination has not been checked on a radio yet, not that it is known not to work.

- **ArduPilot** (Plane, QuadPlane, Copter and Rover, with each one's own mode names): attitude, GPS, home, battery and capacity, flight mode, armed and flying flags, failsafes, waypoint, wind and status messages. Flight time counts only while ArduPilot reports it is flying.
- **INAV** (tested with 7, 8 and 9): attitude, GPS, altitude, speeds, battery, flight mode and ready to arm. Airspeed only with a pitot, real or virtual. No status messages. Flight time counts from arming.
- **Betaflight:** attitude, GPS, speed, battery, flight mode, and ready to arm from the CRSF flight mode text. No airspeed and no status messages. Over **mLRS**, Betaflight 2025.12 or later runs its receiver link as MAVLink (`serialrx_provider` MAVLINK) and mLRS turns that into the same telemetry; its modes show Betaflight's names (with Tx Ser Port = cbridge at once; otherwise from Betaflight 2026.6's first "Arming disabled" message). Set Tx Ser Port = cbridge for Betaflight: without it OmniDeck can't always tell that it is Betaflight, which the MSL altitude and the firmware version need. Air Mode shows as ACRO there, as Betaflight's MAVLink doesn't report it (over ExpressLRS / Crossfire it shows AIR). The same telemetry comes from ExpressLRS in MAVLink mode, and from INAV over either link (recognised by its OSD message). TOOLS and PARAMS need MSP, which those links don't carry: both pages leave the cycle.
- **PX4** over mLRS: mLRS turns PX4's MAVLink into the same passthrough telemetry as ArduPilot's (attitude, GPS, home, battery, armed, status messages), and the flight mode comes from mLRS's mode text, shown with QGroundControl's names. Over ExpressLRS or Crossfire only PX4's own CRSF telemetry arrives: no arming state, no messages, and one name ("Auto") for several modes. Details in [PX4](#px4).
- **Throttle:** ArduPilot sends its real throttle output. INAV and Betaflight send none, so THR shows your radio's throttle stick (0 to 100 %), which can differ from the motor in INAV's automatic modes.

### ArduPilot over TBS Crossfire at 50 Hz

**A slow, steppy display at 50 Hz is normal, and Yaapu behaves the same way.** TBS Crossfire drops to its 50 Hz RF mode when you force it, or on the Dynamic profile when the signal weakens. At 50 Hz the return link from the receiver to the radio is very narrow: ArduPilot sends its telemetry (horizon, speeds, altitude, flight mode, battery) only once every 3 seconds, and that data also waits in the link, so the radio's horizon can run a few seconds behind the aircraft. Your goggles' OSD is not affected: the flight controller draws it, and it travels on the video link. Mission Planner over USB is not affected either.

What OmniDeck does about it (since 0.3.0), once ArduPilot has reported a TBS link below 150 Hz (its `CRSFv3: Link rate 50Hz` message) and the first 3-second pause has been seen:

- no NO TELEMETRY flash between bursts, speeds stay on screen, and READY TO ARM works;
- ground speed, satellites and distance to home update every second, and voltage, current and mAh every 2 s, from the standard Crossfire GPS and battery sensors (discover them on the radio once);
- the horizon, airspeed, altitude and flight mode can only update as fast as ArduPilot sends them.

ELRS, mLRS, F.Port and S.Port are not affected. **For a live horizon on the radio, force Crossfire to 150 Hz on the transmitter.**

## Parameters and missions: what you need

The [PARAMS page](#params-page-parameter-editor), the [ArduPilot mission download](#missions) and the [mission editor](#mission-editor)'s Send don't just listen to telemetry: they send requests to ArduPilot and wait for its answers. That needs a link that carries messages both ways, and on some links firmware that answers them. These are the three paths tested on a radio:

| Path | Link | PARAMS page | Mission download and Send | What it needs |
|---|---|---|---|---|
| **FrSky MAVlite** | FrSky S.Port or F.Port, ArduPilot passthrough | Any ArduPilot | ArduPlane Stratos v2.2.1 or later | ArduPilot answers parameter requests over FrSky passthrough (MAVlite) out of the box. The mission messages are a Stratos addition |
| **MAVlite over CRSF** | ExpressLRS (Link Mode Normal), TBS Crossfire at 150 Hz | ArduPlane Stratos v2.2.1 or later | ArduPlane Stratos v2.2.1 or later | Stratos carries MAVlite over CRSF. Proposed for upstream ArduPilot as [ArduPilot#35160](https://github.com/ArduPilot/ardupilot/pull/35160) (parameters), still pending: upstream ArduPilot doesn't answer over CRSF yet |
| **OmniDeck script** | ExpressLRS (Link Mode Normal), TBS Crossfire at 150 Hz | Stock ArduPilot 4.7 or later with the [OmniDeck script](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script) | The same | A Lua script on the flight controller's SD card (H7 / F7 boards). It adds an entry to ArduPilot's CRSF menu that OmniDeck writes its requests into, and answers in ArduPilot's own CRSF reply. Not needed with Stratos |
| **mLRS CRSF bridge** | mLRS with **Tx Ser Port = cbridge** | Any ArduPilot | Any ArduPilot | mLRS 1.4.04 (pre-release) or later. OmniDeck speaks standard MAVLink through the module, so no firmware support is needed |

**Get Stratos v2.2.1:** [ArduPlane Stratos](https://github.com/erwinquilloy/ardupilot) is an ArduPlane fork. Download [v2.2.1 full](https://github.com/erwinquilloy/ardupilot/releases/tag/full-v2.2.1) for 2 MB flight controllers (F7, H7) or [v2.2.1 light](https://github.com/erwinquilloy/ardupilot/releases/tag/light-v2.2.1) for 1 MB F4 boards; each release lists its boards and which file to flash.

**Staying on upstream ArduPilot?** Over S.Port / F.Port the PARAMS page works as it is, and mLRS with cbridge works for everything. Over ExpressLRS / Crossfire, ArduPilot 4.7 or later with the [OmniDeck script](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script) gives the PARAMS page, the mission download and Send, and part of the TOOLS page. Built in, without a script, parameters over CRSF need the pull request [ArduPilot#35160](https://github.com/ArduPilot/ardupilot/pull/35160) ("AP_RCTelemetry: carry MAVlite parameter messages over CRSF"), still open. Missions over FrSky S.Port / F.Port are Stratos only.

### Stock ArduPilot over ExpressLRS / Crossfire: the OmniDeck script

A small Lua script for the flight controller that lets stock ArduPilot answer OmniDeck over ExpressLRS and Crossfire, without Stratos. It isn't needed with Stratos, over S.Port / F.Port, or over mLRS cbridge.

**Download:** `OmniDeck_ArduPilot_script.zip` from the [releases page](https://github.com/erwinquilloy/OmniDeck/releases) (with a short README.txt), or [`omnideck_params.lua` from the source](https://github.com/erwinquilloy/OmniDeck/blob/main/ardupilot/omnideck_params.lua).

**Requirements**

- **ArduPilot 4.7 or later** (Plane, Copter, Rover). 4.6 and older can't add a CRSF menu from a script.
- **A firmware with Lua scripting and ArduPilot's OSD parameter menu built in:** H7 and F7 boards with 2 MB flash. 1 MB F405 boards leave them out. Without them the messages say **OmniDeck params: no CRSF scripting in this firmware**.
- **Storage for the script:** the SD card, or on a board without a card slot the onboard flash ArduPilot uses as its card (for example the Flywoo H743 Pro).
- **The link:** ExpressLRS in **Link Mode Normal** (not MAVLink), or Crossfire at **150 Hz**. Keep the usual telemetry setup (`RC_OPTIONS` bit 8, CRSF passthrough).
- **On the radio:** OmniDeck 1.1.0 or later, or the [OmniDeck Param Editor](https://github.com/erwinquilloy/param-editor) 1.0.0.

**Install**

1. Copy `APM/scripts/omnideck_params.lua` from the zip to the flight controller, folder `APM/scripts` (make the folder if there is none): with a card reader, or in Mission Planner › Config › **MAVFtp** (the only way on a board with onboard storage).
2. Set `SCR_ENABLE` = 1, write the parameters and reboot.
3. Check the messages (OmniDeck's Messages page, or the GCS): **OmniDeck params: CRSF mailbox NN** means it runs.

If that line doesn't show: check `SCR_ENABLE` and the folder (`APM/scripts`, not `scripts`), and reboot once more. **CRSF menu failed** or **CRSF entry failed** means ArduPilot refused the script's CRSF menu: check that the receiver is set up as CRSF on that serial port.

OmniDeck finds the script by itself: the first PARAMS read waits a few seconds, then values come about 0.2 s each. What it carries:

| Page | With the script |
|---|---|
| PARAMS | Every list, read and save |
| Missions | Download onto the map (checked every 60 s while disarmed), mission editor Send (disarmed) |
| TOOLS | Baro / airspeed zero, Compass (nose north), Reboot, all disarmed. Level, Accel and Gyro say "not in this firmware": ArduPilot can't run them from a script (use Stratos or mLRS cbridge) |

While disarmed, ArduPilot stops its telemetry for 5 s after each parameter answer: the screen's values may stand still for those seconds, and OmniDeck doesn't count it as a lost link. The [OmniDeck Param Editor](https://github.com/erwinquilloy/param-editor) 1.0.0 uses the same script.

**Setting up each path**

- **FrSky S.Port / F.Port:** nothing beyond the telemetry setup (`SERIALn_PROTOCOL 10` for S.Port, `23` for F.Port). For the mission download and Send, flash Stratos v2.2.1 or later ([full](https://github.com/erwinquilloy/ardupilot/releases/tag/full-v2.2.1) · [light](https://github.com/erwinquilloy/ardupilot/releases/tag/light-v2.2.1)).
- **ExpressLRS / TBS Crossfire on stock ArduPilot 4.7+:** [the OmniDeck script](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script), same link settings as below.
- **ExpressLRS / TBS Crossfire:** flash Stratos v2.2.1 or later ([full](https://github.com/erwinquilloy/ardupilot/releases/tag/full-v2.2.1) · [light](https://github.com/erwinquilloy/ardupilot/releases/tag/light-v2.2.1)) and keep the telemetry setup (`RC_OPTIONS` bit 8, CRSF passthrough). ExpressLRS: **Link Mode Normal**, 150 Hz packet rate or faster. Crossfire: **150 Hz forced**; at 50 Hz the link is too slow for these requests for now.
- **mLRS:** update the module to 1.4.04 (pre-release) or later. In the mLRS Lua script, Tx section, set **Tx Ser Port = cbridge**, then store and reboot the module. The screens keep their telemetry as before. **Tx Ser Port2** has no cbridge in mLRS 1.4 and can stay on wbridge for Mission Planner over WiFi. Checked on a RadioMaster Nomad.

**Not supported**

- **ExpressLRS in MAVLink mode** (ELRS Lua "Link Mode" = MAVLink), with any firmware: the receiver passes only MAVLink to the flight controller, so OmniDeck's requests never arrive, and the module turns only telemetry back into CRSF. Switch Link Mode to Normal, or use S.Port / F.Port or mLRS. The telemetry screens still work in MAVLink mode, as fast as ArduPilot sends MAVLink on that port (1 Hz by default: raise `MAVn_EXTRA1`, `MAVn_EXTRA2` and `MAVn_EXT_STAT`).
- **TBS Crossfire at 50 Hz:** too slow for now. Force 150 Hz.
- **INAV and Betaflight:** the mission editor is ArduPilot only. INAV missions still [download onto the map](#missions). Their PARAMS page has its own needs, below.
- **PX4:** parameters only over **mLRS with Tx Ser Port = cbridge** (the only link that carries PX4's MAVLink to the radio); no mission download or editor. See [PX4](#px4).

**INAV and Betaflight**

The PARAMS page talks MSP to INAV and Betaflight, over the same telemetry link:

| Flight controller | Versions | Links |
|---|---|---|
| INAV | 9.1.0 or later | ExpressLRS (Link Mode Normal), TBS Crossfire at 150 Hz, S.Port / F.Port |
| INAV | 7.0 or later | mLRS (Tx Ser Port = cbridge, Rx Ser Link Mode = mspX). Needs **mLRS 1.5.01 or later on the Tx** (MSP over the CRSF bridge, [mLRS#560](https://github.com/olliw42/mLRS/pull/560)); on 1.5.00 the Tx turns MSP off on the bridge and the radio gets no telemetry at all. The receiver can stay on 1.5.00 |
| Betaflight | 4.5, 2025.12 and 2026.6 | ExpressLRS (Link Mode Normal), TBS Crossfire at 150 Hz, S.Port / F.Port. 2026.6 checked on a quad over ExpressLRS |

- **INAV 7, 8 and 9.0** work over mLRS only. Over the other links INAV 7 and 8 can't carry the setting commands, and INAV 9.0.x answers them without the values (fixed in 9.1.0): the page says "Parameters need INAV 9.1 or later on this link".
- **Betaflight** has no settings by name over MSP, only fixed blocks of bytes whose layout can change between versions. OmniDeck knows the layouts of 4.5, 2025.12 and 2026.6; any other version gets "Parameters need Betaflight 4.5, 2025.12 or 2026.6" with the version it found, and nothing is written. For those, use Betaflight Configurator.

When requests go out and no answer comes back, the PARAMS page says **"The flight controller doesn't answer"**, with a hint for the link in use.

## Install

Download from the [releases page](https://github.com/erwinquilloy/OmniDeck/releases).

### Which zip do I need?

| Your radio | New install | Updating (from 1.0.x: also the voice zip) |
|---|---|---|
| Ethos, installing with **Ethos Suite** | `OmniDeck_Ethos_Suite_1.1.1.zip` | `OmniDeck_Ethos_Suite_1.1.1.zip` |
| Ethos, copying the files yourself | `OmniDeck_Ethos_1.1.1_full.zip` | `OmniDeck_Ethos_1.1.1_update.zip` |
| EdgeTX | `OmniDeck_EdgeTX_1.1.1_full.zip` | `OmniDeck_EdgeTX_1.1.1_update.zip` |

Flying stock ArduPilot 4.7+ over ExpressLRS / Crossfire (no Stratos)? Also get `OmniDeck_ArduPilot_script.zip` for the flight controller.

| Zip | What's in it |
|---|---|
| `_full.zip` (about 25 MB) | OmniDeck with the Aria and Guy voices. For a new install. |
| `_update.zip` (about 0.5 MB) | **For everyone who already has OmniDeck.** OmniDeck only. Your voices, settings, missions, flight logs and `params.txt` stay as they are. |
| `OmniDeck_Ethos_Suite_1.1.1.zip` | For **Ethos Suite** (Lua Library › Install from local .zip). Aria and Guy built in. Don't unzip it. |
| `OmniDeck_Voice_*.zip` | Voice packs on their own: Aria and Guy, or one of the other voices below. |
| `OmniDeck_ArduPilot_script.zip` | Not for the radio: the [flight controller script](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script) and a README. |

- **One Ethos zip for every Ethos radio** (X20 family, X18 and the rest): it holds the 800 x 480 and the smaller-screen code, and the radio picks the right one.
- **EdgeTX colour radios:** TX16S MK2 (480 x 272), MK3 and MK3 Max (800 x 480), TX15 and Jumper T15 (480 x 320), Jumper T18 (480 x 272).
- The `_full` and `_update` zips hold an `INSTALL.txt` with the steps below.

**More voices:** the `_full` and Suite zips carry Aria and Guy. For another voice, extract its zip at the **root** of the SD card, once: it adds to the `audio` folder next to OmniDeck, and OmniDeck updates leave that folder alone.

| Voice pack | For |
|---|---|
| `OmniDeck_Voice_Ethos.zip` | Ethos, copied by hand: `scripts/omnideck/audio/Aria`, `audio/Guy`. Not needed with the Suite or `_full` zip. |
| `OmniDeck_Voice_EdgeTX.zip` | EdgeTX: `WIDGETS/OmniDeck/audio/Aria`, `audio/Guy`. Not needed with the `_full` zip. |
| `OmniDeck_Voice_Ava_Ethos.zip`, `_Liam_`, `_Ryan_` (and `_EdgeTX.zip`) | More English voices: Ava (US), Liam (Canada), Ryan (UK). Pick one under **Voice**. |
| `OmniDeck_Voice_ArIt_Ethos.zip`, `OmniDeck_Voice_ArIt_EdgeTX.zip` | Italian voice. |

**No SD card?** On radios that keep everything on built-in storage, the same folders go on the radio's internal drive: the one that already holds `scripts` (Ethos) or `WIDGETS` (EdgeTX). Wherever this guide says "card", read that drive. Put map tiles on the same drive as OmniDeck, and check the free space first: a satellite tile set can run to hundreds of MB.

### Ethos

Two ways in: Ethos Suite, or copying the files yourself. Both end with the same `scripts/omnideck/` folder.

**With Ethos Suite** (`OmniDeck_Ethos_Suite_1.1.1.zip`)

1. Connect the radio by USB and start **Ethos Suite**.
2. Open **Lua Library › Install from local .zip** and pick `OmniDeck_Ethos_Suite_1.1.1.zip`. The Suite installs OmniDeck to `scripts/omnideck/` on the radio's SD card or internal storage, whichever the radio uses.
3. Disconnect and restart the radio, then carry on from step 4 below.

The Suite zip carries the `ethos_lua_manifest.json` that current Ethos Suite versions ask for ("No ethos_lua_manifest.json found at zip root" with older OmniDeck Suite zips); older Suites install it too.

If `scripts/omnideck/missions/` isn't there afterwards, make it for your ArduPilot `.waypoints` files; the `logs` folder appears with the first flight log. Map tiles are never in a package; copy them as in [Map tiles](#map-tiles).

**By hand** (`OmniDeck_Ethos_1.1.1_full.zip`, or `_update.zip` to update)

1. Connect the radio by USB and choose the SD card, or use a card reader.
2. Copy the `scripts` folder from the package to the **root** of the card. You should end up with:

   ```
   scripts/omnideck/
   ├── main.lua      loader: picks x18/ or x20/ by screen width
   ├── x20/          the code for 800 x 480 screens
   ├── x18/          the code for 480 x 320 and smaller
   ├── audio/        voice packs (separate download)
   ├── tones/        message beeps
   ├── logos/        panel logos; add your own PNG here
   ├── missions/     ArduPilot .waypoints files
   ├── logs/         one text file per flight
   ├── params_starter.txt the start of your own PARAMS list (Params page = User)
   └── params_example.txt every built-in list, to copy rows from
   ```
3. Eject the card and restart the radio.
4. Add **OmniDeck** to a screen with a **full-screen** layout. In a smaller slot it shows only the minimap.
5. Long-press the widget and choose **Configure widget** for the [settings](#settings).

**Updating:** see [Updating](#updating): copy the new files over the old ones, then delete the old `.luac` files.

### EdgeTX

1. Connect the radio by USB and pick **USB Storage (SD)**, or use a card reader.
2. Copy the `WIDGETS` and `SCRIPTS` folders to the **root** of the card:

   ```
   WIDGETS/OmniDeck/
   ├── main.lua  etx.lua  ui.lua  hud.lua  map.lua ...
   ├── params.lua  plist.lua  medit.lua   PARAMS page and mission editor
   ├── cplist.lua  rplist.lua  px4clist.lua  px4plist.lua   copter, rover and PX4 lists
   ├── audio/        voice packs (separate download)
   ├── fixed/        pre-drawn panel and HUD frames
   ├── tones/  logos/  missions/
   ├── logs/         one text file per flight
   ├── params_starter.txt the start of your own PARAMS list (Params page = User)
   └── params_example.txt every built-in list, to copy rows from
   SCRIPTS/TOOLS/
   ├── OmniDeck Setup.lua    the settings, per model
   └── OmniDeck Check.lua    load test that shows any error
   ```
3. Eject the card and restart the radio.
4. Add a screen with a **one-zone layout** (no top bar, no sliders, no trims) and pick OmniDeck for the zone, or an **App mode** layout with OmniDeck as its widget.
5. Bring OmniDeck to the front to change pages and zoom (see below): EdgeTX passes touch and keys to a widget only then.
6. Settings: **SYS › Tools › OmniDeck Setup**.

**Full screen or App mode:**

- **One-zone (full screen) layout:** long-press the widget and choose **Full screen**. Then tap the screen or press the scroll wheel's centre button (ENTER) to change pages. Long-press RTN to leave full screen. [Video](https://youtu.be/EEuMdyWKpXo)
- **App mode layout**: press and hold the widget screen. The EdgeTX button in the corner goes away, and a screen tap or the scroll wheel's centre button changes pages. To get back to the EdgeTX menus, hold RTN until the EdgeTX button appears again. [Video](https://youtu.be/JLlAgr9WBSo)
- Not in front, a one-zone screen still shows the full display (a small zone only the minimap), and a [page switch](#changing-pages) still turns the pages.

**Updating:** see [Updating](#updating): copy the new files over the old ones and restart the radio. From 1.1.1 OmniDeck deletes the old `.luac` files itself.

**Not in the widget list?** Run **SYS › Tools › OmniDeck Check**: it loads the widget the way EdgeTX does and shows the exact error.

### Updating

Use the `_update` zip, not the `_full` zip (Ethos Suite: the newer Suite zip). Coming from 1.0.x, also extract the voice zip for your radio (`OmniDeck_Voice_Ethos.zip` or `OmniDeck_Voice_EdgeTX.zip`), as the call-outs added in 1.1.0 need its voices. The radios keep a compiled copy (`.luac`) of each Lua file. On Ethos, **delete those after every update**, or the radio can go on running the old code, or a mix of old and new. On EdgeTX, OmniDeck 1.1.1 and later deletes them itself.

**Ethos, by hand**

1. Connect the radio by USB and choose the SD card, or use a card reader.
2. Copy the `scripts` folder from the zip to the **root** of the card, replacing the files already there.
3. Delete every `.luac` file in `scripts/omnideck/` and in its `x20/` and `x18/` folders (for example `scripts/omnideck/main.luac`).
4. Eject the card and restart the radio.

**Ethos Suite:** install the newer Suite zip, then do step 3 above with the radio connected.

**EdgeTX**

1. Connect the radio by USB and pick **USB Storage (SD)**, or use a card reader.
2. Copy the `WIDGETS` and `SCRIPTS` folders from the zip to the **root** of the card, replacing the files already there.
3. Eject the card and restart the radio. That's all: at the first start of a new version OmniDeck deletes the radio's old compiled copies (`.luac`) itself, and EdgeTX compiles the new files (EdgeTX 2.9 or later). This works when updating from 1.1.0 or older too. If OmniDeck shows **OmniDeck updated: restart the radio**, or reacts slowly to taps after the update, restart it once more.
4. Check the version in **SYS › Tools › OmniDeck Setup**. Only if it still shows the old version: delete every `.luac` file in `WIDGETS/OmniDeck/`, and `OmniDeck Setup.luac` and `OmniDeck Check.luac` in `SCRIPTS/TOOLS/`, once, then restart.

**What stays:** your settings (Ethos: in the model; EdgeTX: `WIDGETS/OmniDeck/<model name>.cfg`), the voice packs in `audio/`, missions, flight logs, your logos and your `params.txt` (the packages carry only `params_starter.txt`, since 1.1.0: don't copy an older zip over it).

**A Lua error right after an update** (such as `ERROR in create(): ... attempt to index a nil value`) means a `.luac` file was left, or one was compiled while files were still being copied: delete the `.luac` files again and restart. On EdgeTX with 1.1.1 or later this should not happen; if it does, delete them by hand once.

**From a 1.1.0 test build with the LR layout:** LR is gone (a model set to it now shows LRS). Its file can go: `x20/layout4.lua` and `x18/layout4.lua` on Ethos; `WIDGETS/OmniDeck/layout4.lua` and `fixed/l4_*.png` on EdgeTX.

**Ethos from test 41 or older:** also delete the old loose `.lua` files in `scripts/omnideck/` (audio, hud, map, mission, mspclient, summary, telem, tiles, ui) but keep the new `main.lua` and the folders. `lastpos.txt` is no longer used.

## Flight controller setup

What reaches the radio decides what OmniDeck can show. Six ways in:

- **FrSky passthrough** (ArduPilot over CRSF, S.Port or F.Port, and mLRS): the telemetry Yaapu reads. Everything on the main page, map and messages.
- **CRSF telemetry** (INAV, Betaflight and PX4 over ELRS or Crossfire): the radio's own sensors. No status messages.
- **MAVlite over CRSF** (ArduPilot with Stratos firmware; S.Port / F.Port on any ArduPilot): parameters and the TOOLS page, carried inside the passthrough link.
- **The OmniDeck script** (stock ArduPilot 4.7+ over ELRS or Crossfire): parameters, missions and part of TOOLS through ArduPilot's CRSF menu ([setup](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script)).
- **MSP over CRSF** (INAV, Betaflight): PARAMS, TOOLS and INAV mission download.
- **MAVLink through the mLRS bridge** (mLRS Tx Ser Port = **cbridge**): real MAVLink to the radio. PARAMS and missions on ArduPilot and PX4, PX4's mode names, Return type.

| Flight controller | Link | Setting | Telemetry | PARAMS, TOOLS, missions |
|---|---|---|---|---|
| ArduPilot | CRSF (ELRS, Crossfire) | `RC_OPTIONS` bit 8, CRSF passthrough. With ELRS keep packet rate × telemetry ratio above about 30 telemetry frames a second. | Passthrough | MAVlite: needs [Stratos](#parameters-and-missions-what-you-need) |
| ArduPilot | S.Port | `SERIALn_PROTOCOL 10` | Passthrough | MAVlite |
| ArduPilot | F.Port (R9, Archer 2.4) | `SERIALn_PROTOCOL 23` | Passthrough | MAVlite |
| ArduPilot | mLRS | Tx module sends CRSF passthrough to the radio; **Tx Ser Port = cbridge** for parameters and missions. | Passthrough | MAVLink (cbridge) |
| INAV, Betaflight | CRSF (ELRS, Crossfire) | Normal CRSF telemetry. | CRSF sensors | MSP (INAV 9.1+; 7.0+ over mLRS mspX; Betaflight 4.5 / 2025.12 / 2026.6) |
| INAV | S.Port, F.Port | Serial RX, provider `FPORT` (F.Port), half-duplex ON, signal on the UART's TX pad. Turn on **Use Pitch & Roll sensors in telemetry** for the horizon. | S.Port sensors | MSP |
| INAV, Betaflight | mLRS or ELRS MAVLink mode | Receiver link as MAVLink (INAV: `MAVLINK` telemetry; Betaflight 2025.12+: `serialrx_provider` MAVLINK). | Passthrough (from MAVLink) | None: no MSP on these links |
| PX4 | mLRS | [Setup with mLRS](#setup-with-mlrs). | Passthrough + mode text | MAVLink (cbridge): PARAMS only |
| PX4 | CRSF (ELRS, Crossfire) | [Setup with ExpressLRS or Crossfire](#setup-with-expresslrs-or-crossfire). | CRSF sensors, limited | None |

- **INAV and Betaflight:** power the aircraft and run **Model › Telemetry › Discover new sensors** on the radio before using OmniDeck. After changing links, delete the old sensors and discover again.
- **ArduPilot ground speed next to airspeed** needs `FRSKY_OPTIONS` bit 0; otherwise only one of the two is sent.
- **Battery capacity:** ArduPilot sends `BATT_CAPACITY`. For INAV and Betaflight enter the pack size under **Battery mAh (INAV/BF only)**. The battery bar also needs a working current sensor.
- **INAV virtual pitot** sends an estimate as if it were airspeed. Set the pitot to NONE if you would rather see ground speed on the tape.
- **PARAMS page, mission download and mission editor:** see [what you need](#parameters-and-missions-what-you-need) for the firmware and link settings (Stratos v2.2.1 or later over CRSF; Tx Ser Port = cbridge on mLRS).

### Link settings on the transmitter

| Link | Setting |
|---|---|
| ELRS | Telemetry ratio **1:8 or more often** (1:4, 1:2). |
| TBS Crossfire | **Dynamic** or **150 Hz forced**. At 50 Hz the telemetry runs seconds late with any flight controller, and Dynamic drops to 50 Hz far out ([why](#ardupilot-over-tbs-crossfire-at-50-hz)). |
| mLRS, F.Port | The defaults work. |

### mLRS versions

| What | mLRS on the Tx module | Receiver |
|---|---|---|
| ArduPilot: PARAMS and missions (Tx Ser Port = cbridge) | 1.4.04 or later | one the Tx binds to |
| PX4: PARAMS (Tx Ser Port = cbridge) | 1.4.04 or later | one the Tx binds to |
| PX4: flight mode names in the top bar | 1.5.01 or later ([PX4 flight modes](#flight-modes)) | one the Tx binds to |
| INAV over MSP: Rx Ser Link Mode = **mspX**, Tx Ser Port = **cbridge** | **1.5.01 or later** | 1.5.00 is fine |
| Betaflight over MAVLink: a vertical speed that follows a climb in about 1 s (discover the sensors again) | 1.5 or later | one the Tx binds to |

- **mLRS 1.5.01** is a pre-release on the [mLRS releases page](https://github.com/olliw42/mLRS/releases) (2026-11-29 or later). It has MSP over the CRSF bridge ([mLRS#560](https://github.com/olliw42/mLRS/pull/560)); 1.5.00, also as re-released, doesn't. Only the Tx module needs it: a 1.5.01 Tx binds a 1.5.00 receiver.
- **The symptom on 1.5.00:** INAV with Tx Ser Port = cbridge gives **no telemetry at all** on the radio, because the 1.5.00 Tx turns MSP off on the bridge. Update the Tx to 1.5.01; until then a Tx Ser Port other than cbridge brings the telemetry back, without PARAMS.

## PX4

OmniDeck shows a PX4 aircraft over **mLRS**: the main page, map, messages, voice and the PARAMS page. mLRS turns PX4's MAVLink into the passthrough telemetry OmniDeck reads for ArduPilot, so the screens work as they do there. Telemetry tested with PX4 over mLRS 2.4 GHz on an X20S, and PX4 over ExpressLRS by a tester (with the limits [below](#setup-with-expresslrs-or-crossfire)); the PX4 PARAMS page tested over mLRS cbridge by a tester.

### Flight modes

The top bar and the voice use the names **QGroundControl** shows: Manual, Altitude, Position, Position Slow, Orbit, Hold, Mission, Return, Takeoff, Land, Follow Me, Precision Land, VTOL Takeoff, Guided Course, Acro, Offboard, Stabilized, Rattitude, Simple, Termination, Altitude Cruise; Descend and Parking (QGroundControl has no name for these) as PX4 calls them.

- **Needs mLRS Tx firmware from 2026-11-29 or later** (a pre-release at the time of writing). The mode reaches the radio only as mLRS's mode text, and the official mLRS 1.5 sends none for PX4: the top bar then stays on the mode-0 name (STABILIZE on a copter, MANUAL on a plane). QGroundControl is not affected, it reads PX4's own messages.
- OmniDeck takes the aircraft for a PX4 once that text has named a PX4 mode for 2 s. During the first 2 s after connecting the top bar can show the ArduPilot name.
- **Fixed wing:** the same names as for every vehicle, as QGroundControl shows them: Position and Hold (Orbit and Altitude Cruise are modes of their own).
- The voice says each mode ("Position flight mode", "Return flight mode" ...), and PX4 messages worth hearing: takeoff and landing detected, failsafe, low / critical / emergency battery, ground station link lost and regained, arming denied, preflight check failed, pilot took over, mission complete, no valid mission, mode change failed, terrain collision risk.

#### Return and its type

![PX4 in Return, RTL_TYPE 0](docs/screens/px4_return.png)

Where PX4's Return mode goes depends on its `RTL_TYPE` ([PX4 Return mode](https://docs.px4.io/main/en/flight_modes/return)). OmniDeck reads it over mLRS cbridge when the PX4 connects and each time Return starts, and the top bar shows it:

| `RTL_TYPE` | Top bar | Goes to |
|---|---|---|
| 0 | Return Home | Home or the closest rally point (the multicopter default) |
| 1 | Return Land | Mission landing or the closest rally point (the fixed-wing and VTOL default) |
| 2 | Return Path | Along the mission path: to the mission landing, else home by the reversed mission |
| 3 | Return Near | The closest of home, mission landing start or rally point |
| 4 | Return Short | Mission landing or home by the reversed mission, whichever has fewer waypoints |
| 5 | Return Rally | The closest rally point only (newer PX4) |
| 6 | Return Batt | Home first if the battery allows, else the closest rally point (newer PX4) |

- It shows the setting, not the point PX4 picks: with types 0, 1, 3 and 4 PX4 chooses at the moment Return starts, and doesn't send that choice.
- Without mLRS cbridge (or until the answer arrives) the top bar shows plain **Return**. QGroundControl shows "Return", or "Safe Recovery" with a PX4 that announces MAVLink standard modes: the same mode.
- The voice says "Return flight mode" for every type.

### Setup with mLRS

Wire the mLRS receiver's serial port to a TELEM port (TELEM1 is easiest: PX4 already runs MAVLink there) and its SBUS output to RC IN.

| PX4 parameter | Value | Why |
|---|---|---|
| `MAV_0_CONFIG` | 101 (TELEM 1) | The default. On TELEM 2 use `MAV_1_CONFIG` = 102 and the `MAV_1_` / `SER_TEL2_` parameters instead |
| `MAV_0_MODE` | 0 (Normal) | The full stream: heartbeat, attitude, GPS, battery, messages |
| `MAV_0_RATE` | 50 Hz: 2000 · 31 Hz: 1200 · 19 Hz: 700 (bytes/s) | About half the link, so parameter answers have room |
| `MAV_0_RADIO_CTL` | 1 (Enabled) | PX4 slows down when the radio's buffer fills |
| `SER_TEL1_BAUD` | 57600 (FLRC: 115200) | The same as mLRS **Rx Ser Baudrate** |
| `RC_INPUT_PROTO` | -1 (Auto) | Finds the SBUS on RC IN |

Reboot PX4 after changing them. In the mLRS Lua script:

- **Rx Ser Link Mode** = mavlink or mavlinkX, **Rx Out Mode** = sbus, **Rx Ser Baudrate** = as PX4.
- **Rx Snd RadioStat** = **meth_b**: mLRS's flow-control method for PX4 (`ardu_1` is ArduPilot's).
- **Tx Ser Port** = **cbridge**: needed for the PARAMS page ([what you need](#parameters-and-missions-what-you-need)).

### Setup with ExpressLRS or Crossfire

PX4 reads CRSF on a full UART, not on RC IN: set `RC_CRSF_PRT_CFG` to that port (for example 102, TELEM 2; PX4 sets 420000 baud itself), `RC_CRSF_TEL_EN` = 1 for telemetry, and no MAVLink instance on the same port. OmniDeck then shows PX4's own CRSF telemetry: attitude, GPS, battery, altitude, link, and the flight mode. It knows a PX4 from its mode names and uses PX4's voice. PX4 sends less over CRSF than over mLRS, and nothing on the radio can fill the gaps:

- **No armed state.** PX4's CRSF telemetry never says armed or disarmed, so the top bar shows neither (it used to read ARMED from the start). What follows from arming doesn't happen either: no flight summary on disarm, no armed / disarmed call-outs, no battery call-outs, and home is the first good GPS fix.
- **One name for several modes.** PX4 sends **Auto** for Hold, Takeoff, Land, Follow Me, Precision Land and Descend, and **Unknown** for Position Slow, Orbit and VTOL Takeoff (a fixed wing's Position comes as **Cruise**). OmniDeck shows and says what arrives ("Unknown" is silent).
- **No messages, no PARAMS, no TOOLS:** those need MAVLink, which only mLRS cbridge brings to the radio. For the full picture use mLRS ([Setup with mLRS](#setup-with-mlrs)).

### PX4 parameters

| | | |
|---|---|---|
| ![PX4 copter, FLIGHT group](docs/screens/params_px4.png) | ![PX4 option row in the editor](docs/screens/params_px4_option.png) | ![PX4 VTOL groups](docs/screens/params_px4_vtol.png) |
| PX4 copter, FLIGHT group, in Position. | An option row (`NAV_RCL_ACT`) by name. | A VTOL: the plane groups, then the hover groups as MC .... |

The PARAMS page reads and sets PX4 parameters through the mLRS bridge (Tx Ser Port = cbridge), from built-in lists made from the PX4 1.17 parameter reference. The list follows the vehicle type PX4 reports: a multicopter gets the copter list, a fixed wing the plane list, a VTOL the plane list followed by the copter groups it doesn't have yet (named MC FLIGHT, MC TKO/LAND, ...). On Ethos, the PX4 code and lists are loaded only when a PX4 is connected, so other aircraft use no extra memory.

**Copter (40)**

| Group | Parameters |
|---|---|
| FLIGHT | `MPC_XY_VEL_MAX`, `MPC_XY_CRUISE`, `MPC_Z_VEL_MAX_UP`, `MPC_Z_VEL_MAX_DN`, `MPC_TILTMAX_AIR`, `MPC_MAN_TILT_MAX`, `MPC_MAN_Y_MAX`, `MPC_THR_HOVER` |
| TKO/LAND | `MIS_TAKEOFF_ALT`, `MPC_TKO_SPEED`, `MPC_LAND_SPEED`, `MPC_LAND_ALT1`, `MPC_LAND_ALT2`, `COM_DISARM_LAND` |
| RETURN | `RTL_RETURN_ALT`, `RTL_DESCEND_ALT`, `RTL_LAND_DELAY`, `RTL_TYPE` |
| FAILSAFE | `COM_RC_LOSS_T`, `NAV_RCL_ACT`, `COM_DL_LOSS_T`, `NAV_DLL_ACT`, `COM_LOW_BAT_ACT`, `GF_ACTION`, `GF_MAX_HOR_DIST`, `GF_MAX_VER_DIST` |
| BATTERY | `BAT_LOW_THR`, `BAT_CRIT_THR`, `BAT_EMERGEN_THR` |
| RATE PID | `MC_ROLLRATE_P`, `MC_ROLLRATE_I`, `MC_ROLLRATE_D`, `MC_PITCHRATE_P`, `MC_PITCHRATE_I`, `MC_PITCHRATE_D`, `MC_YAWRATE_P`, `MC_YAWRATE_I` |
| ATTITUDE | `MC_ROLL_P`, `MC_PITCH_P`, `MC_YAW_P` |

**Plane (46)**

| Group | Parameters |
|---|---|
| FLIGHT | `FW_AIRSPD_STALL`, `FW_AIRSPD_MIN`, `FW_AIRSPD_TRIM`, `FW_AIRSPD_MAX`, `FW_R_LIM`, `FW_P_LIM_MAX`, `FW_P_LIM_MIN`, `FW_THR_MIN`, `FW_THR_TRIM`, `FW_THR_MAX` |
| TECS | `FW_T_CLMB_MAX`, `FW_T_SINK_MIN`, `FW_T_SINK_MAX`, `FW_T_SPDWEIGHT` |
| LAUNCH | `FW_LAUN_DETCN_ON`, `FW_LAUN_AC_THLD`, `FW_LAUN_MOT_DEL`, `MIS_TAKEOFF_ALT` |
| LANDING | `FW_LND_ANG`, `FW_LND_FLALT`, `FW_LND_AIRSPD` |
| RETURN | `RTL_RETURN_ALT`, `RTL_DESCEND_ALT`, `RTL_TYPE`, `NAV_LOITER_RAD` |
| FAILSAFE | `COM_RC_LOSS_T`, `NAV_RCL_ACT`, `COM_DL_LOSS_T`, `NAV_DLL_ACT`, `COM_LOW_BAT_ACT`, `GF_ACTION`, `GF_MAX_HOR_DIST`, `GF_MAX_VER_DIST` |
| BATTERY | `BAT_LOW_THR`, `BAT_CRIT_THR`, `BAT_EMERGEN_THR` |
| RATE PID | `FW_RR_P`, `FW_RR_I`, `FW_RR_FF`, `FW_PR_P`, `FW_PR_I`, `FW_PR_FF`, `FW_YR_P`, `FW_YR_FF` |
| ATTITUDE | `FW_R_TC`, `FW_P_TC` |

- Option rows show PX4's names ("Return", "Land"); PX4's values have gaps (no 4 for RC loss), and the editor steps through the real ones.
- A save is sent as the parameter's own type (whole number or decimal, as PX4 reported it) and read back. PX4 checks no ranges itself, so the rows keep to the reference's limits.
- In flight with **Gains and trim**: the RATE PID and ATTITUDE groups.
- Your own PX4 list: `@px4_copter` and `@px4_plane` parts in [`params.txt`](#your-own-list-paramstxt-params-page--user); options there as `value:name` pairs (`1:Hold,2:Return,3:Land`).

## Main page and HUD

### Main page layouts

Setting **Main page layout**, saved per model: **OG**, **Neo**, **Blitz** or **LRS** (the default from 1.1.1; it was OG). The top bar and the message line are the same in all four.

| OG | Neo |
|---|---|
| ![OG layout](docs/screens/main.png) | ![Neo layout](docs/screens/main_neo.png) |
| **Blitz** | **LRS** |
| ![Blitz layout](docs/screens/main_blitz.png) | ![LRS layout](docs/screens/main_lrs.png) |

- **OG**: the main page of 1.0.x, unchanged. The callouts below are on OG.
- **Neo** (new in 1.1.0): the HUD a little narrower and shorter, with HOME (and TOT) and FLIGHT TIME in a row under it; a smaller top-right panel and six taller data blocks with bigger figures, for reading outdoors.
- **Blitz** (new in 1.1.0): no top-right panel. Four columns: **LINK** (LQ and RSSI as bars), the HUD with **AS** and **GS** as bars under it, **FLIGHT** (flight time, ALT with VS, HOME with TOT, efficiency) and **battery** (average cell or pack voltage, capacity LEFT and CURR as bars, mAh used and the pack voltage). A red line on a bar marks the flight's highest current and speeds, and its lowest cell voltage.
- **LRS** (the default; new in 1.1.0), a big horizon with numbers around it, for reading at a glance. The layout is [MomoBrut](https://github.com/MomoBrut)'s: his design, and his many ideas and rounds of testing shaped it. On the HUD, the OG speed ladder and the altitude tape (**AGL**, the height above home), with the speed and the altitude in their pointers. Under the speed pointer **GS** (ground speed, when the pointer shows airspeed) and **WS** (wind speed with an arrow for the direction, ArduPilot only); WS always sits at the bottom, level with **V**, so it stays put whether or not the GS box shows. Under the altitude pointer **M** (MSL, the altitude above sea level; [on INAV and Betaflight](#altitude-on-inav-and-betaflight)); **V** (vertical speed) at the bottom; the top-right panel beside it. Under the HUD three columns: **RSSI**, **LQ** and **PWR** (the power the transmitter sends at); **HOME**, **DIST** (flown this flight) and **REM**; **CURR**, **EFF** and **TIME** (flight time). The position panel (right, under the minimap) starts with a white **house** icon and a blue **home arrow** that points to home against the aircraft's nose (straight up: home is ahead), with **LAT** and **LON** between them and the numbers. The house marks the arrow as the way home; it is drawn as soon as there is room for it (it is left out on a very small screen), the arrow only once there is a home position and a heading. The last panel starts with the **GPS position** (LAT and LON), then two bars: the battery (pack voltage with the average cell under it, or the other way round with **Battery block shows** = Average cell) and the capacity (the mAh left with the percent under it, or with **Capacity shows (LRS)** = % the percent with the mAh under it; without a capacity, the mAh used). Units sit under the labels. There is no throttle or RPM block on LRS. Times past 99 minutes show as `123:45`, a size smaller. The figures are the same size on Ethos and EdgeTX for the same screen size. On EdgeTX the panels are a pre-drawn picture for 480 x 272, 480 x 320 (TX15) and 800 x 480; other sizes draw them live.
- **REM** on LRS is the flight time left before you must turn home to land with the reserve still in the pack (**REM reserve (LRS)**, 20 % of the pack by default). OmniDeck takes the mAh used per second since arming and, with a GPS home, takes off the time to fly home at this flight's average ground speed. It reads `--:--` until it has an estimate: armed, 30 s of flight time, a battery capacity (ArduPilot's `BATT_CAPACITY`, or **Battery capacity** in the settings for INAV and Betaflight) and the mAh used. Amber under 2 minutes, red at 0. INAV and Betaflight over S.Port / F.Port read `--:--` (their fuel reading there may be a percent, not mAh). It is an estimate: it assumes the rest of the flight burns as the flight so far did.

| | | |
|---|---|---|
| ![Neo on the X18](docs/screens/main_neo_x18.png) | ![Blitz on the X18](docs/screens/main_blitz_x18.png) | ![LRS on the X18](docs/screens/main_lrs_x18.png) |
| Neo on the X18 (480 x 320), with the OmniDeck logo panel. | Blitz on the X18. | LRS on the X18, with the OmniDeck logo panel. |

The EdgeTX look is in [On EdgeTX](#on-edgetx).

### RPM in the throttle block

Setting **Throttle block shows**: **Throttle** (the default, as before) or **RPM**, for the THR block of Neo and OG (LRS has no throttle block). With RPM the block reads **RPM** with the motor speed, the throttle percent as its small line (THR 55%), and keeps the throttle bar.

![The throttle block showing RPM](docs/screens/main_rpm.png)

- The RPM comes from ArduPilot's passthrough telemetry, which carries **RPM1** and **RPM2**. With both, OmniDeck shows their average; a sensor that reads 0 counts as missing, so a single sensor shows alone. With no RPM for 5 s the block reads `--`.
- More motors: set ArduPilot's `RPM1_TYPE` to 5 (ESC telemetry) and `RPM1_ESC_MASK` to the motors' outputs. ArduPilot averages them into RPM1.
- INAV, Betaflight and PX4 send no RPM here: keep Throttle.

### Callouts

Yellow pins mark the top bar and the HUD, blue pins the top-right panel and the data blocks. The layout here is OG; Neo and Blitz show the same items in other places.

![Main page with numbered callouts](docs/screens/main_annotated.png)

**Top bar**

| | |
|---|---|
| 1 | **Flight mode** as the flight controller names it (FBWA, AUTO, RTL, ANGL, ACRO, AIR...). Spoken on each change. Betaflight 4.5 and older send STAB for angle mode over ExpressLRS / Crossfire: OmniDeck asks for the firmware version and then shows ANGL, as on newer versions. ArduPilot keeps its STAB. |
| 2 | **Arm state:** ARMED in red, DISARMED in grey. **NO TELEMETRY** replaces both when the link drops. |
| 3 | **Model name** from the radio. |
| 4 | **Radio battery** (TX voltage). |
| 5 | **GPS fix and satellites**, e.g. 3D 14. Green with a 3D fix. ArduPilot's telemetry carries at most 15: over Crossfire or ELRS the real count comes from the Crossfire GPS sensor, over S.Port or F.Port it shows 15+. |
| 6 | **Link quality and RSSI** from the receiver. |

**HUD**

| | |
|---|---|
| 7 | **Heading box and compass strip:** heading in degrees, with N, NE, E... on the strip above it. Betaflight: see [Heading on Betaflight](#heading-on-betaflight). |
| 8 | **Roll scale and pointer:** ticks around the top of the horizon; the yellow pointer shows the bank angle. |
| 9 | **Home marker H:** where home is relative to the nose. The strip's full width is ±90°; past that the H parks at the end on home's side (turn that way), and it hides only when home is within 5° of the tail. |
| 10 | **Speed unit** for the speed tape (km/h, m/s, kn or mph). The altitude tape on the right has its own (m or ft). |
| 11 | **Speed tape:** airspeed when the aircraft sends it. With no airspeed (no pitot, Betaflight) it shows ground speed. |
| 12 | **Speed value box:** black for airspeed, green when the tape is showing ground speed. |
| 13 | **GS box:** ground speed under the airspeed box, when both are available. |
| 14 | **Altitude tape and value box:** altitude above home. |
| 15 | **Pitch ladder:** a line every 10°, short marks at 5°. |
| 16 | **Aircraft symbol:** the yellow wings and dot; the horizon moves around it. |
| 17 | **Vertical speed bar** on the HUD's right edge: green climbing, red sinking, with a thin white frame, full at ±5 m/s. |
| 18 | **Sky and ground.** While disarmed the arming state shows here, under the aircraft symbol. |
| 19 | **Latest status message** in the bottom bar, coloured by severity. |

The vertical speed bar (17), here on LRS:

| Climbing | Sinking |
|---|---|
| ![Climbing at 3.5 m/s: green bar](docs/screens/main_vspeed_climb.png) | ![Sinking at 3.5 m/s: red bar](docs/screens/main_vspeed_sink.png) |

**Top-right panel and data blocks**

| | |
|---|---|
| A | **Top-right panel**, by default the minimap: range rings, aircraft, home and (on Ethos) trail and mission. |
| B | **Home badge:** the H in a blue-framed box. When home is off the minimap it sits on the edge with the distance to home. |
| C | **HOME:** distance to home. The small TOT note is the total distance flown. |
| D | **FLIGHT TIME:** white while the clock runs. After a disarm the last flight's time stays, dimmed, until the next arming. |
| E | **ALT:** altitude now. |
| F | **AS / GS:** airspeed and ground speed now. GS alone when there is no airspeed. |
| G | **Battery:** capacity left as a bar, voltage on top. Green, amber below 30 %, red below 15 % or on a battery failsafe. |
| H | **USED:** mAh drawn from the pack. |
| I | **CURR:** current now, with the flight's maximum. |
| J | **THR:** throttle with a bar, and the live efficiency in the corner. |

### Top-right panel choices

Setting **Main page top-right panel** (Ethos) or **Top-right panel** (EdgeTX Setup):

| Choice | What it shows |
|---|---|
| Minimap | The default. Range rings, aircraft, home badge; trail and mission on Ethos. |
| Home arrow | The OmniDeck logo before arming, then a large arrow pointing home. Up means home is straight ahead. |
| Radar | Home and aircraft on a radar disc, in the style of iNav LuaTelemetry. |
| OmniDeck logo | The logo only. |
| Logo file (Ethos) · Stratos logo (EdgeTX) | On Ethos, any PNG in `scripts/omnideck/logos/`, picked under **Logo file**. |

| | |
|---|---|
| ![Home arrow panel](docs/screens/main_homearrow.png) | ![X18 with the logo panel](docs/screens/main_x18.png) |
| Home arrow panel: home is about 20° to the right. | X18 (480 x 320) with the OmniDeck logo panel. |

### Arming states

| | |
|---|---|
| ![Not ready to arm](docs/screens/main_disarmed.png) | ![Ready to arm](docs/screens/main_ready.png) |
| NOT READY TO ARM, with the PreArm reason in the bottom bar. | READY TO ARM. The dimmed 00:20 is the last flight's time. |

The box, and the "ready to arm" voice, show only where the flight controller tells it: INAV over every link except MAVLink, and Betaflight 2025.12 or later over ExpressLRS / Crossfire. They stay off for INAV, Betaflight and PX4 over MAVLink, and for Betaflight 4.5 and older, whose text can say ready while arming is blocked. "Arming disabled" messages still show on the message line.

ArduPilot sends no such flag either, so OmniDeck works it out: NOT READY holds for 40 s after a PreArm or critical message, and while a fitted GPS has no 3D fix, the EKF reports a problem or a failsafe is active. READY needs 40 s disarmed with none of these. Until then it shows CHECKING ARMING. The flight controller still has the last word.

### INAV and Betaflight

![INAV in ANGLE mode](docs/screens/main_inav.png)

INAV in ANGL mode with no pitot: the speed box is green because the tape shows ground speed, and the AS / GS block shows GS alone. THR is the radio's throttle stick.

#### Altitude on INAV and Betaflight

The altitude tape and **ALT** show the height above the arming point (Betaflight) or home (INAV). **M** on the LRS layout is the altitude above sea level, once there is a 3D fix:

| | Disarmed | Armed |
|---|---|---|
| **Betaflight**, ExpressLRS / Crossfire | ALT 0, M = the GPS altitude | M = the ground's altitude + ALT |
| **Betaflight**, mLRS MAVLink / mavlinkX (Tx Ser Port = cbridge) | the same | the same |
| **INAV**, ExpressLRS / Crossfire / mLRS mspX (Tx Ser Port = cbridge) | M = INAV's GPS altitude, asked once it has a 3D fix | M = the ground's altitude + the height |

- The ground's altitude is the last GPS altitude before arming, so M doesn't jump at the arm. A GPS altitude can be 5 to 10 m off.
- Betaflight 4.3 never sends the altitude above sea level: M isn't right there, ALT is. In flight ALT is the flight controller's own height. Betaflight 2026.6 or later over ExpressLRS / Crossfire sends only the GPS altitude: there ALT and M also follow the GPS altitude's wander.
- **Betaflight 4.5 and older over ExpressLRS / Crossfire:** ALT and the vertical speed need Betaflight's GPS feature on (`feature GPS` in the CLI), as these versions send the height only together with the GPS data. With a barometer no GPS fix is needed. The height comes in whole metres and never below 0. Betaflight 2025.12 and later send the barometer's height without the GPS feature too.
- **Betaflight over ExpressLRS / Crossfire, armed without a 3D fix:** ALT comes from the barometer and M stays off until there is a fix (up to Betaflight 2025.12: until the next arming with a fix). On a board without a barometer, ALT starts at the first fix (up to Betaflight 2025.12 it stays at 0 until the next arming with a fix). If the fix is lost in flight, ALT goes on with the barometer.
- **Betaflight over mLRS:** M moves in 1 m steps when the radio has the **GPS alt** sensor (EdgeTX: **GAlt**). Without it, in 10 m steps from 100 m above sea level: discover the sensors again with a GPS fix.
- **Betaflight over mLRS without a GPS module:** ALT and the vertical speed come through Tx Ser Port = cbridge. Without cbridge there is no ALT, as mLRS takes it from a message Betaflight sends only with a GPS module.
- For about the first second after arming Betaflight, the vertical speed stays at 0 on purpose where OmniDeck works it out from the altitude. Over mLRS, ALT does too.
- **Betaflight up to 2025.12 over ExpressLRS / Crossfire, at the disarm:** ALT can show the altitude above sea level for a moment. **MAX ALT** in the flight summary leaves that reading out on fields 15 m or more above the sea.

#### Heading on Betaflight

Over ExpressLRS / Crossfire OmniDeck shows the quad's own heading (the radio's **Yaw** sensor), as it does over mLRS. Before 1.1.1 it was the GPS course, which means nothing without a fix or while hovering. If the radio has no Yaw sensor, OmniDeck still uses the GPS course: discover the sensors again.

- **With a compass:** Betaflight has to use it for its heading. Calibrate it, then in the CLI: Betaflight 2026.6 `set trust_mag = ON` (off by default); Betaflight 4.5 and 2025.12 `set gps_rescue_use_mag = ON` (on by default). Then `save`. Both settings also change what Betaflight itself flies by, for example in GPS Rescue.
- **Without a compass:** the heading starts at 0 when the quad is powered, whichever way it points, and lines up with the GPS course once it flies forward with a fix.

## Changing pages

Tap the screen or press ENTER for the next page, RTN for the page before (EdgeTX: a short press; a long one leaves full screen). On PARAMS and TOOLS, RTN first steps back out of a group or a choice, then turns the page ([keys](#keys-and-touch)). The wheel zooms the map and scrolls the messages. On EdgeTX this works in full screen.

A **Page switch** turns the pages with a switch on the radio, also when OmniDeck is not full screen: on Ethos in the widget settings, on EdgeTX in OmniDeck Setup. **Page switch action** picks how:

- **Up previous, down next:** for a 3-position switch. Flip up = one page back, flip down = one page on, the middle does nothing and the page stays. The default on Ethos.
- **Next page (flip up / press):** one page on with each flip, or each press of a momentary switch such as SH. The default on EdgeTX.
- **Position picks page:** a 3-position switch, up = Main, middle = Map, down = Messages.

| Page | In the cycle |
|---|---|
| Main | Always. |
| Map | Always. |
| Messages | Setting **Messages page**: Auto (the default), On or Off. Auto = in the cycle when messages arrive: ArduPilot, PX4 over mLRS, and INAV or Betaflight over MAVLink (mLRS, ELRS MAVLink mode). Not for INAV, Betaflight or PX4 over CRSF, S.Port or F.Port, which send none. |
| Flight stats | Setting **Flight stats page**, Off by default. On: always in the cycle, live during the flight. |
| Sensor check | Setting **Sensor check page**, Off by default. Turn it on when you report a problem. |
| TOOLS | Setting **Tools page**, Off by default. ArduPilot, INAV and Betaflight; right before PARAMS. See [TOOLS page](#tools-page). With a PX4 the page says "No tools for PX4" (calibrate in QGroundControl). |
| PARAMS | Setting **Params page**, Off by default. ArduPilot, PX4 (over mLRS cbridge), INAV 9.1+ (7.0+ over mLRS mspX) and Betaflight 4.5 / 2025.12 / 2026.6. ENTER and the wheel work inside the page; RTN leaves it (see [keys](#keys-and-touch)). A PX4 over ELRS or Crossfire gets a page saying it needs mLRS cbridge. |

**INAV or Betaflight over MAVLink** (mLRS, or ExpressLRS in MAVLink mode): TOOLS and PARAMS leave the cycle, because both need MSP and these links carry only MAVLink. Messages stay (Auto). Until the first message or heartbeat shows which flight controller it is, it looks like ArduPilot for a moment.

The **flight summary** opens by itself on disarm (if **Flight summary on disarm** is On and the aircraft was armed for at least 10 s) and goes back to the main page after 15 s. Tap or turn to another page to leave sooner.

## Map

![Map page](docs/screens/map.png)

- **Info box** (top left): distance to home, altitude, airspeed, the active waypoint and its distance, and the tile set with its zoom when tiles are on.
- **Wind** (top right): the blue arrow and its speed.
- **Range rings** with their distances. The map zooms itself; + and − or the wheel zoom by hand. A tap near a button or in the gap between them counts as that button; a tap elsewhere on the map changes page.
- **Trail** in yellow. The **H** badge marks home; off the map it waits on the edge with the distance.
- **Bottom bar:** the aircraft's latitude and longitude.
- **Map view** and **Map orientation** settings: aircraft-centred, home-centred or fixed, north up or heading up. A tiled map is always north up. **Home-centred** zooms out at once when the aircraft nears the edge, and back in one zoom at a time; with map tiles only 12 s after the last zoom step and once the aircraft is well inside the closer zoom, so the tiles aren't reloaded over and over. **Fixed** (as in Yaapu): the map stands still and the aircraft moves over it; within 15 % of an edge the map moves to a new centre a quarter screen ahead along the track. Always north up.
- **No GPS fix:** the map shows **NO GPS** when no GPS is detected, and **WAITING FOR GPS FIX** with the satellite count (minimap: **NO FIX**) until a 3D fix (ArduPilot) or 5 satellites (INAV, Betaflight), on a black box below the centre so the aircraft and home stay in view. Positions from before the fix are not used.
- **3D fix but no position:** the map shows **WAITING FOR POSITION** with the satellite count (minimap: **NO POSITION**). Over ExpressLRS / Crossfire the position comes in its own frame: if it stays, discover the radio's telemetry sensors again so the **GPS** sensor is there.
- **EDIT** (lower right, with **ArduPilot mission download** On and an ArduPilot flight controller): opens the [mission editor](#mission-editor) on EdgeTX colour radios and the Ethos X20 family. Not shown for Betaflight or INAV over mLRS MAVLink, or in ExpressLRS MAVLink mode: no mission can be sent there.

| | |
|---|---|
| ![Aircraft-centred map](docs/screens/map_aircraft.png) | ![Telemetry lost](docs/screens/telemetry_lost.png) |
| Aircraft-centred, north up, home off to the south. | Telemetry lost: red frame, NO TELEMETRY, last position kept. |
| ![Waiting for a GPS fix](docs/screens/map_nofix.png) | |
| No fix yet: WAITING FOR GPS FIX with the satellite count, below the centre. | |

## Messages

![Messages page](docs/screens/messages.png)

- ArduPilot status messages, newest at the bottom, each with how long ago it arrived. Errors in red, warnings in amber.
- The same message repeated shows once, with a count.
- The wheel scrolls back; the bar on the right shows where you are.
- **Message beep:** one blip for info, a double beep for a warning, a two-tone alarm for an error. A burst gives one beep.

## Flight summary and stats

![Flight summary](docs/screens/summary.png)

Flight time, distance flown, furthest from home, maximum altitude, ground speed and airspeed, mAh used, efficiency, lowest voltage, maximum current, lowest link quality, and link losses. With **Flight stats page** On the same page is in the cycle during the flight (FLIGHT TIME (NOW), figures so far), and says "No flight yet" before the first one.

**Flight logs:** at each disarm after at least 10 s armed, the flight is saved as its own text file, `<model>-<YYYY-MM-DD>-<HHMMSS>.txt`, whether or not the summary page is set to open. It holds the date and time, model, flight controller and link, the summary's figures, home, the last position and the last 10 messages. Ethos: `scripts/omnideck/logs/`. EdgeTX: `WIDGETS/OmniDeck/logs/`. The date and time come from the radio's clock: set it once in the radio's settings, or every log is dated 2000-01-01 (common on a TX16S).

## Sensor check

![Sensor check](docs/screens/sensor_check.png)

Each value, the radio sensor it comes from, and its reading. "not found" in red means the radio has no such sensor (here INAV with no pitot, so no airspeed, and a receiver with one antenna, so no RSSI2). The header shows the version, the link, whether passthrough is arriving, the flight controller with its firmware version (**fc INAV 9.1.0**) and the Lua time per update. Turn it on with **Sensor check page** and send a photo of it with any report. On a diversity receiver each antenna has a row (**rssi1**, **rssi2**), and over CRSF the main page shows the stronger of the two. The **baro** row is the radio's Altitude sensor (EdgeTX: Alt).

**The firmware version** shows for INAV and Betaflight over ExpressLRS, Crossfire, S.Port, F.Port and mLRS mspX, for ArduPilot over ExpressLRS, Crossfire and mLRS, and for Betaflight 2026.6 or later over mLRS MAVLink / mavlinkX. mLRS needs Tx Ser Port = cbridge. Without an answer only the name shows; **(MAVLink, no cbridge)** behind it means that setting is missing. Until Betaflight's first "Arming disabled" message, a missing cbridge can also show it as ArduPilot or INAV: switch the radio on before the quad, or check the setting.

When the rows don't all fit (smaller screens such as the TX16S MK2, or the extra S.Port and EdgeTX link lines in the header), the list scrolls under the header (a header line too wide for the screen goes on in the next row): turn the wheel, or drag up and down. A scrollbar at the right edge shows there is more. A tap still turns the page.

With ArduPilot and the PARAMS page or mission download On, the header also has a **Params:** line (messages sent, received and bad) and, once a mission is downloaded, **mission: N items**. Over mLRS (cbridge) two more lines: **mLRS bridge in** (bytes and frames a second, and frames EdgeTX had to drop) and **Param answers** (how many, average / longest / last answer time, asked again, n/a), with **lost %**, the share of the aircraft's MAVLink stream that never reached the radio. If "lost" stays above a few percent, lower the aircraft's stream rates. Include these lines in a report about the PARAMS page or the mission editor.

## TOOLS page

| | | |
|---|---|---|
| ![TOOLS on INAV, calibration in progress](docs/screens/tools_inav.png) | ![TOOLS on Betaflight](docs/screens/tools_betaflight.png) | ![TOOLS on ArduPilot](docs/screens/tools_ardupilot.png) |
| INAV: the accelerometer calibration counts its sides. | Betaflight: profiles, rate profiles and Acc trim. | ArduPilot over S.Port. |

One tap does what a stick command or a ground station button does, at the field and without a laptop. Turn it on with **Tools page** = On (Ethos: widget settings; EdgeTX: OmniDeck Setup). OmniDeck finds the flight controller by itself and shows its buttons. The page comes right before PARAMS.

| Flight controller | Buttons |
|---|---|
| INAV | Calibrate Acc / Mag, profile 1-3, battery profile 1-3, Save, Reboot |
| Betaflight | Calibrate Acc / Mag, PID profile 1-4, rate profile 1-4, Acc trim (pitch / roll, one step a tap, as the stick trims), Save, Reboot. Profile and trim changes are saved after the disarm |
| ArduPilot | Level, Accel (simple, model level), Gyro, Baro / airspeed zero, Compass with the nose pointing north (ArduPilot's "large vehicle" calibration, needs a GPS fix), Reboot |
| PX4 | None: calibrate in QGroundControl |

- **ArduPilot links:** stock ArduPilot over S.Port / F.Port: Baro and Reboot. Stock ArduPilot 4.7+ over ExpressLRS / Crossfire with the [OmniDeck script](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script): Baro, Compass and Reboot (Level, Accel and Gyro say "not in this firmware"). [ArduPlane Stratos](https://github.com/erwinquilloy/ardupilot) v2.3.1 or later: all of them, over S.Port / F.Port and ExpressLRS / Crossfire. mLRS with Tx Ser Port = cbridge: all of them on any ArduPilot.
- **INAV and Betaflight links:** the same as their PARAMS page, [listed here](#parameters-and-missions-what-you-need) (MSP). Not over MAVLink.
- **A tap anywhere but a button** turns to the next page, as on the other pages. With nothing picked, ENTER goes on to PARAMS and RTN back to the page before.
- **Locked while armed.** Reboot and Compass ask for a second tap. Once the flight controller restarts, the page closes to the main page (ArduPilot: about 1 s after the restart); a refused reboot stays, with the reason, and "no answer" means the flight controller didn't react.

**Calibration progress.** INAV and Betaflight don't say themselves when a calibration is done, so the page follows it:

- **INAV Acc** takes 6 sides, one tap each, starting with the flight controller's top up (within about 30°). The page counts them ("Acc 3/6 done. Next: nose down, left down, right down"), and says when INAV has saved the result, or that it failed and has to start again level. A tap on a side already taken, or with the model moving, says "nothing new taken". Once INAV is calibrated, only a tap with the top up starts a new set.
- **INAV Mag** counts the seconds of turning and shows the new offsets once INAV has saved them.
- **Betaflight:** "Acc calibrated and saved". Mag: saved, or "no movement within 15 s, nothing saved".
- **Mag** says "No compass found" when the flight controller has none, or its firmware was built without compass support (Betaflight `USE_MAG`, the MAG option of the online build), instead of sending it.

![TOOLS on a TX16S MK2](docs/screens/edgetx_tools.png)

TOOLS page credit: [Marcin J (jaroszmm)](https://github.com/jaroszmm).

## PARAMS page (parameter editor)

![PARAMS page on opening: nothing picked, NEXT > in the lower right](docs/screens/params.png)

Read and change flight controller settings from the radio at the field, without a laptop: ArduPilot (ArduPlane, ArduCopter and Rover, each with its own list), [PX4](#px4-parameters) over mLRS, [INAV](#inav-settings) 9.1 or later (7.0 or later over mLRS) and [Betaflight](#betaflight-settings) 4.5, 2025.12 or 2026.6. Turn it on with **Params page**: **Auto** shows the built-in list for the flight controller and vehicle, **User** [your own list](#your-own-list-paramstxt-params-page--user) (Off by default); the page then joins the page cycle whenever the flight controller is one of them. It works on every colour radio: Ethos X20 family, X18, and EdgeTX. Check [what you need](#parameters-and-missions-what-you-need) first: over S.Port and F.Port any ArduPilot answers; over ELRS and Crossfire it needs ArduPlane Stratos v2.2.1 or later, or stock ArduPilot 4.7+ with the [OmniDeck script](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script); over mLRS, the cbridge setting (and only that for PX4). On black-and-white radios use the [OmniDeck Param Editor](https://github.com/erwinquilloy/param-editor).

### Groups

The left column holds the groups, the right column the open group's rows: name, value and unit. The list follows the vehicle type ArduPilot sends with the telemetry: planes and VTOLs get the ArduPlane groups, copters and helicopters the ArduCopter groups, rovers and boats the Rover groups. Until the type has arrived (a few seconds) the page says "Reading the vehicle type"; with none after 6 s it shows the ArduPlane list.

**ArduPlane (77)**

| Group | Parameters |
|---|---|
| FLIGHT | `ROLL_LIMIT_DEG`, `PTCH_LIM_MAX_DEG`, `PTCH_LIM_MIN_DEG`, `ARSPD_USE`, `NAVL1_PERIOD`, `THR_MIN`, `PTCH_TRIM_DEG`, `KFF_THRAT2ELEV`, `KFF_RDDRMIX`, `YAW2SRV_DAMP` |
| LAUNCH | `TKOFF_ALT`, `TKOFF_LVL_PITCH`, `TKOFF_THR_MINACC`, `TKOFF_THR_DELAY`, `TKOFF_THR_MAX` |
| RETURN | `RTL_ALTITUDE`, `RTL_RADIUS`, `WP_LOITER_RAD`, `RTL_AUTOLAND` |
| FAILSAFE | `FS_SHORT_ACTN`, `FS_LONG_ACTN`, `FS_LONG_TIMEOUT`, `BATT_LOW_VOLT`, `BATT_CRT_VOLT`, `BATT_FS_LOW_ACT` |
| ARMING | `ARMING_SKIPCHK` (as a list of checks), `ARMING_RUDDER`, `ARMING_REQUIRE` |
| TECS | `TRIM_THROTTLE`, `AIRSPEED_CRUISE`, `THR_MAX`, `AIRSPEED_MAX`, `TECS_PITCH_MAX`, `TECS_CLMB_MAX`, `FBWB_CLIMB_RATE`, `AIRSPEED_MIN`, `STAB_PITCH_DOWN`, `TECS_SINK_MIN`, `TECS_PITCH_MIN`, `TECS_SINK_MAX`, `KFF_THR2PTCH`: the TECS tuning helper's results, in its order |
| LANDING | `LAND_FLARE_ALT`, `LAND_FLARE_SEC`, `LAND_PITCH_DEG`, `TECS_LAND_ARSPD` |
| PID | `RLL_RATE_P`, `_I`, `_D`, `_FF`, `PTCH_RATE_P`, `_I`, `_D`, `_FF`, `RLL2SRV_TCONST`, `PTCH2SRV_TCONST`, `RLL2SRV_RMAX`, `PTCH2SRV_RMAX_UP`, `PTCH2SRV_RMAX_DN`, `AUTOTUNE_LEVEL` |
| VTOL | `Q_ASSIST_SPEED`, `Q_ASSIST_ALT`, `Q_RTL_MODE`, `Q_TRANSITION_MS`, `Q_LAND_FINAL_SPD`, `Q_FS_EKF_HOLD`, `Q_A_ANGLE_MAX` |
| Q PID | `Q_A_RAT_RLL_P`, `_I`, `_D`, `Q_A_RAT_PIT_P`, `_I`, `_D`, `Q_A_RAT_YAW_P`, `_I`, `Q_A_ANG_RLL_P`, `Q_A_ANG_PIT_P`, `Q_A_ANG_YAW_P` |

**ArduCopter (51)**, for copters and helicopters:

| Group | Parameters |
|---|---|
| FLIGHT | `ATC_ANGLE_MAX`, `LOIT_SPEED_MS`, `LOIT_ANG_MAX`, `PILOT_SPD_UP`, `PILOT_SPD_DN`, `WP_SPD`, `WP_SPD_UP`, `WP_SPD_DN`, `WP_RADIUS_M`, `ACRO_RP_RATE`, `MOT_THST_HOVER` |
| TKO/LAND | `PILOT_TKO_ALT_M`, `LAND_SPD_MS`, `LAND_SPD_HIGH_MS`, `LAND_ALT_LOW_M`, `DISARM_DELAY` |
| RTL | `RTL_ALT_M`, `RTL_ALT_FINAL_M`, `RTL_SPEED_MS`, `RTL_CLIMB_MIN_M`, `RTL_LOIT_TIME`, `RTL_ALT_TYPE` |
| FAILSAFE | `FS_THR_ENABLE`, `FS_GCS_ENABLE`, `FS_EKF_ACTION`, `BATT_LOW_VOLT`, `BATT_CRT_VOLT`, `BATT_FS_LOW_ACT`, `BATT_FS_CRT_ACT`, `FENCE_ENABLE`, `FENCE_ALT_MAX`, `FENCE_RADIUS`, `FENCE_ACTION` |
| ARMING | `ARMING_SKIPCHK`, `ARMING_RUDDER`, `MOT_SPIN_ARM`, `MOT_SPIN_MIN` |
| RATE PID | `ATC_RAT_RLL_P`, `ATC_RAT_RLL_I`, `ATC_RAT_RLL_D`, `ATC_RAT_PIT_P`, `ATC_RAT_PIT_I`, `ATC_RAT_PIT_D`, `ATC_RAT_YAW_P`, `ATC_RAT_YAW_I` |
| ANGLE | `ATC_ANG_RLL_P`, `ATC_ANG_PIT_P`, `ATC_ANG_YAW_P`, `ATC_INPUT_TC`, `AUTOTUNE_AGGR`, `AUTOTUNE_AXES` |

**Rover (35)**, for rovers and boats:

| Group | Parameters |
|---|---|
| SPEED | `CRUISE_SPEED`, `CRUISE_THROTTLE`, `WP_SPEED`, `SPEED_MAX`, `ATC_ACCEL_MAX`, `ATC_DECEL_MAX` |
| STEERING | `ATC_STR_RAT_MAX`, `ACRO_TURN_RATE`, `TURN_RADIUS`, `PILOT_STEER_TYPE` |
| NAV | `WP_RADIUS`, `WP_PIVOT_ANGLE`, `LOIT_TYPE`, `LOIT_RADIUS`, `RTL_SPEED` |
| FAILSAFE | `FS_ACTION`, `FS_TIMEOUT`, `FS_THR_ENABLE`, `FS_GCS_ENABLE`, `BATT_LOW_VOLT`, `BATT_CRT_VOLT`, `BATT_FS_LOW_ACT`, `BATT_FS_CRT_ACT` |
| ARMING | `ARMING_SKIPCHK`, `ARMING_RUDDER`, `MOT_THR_MIN`, `MOT_THR_MAX` |
| STEER PID | `ATC_STR_RAT_P`, `ATC_STR_RAT_I`, `ATC_STR_RAT_D`, `ATC_STR_RAT_FF` |
| SPEED PID | `ATC_SPEED_P`, `ATC_SPEED_I`, `ATC_SPEED_D`, `ATC_SPEED_FF` |

![ArduCopter, FLIGHT group](docs/screens/params_copter.png)

Every name in these lists was checked against ArduPilot 4.7.3's parameter list (Plane, Copter, Rover). Two ArduPlane rows exist only in [ArduPlane Stratos](https://github.com/erwinquilloy/ardupilot): `KFF_THRAT2ELEV` and `Q_FS_EKF_HOLD`; on stock ArduPlane they show n/a.

VTOL and Q PID show only on a quadplane (`Q_ENABLE` 1). Choice parameters such as `ARSPD_USE`, `RTL_AUTOLAND` or `FS_LONG_ACTN` show their meaning ("Use", "RTL") rather than a number. A parameter the flight controller doesn't have shows **n/a** (for example `Q_FS_EKF_HOLD`, which only Stratos has); ENTER on an n/a row asks once more. Over mLRS an n/a row of the open group is also asked again by itself after 10 s, since an answer can be lost on the way.

### Reading

- **Only the open group is read**, one value at a time, the selected row first. Values already read are kept when you open another group, so going back is instant.
- While a group is read, a thin bar under the top bar and **reading n/m** in the lower right show how far it is; **n read** when done. A row not read yet shows **...**.
- Values are read only while the page is open. Telemetry keeps coming in while it reads.
- The page's code leaves the radio's memory 10 s after you leave the page (it stays while the mission download or the editor uses it), so the other pages keep their speed.

### Keys and touch

The page opens with **nothing picked**: the open group shows, but no group is highlighted, as on the TOOLS page.

| Where | Wheel | ENTER | RTN | Touch |
|---|---|---|---|---|
| Nothing picked (on opening) | Highlights the open group | Next page | Previous page | **NEXT >**: next page. Tap a group to open it |
| Group column (left) | Moves the highlight. Nothing is opened or read | Opens the group, cursor on its first row | Back to nothing picked | **< BACK**: nothing picked. Tap a group to open it |
| Rows (right) | Moves the cursor, inside the open group | Opens the editor for that row | Back to the group column | **< BACK**: nothing picked. Tap a row to edit it |
| Editor | Changes the value by its step | Saves | Back, without saving | **-**, **+** (hold to repeat), **Back**, **Save** (X18: also **-10**, **+10**) |

- **RTN steps back one level at a time:** editor, rows, group column, nothing picked, then the previous page. Coming back to the page, nothing is picked again.
- The button in the lower right reads **NEXT >** with nothing picked and **< BACK** in a group. When a group has more rows than fit, up and down arrows appear left of it; groups that fit show none.
- A tap that hits no button or row does nothing, so the page is never left by a missed tap. Only the "doesn't answer" screen, which has no buttons, turns the page on a tap; there ENTER is the next page and RTN the previous one.
- The bottom line shows the keys for where you are.
- **Leaving the page drops a change you didn't save:** turn the page (RTN, a page switch, the summary at disarm) with the editor open and the value is thrown away; coming back shows the flight controller's value. A Save already pressed still goes through.
- **Big steps:** the X18 has **-10 / +10** buttons and the X20 and EdgeTX a row above - + (where it fits). They move **ten steps of that row**, and are labelled with the real jump: -500 / +500 on a 50 ms step, -5 / +5 on a 0.5 m step; on a step-1 row they read -10 / +10.
- **Hold - or +** (and the big step buttons) and the value keeps stepping: after half a second, 10 steps a second, faster after 2.5 s, until you lift the finger or slide it off the button. A tap is still one step, and nothing is sent before Save.
- **X18 (480 x 320):** larger groups and rows for touch; drag either column to scroll.

| | |
|---|---|
| ![TECS group, cursor on AIRSPEED_CRUISE](docs/screens/params_tecs.png) | ![Editor after a save](docs/screens/params_saved.png) |
| The TECS group open, cursor on `AIRSPEED_CRUISE`. | The editor: name, description, range and step, and the value before. **Saved and verified** after Save. |

### Editing and saving

1. Open the group, move to the row and press ENTER (or tap the row).
2. Turn the wheel, or tap **-** and **+**. The editor shows the allowed range, the step and the value before you started (**was**).
3. Press ENTER or tap **Save**.

- A save is sent **once**. **Saved and verified** shows only when the value read back from the flight controller matches.
- **No answer: check the value in a GCS** means no reply came. OmniDeck never repeats a save by itself.
- **Not saved: FC has ...** means ArduPilot kept another value, for example one outside its own limits.
- Rows whose lowest value is -1 (`Q_ASSIST_SPEED`, `RTL_ALTITUDE`, `TECS_LAND_ARSPD`) step between 0 and -1.
- ArduPilot stores the value at once, as from a GCS. Some parameters only take effect after a reboot, as in Mission Planner.

### Armed and in flight

- **While armed the page is view only:** the editor opens but says **Armed: view only**, and nothing is written.
- Setting **Params: edit in flight** = **Gains and trim** lets these rows be changed while armed. Change one wheel click at a time, with height to spare, as when tuning from a GCS.

| Flight controller | Changeable in flight (Gains and trim) |
|---|---|
| ArduPlane / QuadPlane | PID and Q PID groups, `PTCH_TRIM_DEG`, `KFF_THRAT2ELEV` |
| ArduCopter | RATE PID and ANGLE groups |
| Rover | STEER PID and SPEED PID groups |
| PX4 | RATE PID and ATTITUDE groups |
| INAV | FW PID and MC PID groups (including hover throttle and the two landing speeds), `fw_level_pitch_trim` ([INAV settings](#inav-settings)) |
| Betaflight | the PID sliders (filter sliders aside), PID group, the FF D group (all but `feedforward_averaging`), and the TUNE gains anti gravity, I-term relax cutoff, TPA rate, TPA breakpoint and throttle boost ([Betaflight settings](#betaflight-settings)) |

In [your own list](#your-own-list-paramstxt-params-page--user) a built-in row keeps its own rule under any group name; a `[GROUP] flight` line, or a group named PID, Q PID, TRIM, FW PID or MC PID, makes its rows changeable in flight too.

### ARMING_SKIPCHK

![ARMING_SKIPCHK check list](docs/screens/params_skipchk.png)

`ARMING_SKIPCHK` opens as a list of ArduPlane's arming checks, each **CHECK** or **SKIP**, with the number skipped at the top. The wheel moves through the checks and the buttons, ENTER flips a check or presses a button; or tap a check to flip it. **All on** checks everything (0); **All off** skips every check (-1, shown as ALL SKIPPED). Save writes the new value.

### Your own list: params.txt (Params page = User)

![Your own list: a short plane list](docs/screens/params_user.png)

With **Params page = User** the PARAMS page shows **only the rows you put in `params.txt`**, for people who want a short list of what they change at the field. One file covers every model and every flight controller: it has one part for each, and the page uses the part for what is connected. A flight controller or vehicle with no rows in the file keeps its built-in list, and the page says so ("params.txt has no @copter part: built-in list shown"). With **Auto** the file is not read at all.

**Where:** `scripts/omnideck/params.txt` on Ethos, `WIDGETS/OmniDeck/params.txt` on EdgeTX. The zips have a `params_starter.txt` (OmniDeck copies it to `params.txt` when there is none), with a short list for each part, every row switched off with `#`. Next to it, `params_example.txt` has **every built-in list** in the same format, to copy rows from.

**Step by step**

1. Radio: OmniDeck settings (Ethos: the widget's settings; EdgeTX: SYS › Tools › OmniDeck Setup) › **Params page** = **User**.
2. Connect the radio to the PC (USB, SD card mode) and open `params.txt` in a text editor.
3. Under the line for your aircraft (`@plane`, `@copter` ...), take the `#` off the rows you want, or copy rows from the same part of `params_example.txt`. Delete what you don't need.
4. Save the file and disconnect the radio.
5. Open the PARAMS page. The lower line says **Your list: params.txt @plane** (or the part in use), and the groups are yours. Changed the file while OmniDeck was running? Leave the PARAMS page for 10 s and come back, or select the model again: the file is read when the page loads.

**An example**

```
@plane
[FIELD]
AIRSPEED_CRUISE | Cruise speed
TRIM_THROTTLE | Cruise throttle
RTL_ALTITUDE | RTL altitude | 5

[TUNE] flight
PTCH_TRIM_DEG | Pitch trim
RLL_RATE_P | Roll P

[SERVOS]
SERVO2_TRIM | Elevator trim | 1 | 1400 | 1600 | us

@copter
[FLY]
ATC_ANGLE_MAX | Max lean
WP_SPD | Mission speed
```

**The format**

| Line | Meaning |
|---|---|
| `@plane` | The rows below are for one flight controller or vehicle: `@plane` (ArduPlane and QuadPlane), `@copter` (ArduCopter, helicopters), `@rover` (Rover, boats), `@px4_copter`, `@px4_plane` (a PX4 VTOL reads both), `@inav`, `@bf`. Rows before any `@` line are the plane's |
| `[GROUP]` | The rows below go to this group (a tab on the left), in the file's order. At most 14 groups of 12 characters |
| `[GROUP] flight` | ...and these rows can be changed in flight with **Params: edit in flight** = Gains and trim |
| `NAME \| label \| step \| min \| max \| unit \| options` | One row. Only `NAME` is needed (ArduPilot and PX4 16 characters; INAV and Betaflight by their CLI name, up to 40) |
| `# ...` | A comment, also at the end of a line |

- **A name from the built-in list keeps what it has:** option names, the `ARMING_SKIPCHK` check list, the quadplane (`Q_ENABLE`) rule, INAV's units, and whether it can be changed in flight. A label, step or unit on the line replaces its own; ArduPilot rows also take min / max.
- **Other names:** ArduPilot and INAV read them as they are, and the flight controller checks the range. Without a step the wheel moves 1 for whole numbers, otherwise about 1 % of the value. PX4 checks no ranges: give a PX4 row its step, min and max, and option rows `value:name` pairs (`1:Hold,2:Return,3:Land`). **Betaflight** has only its own 71 settings over the radio link: other names are skipped.
- **Limits:** 100 rows and 14 groups per part. A line that can't be read is skipped; the lower line says how many and the first one's line number ("4 lines skipped, first: line 10").
- **Updating OmniDeck:** your `params.txt` stays. Since 1.1.0 the packages carry `params_starter.txt` instead, and OmniDeck makes `params.txt` from it the first time Params page = User finds none. (Don't copy a zip older than 1.1.0 over it: those still carried a `params.txt`.)
- **Coming from 1.0.0:** a 1.0.0 `params.txt` added its rows to the built-in list. Since 1.0.1 its rows show only with User, and then they are the whole list: add the built-in rows you still want (copy them from `params_example.txt`), or keep Auto for the built-in list.

### INAV settings

| | |
|---|---|
| ![INAV PARAMS page, FLIGHT group](docs/screens/params_inav.png) | ![INAV choice setting in the editor](docs/screens/params_inav_choice.png) |
| INAV 9.1, FLIGHT group: CLI names, plain units. | A choice setting (`nav_rth_alt_mode`) by name, with the value before. |
| ![INAV EZ TUNE group](docs/screens/params_inav_ez.png) | |
| EZ TUNE on a VTOL in multirotor mode (profile 2). | |

With INAV 9.1 or later (7.0 or later over mLRS mspX) the page reads and changes INAV settings by their CLI names, shown in plain units (degrees, m, m/s) where INAV stores decidegrees, cm and cm/s. Ranges and choice names (for example RTH alt mode AT_LEAST / MAX) come from the flight controller; a setting it doesn't have shows n/a.

| Group | Settings |
|---|---|
| FLIGHT | `max_angle_inclination_rll`, `max_angle_inclination_pit`, `fw_level_pitch_trim`, `roll_rate`, `pitch_rate`, `yaw_rate`, `fw_turn_assist_pitch_gain` |
| LAUNCH | `nav_fw_launch_thr`, `nav_fw_launch_idle_thr`, `nav_fw_launch_accel`, `nav_fw_launch_climb_angle`, `nav_fw_launch_motor_delay`, `nav_fw_launch_max_altitude`, `nav_fw_launch_max_angle` |
| NAV | `nav_fw_cruise_thr`, `nav_fw_min_thr`, `nav_fw_max_thr`, `nav_fw_pitch2thr`, `nav_fw_climb_angle`, `nav_fw_dive_angle`, `nav_fw_bank_angle`, `nav_fw_cruise_speed`, `nav_fw_allow_manual_thr_increase`, `nav_fw_loiter_radius` |
| RTH | `nav_rth_altitude`, `nav_rth_alt_mode`, `nav_rth_home_altitude`, `nav_rth_climb_first` |
| LANDING | `nav_fw_land_approach_length`, `nav_fw_land_glide_alt`, `nav_fw_land_flare_alt`, `nav_fw_land_glide_pitch`, `nav_fw_land_flare_pitch` |
| MISSION | `nav_wp_radius`, `nav_auto_speed`, `nav_max_auto_speed`, `nav_extra_arming_safety` |
| FW PID | `fw_p_roll`, `_i`, `_d`, `_ff`, `fw_p_pitch`, `_i`, `_d`, `_ff`, `fw_p_yaw`, `_i`, `_ff`, `tpa_rate`, `tpa_breakpoint`, `fw_tpa_time_constant` |
| MC PID | `mc_p_roll`, `_i`, `_d`, `mc_p_pitch`, `_i`, `_d`, `mc_p_yaw`, `_i`, `nav_mc_hover_thr`, `nav_land_maxalt_vspd`, `nav_land_minalt_vspd` |
| EZ TUNE | `ez_enabled`, `ez_response`, `ez_damping`, `ez_stability`, `ez_aggressiveness`, `ez_axis_ratio`, `ez_filter_hz`, `ez_rate`, `ez_expo`, `ez_snappiness` |

- **Save:** INAV sets the value, OmniDeck reads it back, then stores it in EEPROM while disarmed: **Saved, verified and stored**.
- **In flight:** OmniDeck asks INAV itself whether it is armed. With **Params: edit in flight** = **Gains and trim**, the PID groups, level trim and hover throttle can be changed; they work at once and are stored after the disarm, on any page. The hint line shows **NOT STORED** until then. Keep the radio linked a few seconds after the disarm before unplugging the battery.
- **VTOL** (`mixer_control_profile_linking` ON): INAV reads and writes the active profile only, shown on the hint line (for example "profile 2 MULTIROTOR"). Hover PIDs (MC PID) can be changed only in multirotor mode and plane PIDs (FW PID) only in fixed-wing mode; flip the VTOL switch on the bench, disarmed, to edit the other set.
- **EZ TUNE** (multirotor): the Configurator's EZ Tune tab. With `ez_enabled` ON, INAV works out the multirotor PIDs, rates and filters from these sliders; OmniDeck makes INAV apply a change at once, and the MC PID rows are read again. Hidden on a plane; on a VTOL it can be changed in multirotor mode only. n/a on a build without EZ Tune.
- The INAV mission download pauses while the page talks to INAV.

### Betaflight settings

| | |
|---|---|
| ![Betaflight PARAMS page, SLIDERS group](docs/screens/params_betaflight_sliders.png) | ![Betaflight PARAMS page, TUNE group](docs/screens/params_betaflight.png) |
| SLIDERS, the first group: the Configurator's sliders, 1.00 = default. | TUNE. The hint line shows the version, the PID and rate profile and the rates type. |

With Betaflight 4.5, 2025.12 or 2026.6 the page reads and changes 71 settings of the **active** PID and rate profile, named as in the Betaflight CLI. Choice settings show by name (TPA mode PD / D, throttle limit OFF / SCALE / CLIP).

| Group | Settings |
|---|---|
| SLIDERS | the Configurator's tuning sliders: `simplified_pids_mode` (OFF / RP / RPY), `simplified_master_multiplier`, `_pi_gain`, `_d_gain`, `_feedforward_gain`, `_d_max_gain` (4.5: `_dmax_gain`), `_i_gain`, `_pitch_d_gain`, `_pitch_pi_gain`; gyro and D-term filter sliders (on / off, multiplier) |
| PID | `p_`, `i_`, `d_` for roll, pitch and yaw |
| FF D | `f_roll`, `f_pitch`, `f_yaw`; `d_max_roll`, `_pitch`, `_yaw`, `d_max_gain` (4.5: `d_min_...`); `feedforward_transition`, `_averaging`, `_smooth_factor`, `_jitter_factor`, `_boost`, `_max_rate_limit` |
| TUNE | `anti_gravity_gain`, `iterm_relax_cutoff`, `tpa_mode`, `tpa_rate`, `tpa_breakpoint`, `throttle_boost`, `dyn_idle_min_rpm` (in rpm), `motor_output_limit`, `vbat_sag_compensation`, `thrust_linear`, `angle_limit` |
| RATES | RC rate, super rate and expo per axis (labels follow the rates type: Actual shows center / max rate in deg/s), `thr_mid`, `thr_expo`, `throttle_limit_type`, `throttle_limit_percent` |
| FILTERS | gyro and D-term lowpass, dynamic notch (count, Q, min, max), RPM filter (harmonics, min) |

- **Save:** the block is read fresh, only that setting changed, sent back up to the end of its group, read back, then stored in EEPROM while disarmed: **Saved, verified and stored**. Everything else in the block is left as it was.
- The hint line shows the version, the PID and rate profile and the rates type. Switch profiles in Betaflight; the page follows.
- **SLIDERS:** shown as in Configurator (1.00 = the default). A save sends all sliders back and Betaflight works out the PIDs, feedforward and filters again; the PID, FF D, TUNE and FILTERS rows are read again. The PID sliders act only while `simplified_pids_mode` is RP or RPY; a PID changed by hand is overwritten at the next slider save.
- A build without the dynamic notch or RPM filter shows those rows as n/a.
- **In flight:** the same rules as INAV. With **Gains and trim** these can be changed while armed: the PID sliders, PID, FF D (FF averaging aside) and the TUNE gains: anti gravity, I-term relax cutoff, TPA rate and breakpoint, throttle boost. Rates, filters, TPA mode and the motor, idle and angle settings are view only while armed.

## On EdgeTX

| | | |
|---|---|---|
| ![EdgeTX main, Neo](docs/screens/edgetx_main_neo.png) | ![EdgeTX map](docs/screens/edgetx_map.png) | ![EdgeTX summary](docs/screens/edgetx_summary.png) |

The same pages, drawn a little lighter: the main-page minimap has no trail or mission (the Map page has both), the tapes label every other step and the pitch ladder is labelled on one side.

All four [main page layouts](#main-page-layouts) are on EdgeTX too. Neo is the first picture above; OG and Blitz on a TX16S MK2 (480 x 272):

| | |
|---|---|
| ![EdgeTX main, OG](docs/screens/edgetx_main.png) | ![EdgeTX main, Blitz](docs/screens/edgetx_main_blitz.png) |

LRS on a TX16S MK2 (480 x 272); the same layout fits the TX15's 480 x 320 screen:

![EdgeTX LRS](docs/screens/edgetx_main_lrs.png)

On 800 x 480 (TX16S MK3): OG, Neo, Blitz and LRS.

| OG | Neo |
|---|---|
| ![EdgeTX OG on 800 x 480](docs/screens/edgetx_main_800x480.png) | ![EdgeTX Neo on 800 x 480](docs/screens/edgetx_main_neo_800x480.png) |
| **Blitz** | **LRS** |
| ![EdgeTX Blitz on 800 x 480](docs/screens/edgetx_main_blitz_800x480.png) | ![EdgeTX LRS on 800 x 480](docs/screens/edgetx_main_lrs_800x480.png) |
| **LRS with Average cell and %** | **LRS with mAh used** |
| ![EdgeTX LRS, average cell and percent](docs/screens/edgetx_main_lrs_cell_pct.png) | ![EdgeTX LRS, mAh used](docs/screens/edgetx_main_lrs_used.png) |

The PARAMS page and the mission editor work the same on EdgeTX, in full screen. The editor's buttons fit the 480 x 272 screen of the TX16S MK2.

| | |
|---|---|
| ![EdgeTX PARAMS page, TECS group](docs/screens/edgetx_params.png) | ![EdgeTX mission editor](docs/screens/edgetx_medit.png) |
| PARAMS page on a TX16S MK2: the TECS group, with row arrows and BACK in the bottom row. | Mission editor on a TX16S MK2: a loiter-turns item selected. |

### EdgeTX versions and the CPU limit

EdgeTX stops a widget whose screen update runs more than about 20,000 Lua instructions (the "CPU limit" message). It counts instructions, not time, so a faster radio gets no extra room. Ethos has no such limit. OmniDeck lets EdgeTX draw the horizon ground and clipped lines in C where the version allows it. Since 1.1.1 the few heaviest updates (start-up, the first update after leaving a menu or another screen, a model change, and the one that loads the PARAMS or mission code) skip their drawing for a tenth of a second, and the map tiles are drawn with much less Lua, so those no longer reach the limit.

| EdgeTX | Horizon ground in C | Clipped lines in C | Heaviest main-page update |
|---|---|---|---|
| 2.11, 2.12 | Yes | All | 72 % of the limit |
| 2.9, 2.10 | Yes | Only lines with no part left of or above the screen | 73 % of the limit |

0.4.1, worst case in the EdgeTX simulator (`tools/sim_edgetx.py`, run as EdgeTX 2.12.0 and 2.9.4): ArduPilot over CRSF with a 120-waypoint mission. The heaviest page of all is the map over S.Port while the ArduPilot mission is downloaded and edited: 80 % on 2.9, 77 % on 2.12. The PARAMS page peaks at 56 %, INAV at 62 %. The 800 x 480 screen costs the same as 480 x 272.

**Recommendation:** use EdgeTX 2.11 or later, ideally the latest 2.12.x. Keep the radio's own telemetry alarms and the flight controller's failsafes as your safety net; OmniDeck is a display. Since 2.11.1, EdgeTX refuses sound files whose path is longer than 45 characters: the bundled packs fit, and your own pack's folder name should be 4 letters or fewer.

## Settings

On Ethos: long-press the widget › **Configure widget**. On EdgeTX: **SYS › Tools › OmniDeck Setup**, saved per model to `WIDGETS/OmniDeck/<model name>.cfg`; the widget itself has one option, **Page**, to fix a page per screen.

| | | |
|---|---|---|
| ![OmniDeck Setup, first rows](docs/screens/edgetx_setup_1.png) | ![OmniDeck Setup, missions, pages and the parameter settings](docs/screens/edgetx_setup_2.png) | ![OmniDeck Setup, last rows](docs/screens/edgetx_setup_3.png) |
| Link, units, main page and map. | Missions, pages (with the page switch) and the parameter settings: here Params page = User, edit in flight = Gains and trim. | Message beep, battery, throttle block, LRS and alarms. |

The list is grouped the same way on both systems: link, units, main page, map, missions, pages, parameters, then voice and alarms. Settings new in 1.0.0 start Off, apart from the page switch action on Ethos (Up previous, down next).

| Setting | Choices | Notes |
|---|---|---|
| OmniDeck version | | Ethos: the first line of the settings. EdgeTX: in the OmniDeck Setup title. |
| **Link** | | |
| Telemetry link | Auto · CRSF / ELRS / mLRS · S.Port / F.Port / FBUS | Auto picks the link whose sensors are receiving. On EdgeTX (since 1.1.1) it goes by the RF module that is switched on in the model, so PARAMS and TOOLS no longer stop now and then with "The flight controller doesn't answer". |
| **Units** | | |
| Speed units | km/h · m/s · knots · mph | |
| Altitude units | metres · feet | |
| Efficiency units | Wh/km · mAh/km · Wh/mi · mAh/mi | Shown in the THR block and the summary. |
| **Main page** | | |
| Start page | Main · Map | |
| Main page layout | OG · Neo · Blitz · LRS | LRS by default (OG before 1.1.1). See [Main page layouts](#main-page-layouts). |
| Main page top-right panel (Ethos) · Top-right panel (EdgeTX) | Minimap · Home arrow · Radar · OmniDeck logo · Logo file / Stratos logo | See [Top-right panel choices](#top-right-panel-choices). |
| Logo file (Ethos) | None · PNGs in `logos/` | For the Logo file panel. It fills the panel, proportions kept. |
| Battery block shows | Battery voltage · Average cell | On OG, Neo, Blitz and LRS. Average cell: the gauge shows the cell voltage and a small line the pack (BATT 15.8V); otherwise the other way round (AVE CELL 3.95V). The cell count comes from **Battery cells**, or from the voltage. |
| Throttle block shows | Throttle · RPM | Neo and OG. RPM: ArduPilot's RPM1 / RPM2 (averaged), the throttle as the small line. See [RPM in the throttle block](#rpm-in-the-throttle-block). |
| Capacity shows (LRS) | mAh (% as note) · % (mAh as note) · mAh used | LRS only: the capacity bar's figure is the mAh left with the percent under it (the default), the percent with the mAh under it, or the mAh used (new in 1.1.1). The bar always shows what is left. Without a battery capacity it shows the mAh used. |
| REM reserve (LRS) | 0 to 50 % (20 %) | LRS only: the part of the pack kept back when working out **REM**, the flight time left. See [Main page layouts](#main-page-layouts). |
| **Map** | | |
| Map orientation | North up · Heading up | A tiled map is always north up. |
| Map view | Aircraft centred · Home centred · Fixed | Home centred zooms out when the aircraft nears the map's edge, and back in on the way home. Fixed: the map stands still and moves on ahead when the aircraft nears its edge (as in Yaapu), north up. |
| Zoom source (Ethos) · Map zoom control (EdgeTX) | A pot, slider or switch | Optional manual zoom. |
| Map tiles | Off · the tile sets found on the card | EdgeTX also has Auto, the first set found. |
| Flight trail | On · Off | Ethos has a button to clear the trail and learned waypoints. |
| **Missions** | | |
| Mission file (Ethos) | None · `.waypoints` files | ArduPilot; without a file, waypoints are learned from telemetry. |
| ArduPilot mission download | Off · On | Off by default. The aircraft's mission on the map, and the map page's EDIT button for the [mission editor](#mission-editor). Needs [one of these paths](#parameters-and-missions-what-you-need). Off takes the mission off the map again. |
| INAV mission download | Off · On | Off by default. Ethos also has a Re-download button. |
| **Pages** | | |
| Page switch, Page switch action | A switch · Up previous, down next · Next page (flip up / press) · Position picks page | Changes page outside full screen too; see [Changing pages](#changing-pages). On Ethos new in 1.0.0, Up previous, down next by default. |
| Messages page | Auto · On · Off | Auto: in the cycle when messages arrive |
| Flight stats page | Off · On | On: in the cycle, live in flight. |
| Flight summary on disarm | On · Off | |
| Sensor check page | Off · On | |
| **Parameters** | | |
| Tools page | Off · On | Off by default. Puts the [TOOLS page](#tools-page) in the cycle, right before PARAMS. |
| Params page | Off · Auto · User | Off by default. Puts the [PARAMS page](#params-page-parameter-editor) in the cycle for ArduPilot, PX4, INAV and Betaflight. **Auto:** the built-in list for the flight controller and vehicle. **User:** [your own list](#your-own-list-paramstxt-params-page--user) from `params.txt` (the built-in list where it has no part). (1.0.0: "Params page (ArduPilot, INAV)", Off · On; On is now Auto.) |
| Params: edit in flight | Off · Gains and trim | Off: view only while armed. Gains and trim: the gains and trims can be changed in flight ([which rows](#armed-and-in-flight)). |
| **Voice and alarms** | | |
| Voice | Off · voice packs on the card | Picking one plays a test clip. |
| Message beep | Every message · Warnings and errors · Off | Works with the voice off. |
| Battery mAh (INAV/BF only) | 0 to 50,000 (EdgeTX 30,000), in steps of 50 | ArduPilot sends its own capacity. |
| Battery cells | 0 = auto, up to 14 | Set it for Li-ion or a part-charged pack. |
| Low / Critical voltage alarm | Volts per cell, 0 = off | "Low voltage" every 30 s, "Critical voltage" every 15 s, after 5 s below. |
| Low altitude alarm | 0 = off, up to 3,000 | "Terrain, pull up" when armed and below it, after having been above it once. |

## Map tiles

Without tiles you get a vector map with range rings. For satellite or street maps, OmniDeck reads the tile folders used by the [ETHOS Mapping Widget](https://github.com/b14ckyy/ETHOSMappingWidget-Revisited), so tiles made for it, and Yaapu's Google tiles, work as they are. You don't need the Mapping Widget itself.

1. On a PC open the [High Resolution Map Generator](https://martinovem.github.io/High-Resolution-Map-Generator/) in Chrome or Edge.
2. Set **Output Target Widget** to **OmniDeck**, then **OmniDeck Sub-Target** to **OmniDeck - ETHOS** or **OmniDeck - EdgeTX**: the tiles go to the right folder for your radio by themselves. The **b14ckyy ETHOS Mapping Widget** target makes the same tiles for Ethos (on EdgeTX copy them to `IMAGES` instead of `bitmaps`). INAV Configurator 10 has the same generator in its **Map Generator** tab, with the b14ckyy target; the OmniDeck target is proposed there ([inav-configurator#2881](https://github.com/iNavFlight/inav-configurator/pull/2881)).
3. Pick the provider and map type, for example Google Satellite, and a zoom range such as 12 to 17. Draw a box larger than the area you fly in.
4. **Sync to SD Card** with the radio's card linked at its root, or download the ZIP. The OmniDeck - ETHOS ZIP starts with `ethosmaps/`: extract it into `bitmaps`. The OmniDeck - EdgeTX ZIP starts with `IMAGES/`: extract it at the card root.
5. Check the paths below. Capitals matter: `GOOGLE/Satellite`, not `google/satellite`.
6. Restart the radio and pick the set under **Map tiles**. Only sets found on the card are listed, with their zoom range.

<img src="docs/screens/map_generator_omnideck.jpg" width="300" alt="The map generator with OmniDeck as the output target">

With a Google Satellite set, the Map page and the main page's minimap look like this (the ArduPilot test field at Canberra, zoom 17; the screenshots were made in the simulator from tiles cached by Mission Planner, and on the radio the tiles come from the map generator):

| | |
|---|---|
| ![Map page with satellite tiles](docs/screens/map_tiles_satellite.jpg) | ![Main page minimap with satellite tiles](docs/screens/main_tiles_satellite.jpg) |

### Ethos

```
bitmaps/ethosmaps/maps/            <- the generator's "maps" folder goes here
├── GOOGLE/
│   └── Satellite/
│       ├── 12/ ... 17/            one folder per zoom level
│       │   └── 117554/            tile column (x)
│       │       └── 47906.jpg      tile row (y)
├── ESRI/   OSM/   MAPTILER/
bitmaps/yaapu/maps/                Yaapu Google tiles, as they are
```

One tile: `/bitmaps/ethosmaps/maps/GOOGLE/Satellite/15/27470/15200.jpg`. The `bitmaps` folder sits at the root of the same drive as `scripts`; create it if there is none.

### EdgeTX

```
IMAGES/ethosmaps/maps/             <- IMAGES, not bitmaps
├── GOOGLE/Satellite/15/27470/15200.jpg
├── ESRI/   OSM/   MAPTILER/
IMAGES/yaapu/maps/                 Yaapu Google tiles
```

One tile: `/IMAGES/ethosmaps/maps/GOOGLE/Satellite/15/27470/15200.jpg`. In OmniDeck Setup › **Map tiles**: Auto (first set found), Off, or a set by name.

- JPG tiles load fastest; PNG works too.
- **Zoom range:** + and − stop at the lowest and highest zoom folders on the card. Delete empty zoom folders, or they count too.
- **Ethos:** after a zoom change the whole screen of tiles is loaded and drawn at once (one longer frame), with **ZOOM n** over the map for a second, as in Yaapu. While flying, new tiles are queued nearest the aircraft first.
- **EdgeTX:** after a zoom change the map fills in from the aircraft outward, three tiles per screen update (two otherwise: EdgeTX decodes each tile inside the update). Once the screen is loaded, the tiles around it load too, the side you are flying towards first, so the next row is there before it scrolls in. The tiles stay inside EdgeTX's 2 MB for Lua pictures; on an 800 x 480 screen that is about 70 tiles, so at speed a few tiles can still fill in at the leading edge.

## Missions

- **INAV:** with **INAV mission download** turned on (it is off by default), OmniDeck downloads the mission from the flight controller over the telemetry link (CRSF/ELRS or S.Port), a few seconds after the link comes up.
  - Waypoints show numbered, holds as H and landings as L; the active waypoint is green.
  - A mission uploaded after the radio started shows within about 10 s while the aircraft is disarmed.
  - Only the first mission on the flight controller is shown. **Save it to EEPROM** in INAV Configurator, or the flight controller won't have it after a power cycle.
- **ArduPilot, downloaded from the aircraft:** turn on **ArduPilot mission download** (Off by default). It needs [one of these paths](#parameters-and-missions-what-you-need): ArduPlane Stratos v2.2.1 or later over S.Port, F.Port, ELRS or Crossfire at 150 Hz, stock ArduPilot 4.7+ over ELRS or Crossfire with the [OmniDeck script](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script), or any ArduPilot over mLRS with cbridge.
  - The whole mission draws on the map (and on the Ethos minimap), each item numbered as in Mission Planner, with T before the takeoff and L before a landing (T1, L9); the active waypoint is green. Items without a position (speed change, land start, jump, RTL) are in the mission but not on the map.
  - While disarmed OmniDeck checks every 10 s (every 60 s through the OmniDeck script) whether the mission changed, for example after an upload from Mission Planner, and downloads it again. The first download also works armed.
  - Up to 100 items. The Sensor check page shows **mission: N items**.
  - It takes over from a mission file and from learned waypoints. Turning the setting Off takes it off the map again.
  - On EdgeTX colour radios and the Ethos X20 family, the map page's **EDIT** button opens the [mission editor](#mission-editor). The X18 shows the mission but has no editor.
- **ArduPilot, without the download:**
  - **Ethos:** copy a Mission Planner / QGC `.waypoints` file to `scripts/omnideck/missions/` and pick it under **Mission file**; the whole route draws, with the active waypoint in green.
  - **Without a file, and on EdgeTX:** each waypoint is placed on the map when it becomes active, from ArduPilot's distance and bearing to it, so the route builds up as you fly.
- **Betaflight:** no missions.

![ArduPilot mission downloaded onto the map](docs/screens/map_mission.png)

A downloaded mission on the X20 map page: takeoff T1, waypoints 2, 4 and 6, loiter 5, approach waypoint 8 and the landing L9 (under the aircraft). Items 3 (speed change) and 7 (land start) have no position. EDIT is in the lower right.

## Mission editor

Make a mission on the radio, or change the one on the aircraft, and send it, without a laptop. On **EdgeTX colour radios** (TX16S MK2 480 x 272, MK3 and MK3 Max 800 x 480) and the **Ethos X20 family**. The X18's screen is too small for it.

**Needs:** **ArduPilot mission download** On, an ArduPilot flight controller, and for Send [one of these paths](#parameters-and-missions-what-you-need): ArduPlane Stratos v2.2.1 or later over S.Port, F.Port, ELRS or Crossfire at 150 Hz, stock ArduPilot 4.7+ over ELRS or Crossfire with the [OmniDeck script](#stock-ardupilot-over-expresslrs--crossfire-the-omnideck-script), or any ArduPilot over mLRS with cbridge.

![Mission editor with the downloaded mission](docs/screens/medit.png)

### The screen

- **Info line** (under the top bar): the selected item as **number/total**, its type and its values, for example `5/9 LOITER TURNS [ALT 120m] TURNS 2 RAD 80m`. The field that **-** and **+** change is in brackets. **<** and **>** at its ends: tap the left or right third of the line for the previous or next item, including the ones not on the map.
- **Map:** the route in yellow, the selected item in green. The map centres on the selected item; for an item without a position, on the nearest one before it. The aircraft and home stay where they are. **+** and **-** on the right zoom.
- **Buttons** along the bottom: **Type**, **Field**, **-**, **+**, **<**, **>**, **Del**, **Send**, **Done**.

### Start

1. On the map page, tap **EDIT**.
2. The editor opens on the downloaded mission (**Editing the downloaded mission**), or on a new one with a takeoff at home (**New mission**) when the aircraft has none.

A downloaded mission with commands the editor can't keep, such as servo or camera commands, is not opened: editing would drop them. Make a new one (Del twice on the takeoff) or change it in a GCS.

### Make and change items

| To | Do |
|---|---|
| Add a waypoint | Tap the map where it should go. It goes after the selected item, at the altitude of the last waypoint or loiter before it (100 m if there is none). |
| Select an item | Tap its point on the map, or tap the left / right third of the info line. ENTER selects the next item. |
| Change its type | **Type** steps through Waypoint, Loiter (unlimited), Loiter turns, Loiter time, Land, RTL, Speed change, Land start and Jump. On a quadplane (`Q_ENABLE` 1) also VTOL land and Transition, and Type on the first item switches Takeoff and VTOL takeoff. |
| Change a value | **Field** picks the value, **-** and **+** change it; the wheel changes it in half steps. |
| Move it in the list | **<** and **>** move it earlier or later. The takeoff stays first. |
| Delete it | **Del**. The item before it becomes selected, so a tap on the map puts a new point in its place: to move a waypoint, Del it and tap where it should be. |
| Start again | **Del** twice on the takeoff (within 4 s): a new mission with only the takeoff. |

| Field | Items | - / + | Wheel |
|---|---|---|---|
| Altitude | Waypoint, loiters, land, takeoff | 1 m | 1 m |
| Turns | Loiter turns | 1 | 1 |
| Radius | Loiter unlimited, loiter turns (0 = `WP_LOITER_RAD`) | 10 m | 5 m |
| Time | Loiter time | 10 s | 5 s |
| Speed | Speed change (airspeed; -1 = no change) | 1 m/s, shown in your speed units | 1 m/s |
| Target, Repeat | Jump: the item number to jump to, and how often (-1 = forever) | 1 | 1 |
| Direction | Transition: to fixed wing or to VTOL | toggles | toggles |

A timed loiter has no radius of its own: ArduPilot uses `WP_LOITER_RAD` for it. A mission holds up to 60 items in the editor.

![Mission editor, a loiter-turns item selected](docs/screens/medit_loiter.png)

### Send

1. Disarm. Send is refused while armed ("Disarm to send"), and ArduPilot refuses it too.
2. Tap **Send**. OmniDeck clears the mission on the aircraft, writes it item by item (**Sending n/m**), then downloads it again and compares.
3. **Sent and verified**: the aircraft holds exactly what is on the screen. **Refused: ...** shows ArduPilot's reason (each item goes through ArduPilot's own checks, as an upload from Mission Planner). **No answer: check the mission in a GCS** means the link dropped part way.

Over mLRS, Send uses ArduPilot's standard mission upload, the same as Mission Planner. Home stays as it is on the aircraft.

### Leave

**Done** or RTN leaves the editor. A mission not sent is dropped; the map shows the aircraft's mission again.

**Before flying a mission made on the radio**, check it on the map once more, and in a GCS when you can. As with any mission upload, the aircraft flies what it holds.

## Voice and alarms

- **Call-outs:** flight modes (ArduPilot, PX4, INAV and Betaflight names), arm and disarm, battery percent (50, 40, 30, 25, 20, 15, 10 and 5 % while armed), failsafes, GPS fix changes, telemetry lost and recovered, ready and not ready to arm, and status messages worth hearing, such as "Takeoff complete".
- **Waypoints on ArduPilot** (since 1.1.1): "Reached waypoint", "Passed waypoint" and "Reached command" with the number, on every lap.
- **"GPS home acquired"** (since 1.1.1), only while disarmed: when ArduPilot has taken its position from the GPS (its message "EKF3 IMU0 origin set", about 10 s after a good 3D fix), or when INAV has set its home. It doesn't mean ready to arm. INAV: over S.Port, F.Port, ExpressLRS and Crossfire (on the last two not with `nav_extra_arming_safety` = ON), not over mLRS.
- **ArduPilot warnings** (since 1.1.0): VTOL thrust loss, crash detected, critical battery, vibration compensation on, landing complete, fence breached and fence breach cleared, and ArduPlane Stratos's VTOL motor check ("VTOL motor failed. Back to fixed wing").
- **PX4:** its modes ("Position flight mode") and the PX4 messages listed under [PX4](#flight-modes), in every voice pack.
- **Voice packs:** Aria and Guy, plus Ava (US), Liam (Canada), Ryan (UK) and an Italian voice, each a separate download ([Install](#install)) into `scripts/omnideck/audio/` on Ethos and `WIDGETS/OmniDeck/audio/` on EdgeTX. The 1.1.0 call-outs need the packs from 1.1.0; an older pack stays silent for them. A copy of Yaapu's English sound folder also works, because the file names match.
- **Alarms:** low and critical voltage per cell, and the low-altitude "Terrain, pull up". See [Settings](#settings).

## OmniDeck Mono (black-and-white radios)

OmniDeck Mono is OmniDeck for EdgeTX radios with a black-and-white screen: 128 x 64, and from 0.1.2 also 212 x 64 (Taranis X9D, X9D+, X9E). It decodes telemetry the same way as the colour builds, for ArduPilot, INAV and Betaflight over CRSF (ExpressLRS, TBS Crossfire, mLRS), S.Port and F.Port, and fits it on six small pages. It runs as an EdgeTX **telemetry screen script**, not a widget.

![OmniDeck Mono main page](docs/mono/img/main.png)

**Status:** 0.1.3, beta. 0.1.3 adds PX4 over mLRS (flight modes with QGroundControl's names, PX4 voice) and Rover mode names. Bench-tested on a TX12 MK2 (EdgeTX 2.12) with ArduPilot and INAV over ExpressLRS, and over mLRS 1.4.04, and tested by a tester on a RadioMaster GX12. Not yet tried on the Pocket or Boxer. 0.1.2 uses the whole width of 212 x 64 screens (Taranis X9D, X9D+, X9E), checked in the simulator but not yet on a Taranis; on 128 x 64 it looks the same as 0.1.1.

**Full guide: [OmniDeck Mono](docs/mono/README.md)** (install, keys, every page, settings, memory, problems).

- **Download:** `OmniDeck_Mono_0.1.3.zip` from the [OmniDeck Mono release](https://github.com/erwinquilloy/OmniDeck/releases/tag/mono-v0.1.3). Copy its `SCRIPTS` folder to the root of the SD card, then **MODEL › DISPLAY**, a screen, **Script**, **omnid**. Keep the `.luac` files: the radio runs out of memory compiling the telemetry code itself.
- **Pages:** Main (horizon, heading and home marker, and a labelled column: ALT, SPD, H, BAT, CUR, EF, TIM), Map (aircraft- or home-centred, wheel zoom, coordinates), Messages (ArduPilot), Flight stats (optional), Link check, Sensor check (optional). ENTER moves to the next page. The flight summary opens by itself at disarm and goes back to the start page after 15 s, and a flight log can be written to the SD card.
- **Settings:** SYS › Tools › OmniDeck Setup, per model: voice, message beeps, units, summary, flight log, voltage and low-altitude alarms, pack capacity, start page, map view, optional pages and link.
- **Units:** `m`, `km` above 999 m, `k` for km and km/h, `ft`, `mi`, `WH/km` and the rest as set in Setup.
- **Parameters:** use the [OmniDeck Param Editor](https://github.com/erwinquilloy/param-editor) 1.0.0 (ArduPilot, PX4 over mLRS, INAV 9.1+ with EZ Tune, Betaflight 4.5 / 2025.12 / 2026.6 with the sliders, stock ArduPilot 4.7+ over ELRS with the OmniDeck script; SYS › Tools › OmniDeck Params); OmniDeck Mono has no editor of its own.
- **Memory:** about 127 KB of Lua memory on a TX12 MK2; OmniDeck Mono 0.1.0 used about 97 to 107 KB, and 0.1.1 about 15 KB less; the Link check page shows it. Pages load one at a time.
- **Compared with the colour builds:** no map tiles, only the active waypoint on the map, no mission files or INAV mission download, no touch or tapes.

## Reporting a problem

Post it on the [Arduplane Stratos Discord](https://discord.gg/NrfaPSpEFp) with the radio model and its Ethos or EdgeTX version, the flight controller and its version, the link, and a photo of the **Sensor check** page. For a script error, send the exact text.

- **No telemetry on INAV or Betaflight:** discover the sensors again on the radio with the aircraft powered. After an **Ethos firmware update**, delete the model's sensors first and then discover again: stale sensors can make telemetry freeze and resume. If the model has already heard an ArduPilot (the old aircraft was still sending after a model change, or both fly on one model), OmniDeck keeps taking it for an ArduPilot: pick another model on the radio and come back.
- **Ethos 26, mLRS: the signal bar at the top is grey but OmniDeck shows telemetry:** expected. Ethos 26 never turns that bar on for this link, and OmniDeck judges the link from the sensor data instead. Needs OmniDeck 1.1.0 or later.
- **Horizon level on INAV over S.Port or F.Port:** turn on **Use Pitch & Roll sensors in telemetry** in INAV.
- **Flight time 00:00 on ArduPilot on the bench:** expected. It only counts while ArduPilot reports it is flying.
- **No flight summary:** the aircraft has to be armed for at least 10 s.
- **Tiles not listed:** check the folder path and capitals, then restart the radio.
- **Display steps every few seconds on TBS Crossfire with ArduPilot:** Crossfire is in its 50 Hz mode; see [ArduPilot over TBS Crossfire at 50 Hz](#ardupilot-over-tbs-crossfire-at-50-hz). Force 150 Hz on the transmitter for a smooth horizon.
- **M (MSL) doesn't show:** it needs a 3D fix, on Betaflight best before arming. INAV and Betaflight over mLRS also need Tx Ser Port = cbridge.
- **Betaflight over mLRS shows no firmware version, or no ALT without a GPS module:** set **Tx Ser Port = cbridge** in the mLRS Lua script (Tx section), then store and restart the module. The version also needs Betaflight 2026.6 or later.
- **No ALT and no vertical speed on Betaflight 4.5 or older over ExpressLRS / Crossfire:** turn on the GPS feature (CLI: `feature GPS`, then `save`). A GPS fix isn't needed with a barometer. ALT stays at 0 until the quad is armed.
- **ArduPilot over ExpressLRS, the vertical speed misses short climbs:** run **Discover new sensors** on the radio once, with the aircraft powered (ArduPilot 4.6 or later). OmniDeck then also reads the `VSpd` (EdgeTX) or `VSpeed` (Ethos) sensor. Climbs shorter than about half a second can still be missed.
- **Betaflight's heading doesn't follow the compass:** see [Heading on Betaflight](#heading-on-betaflight).
- **EdgeTX "CPU limit" or widget missing:** run OmniDeck Check; update to EdgeTX 2.11 or later.
- **PARAMS page says "The flight controller doesn't answer":** check [what you need](#parameters-and-missions-what-you-need). Over ELRS or Crossfire it needs ArduPlane Stratos v2.2.1 or later; over mLRS, Tx Ser Port = cbridge; ELRS in MAVLink mode and Crossfire at 50 Hz can't carry it. Over S.Port / F.Port check the passthrough setting on the receiver's port.
- **PARAMS page says "Parameters need INAV 9.1 or later on this link" or "Parameters need Betaflight 4.5, 2025.12 or 2026.6":** the flight controller's version is one the page can't work with over this link (it names the version when it knows it). Update it, or use INAV or Betaflight Configurator. INAV 7, 8 and 9.0 work over mLRS with mspX.
- **Rows stay "..." or turn "n/a" over a weak link:** ENTER on an n/a row asks again. "n/a" on a strong link means the flight controller has no such parameter.
- **No mission on the map with ArduPilot mission download On:** the same requirements as the PARAMS page, but the download needs Stratos v2.2.1 or later on every link except mLRS.

## Development

The shared code in `scripts/omnideck/` runs on Ethos as it is. On EdgeTX, `edgetx/WIDGETS/OmniDeck/etx.lua` provides the Ethos-style calls over EdgeTX's, and all shared modules stay valid Lua 5.2.

- **Ethos simulator:** `python tools/sim.py [outdir] [--sport] [--native] [--tiles] [--res 800x480|480x320|480x272]` runs the widget in Lua 5.4 (lupa) against a stubbed Ethos API, feeds a simulated flight encoded as `AP_Frsky_SPort_Passthrough.cpp` does (or native sensors with `--native`), checks the decoded values and renders every page to PNG.
- **EdgeTX simulator:** `python tools/sim_edgetx.py [outdir] [--sport] [--native]` runs it in Lua 5.2 with EdgeTX's instruction limit (about 20,000 Lua instructions per widget call) and checks decoding, pages, touch, sound, link loss, the Setup tool and a 120-waypoint mission. The heaviest page must stay within 88 % of the limit.
- **EdgeTX build:** `python tools/build_edgetx.py <SD root> [--audio <voice folders>]` writes `WIDGETS/OmniDeck/` and the tools.
- **Voice packs:** `python tools/voicepack.py <folder> Aria Guy` builds packs from `tools/phrases.psv`.

## Credits

OmniDeck is written by Erwin Quilloy. It builds on what these projects worked out first; their code was read as reference.

- **[Yaapu FrSky Telemetry Script](https://github.com/yaapu/FrskyTelemetryScript)** by Alessandro Apostoli (yaapu): ArduPilot passthrough decoding, status-text and sound handling, and the flight timer that follows ArduPilot's flying flag. Its sound file names let Yaapu voice folders work as OmniDeck packs.
- **[ETHOS Mapping Widget Revisited](https://github.com/b14ckyy/ETHOSMappingWidget-Revisited)** by Marc Hoffmann (b14ckyy): the tile folder layout OmniDeck reads, and Ethos file and settings-storage behaviour. Originally by yaapu.
- **[High Resolution Map Generator](https://github.com/MartinovEm/High-Resolution-Map-Generator)** by Emiliyan Martinov (MartinovEm): the web tool that makes the map tiles.
- **[INAV Telemetry Dashboard for Ethos](https://github.com/iNavFlight/ETHOS-Telemetry-Dashboard)** by Rob Thomson (iNavFlight): INAV and Betaflight sensor names over CRSF and S.Port, flight-mode and arming decoding, and creating the sensors Ethos doesn't discover on R9.
- **[iNav OpenTX Telemetry Widget](https://github.com/iNavFlight/OpenTX-Telemetry-Widget)** (iNavFlight): how INAV flight time is counted, from arming.
- **dashx Project:** reading Ethos's own telemetry-lost flag, so a lost link shows at once.
- **[LeoBar (leobarua)](https://github.com/leobarua):** hardware.
- **[Marcin J (jaroszmm)](https://github.com/jaroszmm):** contributor and tester, and credit for the TOOLS page and the RTN previous-page patch.
- **[MomoBrut](https://github.com/MomoBrut):** the LRS main page layout (his design, and a great many ideas and tests that shaped it, including REM, the home arrow and the battery bars), tester, PX4 tests, and credit for the Betaflight SLIDERS patch.
- **Shawn Underwood:** found and reported the Ethos 26 bug where OmniDeck showed no telemetry over mLRS with INAV.
- **Testers:** thank you to everyone who tested the pre-release builds and sent feedback.
- **Voices:** Aria and Guy are generated with Microsoft Edge text-to-speech voices.

## Licence

OmniDeck is free software under the [GNU General Public License v3.0](LICENSE).

## Support

OmniDeck is free. If it helps you fly, a coffee keeps it going: PayPal [$10](https://paypal.me/iamwinq/10USD) · [any amount](https://paypal.me/iamwinq), or [Ko-fi](https://ko-fi.com/windfpv).
