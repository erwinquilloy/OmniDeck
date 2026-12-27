# Changelog

OmniDeck for colour radios (FrSky Ethos and EdgeTX) and OmniDeck Mono for black-and-white EdgeTX radios. Newest first. Each entry lists what changed since the previous public release, as it behaves in that version. The parameter tool for black-and-white radios, the [OmniDeck Param Editor](https://github.com/erwinquilloy/param-editor), has its own releases.

- [OmniDeck 1.1.1](#omnideck-111)
- [OmniDeck 1.1.0](#omnideck-110)
- [OmniDeck 1.0.1](#omnideck-101--2026-12-07)
- [OmniDeck Mono 0.1.3](#omnideck-mono-013--2026-12-07)
- [OmniDeck 1.0.0](#omnideck-100--2026-11-27)
- [OmniDeck Mono 0.1.2](#omnideck-mono-012--2026-11-27)
- [OmniDeck 0.4.1](#omnideck-041--2026-11-23)
- [OmniDeck Mono 0.1.1](#omnideck-mono-011--2026-11-23)
- [OmniDeck Mono 0.1.0](#omnideck-mono-010--2026-11-20)
- [OmniDeck 0.3.0](#omnideck-030--2026-11-12)

## OmniDeck 1.1.1

Changes since 1.1.0. Ethos (X20 family, X18 and other 480 × 320 screens) and EdgeTX colour radios.

### Map tiles on EdgeTX

- **No more empty map while flying:** since 1.0.1h the whole map could empty each time the aircraft crossed a tile edge, and even standing still on a tile edge with the GPS drifting ("the map outruns the tiles"). A number OmniDeck used to find each tile was too big for EdgeTX's Lua, whose numbers are 32-bit. The tiles now stay loaded and the map slides smoothly, as in 1.0.0.
- **The tiles around the screen load ahead**, the side the aircraft is flying towards first, so the next row is there before it scrolls in. EdgeTX's 2 MB for Lua pictures holds about 70 tiles, so on an 800 × 480 screen a few tiles can still fill in at the leading edge at speed.
- **Zoom change:** the old zoom is dropped at once (no stretched tiles) and the new zoom fills in from the aircraft outward, three tiles per screen update: 1 to 2 s on a TX16S MK2, about 2.5 s on an MK3.
- **2 MB for Lua pictures:** the tiles stay inside it, so the map no longer stays blank or half blank on an 800 × 480 radio (already in the EdgeTX 1.1.0 download of 20 December).
- The map's tiles take much less Lua time to draw.

### No "CPU limit" on EdgeTX

- **While the aircraft connects over mLRS** (Tx Ser Port = cbridge) OmniDeck no longer stops with "CPU limit": the mLRS data takes much less Lua work. Reported by [MomoBrut](https://github.com/MomoBrut).
- The update after a pause (start-up, coming back from a menu or another screen), the one that finds another model and the one that loads the PARAMS or mission code no longer stop OmniDeck with "CPU limit": they skip their drawing for a tenth of a second, and after a pause the telemetry that queued meanwhile is read after drawing.

### Updating on EdgeTX

- OmniDeck deletes the radio's old compiled files (`.luac`) itself at the first start of a new version (EdgeTX 2.9 or later), and the zips date every file at the build, so the radio always compiles the new code. No need to delete them by hand any more. If OmniDeck reacts slowly to taps after the update, restart the radio once more: see [Updating](README.md#updating).

### Telemetry link = Auto on EdgeTX

- PARAMS and TOOLS no longer stop now and then with "The flight controller doesn't answer" (seen with INAV 8 over mLRS). EdgeTX has one telemetry queue for all links, and Auto read it as CRSF and as S.Port in turn, which broke frames; FrSky links had the same fault the other way round. Auto now goes by the RF module that is switched on in the model.

### Changing models on EdgeTX

- With an ArduPilot still powered at the model change, a Betaflight or INAV on the new model stayed without telemetry until another model was picked: the last data of the old aircraft was read on the new model. It is thrown away now. If the new model still receives the old aircraft (the same ExpressLRS binding, model match off), unplug that one before changing models.

### PARAMS and TOOLS (Ethos and EdgeTX)

- **INAV 7, 8 and 9.0 over mLRS** (Rx Ser Link Mode = mspX, Tx Ser Port = cbridge, mLRS 1.5.01 or later on the Tx module). Over ExpressLRS, Crossfire, S.Port and F.Port they still need INAV 9.1 or later, and both pages now say so; with INAV 7 or 8 they opened, but no values loaded.
- **Reboot on ArduPilot:** the page goes to the main page about 1 s after the flight controller has restarted. Over ExpressLRS / Crossfire it stayed at "Reboot: sending..." for good. If the flight controller doesn't react, the page says "no answer".

### Map (Ethos and EdgeTX)

- **Home-centred map:** with map tiles it zooms back in only 12 s after the last zoom step (in or out), and only once the aircraft is well inside the closer zoom (about a quarter of the way to the edge, a third before). It no longer zooms in and out near the edge, reloading the tiles each time. Zooming out stays immediate.
- **Fixed view:** home is drawn from its own position, so it stays in place while the aircraft moves over the map.
- **Map tiles:** a new scan of the card's map folders (closing the settings, a settings re-read) no longer reloads the map when the tile set stays the same.

### Mission editor

- **Betaflight or INAV over mLRS MAVLink, and ExpressLRS MAVLink mode:** no **EDIT** button (EdgeTX, Ethos X20 family) and no mission download, as no mission can be sent there (as with PARAMS and TOOLS). An open editor closes once such a flight controller is recognised. Reported by [MomoBrut](https://github.com/MomoBrut).

### Altitude (MSL) and vertical speed

- **INAV over ExpressLRS, Crossfire and mLRS mspX** (Tx Ser Port = cbridge): **M** on the LRS layout is the real altitude above sea level. INAV 7, 8 and 9 send only the height above the start there, so OmniDeck asks INAV for its GPS altitude on the ground, after the 3D fix, and adds the height in flight.
- **Betaflight over ExpressLRS / Crossfire:** MSL from the GPS altitude. Disarmed, the height is 0 and MSL is the GPS altitude; armed, MSL is the ground's altitude plus the height. This also holds on Betaflight 4.5, whose GPS altitude turns into the height above the arming point once armed.
- **Betaflight over ExpressLRS / Crossfire, armed without a 3D fix:** the height comes from the barometer, and M stays off until there is a fix. Betaflight 2026.6 and later send the GPS's altitude without a fix too (-17 m on a u-blox): M showed that, and the height read -17 or stayed at 0. The same when the fix is lost in flight.
- **Betaflight over ExpressLRS / Crossfire, height or sea level:** older versions switch their GPS altitude to the height at the arm, 2026.6 and later don't. OmniDeck now tells them apart with the barometer. Before, up to 2025.12 the height read low by the field's own altitude on fields about 4 to 10 m above the sea, and on 2026.6 and later a fix lost or an altitude jump in the first 5 s after arming could show the sea level as the height for the whole flight.
- **MAX ALT in the flight summary, Betaflight up to 2025.12 over ExpressLRS / Crossfire:** it could be the field's own altitude instead of the highest height. These versions send the altitude above sea level again at the disarm, sometimes a moment before OmniDeck sees the disarm. MAX ALT now leaves that reading out on fields 15 m or more above the sea. ALT can still show it for a moment.
- **Betaflight over mLRS MAVLink / mavlinkX** (Tx Ser Port = cbridge): height and MSL now work as over ExpressLRS. MSL moves in 1 m steps with the radio's GPS alt sensor (EdgeTX: GAlt); before, it moved in 10 m steps from 100 m above sea level, and so seemed to stand still.
- **Vertical speed:** worked out from the altitude when none is sent (ExpressLRS, Crossfire). Betaflight 4.5 and older send none: the bar stayed at 0 when the model still had the sensors of a newer Betaflight, and it now follows a climb in about 1 s. These versions send the height only with the GPS feature on (`feature GPS`); with a barometer no fix is needed. Betaflight over mLRS always sends 0, so it is worked out there too; with mLRS 1.5 or later it follows a climb in about 1 s.
- **Betaflight over mLRS MAVLink / mavlinkX without a GPS module** (Tx Ser Port = cbridge): the height and the vertical speed work now. mLRS takes the height from a message Betaflight sends only with a GPS module, so nothing but the heading showed. The same when the GPS module drops out in flight.
- **ArduPilot 4.6 or later over ELRS:** the vertical speed updates two to three times as often on a fast link, about every 0.3 s. OmniDeck now also reads the climb rate ArduPilot sends as a normal sensor (`VSpd` on EdgeTX, `VSpeed` on Ethos; discover new sensors once). Reported by MomoBrut.
- **ArduPilot, before the 3D fix:** M on the LRS layout stays off until there is a 3D fix. It showed what the GPS sends without one, -17 m on a u-blox. Reported by MomoBrut.
- **Vertical speed bar on the HUD:** red while sinking, with a thin white frame (on the green too). The orange was hard to see on the brown ground. Suggested by MomoBrut.

MSL and vertical speed on Betaflight reported and tested by [MomoBrut](https://github.com/MomoBrut).

### Heading on Betaflight

- **Betaflight over ExpressLRS / Crossfire:** the quad's own heading (the radio's Yaw sensor), so with a compass it is right without a GPS fix and while hovering. It was the GPS course. Betaflight 2026.6 uses its compass only with `trust_mag = ON`. Reported by [MomoBrut](https://github.com/MomoBrut).

### Arming box and "ready to arm" voice

- Shown only where the flight controller tells it. Hidden for INAV, Betaflight and PX4 over MAVLink, where CHECKING ARMING stayed for ever or a PX4 got a READY TO ARM that meant nothing, and for Betaflight 4.5 and older over ExpressLRS / Crossfire, which could read READY TO ARM while arming was blocked. "Arming disabled" messages still show.

### Voice

- **Waypoint numbers on ArduPilot:** "Reached waypoint", "Passed waypoint" and "Reached command" now say the number too, in the radio's own voice, on every lap.
- **"GPS home acquired"**, only while disarmed: when ArduPilot has taken its position from the GPS (its message "EKF3 IMU0 origin set", about 10 s after a good 3D fix), or when INAV has set its home. It doesn't mean ready to arm. INAV: over S.Port, F.Port, ExpressLRS and Crossfire (on the last two not with `nav_extra_arming_safety` = ON), not over mLRS, which doesn't pass it on.
- **Angle mode on Betaflight 4.5 and older over ExpressLRS / Crossfire:** spoken now ("angle"), and shown as **ANGL**, as on newer versions. It showed STAB, the word these versions send, and had no sound. OmniDeck asks the flight controller for its firmware version first, so STAB shows for a moment and ArduPilot keeps its own STAB.

### Sensor check

- **The flight controller's firmware version** next to its name ("fc INAV 8.0.1"): INAV and Betaflight over ExpressLRS, Crossfire, S.Port, F.Port and mLRS mspX; ArduPilot over ExpressLRS, Crossfire and mLRS; Betaflight 2026.6 or later over mLRS MAVLink / mavlinkX. mLRS needs Tx Ser Port = cbridge; when it is missing the page says "no cbridge", for Betaflight from its first "Arming disabled" message on.
- A row for each antenna (**rssi1**, **rssi2**) on a diversity receiver; over CRSF the main page shows the stronger of the two. Reported by [MomoBrut](https://github.com/MomoBrut).
- A **baro** row (the radio's Altitude sensor), the mission on its own line, and header lines too wide for the screen go on in the next row.

### Settings

- **Main page layout:** LRS is the default, it was OG. A model whose settings were saved with 1.1.0 keeps its layout; the others show LRS after the update, also when coming from 1.0.x. To go back: Main page layout = OG.
- **Capacity shows (LRS):** a third choice, **mAh used**. The bar still shows what is left.
- **Battery mAh (INAV/BF only)** changes in steps of 50 mAh (it was 100 on EdgeTX).

## OmniDeck 1.1.0

Changes since 1.0.1. Ethos (X20 family, X18 and other 480 × 320 screens) and EdgeTX colour radios.

### Main page layouts (new)

Four main page layouts, set per model in the settings under **Main page layout**:

- **OG**, the default: the main page as it was in 1.0.x.
- **Neo**: a narrower HUD with HOME and FLIGHT TIME under it, a smaller minimap and six larger data blocks with bigger figures, for reading outdoors.
- **Blitz**: no minimap; link, speeds and battery as bars, with red marks at the flight's highest current and speeds and lowest cell voltage.
- **LRS**, a big horizon with numbers around it (the layout is [MomoBrut](https://github.com/MomoBrut)'s design, shaped by his many ideas and testing): on the HUD the OG speed ladder, with **GS** and **WS** (wind speed with a direction arrow, ArduPilot only) under the speed pointer (WS always at the bottom, level with **V**, so it does not move when GS is not shown), **M** (MSL) under the altitude pointer and **V** (vertical speed) at the bottom; the top-right panel beside it; under the HUD three columns, **RSSI / LQ / PWR**, **HOME / DIST / REM** and **CURR / EFF / TIME**; and a last panel with a **house** icon and a blue **home arrow** (the arrow points to home against the nose; hidden without a home position and a heading), the **GPS position** and two bars, the battery and the capacity. Times past 99 minutes show as `123:45`, a size smaller. The readings are the same size on Ethos and EdgeTX for the same screen size.
- **REM** (LRS): the flight time left before you must turn home to land with the reserve still in the pack. It uses the mAh burned per second since arming and, with a GPS home, takes off the time to fly home at the flight's average ground speed. `--:--` until armed, 30 s of flight time, a battery capacity and the mAh used are known (and always on INAV / Betaflight over S.Port / F.Port, where the fuel reading may be a percent). Amber under 2 minutes, red at 0.
- **REM reserve (LRS)** (new setting): the part of the pack kept back, 0 to 50 % (20 % by default).
- **Battery block shows** (Battery voltage / Average cell) also applies to LRS: the bar's figure is the pack or the average cell, the other as the small line.
- **Capacity shows (LRS)** (new setting): **mAh** (the default: the mAh left, the percent as the small line) or **%** (the percent, the mAh as the small line). Without a battery capacity the bar shows the mAh used.
- On EdgeTX the LRS panels come as a pre-drawn picture for 480 x 272 (TX16S MK2, Jumper T15), 480 x 320 (TX15) and 800 x 480 (TX16S MK3); other sizes draw them live.
- **RSSI** over CRSF is the better of the receiver's two antennas (1RSS, 2RSS), on every layout. Credit: [MomoBrut](https://github.com/MomoBrut).

Your settings stay as they are, and a new model starts on OG.

### Updating (reminder)

After copying the new files, **delete every `.luac` file**: Ethos in `scripts/omnideck/`, `x18/` and `x20/`; EdgeTX in `WIDGETS/OmniDeck/` and its folders plus `OmniDeck Setup.luac` and `OmniDeck Check.luac` in `SCRIPTS/TOOLS/`; then restart the radio. The steps are in the README under [Updating](README.md#updating).

### Map tiles (changed)

The [High Resolution Map Generator](https://martinovem.github.io/High-Resolution-Map-Generator/) has **OmniDeck** as an output target (sub-target **OmniDeck - ETHOS** or **OmniDeck - EdgeTX**): the tiles go to the right folder for your radio by themselves. Tiles made before stay valid. See [Map tiles](README.md#map-tiles).

### RPM in the throttle block (new)

- Setting **Throttle block shows**: Throttle (the default, as before) or RPM, on Neo and OG.
- RPM shows ArduPilot's RPM1 and RPM2 from its passthrough telemetry, averaged when both are there (a sensor reading 0 counts as missing), with the throttle percent as the small line and the throttle bar kept. More motors: `RPM1_TYPE` 5 with `RPM1_ESC_MASK`, which ArduPilot averages into RPM1.

### Stock ArduPilot over ExpressLRS / Crossfire (new)

- **The OmniDeck script** for ArduPilot 4.7 or later without Stratos: [`omnideck_params.lua`](https://github.com/erwinquilloy/OmniDeck/blob/main/ardupilot/omnideck_params.lua), also as `OmniDeck_ArduPilot_script.zip`. Copy it to `APM/scripts` on the flight controller's SD card, set `SCR_ENABLE` = 1 and reboot; the messages show "OmniDeck params: CRSF mailbox NN". Needs 2 MB flash (H7 / F7). ExpressLRS in Link Mode Normal.
- It adds an entry to ArduPilot's CRSF menu; OmniDeck writes its requests into it and the script answers in ArduPilot's own CRSF reply. OmniDeck finds it by itself once a request goes unanswered, and never reads the OSD parameter slots of ArduPilot's menu (reading one with no parameter behind it crashes ArduPilot 4.7.x). Stratos keeps its own MAVlite and never uses the script.
- **PARAMS:** every list, read and save, about 0.2 s a parameter.
- **TOOLS:** Baro / airspeed zero, Compass (nose north) and Reboot, disarmed. Level, Accel and Gyro answer "not in this firmware": ArduPilot can't run them from a script. Use Stratos or mLRS cbridge for those.
- **Missions:** download onto the map (checked every 60 s while disarmed through the script) and the mission editor's Send (disarmed).
- ArduPilot stops its telemetry for 5 s after each parameter answer while disarmed: the screen's values may stand still that long, and the edges no longer flash red for it, on any page.
- Needs a firmware with Lua scripting and the OSD parameter menu (most H7 / F7 builds). Boards without a card slot work when ArduPilot uses onboard flash as its card: copy the script with Mission Planner's MAVFtp.
- Bench-tested on stock ArduPlane 4.7.3 over ELRS.
- **No red edges** while the PARAMS page or the mission download talks to stock ArduPilot over ExpressLRS: ArduPilot pauses its telemetry for 5 s after each parameter answer, so OmniDeck now leaves it a gap every few seconds.

### PARAMS page

- **Betaflight SLIDERS** (new first group): the Configurator's tuning sliders over MSP simplified tuning: PID sliders off / RP / RPY, master multiplier, P & I, D, FF, dynamic damping, I, pitch:roll D and P / I / FF, gyro and D-term filter sliders (on / off, multiplier). Shown as in Configurator (1.00 = default). A save sends all sliders and Betaflight works out the PIDs, feedforward and filters again; the other groups are read again. While the PID sliders are on, a PID changed by hand is overwritten at the next slider save. 71 Betaflight settings in all. Credit: [MomoBrut](https://github.com/MomoBrut).
- **INAV EZ TUNE** (new group after MC PID): `ez_enabled`, response, damping, stability, aggressiveness, axis ratio, filter, rate, expo, snappiness. A change is applied at once (OmniDeck asks INAV for its PIDs, which makes it run EZ Tune) and the hover PIDs are read again. Hidden on a plane; on a VTOL it can be changed in multirotor mode only. 72 INAV settings in all.
- Rows of the SLIDERS and EZ TUNE groups show their labels instead of the CLI names.
- **Your `params.txt` is never replaced** by an update: the zips carry `params_starter.txt`, and the first time Params page = User finds no `params.txt`, OmniDeck makes it from the starter. Setting names in it can be up to 40 characters.
- **Opens with nothing picked:** the open group shows, but no group is highlighted. ENTER turns to the next page and RTN to the previous one, as on TOOLS. The wheel highlights a group; RTN steps back one level at a time (editor, rows, groups, nothing picked, previous page). The button in the lower right reads **NEXT >** with nothing picked and **< BACK** in a group. Leaving the page and coming back starts with nothing picked again.
- **PX4 over mLRS:** no "The flight controller doesn't answer" flash while the mLRS bridge is still waking up.
- **INAV over S.Port / F.Port:** an INAV start-up read that never gets an answer no longer leaves the page empty (INAV 9.1 + F.Port); OmniDeck goes on without it. On the X20 family the settings also load faster: up to 4 request frames an update, and more time before a read is asked again.

### Voice

- **ArduPilot warnings spoken:** VTOL thrust loss, crash detected, critical battery, vibration compensation on, landing complete, fence breached and fence breach cleared, and ArduPlane Stratos's VTOL motor check ("VTOL motor failed. Back to fixed wing").
- **More flight modes:** INAV Launch, Betaflight Autopilot and GPS Rescue, Rover Dock and Steering.
- **New voices:** Ava (US), Liam (Canada), Ryan (UK).
- **Voice packs are a separate download** (`OmniDeck_Voice_Ethos.zip`, `OmniDeck_Voice_EdgeTX.zip`, one zip per extra voice). Extracted once at the card's root, they stay through OmniDeck updates. The new call-outs need the 1.1.0 packs; an older pack stays silent for them. The Ethos Suite package still has Aria and Guy built in.

### Map

- **Ethos:** after a zoom change the whole screen of tiles is loaded and drawn at once, with "ZOOM n" over the map for a second, as in Yaapu.
- **EdgeTX:** after a zoom change the old zoom stays, stretched, until the new one has loaded; no blinking when the zoom changes again before that, and no several-step jump on the auto zoom-out. Tiles one past each edge load ahead.
- **Home centred with tiles:** the auto zoom uses the whole map: it zooms out only when the aircraft nears the map's own edge, and back in sooner on the way home.
- **EdgeTX:** the aircraft arrow on the minimap and the map page has a thicker black border, and the NO FIX / NO POSITION label sits between the two rings (all layouts).
- **Map view Fixed** (new, as in Yaapu): the map stands still and the aircraft moves over it; within 15 % of an edge the map moves to a new centre a quarter screen ahead along the track. North up.
- **EdgeTX, aircraft centred:** the map slides on between position updates and eases onto each new one, instead of jumping. The main page minimap keeps the map page's tiles, so the map page no longer reloads them each time.
- **No freeze without a GPS fix:** a GPS with no fix could send positions anywhere on Earth, and zooming in on the map page froze the radio (X18). Lines far off the map are now cut before drawing, and a position counts only with a 3D fix (ArduPilot) or 5 or more satellites (INAV, Betaflight). The map shows **NO GPS** with no GPS, and **WAITING FOR GPS FIX** with the satellite count (minimap: **NO FIX**) until the fix, then **WAITING FOR POSITION** (minimap: **NO POSITION**) while a 3D fix has no position yet: white on a black box, a quarter of the map below the centre (clear of the aircraft and home), in a font sized to the screen.

### Links and flight controllers

- **PX4 over ExpressLRS / Crossfire** is recognised from PX4's own CRSF mode names. No ARMED from the start (PX4 sends no armed state over CRSF, so none is shown, and no flight summary or armed / battery call-outs). PX4 sends "Auto" for Hold, Takeoff, Land, Follow Me, Precision Land and Descend, and "Unknown" for Position Slow, Orbit and VTOL Takeoff: shown and spoken as sent. PARAMS says it needs mLRS cbridge; TOOLS has no tools for PX4.
- **PX4 plane:** Position and Hold keep those names, as QGroundControl shows them.
- **ExpressLRS MAVLink mode** is recognised: PARAMS and TOOLS say at once that they need Link Mode Normal or mLRS, and the sensor check shows "AP/PX4 (ELRS MAVLink mode)".
- **No false PX4:** stock ArduCopter over ELRS with the OmniDeck script was taken for a PX4 (the STABILIZE mode text, read before the frame type arrived, looked like PX4's) and the PARAMS page showed the PX4 list. OmniDeck now waits for the frame type. PX4 over mLRS without cbridge is no longer called ExpressLRS MAVLink mode. Found and tested by [MomoBrut](https://github.com/MomoBrut).
- **No wrong mode for a moment:** a mode other than the one shown counts only when two telemetry packets in a row say so (one bad packet never reaches the screen or the voice); a failsafe shows at once.
- **No false INAV / Betaflight on ArduPilot:** a status text hit by dropped packets can lose its lower case and look like INAV's OSD message; one such text made an ArduPilot flight controller read as INAV or Betaflight for a few seconds, so Manual showed as ACRO and FBWA as ANGLE. An all-caps text now counts only when a second one follows within 20 s (INAV repeats its message every second or so; "INAV:" and "Arming disabled:" texts still count at once). Over mLRS the HEARTBEAT that names the autopilot is believed only with a correct CRC.

- **Ethos 26 with mLRS (INAV):** OmniDeck showed NO TELEMETRY although every sensor was live. Ethos 26 never raises its "telemetry active" flag on that link (its signal bar stays grey). OmniDeck now believes the flag only after it has seen it on once; until then it judges the link from the data (frames arriving, or roll, RSSI, voltage or pitch changing). On Ethos 1.6.x the flag still decides at once. Credit: Shawn Underwood, who found and tested it.
- **INAV over F.Port: roll or pitch missing on some boots.** Ethos had not yet found INAV's roll or pitch sensor and OmniDeck took a dead sensor with the same name instead. A sensor with no value is now only a fallback, and OmniDeck creates INAV's missing roll and pitch sensors itself (up to three tries, never a duplicate).

### Keys

- **RTN turns to the previous page** (credit: [Marcin J (jaroszmm)](https://github.com/jaroszmm)), as ENTER turns to the next: Main, Map, Messages, flight summary, sensor check and TOOLS. On EdgeTX a short RTN; a long RTN still leaves full screen. On PARAMS and TOOLS, RTN first closes what is open, one level at a time, then turns to the previous page.

### mLRS

- **INAV over mLRS** (Rx Ser Link Mode mspX, Tx Ser Port cbridge) needs **mLRS 1.5.01 or later on the Tx** module. On 1.5.00 the Tx turns MSP off on the CRSF bridge and the radio gets no telemetry at all. The receiver can stay on 1.5.00: a 1.5.01 Tx binds it. mLRS 1.5.01 is a pre-release ([mLRS#560](https://github.com/olliw42/mLRS/pull/560)); the official 1.5.00, also as re-released, doesn't carry MSP over the bridge.

### Settings

- **The OmniDeck version** shows on the first line of the widget settings (Ethos) and in the OmniDeck Setup title (EdgeTX).

## OmniDeck 1.0.1 — 2026-12-07

Changes since 1.0.0. Ethos (X20 family, X18 and other 480 × 320 screens) and EdgeTX colour radios (TX16S MK2 480 × 272, TX16S MK3 800 × 480).

### PX4 over mLRS (new)

- **Flight mode** in the top bar with the names QGroundControl shows: Manual, Altitude, Position, Position Slow, Orbit, Hold, Mission, Return, Takeoff, Land, Follow Me, Precision Land, VTOL Takeoff, Guided Course, Acro, Offboard, Stabilized, Rattitude, Simple, Termination, Altitude Cruise; Descend and Parking as PX4 calls them (QGroundControl has no name for them). It comes from mLRS's mode text and needs **mLRS Tx firmware from 2026-11-29 or later**; with the official mLRS 1.5 the top bar stays on STABILIZE / MANUAL (mLRS sends PX4's mode only as text). OmniDeck takes the aircraft for a PX4 once that text has named a PX4 mode for 2 s.
- **Fixed wing:** Position reads **Cruise** and Hold **Orbit**, PX4's and QGroundControl's names for a plane. A VTOL keeps Position and Hold.
- **Return shows its type:** "Return Home", "Return Land", "Return Path", "Return Near", "Return Short", "Return Rally", "Return Batt" for `RTL_TYPE` 0 to 6, read through the mLRS bridge (cbridge) when the PX4 connects and each time Return starts, also with the PARAMS page off; plain "Return" without cbridge. The voice stays "Return".
- **Voice:** every PX4 mode, and PX4's messages worth hearing (takeoff and landing detected, failsafe, low / critical / emergency battery, ground station link lost and regained, arming denied, preflight check failed, pilot took over, mission complete, no valid mission, mode change failed, terrain collision risk). In every voice pack, Italian included.
- **PARAMS page for PX4**, over mLRS with Tx Ser Port = cbridge: built-in lists from the PX4 1.17 parameter reference, picked by the vehicle type PX4 reports.
  - Copter, 40 parameters: FLIGHT, TKO/LAND, RETURN, FAILSAFE, BATTERY, RATE PID, ATTITUDE.
  - Plane, 46 parameters: FLIGHT, TECS, LAUNCH, LANDING, RETURN, FAILSAFE, BATTERY, RATE PID, ATTITUDE.
  - VTOL: the plane list, then the copter groups it doesn't have yet, named MC ....
  - Option rows by PX4's names (with PX4's gaps in the values); each save sent as the parameter's own type (whole number or decimal) and read back.
  - In flight with Gains and trim: RATE PID and ATTITUDE.
  - On Ethos the PX4 code and lists load only when a PX4 is connected, so other aircraft use no extra memory.
  - PX4 parameters need mLRS: ExpressLRS, Crossfire and S.Port can't carry PX4's MAVLink to the radio.

### TOOLS page (new)

Credit: [Marcin J (jaroszmm)](https://github.com/jaroszmm).

- One tap does what a stick command or a ground station button does, on the X20, X18 and EdgeTX. Off by default: widget settings (Ethos) or OmniDeck Setup (EdgeTX), "Tools page" = On. OmniDeck finds the flight controller by itself and shows its buttons:
  - **INAV:** calibrate Acc / Mag, profile 1-3, battery profile 1-3, Save, Reboot.
  - **Betaflight:** calibrate Acc / Mag, PID profile 1-4, rate profile 1-4, Acc trim (pitch / roll, one step a tap, as the stick trims), Save, Reboot. Profile and trim changes are saved after the disarm.
  - **ArduPilot:** Level, Accel (simple, model level), Gyro, Baro / airspeed zero, Compass with the nose pointing north (ArduPilot's "large vehicle" calibration, needs a GPS fix), Reboot. Stock ArduPilot over S.Port / F.Port: only Baro and Reboot. ArduPlane Stratos 2.3.1 or later: all of them, over S.Port / F.Port and ExpressLRS / Crossfire. mLRS (cbridge): all of them on any ArduPilot.
  - PX4: no tools (calibrate in QGroundControl).
- Reboot and Compass ask for a second tap. Every button is locked while armed.
- Once a reboot has gone out, the page closes to the main page while the flight controller restarts. A refused reboot stays on the page, with the reason.
- Calibrations show their progress on INAV and Betaflight, which don't say themselves when a calibration is done:
  - **INAV Acc** takes 6 sides, one tap each, starting level. The page counts them ("Acc 3/6 done. Next: nose down, left down, right down"), says when INAV has saved the result, or that it failed and has to start again level. A tap on a side already taken, or with the model moving, says "nothing new taken". Once INAV is calibrated, only a tap with the model level starts a new set.
  - **INAV Mag** counts the seconds of turning and shows the new offsets once INAV has saved them.
  - **Betaflight:** "Acc calibrated and saved". Mag: saved, or "no movement within 15 s, nothing saved".
  - Mag says "No compass found" when the flight controller has none, or its firmware was built without compass support (Betaflight `USE_MAG`, the MAG option of the online build), instead of sending it.
- The page comes right before PARAMS, so BACK on PARAMS goes to the main page.

### PARAMS page

- **ArduCopter and Rover lists** (new), picked from the vehicle type ArduPilot sends with the telemetry:
  - ArduCopter and helicopters, 51 parameters: FLIGHT, TKO/LAND, RTL, FAILSAFE, ARMING, RATE PID, ANGLE.
  - Rover and boats, 35 parameters: SPEED, STEERING, NAV, FAILSAFE, ARMING, STEER PID, SPEED PID.
  - Planes and VTOLs keep the 77-row list. Until the type arrives the page says "Reading the vehicle type"; with none after 6 s it shows the plane list.
  - Every name checked against ArduPilot 4.7.3's parameter list.
- **Setting "Params page": Off / Auto / User** (was "Params page (ArduPilot, INAV)", Off / On; On becomes Auto).
  - **Auto:** the built-in list for the flight controller and vehicle.
  - **User:** your own list from `params.txt`, which has one part per flight controller or vehicle: `@plane` (rows before any `@` line too), `@copter`, `@rover`, `@px4_copter`, `@px4_plane`, `@inav`, `@bf`. The part for what is connected is the whole list; a flight controller or vehicle with no rows in the file keeps its built-in list, and the page says so.
  - A built-in name keeps its option names, the arming-check list, the quadplane rule, INAV's units and its in-flight rule; a line can set its label, step and unit (ArduPilot also min / max). Other ArduPilot, INAV and PX4 names work too; Betaflight has only its own 58. `[GROUP] flight` makes a group's rows changeable in flight.
  - The page says which list is in use ("Your list: params.txt @plane") and how many lines it skipped, with the first one's line number.
  - The zips have a `params.txt` to start from (a short list per part, rows off with `#`) and `params_example.txt` with every built-in list in the same format.
- **Changed:** `params.txt` no longer adds rows to the built-in list (1.0.0 did, with the page On). Its rows show only with Params page = User, and then they are the whole list.
- **Big step buttons move ten steps of the row** and are labelled with the real jump: the X18's -10 / +10 (for example -500 / +500 on a 50 ms step), and on the X20 and EdgeTX a row above - + where it fits. They used to say ±10 whatever the step. The INAV throttle rows are back to a 10 µs step on the X18, as on the other radios.
- An n/a row of the open group is asked again by itself after 10 s over mLRS (30 s before), since an answer can be lost on the way.
- **Fixed (EdgeTX):** saving a Betaflight setting over mLRS (MSP over cbridge) could stop the widget with a "CPU limit" script error. The MSP checksum is now worked out four bits at a time.

### Messages

- **A repeating set of messages groups too.** ArduPilot repeats its PreArm checks in a cycle (compass, GPS, battery ...): each one now stays one line with a count, for example "PreArm: GPS 1: Bad fix (x14)", moved to the bottom when it comes again, instead of filling the page. A message seen again within the last 10 lines or 2 minutes joins its line; later it gets a new one. A repeat still beeps (by the Message beep setting); a spoken message is said only the first time.

### Map (EdgeTX)

- **No more blank map while zooming.** The tiles of the last zoom stay on screen, stretched, until the new zoom's tiles have loaded, and zooming back shows them at once without reading the SD card. The TX16S MK3 uses less of EdgeTX's Lua time while zooming (76 % of the limit at most, from 90-95 %). Ethos maps are unchanged.
- **EdgeTX: one tap turns the page.** On the TX16S MK3 a tap sometimes needed a second one: on the busy main and map pages EdgeTX can drop the touch's press, and a touch that ended without its "tap" event was ignored. It now counts; a drag stays a drag.

### mLRS

- **INAV and Betaflight over mLRS MAVLink are no longer taken for ArduPilot.** mLRS turns any flight controller's MAVLink into ArduPilot-style telemetry, so OmniDeck used to show "fc ArduPilot" and ArduPilot mode names (Betaflight's Acro read MANUAL). With mLRS Tx Ser Port = cbridge, OmniDeck now reads the flight controller's heartbeat: Betaflight modes get their own names (Acro, Angle, Horizon, Alt Hold, Pos Hold, Autopilot, Rescue, Failsafe; Betaflight 4.5, 2025.12 and 2026.6), the sensor check page shows "fc Betaflight (MAVLink)" or "fc INAV (MAVLink)", and the TOOLS and PARAMS pages say they don't work over MAVLink. Without cbridge, and over **ExpressLRS in MAVLink mode** (tester report: "Ardupilot detected", ArduPilot modes, NOT READY and the ArduPilot parameter list on Betaflight 2026.6 / 2026.12), OmniDeck recognises the flight controller from its messages: Betaflight 2026.6 and later from its "Arming disabled: ..." text, INAV from its OSD message (sent in capitals, "WAITING FOR GPS FIX") or INAV 10's "Notice: INAV: Entering ..." (INAV 10 also sends "Arming disabled: ..."; its INAV texts win). INAV 10's mode text gives the exact name, Angle Hold included. Then Betaflight and INAV modes get their own names (INAV's from the ArduPilot mode INAV sends; on a plane Horizon and Angle Hold both show HORIZON, on a copter Angle and Horizon both ANGLE; Course Hold, which INAV 9.1 sends with the failsafe number, shows CRS HOLD unless the failsafe flag is set, and a failsafe landing shows LAND), there is no READY / NOT READY guess, and **PARAMS leaves the page cycle** like TOOLS (parameters need MSP, which MAVLink doesn't carry). Betaflight 2025.12 sends no such text. An ArduPilot message later (another aircraft on the same model) switches back.
- **Faster PARAMS at 50 Hz:** the radio reads more bridge frames per update while the PARAMS page or a mission waits for answers (X20 and X18 up to 12; EdgeTX up to 12, the extra ones only while the update has CPU to spare).
- A missing answer is asked again after three times the measured answer time (2 to 8 s) instead of a fixed 3.5 s.
- **Ethos uses less Lua memory** on the PARAMS page over mLRS: bridge frames are read in place, the MAVLink stream is not parsed while nothing waits for an answer, and Lua's memory is collected a little each update. This fixes an X20S restarting into emergency mode while reading at 19 Hz.
- **Sensor check page:** "mLRS bridge in" (bytes and frames a second, frames EdgeTX dropped), "Param answers" (count, average / longest / last time, asked again, n/a) and **lost %**, the share of the aircraft's MAVLink stream that never reached the radio.

### Flight modes

- **Rover and boats** show their own mode names (Rover 4.7.3): HOLD read "ACRO", and STEERING, DOCK, SMART RTL had no name. A rover's HOLD says "Hold" in the voice.

## OmniDeck Mono 0.1.3 — 2026-12-07

Changes since Mono 0.1.2 (black-and-white EdgeTX radios).

- **PX4 over mLRS:** the flight mode with the names QGroundControl shows (Position, Hold, Mission, Return ...; Cruise and Orbit on a plane), from mLRS's mode text, as in OmniDeck 1.0.1. Needs mLRS Tx firmware from 2026-11-29 or later; with the official mLRS 1.5 the mode stays on STABILIZE / MANUAL. Return shows plain "Return" (the return type needs the mLRS bridge, which Mono doesn't read: TX12 memory).
- **Voice:** PX4's modes and messages (takeoff / landing detected, battery levels, ground station link lost / regained, arming denied, ...). The Aria and Guy packs in the zip have the new clips.
- **Rover and boats:** their own flight mode names (HOLD showed "ACRO"); a rover's HOLD says "Hold".
- Busiest update 7,300 Lua instructions on 128 x 64 (was 7,200), 8,800 on 212 x 64: well inside EdgeTX's limit.
- Parameters for PX4, ArduCopter and Rover, and your own list: [OmniDeck Param Editor](https://github.com/erwinquilloy/param-editor) 0.3.0.

## OmniDeck 1.0.0 — 2026-11-27

Changes since 0.4.1. Ethos (X20 family, X18 and other 480 × 320 screens) and EdgeTX colour radios (TX16S MK2 480 × 272, TX16S MK3 800 × 480).

### PARAMS page for INAV (new)

- Change INAV settings from the radio, on the X20, X18 and EdgeTX. Needs **INAV 9.1.0 or later**: INAV 7 and 8 can't carry the setting commands over the radio link, and INAV 9.0.x answers them without the values (fixed in 9.1.0). Those versions get "Parameters need INAV 9.1 or later".
- Links: ExpressLRS (Link Mode Normal) and TBS Crossfire at 150 Hz, S.Port / F.Port, and mLRS with a test mLRS Tx firmware ("MSP over cbridge"; stock mLRS drops the radio's MSP).
- 62 settings in 8 groups: FLIGHT, LAUNCH, NAV, RTH, LANDING, MISSION, FW PID, MC PID. Named as in the CLI and shown in plain units (degrees, m, m/s) where INAV stores decidegrees, cm and cm/s. Ranges and choice names come from the flight controller; a setting it doesn't have shows n/a.
- Save: INAV sets the value, OmniDeck reads it back, then stores it in EEPROM while disarmed ("Saved, verified and stored").
- In flight: OmniDeck asks INAV itself whether it is armed. With "Gains and trim" the PID groups, level trim and hover throttle can be changed; they work at once and are stored after the disarm, on any page ("NOT STORED" on the hint line until then).
- VTOL (`mixer_control_profile_linking` ON): the active profile only, shown on the hint line. Hover PIDs can be changed only in multirotor mode and plane PIDs only in fixed-wing mode.
- The INAV mission download pauses while the page talks to INAV.

### PARAMS page for Betaflight (new)

- Change Betaflight settings from the radio, on the X20, X18 and EdgeTX: **Betaflight 4.5, 2025.12 and 2026.6** (MSP API 1.46, 1.47, 1.48), over ExpressLRS / TBS Crossfire (150 Hz) and S.Port / F.Port. Checked on a quad with Betaflight 2026.6 over ExpressLRS.
- Betaflight sends its settings as fixed blocks of bytes whose layout can change between versions. Another version gets "Parameters need Betaflight 4.5, 2025.12 or 2026.6" with the version it found, and nothing is written.
- 58 settings in 5 groups, named as in the Betaflight CLI:
  - **PID:** P, I, D for roll, pitch and yaw.
  - **FF D:** feedforward per axis; D max per axis and D max gain (4.5 calls these D min); FF transition, averaging, smoothing, jitter reduction, boost and max rate limit.
  - **TUNE:** anti gravity, I-term relax cutoff, TPA mode, rate and breakpoint, throttle boost, dynamic idle (in rpm), motor output limit, vbat sag compensation, thrust linear, angle limit.
  - **RATES:** RC rate, super rate and expo per axis (labels follow the rates type: Actual shows center / max rate in deg/s), throttle mid and expo, throttle limit type and percent.
  - **FILTERS:** gyro and D-term lowpass, dynamic notch (count, Q, min, max), RPM filter (harmonics, min). A build without the dynamic notch or RPM filter shows those as n/a.
- Choice settings show by name (TPA mode PD / D, throttle limit OFF / SCALE / CLIP, FF averaging OFF / 2_POINT / 3_POINT / 4_POINT).
- The active PID and rate profile only; the hint line shows the version, both profiles and the rates type. Switch profiles in Betaflight; the page follows.
- Save: the block is read fresh, only that setting changed, sent back up to the end of its group, read back, then stored in EEPROM while disarmed. Everything else in the block stays as it was.
- In flight: as INAV. With "Gains and trim", PID, FF D (FF averaging aside) and the TUNE gains (anti gravity, I-term relax cutoff, TPA rate and breakpoint, throttle boost) can be changed; the rest is view only while armed.
- If the radio can't load the Betaflight list, the page says so and gives the reason.

### PARAMS editor (all flight controllers)

- Leaving the page drops a change you didn't save: turn the page with the editor open (RTN, a page switch, the summary at disarm) and the value is thrown away; coming back shows the flight controller's value. A Save already pressed still goes through.
- The range and the value before ("was") under the big number are in a larger font, on two lines when they don't fit on one.
- Hold **-** or **+** (and -10 / +10 on the X18) and the value keeps stepping: after half a second, 10 steps a second, faster after 2.5 s, until the finger lifts or slides off the button. A tap is still one step; nothing is sent before Save.
- Two settings renamed: "Params page (ArduPilot, INAV)" (was "ArduPilot params page"; it covers Betaflight too) and "Params: edit in flight".
- The "doesn't answer" explanation wraps to fit the screen.

### Page switch

- **Ethos:** new settings **Page switch** and **Page switch action** in the widget settings: turn the pages with a switch, also when OmniDeck is not full screen.
- **New action "Up previous, down next"** (Ethos and EdgeTX), for a 3-position switch: flip up = one page back, flip down = one page on, the middle does nothing. The default on Ethos; on EdgeTX pick it in OmniDeck Setup. "Next page (flip up / press)" and "Position picks page" are still there.

### mLRS

- The PARAMS page, the ArduPilot mission download and the mission editor's Send use mLRS's own bridge frames (0x81 / 0x82) with Tx Ser Port = cbridge. The CRSF MAVLink frames (0xAA) used before were sent wrong by the first mLRS 1.5.00 build (fixed in the re-released 1.5), and the mLRS developer recommends 0x81 / 0x82.
- Works with mLRS 1.4.04, 1.5 and later. mLRS 1.4.00 and 1.4.02 have no bridge: telemetry works there, but no PARAMS page or mission transfer.
- INAV over mLRS: OmniDeck tries the CRSF MSP frames and the mLRS bridge by itself and keeps the one INAV answers on; the Sensor check page shows which.

### TX16S MK3 (800 × 480)

- Main page: the bottom blocks no longer run under the message line.
- Top bar: smaller text, so the TX battery shows.
- OmniDeck Setup: rows no longer overlap, and are taller to tap.
- Touch: a tap that moved a little was taken for a drag and ignored; the limit now scales with the screen.
- Touch: one tap acts once. The PARAMS page's - / + stepped twice and BACK went back twice from one tap; taps on the main and map pages are taken from EdgeTX's own tap event, so none are lost. The mission editor and the PARAMS page act on the press, so a button no longer needs a second tap.

### All radios

- **Battery block:** a small line above the gauge shows the average cell voltage ("AVE CELL 3.95V"). New setting "Battery block shows": Battery voltage (default) or Average cell, which swaps the two ("BATT 15.8V" on the small line). Cell count from "Battery cells", or worked out from the voltage.
- **Logo panel:** the logo (OmniDeck, Stratos or your own PNG in `logos/`) fills the top-right panel as far as it can and keeps its proportions.
- **Top bar:** the model name follows a model switch. When the model name and the TX battery would overlap, the model name is left out; the TX battery always stays.
- **Voltage alarms (Ethos):** the low and critical voltage alarm settings step 0.05 V per wheel tick.
- **Ethos Suite package:** carries `ethos_lua_manifest.json`, which current Ethos Suite versions need ("No ethos_lua_manifest.json found at zip root").
- **Sensor check page:** no longer stops with "attempt to concatenate a nil value (field 'name')" while INAV is connecting or an ArduPilot mission is uploading.

## OmniDeck Mono 0.1.2 — 2026-11-27

- **212 × 64 screens** (FrSky Taranis X9D, X9D+, X9E) use the whole width: the horizon and a wider data column side by side, a full-width map at the same scale, 34-character message lines, wider sensor names and values, and full-width summary, link check, Setup tool and start-failure screens.
- On 128 × 64 every page is the same as in 0.1.1.
- Checked in the simulator at both sizes; not yet on a Taranis.

## OmniDeck 0.4.1 — 2026-11-23

The first public release since 0.3.0. All new features are ArduPilot only and Off by default.

- **PARAMS page:** read and change 77 ArduPlane parameters from the radio, in groups (FLIGHT, LAUNCH, RETURN, FAILSAFE, ARMING, TECS, LANDING, PID, and on a quadplane VTOL and Q PID). Two columns, only the open group read, every save read back ("Saved and verified"), `ARMING_SKIPCHK` as a list of checks, view only while armed unless "Gains and trim", your own rows in `params.txt`. X18: larger rows, drag to scroll, -10 / +10.
- **ArduPilot mission on the map:** downloaded from the aircraft (setting "ArduPilot mission download"), checked every 10 s while disarmed.
- **Mission editor** (EdgeTX colour and the Ethos X20 family): EDIT on the map page; add, move and delete items by touch, item types from waypoint to VTOL land, Send with read-back ("Sent and verified").
- **Settings list grouped** the same way on Ethos and EdgeTX.
- Paths: FrSky MAVlite over S.Port / F.Port (any ArduPilot), MAVlite over CRSF (ArduPlane Stratos v2.2.1 or later), mLRS CRSF bridge (any ArduPilot, mLRS 1.4.04 or later).

## OmniDeck Mono 0.1.1 — 2026-11-23

- **Map like the colour builds:** "MAP VIEW" keeps the aircraft (default) or home in the centre; wheel zoom from 50 m to 50 km; the aircraft's coordinates on the bottom line.
- **Low-altitude alarm:** "Terrain, pull up" when armed and below the "LOW ALT" setting, after having been above it once.
- **About 15 KB less Lua memory** than 0.1.0, which fixes the freezes and "not enough memory" seen on the TX12 MK2, mostly over mLRS. The Link check page shows LUA MEM live and its peak.
- A failed start shows "OmniDeck: not started" with the reason and LUA MEM, and retries every 5 s.

## OmniDeck Mono 0.1.0 — 2026-11-20

First release, beta: OmniDeck for 128 × 64 black-and-white EdgeTX radios as a telemetry screen script. Main page (horizon, heading, labelled data column), map, ArduPilot messages, flight stats, link check, sensor check, flight summary and log, voice with the Aria and Guy packs, settings per model in OmniDeck Setup.

## OmniDeck 0.3.0 — 2026-11-12

- **TBS Crossfire at 50 Hz with ArduPilot:** no false NO TELEMETRY flashes between telemetry bursts; ground speed, satellites, home distance and battery keep updating between them. Force 150 Hz for a live horizon.
- **More than 15 satellites with ArduPilot:** the real count over Crossfire and ELRS, "15+" over S.Port and F.Port.
- **Map + and - buttons** accept taps near them instead of turning the page.
- **Sensor check page scrolls**, so the last sensors are reachable on smaller screens.
- **Ethos Suite install package**, and x.y.z version numbers.
