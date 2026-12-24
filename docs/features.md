# Waze, Moto II and Spedal feature inventory

Supported release **Waze 5.30.0.0**, Android 13+ and ARM64. Each ID identifies behavior to preserve or deliberately review. The user confirmed the effect of BLE-06.

For upgrades, start with the [migration guide](upgrade-waze.md) and consult the [dependency map](#dependency-map). For each affected ID, record the version, result, evidence and outstanding checks. A changed hash indicates a changed file. Even when hashes match, verify event units and meaning.

**Verification methods** — U covers isolated logic, R covers event replay or packet comparison, A requires Android/Waze integration and H requires hardware to confirm physical effects. These codes indicate where to test regardless of existing automation. Java class names refer to [moto2/](../moto2/). See the [BLE protocol](moto2-protocol.md) for byte values.

## Settings and connections

| ID | Scenario and expected result | Verification and source |
|---|---|---|
| UI-01 | Open Waze settings. Beeline and TPMS should each have their own icon. Open each page, go back and reopen it. Check for duplicate rows and verify header spacing on TPMS and original pages. | A · BeelineSetting, TpmsPage, Moto2Settings |
| UI-02 | Switch Waze between Portuguese, English and a language without a catalog. Check the pause and resume buttons (NAV-11), both coordinate menus, the clipboard label and the copy error (MAP-07). Follow the app language and fall back to English when unavailable. Compilation must fail for incomplete catalogs or display strings exceeding 15 bytes or containing characters outside printable ASCII. Extra keys trigger warnings. | U/A · Moto2Language, locales, tools/compile-locales.js |
| UI-03 | With fresh preferences, automatic connection and speed limit display start disabled. Change both settings, close and reopen. Each choice must take effect during the session and persist. | A · Moto2Settings, BeelinePage |
| UI-04 | During active guidance, dismiss Waze from Recents, reopen it and tap the gear on the expanded ETA bar. Settings must open once and Back must return to guidance. A panel collapse alone is a failure. Initialize the coordinator when the previous child fragment manager is absent or destroyed. Preserve the existing guard for a live manager. | U/A · app_nav/a/s.onCreate, FragmentManager.aL |
| CON-01 | Deny and then grant Bluetooth access, disable the adapter and repeat the scan. Show guidance and allow retries. Scan for 12 s, accept names starting with `Moto II` even in advertisements, remove duplicates and stop on exit. | A/H · Moto2PairingList, Moto2Waze.scanName |
| CON-02 | Select a new device, then a paired device. Wait for Android bonding when needed. Handle cancellation, failure and timeout. Manual connections allow up to three attempts. | U/A/H · Moto2Waze.pairAndConnect, Moto2Reconnect.attempts |
| CON-03 | Open the paired device list and individual device page. Check status, name, battery, hardware and firmware versions, unavailable fields and live updates. Disconnecting stops the service and pauses reconnection. | U/A/H · BeelineDevices, BeelineDeviceRow, BeelinePairedDevice, BeelineDevicePage, Moto2Waze, Moto2Reconnect.pause |
| CON-04 | Enable automatic connection with multiple paired devices. Rotate candidates in address order. With the service active, prefer the last connected device if still paired. Check the initial 5 s retry delay, backoff up to 60 s after failures and recovery when Bluetooth returns. | U/A/H · Moto2Waze.nextAutoDevice, connectionChanged, Moto2Reconnect.next |
| CON-05 | Open Waze with the Moto II off, lock the screen and turn the device on. The notification should show waiting and then connected. With the service active and a single or last known device, allow GATT to wait without timing out before connection. | U/A/H · Moto2ConnectionService, Moto2Gatt, Moto2Reconnect.waitForDevice |
| CON-06 | Leave the main screen during navigation, lose BLE and reconnect. Keep the session alive while connected or while the service runs and restore the route. Disconnect explicitly and verify that Waze can again exit on inactivity. The service uses START_NOT_STICKY. Recovery after process death is not guaranteed. | A/H · Moto2Waze.shouldKeepWazeAlive, Moto2ConnectionService, ARM64 patch |

## Transport and home screen

| ID | Scenario and expected result | Verification and source |
|---|---|---|
| BLE-01 | Expose the Android clock, connect, discover characteristics and subscribe to notifications. Enable commands only after the CCCD write succeeds. Release the session on failure or timeout. Ignore callbacks from the previous connection. | A/H · Moto2Gatt |
| BLE-02 | Queue a map during a battery read and a pending write. Serialize operations, defer the next frame until the queue empties and disconnect on a stalled operation. Check fragmentation into writes of at most 20 bytes. | R/H · Moto2Gatt.sendNext, canQueueMinimap, Moto2Route, Moto2Destinations |
| BLE-03 | Read local time and time zone information through the time service. Subscribe and unsubscribe from notifications. Verify the displayed date and time after connection. | U/H · Moto2Gatt.currentTimeValue, clockCallback |
| BLE-04 | Request versions on connection. Send a valid phone battery level every minute. Read the Moto II battery on connection and every 5 min when available. Navigation must continue on devices without a battery service. | R/H · Moto2Gatt |
| BLE-05 | Connect without an active route. Show the home screen and cumulative distance. Manual connection sends the previous trip's end command. Automatic connection preserves the summary. | R/H · Moto2Waze.attemptConnection, Moto2Navigation.update |
| BLE-06 | Connect in December and check for the character on a sleigh on the home screen (`07 0A 01`). Reconnect in January and check for the motorcycle (`07 0A 00`). The session reads the local month when it becomes ready. | R/H · Moto2Gatt.onDescriptorWrite |

## Navigation and trips

| ID | Scenario and expected result | Verification and source |
|---|---|---|
| NAV-01 | Start a route before or after connecting. Open navigation, initialize the trip, refresh the display every 120 s and update instructions and metrics every second. Repeat the active event without resetting statistics. When connecting during a route, open navigation once after the current session's firmware reply. Missing replies leave manual control without blocking route data. Cancel pending opens on route end or disconnect. | R/H · Moto2Waze.applyTripState, Moto2Navigation.update, Moto2Gatt |
| NAV-02 | Compare arrows and distances in meters for left and right turns, left U-turns, lane guidance and side exits. Roundabouts show exit numbers 1 to 255 when supplied. With no valid number, both directional variants show left, right, straight or U icons. Generic and unknown directions without a valid number clear the indicator. | U/R · Moto2Guidance.arrow, Moto2RouteMarkers, Moto2Navigation |
| NAV-03 | For APPROACHING_DESTINATION show the destination icon with the instruction distance, independent of route markers. Exclude intermediate stops. During CONTINUE_STRAIGHT, use segments and official distance to anticipate the next maneuver. With no turn left, clear the arrow and retain remaining route meters until Waze explicitly signals arrival. On hardware verify the straight arrow with a dot (0x00) replaces the last turn, counts down to 0 m and triggers no turn alert. Repeat on a route without turns. Also test missing instructions and negative distances, which may suppress transmission. Check whether the previous arrow remains visible. | U/R/H · Moto2Waze.onInstruction, Moto2Guidance.nextInstruction |
| NAV-04 | Compare meters, hours/minutes and progress with Waze. Missing time uses `00 FF`. Maximum time is 254 h 59 min. Missing progress uses `FFFF`. Valid progress ranges from 0 to 4095 in two fields. Check departure, midpoint, arrival and invalid distance. | U/R · Moto2Navigation.update, Moto2Guidance.routeProgress |
| NAV-05 | With a waypoint, verify stages 0/2 then 1/2. Without one, expect 0/1. Adjust progress for the leg remaining after the waypoint and prevent a jump to the end while the ETA still refers to the waypoint. | U/R · Moto2Waze.onWaypointPositionChanged, Moto2Guidance.routeProgress |
| NAV-06 | Recalculate with changed geometry, route ID or length. Refresh points and markers, discard incompatible estimates and wait for a distance applicable to the new route. Check partial updates and full routes. | R/A · Moto2Waze.onRouteGeometry, onRoute, onRouteDistanceRemaining |
| NAV-07 | Switch between km/h and mph. Convert the speedometer limit to cm/s, treat negative values as zero and clear the display when disabling the option during navigation. | U/H · Moto2Guidance.speedLimit, Moto2Settings.write, Moto2Menu.clearSpeedLimit |
| NAV-08 | End navigation from Waze or the Moto II. Finish only once, clear route and alert state, save mileage and send the summary if connected. Start another trip without inheriting maneuvers. | A/H · Moto2StopNavigation, Moto2Waze.applyTripState, Moto2Menu.finishTrip |
| NAV-09 | With Moto II GATT ready, keep guidance active at the final destination until manual stop. Leave rerouting to Waze. On hardware, stop at the destination and pass it twice. Check for stale instructions or premature summaries. Verify manual stop from each device and normal Waze behavior at intermediate stops, when disconnected and while reconnecting. | A/H · native.arm64, native.predicates, Moto2Waze.isBeelineConnected |
| NAV-10 | Start navigation with all three Beeline display options on. Check local time and Waze ETA, then tap right for the matched street and again for each sensor in code order (one manual page each, no timed rotation). Left reverses the cycle. Check a turn, missing ETA, unnamed roads, long labels, menu timeout, disabled options and reconnection. No enabled data leaves the line empty. Hold the first and last 15-character windows for 2 s each and advance every 500 ms in between. Send changed windows via `1C` without resetting the navigation timer. Verify the maneuver survives scrolling and clearing. | U/A/H · Moto2Info, Moto2TextScroll, Moto2Menu, Moto2Navigation, LocationNativeManager.d, NavigationSessionEtaNativeManager.c, Moto2Tpms |
| NAV-11 | During guidance use orange Pause (Pausar) (#FF830C) between Stop and Continue or request pause on the Moto II. Both controls must show the same state. Green Resume (Despausar) (#2AB332) resumes once. Ignore duplicates, malformed requests and requests outside a trip. Reconnect without losing pause. Keep guidance live and suppress maneuver, camera and police sounds and LEDs including pending police steps. Preserve TPMS emergencies. Verify portrait and landscape, movement while paused, ending while paused and a fresh trip. | U/A/H · Moto2PauseButton, Moto2Waze.setTripPaused, Moto2Gatt, Moto2Menu, Moto2Navigation, VIA-01, VIA-02, ALT-01, ALT-03, ALT-04, TPM-07 |
| GPS-01 | Prefer Waze positions. With the service running, precise location access, an active route and a connected Moto II, accept fallback GPS after more than 3 s without Waze updates. Return to the primary source when available and stop fallback collection at the end. | A/H · Moto2ConnectionService.updateGps, Moto2Waze.submitLocation |
| GPS-02 | Between official distances, estimate progress along the route for up to 8 s with accuracy within 20 m. Freeze progress on gaps over 2.5 s, implausible jumps or ambiguous segments. Resume with a new anchor. Extrapolation must never produce negative meters. | U/R · Moto2RouteProgress, Moto2Route.progressOffset |
| VIA-01 | Multiply the mean of two valid GPS speeds by the elapsed time. At 10 m/s for 5 s, add 50 m. Add nothing for gaps over 5 s. Ignore duplicate, pre-trip and out-of-order samples. | U/R · Moto2Waze.submitLocation, Moto2Guidance.distance |
| VIA-02 | Compare trip distance, average speed over active time including ordinary stops but excluding explicit pauses and final duration in seconds. Zero duration yields zero average speed. Check cumulative mileage on another trip and after restart, including periodic and end-of-trip saves. | R/A/H · Moto2Navigation.rideStats, sendTotalDistance, Moto2Waze.saveMileage |

## Minimap

| ID | Scenario and expected result | Verification and source |
|---|---|---|
| MAP-01 | Orient by heading, send GPS speed in cm/s and change perspective at 194, 750 and 1861 cm/s. Check clipping, subdivision of long segments, deltas and fragments in each profile. | U/R/H · Moto2Route.MapViewport, frame, Moto2Waze.minimapFrame |
| MAP-02 | At crossings or parallel return legs, also use remaining distance to identify the segment. Draw the traveled portion first and overlay the remaining route. When more than 10 m off route, send a target for the dotted connector. | R/H · Moto2Route.frame |
| MAP-03 | Check turn points, numbered waypoints and arrival. Avoid duplicating a waypoint next to the destination. Repeat with a short route and without usable geometry. | U/R · Moto2Route.Markers, addTurnMarkers, addMapIcons |
| MAP-04 | After 3 s of reliable movement, simulate a poor fix with known heading. Predict position along the route for up to 5 s when possible and smooth recovery to a nearby fix. After 2 s without samples, hold the last accepted position as stationary. Mock GPS fixes follow a separate path. | R/A · Moto2MinimapPosition, Moto2Route.prediction |
| MAP-05 | Prefetch side roads up to 305 m ahead, including in the background. Check a maximum of 12 visible roads, a minimum angle of 30°, two edges 8 m apart and a length of 40 m. | R/A/H · Moto2Branches, Moto2RoadProbeBridge, Moto2Route |
| MAP-06 | Compare public roads, private roads and parking lots. Hide types 15 and 16 when identified in the cache. Unclassified roads may appear. Repeat with a missing or invalid cache and confirm that the main route remains visible. | U/A · Moto2RoadTypes, Moto2TileProbe |

## Waze map actions

| ID | Scenario and expected result | Coverage |
| --- | --- | --- |
| MAP-07 | Long-press two different points and open the three-dot menu. Keep preview, parking and any report action. Copy the selected point as latitude, longitude with six decimal places and a period in any locale. Dismiss the sheet. Reject out-of-range coordinates and show a localized error if copying fails. Check both Views and Compose on hardware. | U/A/H · Moto2Waze.copyCoordinates, Moto2CopyCoordinates, `map.coordinates_*` |

## Navigation alerts

| ID | Scenario and expected result | Verification and source |
|---|---|---|
| ALT-01 | Approach a turn from 201 m to 200 m and then 50 m. Expect one beep and then two beeps with white pulses. Entering directly at 50 m triggers only the second level. Avoid repeating a level. Check two identical consecutive turns. | U/R/H · Moto2Guidance.maneuverAlert, Moto2Navigation.alertManeuver |
| ALT-02 | Cross-check route events, native queries every 5 s during map generation and type 10 camera popups with coordinates valid for 60 s. Verify one icon for equivalent positions and refresh after recalculation. | R/A · Moto2RouteMarkers, Moto2RadarQuery, Moto2Waze.onRadarPopup |
| ALT-03 | A speed camera ahead within 150 m both along the route and in a straight line triggers five beeps and a red flash. Check deduplication within 15 m, cameras behind and cameras on parallel roads. | R/H · Moto2Route.sameCamera, frame, Moto2Navigation.alertRadar |
| ALT-04 | Police reports from the native list have a dedicated icon. Within 300 m ahead along the route, verify an audible alert and eight alternating blue/red LED steps at 500 ms intervals. Avoid repeating the same report. | R/H · Moto2RadarQuery, Moto2Route, Moto2Menu.alertPolice |
| ALT-06 | For PERSONAL_SAFETY (24) with both coordinates, draw finish then sad face at the same point. Once per report per trip within 300 m ahead, start two 2 s tones separated by 2 s and orange pulses at 0, 2, 4 and 6 s. Reserve 8 s for the sequence. Apply ALT-05 position checks. Cancel pending pulses on pause, disconnect or trip end. | R/H · Moto2RadarQuery, Moto2Route.frame, Moto2Menu.SafetyAlert, Moto2Gatt |
| ALT-05 | Suppress camera, personal safety and police alerts during position estimation or when more than 50 m off route. Check competing alerts, the shared interval of 1 s or 4.5 s after police alerts and renewed eligibility on the next trip. | R/H · Moto2Waze.minimapFrame, Moto2Menu.refreshDisplay |

## Destinations and Moto II controls

| ID | Scenario and expected result | Verification and source |
|---|---|---|
| DST-01 | Compare firmware 4.2 and 4.3. From 4.3 onward, query favorites every 2 s, preserve order, normalize names and send only changes in names or order, including an empty list. Switch selection to the new list when GATT accepts the final fragment. Use up to 18 data bytes per fragment. | U/R/H · Moto2Gatt.syncSavedPlaces, Moto2Destinations |
| DST-02 | Select a favorite on the native screen and start navigation by index in the published list. Ignore invalid indices, distinguish duplicate names by index and update addresses even when display names stay unchanged. | U/R/A/H · Moto2Gatt, Moto2Destinations.Sync, Moto2StopSearch.startSavedPlaceRoute |
| DST-03 | During navigation, hold the left button to open or confirm. Tap left or right to cycle through categories and results. Restore guidance after 10 s of inactivity or one full result label cycle, whichever takes longer. | U/H · Moto2StopMenu.confirm, move, showResult, showStopText |
| DST-04 | Query `GAS_STATION` or `PARKING_LOT` and retain all results with coordinates in Waze order. Show position, rounded straight-line distance in km (or `?km`) and name. Scroll beyond 15 characters like NAV-10. Restart on selection change and stop on confirmation or dismissal. Allow selection beyond nine in both categories. Omit distance for favorites. Check missing names, accents, errors and empty lists. | U/A/H · Moto2StopSearch.Stop, nearbyResults, searchNearby, loadSavedPlaces, Moto2TextScroll |
| DST-05 | Confirm a waypoint and wait for the Waze coordinator. Show calculation in progress, a green LED on success or a red LED and error on failure. Time out after 60 s and ignore late responses from older requests. | U/R/A/H · Moto2StopMenu.calculateStop, Moto2StopSearch.navigate |
| DST-06 | Request extra confirmation before replacing an existing waypoint. On confirmation, remove the old waypoint. If it remains or the coordinator is unavailable, query again 250 ms after the response. Reject responses at or beyond 10 s. With no response, the overall 60 s timeout applies. Check the final destination and failure after removal because the previous waypoint is not explicitly restored. | U/A/H · Moto2StopMenu.awaitWaypointRemoval, Moto2StopSearch.canAddWaypoint |
| DST-07 | Skip a waypoint from the device. During recalculation, tolerate transient inactivity for up to 10 s without splitting the trip. If navigation actually ends, finalize the summary. | U/R/A/H · Moto2RemoveWaypoint, Moto2Waze.onWaypointSkipStarted, ARM64 patch, Moto2WaypointRequest |

## Spedal TPMS sensors

| ID | Scenario and expected result | Verification and source |
|---|---|---|
| TPM-01 | Add a six-digit hexadecimal code. Reject invalid and duplicate codes. Rename the sensor, reject empty names and remove it. Check that removal clears its options, thresholds and latest reading. | U/A · TpmsContent, Moto2Tpms, Moto2Pressure.sensorCode |
| TPM-02 | Read a manufacturer `00AC` advertisement with at least 15 bytes. The code uses bytes 14, 13, 12. Pressure in kPa = byte 1 × 3.144, temperature in °C = byte 2 − 55, voltage in V = 1.22 + byte 0 / 100. Use unsigned bytes. Ignore short packets. | U/H · Moto2Pressure.decode |
| TPM-03 | Open a sensor without readings, then receive two. Show only the latest with date, time and voltage. Switch psi/bar and °C/°F per sensor and reopen. Preferences and the last sample persist across restarts. Show name, pressure, temperature and voltage on the scrolling line. Prefix the name with ~ after five minutes or for future timestamps. Show --- until the first sample. Never trigger a pressure emergency from the cache. | U/A/H · Moto2Tpms, TpmsContent, Moto2Pressure.Reading |
| TPM-04 | Save three finite, nonnegative, strictly increasing thresholds in the selected unit. Store them in kPa. For A, B, C, verify very low below A, slightly low from A up to but excluding B, good from B through C inclusive and very high above C. | U/A · Moto2Pressure.range, Moto2Tpms.thresholds |
| TPM-05 | Allow display-only scanning while connected with the pressure option on. Monitor alerts only for sensors with pressure or battery thresholds and scan permission while Waze is in the foreground or Beeline is connected. Test screen changes, background operation without a connection and recovery 30 s after scan failure. | U/A/H · Moto2Waze.refreshTpmsMonitoring, Moto2Tpms.updateAlertScan, Moto2Pressure.PressureAlert.matches |
| TPM-06 | Confirm each low range with readings at least 1 s apart in that range. Notify once per sensor for slightly low pressure. A good or high reading immediately clears that notification and resets pending confirmation. Repeated high readings remain visible on the sensor page and produce no alert. | U/A · Moto2Pressure.PressureAlert, Moto2TpmsAlerts.pressureChanged |
| TPM-07 | Only very low pressure triggers a grouped emergency, repeated vibration, a dialog on returning to Waze and a notification when permitted. With the Moto II connected, check beeps and a red LED toggling every 275 ms. Test two sensors and denied notification permission. A high reading must neither start an emergency nor overwrite a pending message. | U/A/H · Moto2TpmsAlerts.pressureChanged, Moto2Pressure.Emergencies, Moto2Gatt.pulsePressureEmergency |
| TPM-08 | Return to the good range during an emergency. The emergency persists until acknowledged in the dialog. Verify that acknowledgment clears the group, notification, vibration and device signal. | U/A/H · Moto2TpmsAlerts.acknowledge, Moto2Pressure.Emergencies |
| TPM-09 | Set a per-sensor battery threshold (0.01–9.99 V) or clear it. Confirm one app-only dialog at or below the threshold, grouped across sensors, pending on resume, with pressure emergencies first. OK suppresses repeats until recovery or process restart. Check invalid input, disabled alerts, removal, backup and rollback. Verify no device signal or vibration. | U/A/H · Moto2Tpms, Moto2TpmsAlerts, Moto2Backup, APK-03 |

**NAV-10, TPM-03, TPM-09 field results.** The rider confirmed the original transient warning appeared and requested a persistent dialog. The rider approved finalization after the revised preview. All 415 automated checks passed. The final five-APK update succeeded on the Galaxy A54 and ADB confirmed Waze MainActivity in the foreground. A raw display probe confirmed the tilde renders. The asterisk did not appear. Still verify the complete scrolling cycle, cold restart with sensors asleep, threshold recovery, two simultaneous low batteries, activity changes and pressure priority with physical sensors. Verify that the battery dialog stays until OK without device signals. No new Waze hooks, native offsets, BLE commands or map contracts are required.

## Diagnostics and distribution

| ID | Scenario and expected result | Verification and source |
|---|---|---|
| DBG-01 | Check TX/RX in Moto2Ble and events in Moto2Radar, Moto2Police, Moto2Safety and Moto2Render. With an attached activity and an available position, retain up to 50 frames in `moto2-render`. | A · Moto2Gatt.logCommand, Moto2Waze.minimapFrame, Moto2RenderLog |
| DBG-02 | During navigation with all three information options disabled and the menu closed, a right tap saves up to 20 recent trip frames in `moto2-debug`. Show confirmation for 3 s if the session remains valid. Inside the list, the tap advances selection. | A/H · Moto2Menu.captureMinimap, Moto2RenderLog.capture |
| DBG-03 | After opening Waze, send SEND_BLE over ADB with 1 to 20 hexadecimal bytes. Reject invalid input or an unavailable session. Distinguish queue acceptance, TX and physical effect. | A/H · Moto2Waze.diagnosticReceiver, [example](../README.md#diagnostics) |
| DBG-04 | START_SAVED_ROUTE requests the third favorite even without BLE, with a delay of 0 to 60000 ms. Reject delays outside that range. Verify actual navigation start and route receipt in addition to the broadcast result. Both commands require DUMP and a running process. | A · Moto2Waze, [example](../moto2/README.md#start-a-saved-route-over-adb) |
| APK-01 | Check the base version and hash, smali inputs and outputs, ARM64 library and catalog generation. Rebuild DEX files and verify the manifest, alignment and matching signatures on the base and splits. | A · build.py, patch-waze.py, tools/AssembleSmali.java, tools/package-apks.py |
| APK-02 | Update with the original key and compare favorites, preferences, sensors and mileage before and after. Stop on a signature mismatch. Follow the [build instructions](../moto2/README.md). | A · installation preserving local data |
| APK-03 | [Save, inspect and restore](../moto2/README.md#back-up-and-restore-moto-ii-data) the five Beeline toggles, TPMS codes, names, units, thresholds and total distance. Preview makes no changes. Reject invalid input, stale device state, active navigation or an active pressure emergency. Save a safety copy before replacing preferences and compare a fresh export afterward. | U/A · Moto2Backup, Moto2Waze.diagnosticReceiver, tools/backup.py |

Keep real captures, keys, APKs and decompiled code out of version control. Remove identifying data before turning logs into regression cases.

## Coverage by version

The [maintenance audit](maintenance-audit.md) records local evidence and open risks. For MAP-05, MAP-06, DST-06, DST-07 and NAV-08 the structural checks also verify the public class and static entry point used by Java reflection in each added smali bridge. On hardware, check road lookup, waypoint replacement and removal, and ending a route from the device. A matching descriptor alone cannot establish correct behavior.

Run from the repository root after building the signed APKs.

```sh
python moto2/run_tests.py
```

Reports go to `moto2/build/coverage-<version>.txt` and `.json`. The runner reads IDs from the inventory tables and matches them to executed method names such as `BLE01_BLE04_...` and IDs declared in contracts. Each ID receives `partial` if at least one behavioral check passed, `structural` if only contracts passed or `none` if no check passed. Failures appear separately. None of these categories certifies a complete scenario. For field validation, follow the table procedures and record the version and outcome.

Exit code 0 indicates local success. Code 1 indicates a failure, unknown ID or uncovered scenario. Code 2 indicates skipped tests with no other failure. Hardware checks appear separately and never affect the exit code. Python discovery includes regressions for the current integration and migration tools.

Use the [JVM prerequisites](../moto2/README.md#run-the-jvm-tests), Build Tools 36.0.0, Apktool 3.0.3 and the originals described in the [migration guide](upgrade-waze.md). The runner decodes the original base in a fresh temporary directory by default. Pass `--decoded DIRECTORY` to reuse a clean decode from the same release. By default it checks the latest `signed` directory under `moto2/build/waze-5.30.0.0-*`. Use `--signed DIRECTORY` to select another build. It checks the signed manifest against the patched original, requires the integration DEX and changed rebuilt DEX files, and verifies the patched native library hash. These checks cannot establish source freshness. Use `python moto2/tools/upgrade.py build` for a fresh build and verification of that exact stage. Neither command contacts a device.

### Limits of local tests

The JVM tests also exercise the following boundaries with synthetic data.

- **CON-06.** After a simulated GATT failure the old write queue and timeout are discarded. Late callbacks from the former connection cannot close or advance a replacement session. The test injects that session. Verify actual automatic reconnection and route restoration with the screen locked.
- **TPM-05, TPM-06.** With no BLE scanner available, the monitoring registry excludes sensors without thresholds, keeps a pending confirmation for unchanged limits, restarts confirmation for changed limits and drops removed sensors. Revoking scan permission clears monitoring on refresh. Check real advertisements and scan retry separately.
- **TPM-07, TPM-08.** The transport sends the red LED and beep commands. Clearing the emergency during a pending write cancels queued signals, sends LED off before ordinary traffic and resumes the queue. Verify physical sound, light and dialog acknowledgment on hardware.
- **APK-03.** A failed initial journal commit leaves the three preference groups untouched. A write failure in any group during recovery keeps the undo snapshot and blocks another restore. A subsequent successful recovery restores all groups. The simulated store models preference visibility in memory.

- **BLE-02.** A pending battery read waits for a write, blocks queued frames and ignores stale callbacks. A failed read releases the queue. A simulated five-second timeout closes a stalled read or write. On hardware, verify actual callback timing, queue recovery and reconnection after radio loss.
- **APK-03.** Simulated termination after each of five successful preference commits preserves the previous sensor, settings and mileage until journal removal. After removal the new state survives. Recovery is idempotent. Android disk persistence and termination during a commit remain unverified.
- **MAP-02.** Decoded BLE geometry distinguishes repeated visits to a crossing and parallel legs about six meters apart. Missing or implausible distance falls back to the closest segment. A return leg about 22 meters away cannot override a fix on the outbound leg. Repeat with real GPS drift and rerouting on the device.

| IDs | Automated evidence | Outstanding device checks |
|---|---|---|
| UI-01, UI-02, UI-03 | Both icon colors, English fallback, catalog validation, defaults and speed limit setting changes in memory | Page insertion and reopening, Waze language and persistence on disk |
| CON-01, CON-06, GPS-01 | Device name prefix, service lifetime and conditions for accepting fallback GPS after 3 s | Permissions, discovery, screen lock and switching real sources |
| BLE-01, BLE-03, BLE-04, BLE-06 | Successful, failed and stale CCCD callbacks, time and zone, version requests, phone battery without a remote battery service and seasonal bytes | GATT discovery, displayed clock, timers, responses and remote readings |
| NAV-06, DST-07, MAP-04 | Distance after route or length changes, transient inactivity, 5 s prediction limit and 2 s without updates | Native recalculation, actual trip end, GPS loss and recovery in the field |
| DBG-01, DBG-02, DBG-03, DBG-04 | Temporary file rotation, 20-frame window, invalid hex rejection and scheduling the third favorite | Android atomic writes, gesture, confirmation, permissions, BLE transmission and actual route start |
| APK-01, APK-02 | DEX replacement in a synthetic ZIP, package and version, split identity, alignment and expected certificate across all five files | Authorized update with before-and-after data comparison. The suite performs no installation |
| **APK-03** | Synthetic preference round trips, failure rollback, pending journal recovery, legacy ZIP checksums and preference types, duplicate JSON field rejection before ADB, simulated ADB preview, safety copy and read-back | On an authorized test device, save a known setup, change one toggle and a sensor name, preview and verify no change, then restore and restart. Compare all three groups. Check DUMP enforcement, navigation and emergency refusal, BLE and alert refresh. No permanent restore has been verified on hardware. |

## JVM unit tests

Run `python moto2/run-unit-tests.py` from the repository root. The script generates strings, compiles all integration Java sources against the Android SDK and then compiles tests in a separate temporary directory. It requires no APK, signing key or phone. See the [prerequisites](../moto2/README.md#run-the-jvm-tests).

Test names identify scenarios. For example, `ALT01` maps to ALT-01. A test may cover only part of a scenario.

| Suite | Coverage |
|---|---|
| [AndroidBoundaryTest](../moto2/tests/unit/AndroidBoundaryTest.java) | Callbacks with Android test doubles. Handler runs post immediately and records the postDelayed delay without running the task. |
| [GuidanceTest](../moto2/tests/unit/GuidanceTest.java) | Arrows and roundabouts, upcoming maneuvers on straight roads, alert levels and repetition, trip stages, speed limits and distance between samples. |
| [RoadTypesTest](../moto2/tests/unit/RoadTypesTest.java) | MAP-06 road type decoding and rejection of invalid synthetic caches. |
| [WaypointRequestTest](../moto2/tests/unit/WaypointRequestTest.java) | DST-06 and DST-07 on the supported release, single consumption on the same thread and cleanup on error. |
| [RouteTest](../moto2/tests/unit/RouteTest.java) | Progress with simulated fixes, loss of accuracy, ambiguity, map packet framing and proximity to cameras, police and personal safety reports, marker order and safety packets. |
| [ProtocolTest](../moto2/tests/unit/ProtocolTest.java) | Bytes and order of transport writes, timing, reconnection on the same navigation instance, summary, text and favorites fragmentation. |
| [PressureTest](../moto2/tests/unit/PressureTest.java) | Sensor codes, Spedal advertisement bytes, conversions, thresholds, range change confirmation and grouped emergencies until acknowledgment. |
| [MinimapTest](../moto2/tests/unit/MinimapTest.java) | Speed profiles, BLE fragment reassembly, road clipping and marker placement across four reference drawings. |
| [StopMenuTest](../moto2/tests/unit/StopMenuTest.java) | Categories, results, text, inactivity, waypoint addition, extra confirmation, waiting for the coordinator, failures and rejection of late responses. |
| [FavoritesTest](../moto2/tests/unit/FavoritesTest.java) | Firmware version, fragmented writes, indices, duplicates, failed refresh, empty list and new session. |
| [ReconnectTest](../moto2/tests/unit/ReconnectTest.java) | Manual and automatic attempts, pause, device selection and rotation, GATT waiting and retry delays. |

Menu tests control the clock and simulate Waze responses. To complete DST-01 through DST-06 on hardware, confirm the actual destination in Waze and the signals on the Moto II. For CON-02 through CON-05, check permissions, Android pairing, Bluetooth recovery and reconnection with the screen locked.

The in-memory transport checks what the app requests. The GATT queue, live GPS, display reactions and recovery after recreating a connection still require integration testing.

Both the preview and final low-pressure-only build opened on the SM-A546E. Physical sensor checks for TPM-05 through TPM-08 remain pending. With the bike parked, use temporary thresholds around a stable reading to simulate each range. Check background scanning, notifications, vibration, dialogs and device signals. Verify silence above the upper threshold with no pending emergency, then verify that a prior very-low emergency still requires acknowledgment. Restore the original thresholds afterward.

### Visual minimap review

The JVM suite feeds a synthetic route to Moto2Route.frame, reassembles BLE records and decodes coordinates. An independent projection produces deterministic SVGs. Comparison is exact, including drawing order and intermediate points. Colors, symbols and stroke widths are diagnostic conventions. The test does not emulate display firmware.

| Reference | What to inspect |
|---|---|
| [Stopped](../moto2/tests/minimap/stopped.svg) | North up, traveled path in gray and remaining route in green. |
| [Slow](../moto2/tests/minimap/slow.svg) | Two edges on the side road, yellow turns, red camera, blue police, purple waypoint and white arrival. The waypoint next to the destination is omitted. |
| [Off route](../moto2/tests/minimap/off-route.svg) | Heading of 35° and dotted link from position to route in the medium profile. |
| [Fast](../moto2/tests/minimap/fast.svg) | Heading of 90°, perspective and clipping in the fast profile. |

On failure, open the generated SVG in `moto2/build/minimap/` and its counterpart in `moto2/tests/minimap/`. Review the affected scenario and coordinate differences. Replace a reference only for intentional geometry changes. Normal runs never overwrite references.

## Automated compatibility checks

The [synthetic migration checks](upgrade-waze.md#synthetic-migration-checks) exercise offline analysis and approval decisions. Three rounds added 65, 9 and 10 tests respectively. [Isolated staging](upgrade-waze.md#stage-the-smali-port) added 12 more tests. All 357 local checks passed on Waze 5.29.5.0. All 60 feature IDs retain partial coverage. Synthetic DEX assembly does not exercise device behavior. No integration contracts or backup fields changed. Device checks below remain pending where indicated.

The staging rehearsal moved the GPS-01 location hook and recovered all 22 insertion sites. GPS-02, VIA-01, VIA-02, MAP-01 and MAP-04 share this dependency. Verify location freshness, trip distance and map position on hardware after a real upgrade. The unchanged control leaves nine IDs for package, manifest and native review. These are outside the smali checks.

With the original APKs in `waze-apks/5.30.0.0/`, run from the project root

```sh
python moto2/tests/compatibility.py
```

Use Python 3.9+, JDK 17+ and Apktool 3.0.3. Set `APKTOOL_JAR` or pass `--apktool path/to/apktool.jar`. The local default is `moto2/build/local-tools/apktool_3.0.3.jar`. The tool uses `JAVA_HOME` or Java on PATH. No key, ADB or device is required.

To evaluate another release without replacing the reference, put its base (`waze.apk` or `base.apk`) and `split_config.arm64_v8a.apk` together in another directory. To write a JSON report to the existing build directory, run

```sh
python moto2/tests/compatibility.py --apks waze-apks/candidate --json > moto2/build/compatibility.json
```

By default, decoding uses a temporary directory and patches are simulated in memory. For faster repeat checks, add `--decoded path/to/decode` with the **original, unpatched** output of `apktool d -r --no-assets` for the same base. In this mode the checker trusts that the directory matches the APK. Never reuse a directory from another version.

The report lists groups with the checked integration point (`check`), potentially affected scenarios (`ids`) and problems (`errors`). Exit code 0 means success and 1 means failure or incomplete analysis. If Apktool fails, smali checks remain pending. Review the report in this order.

1. Check the base, ARM64 library, manifest and DEX availability. A new base typically fails the hash check. The checker continues to reveal other differences. All build safeguards remain active.
2. Check patch input and output hashes. Formatting alone may change a file. Review the insertion point before adjusting indices or hashes.
3. Check smali bridge references and reflection contracts in the [dependency catalog](../moto2/dependencies.json). A missing signature identifies where to investigate. Repeated IDs indicate shared dependencies.
4. Validate affected scenarios in Waze and on hardware. Static checks cannot confirm semantics, units, event delivery, cache data format, installation signatures or physical behavior. Some IDs lack a statically verifiable dependency.

To test the checker itself without APKs, run `python -m unittest discover -s moto2/tests -v`. When adding a patch or reflection dependency, update the corresponding `smali` or `reflection` group in the catalog and the corresponding tests.

## Manual validation

**ALT-06, ALT-05 · Waze 5.30.0.0 on Galaxy A54, 2026-12-22.** The native list supplied type 24 with coordinates and icon `icon_alerter_personal_safety_b`. The first approach triggered at 106 m. Mode 03 flashed instead of pulsing. The rider confirmed a smooth pulse with mode 05, then approved four individual pulses and the two long tones together over ADB. The rider approved the integrated preview. All 410 local checks passed, including four linked to ALT-06. The five signed APKs updated in place and Android reported Waze MainActivity in the foreground. Check a competing maneuver, pause during the sequence, disconnect and reconnect, and a repeat approach on another trip on hardware. Pending pulses can be cancelled but the device completes an already submitted tone command. Alert state is per trip and excluded from backups.

**UI-02, NAV-11, MAP-07 · Waze 5.30.0.0.** The user approved the localization preview on the Galaxy A54. Android reported MainActivity in the foreground. All 412 local checks passed. The phone was unavailable over ADB for the final installation. The approval did not identify which renderer or languages were exercised. Check both menus, both pause states, clipboard metadata and a failed copy in Portuguese, English and an unsupported language on hardware.

**NAV-11, VIA-01, VIA-02 · Waze 5.30.0.0.** The rider approved the revised preview on the Galaxy A54 after the native button, remote controls, resume icon and alert filtering were added. The first preview used a standard Android button with mismatched height and shadow. The rider confirmed that 24 02 alone covers the display. The final build passed 407 local checks, including nine linked to NAV-11. The five signed APKs updated in place and Android reported Waze MainActivity in the foreground. The approval did not separately establish on-road distance accuracy, landscape layout, reconnection while paused or simultaneous TPMS and police alerts. Check those on hardware. End a paused ride and verify the summary stops at pause time. Resume a second ride after moving and verify the first fresh fix sets the new baseline. The pause flag and timestamps live only in the current trip and are excluded from backup. Only existing cumulative mileage persists. A packet already sent to the device cannot be recalled.

**NAV-10, DST-03, DST-04 · Waze 5.30.0.0.** The rider confirmed that parking results returned with `PARKING_LOT` and approved the shared faster scroll preview. The server controls result count. On hardware, still verify selecting a parking lot beyond ninth place, timing under BLE load, missing GPS and disconnecting mid-scroll. Exact display latency was not measured.

**DST-03, DST-04 · Waze 5.30.0.0.** The rider confirmed that the uppercase fuel category restored results and approved the uncapped station list, distance-first labels and scrolling on Moto II. The number of results depends on Waze. Separate hardware checks remain for adding a station past position nine, missing GPS, and disconnecting while a long label scrolls.

### UI-04 · Waze 5.30.0.0 on Galaxy A54, 2026-12-24

All 419 local checks passed, including four linked to UI-04. The five signed APKs updated in place. Android displayed the launcher activity behind the lock screen. The final map launch remains unconfirmed.

Before the fix, two gear taps after activity recreation reached the settings callback but found no coordinator. The rider reproduced this by closing and reopening Waze during guidance and reported that the preview worked. The final patch removes temporary touch logging. Recheck repeated reopen cycles, Back, rotation with a live manager and BLE continuity on hardware. No backup, protocol or map cache changes.

### Waze 5.30.0.0 on Galaxy A54, 2026-12-21

The rider confirmed the Moto II connection, navigation during a ride, intermediate stops and final arrival. Instructions, maps, speed and alerts appeared correct in ordinary use. This ride did not isolate every maneuver, alert type, waypoint replacement, manual stop or arrival with a disconnected device.

ADB checks confirmed the Beeline and TPMS settings pages, five enabled switches, both saved sensors and the map coordinate menu item. The restored export matched the saved snapshot. The final in-place update retained both sensors. Waze opened in the foreground and all five installed APKs matched the signed build. Live pressures, pressure limits and alerts still need a physical TPMS check. Check both wheels and their configured limits before relying on alerts.

Local regression passed 383 checks across 63 partially covered IDs (124 JVM, 215 Python, 42 structural and two integration checks). The signed APK contents matched the field preview entry by entry.

### Migration tool follow-up on 5.30.0.0

The local comparison of 5.29.5.0 with 5.30.0.0 produced one review location for each of 22 sites. It ranked the waypoint getter used by navigation first (DST-05, DST-06), located the street insertion before conversion (NAV-10, GPS-02), and identified the Compose menu using the two named resources (MAP-07). ARM64 analysis reported the GE to LT inversion with both destinations (NAV-09). Ten full native signatures still required manual review. Synthetic regressions cover two successive route ports and rejection of unsafe register, unit and signer changes.

All 394 local checks passed (124 JVM, 226 Python, 42 structural and two integration checks). All 63 IDs retain partial coverage. No Waze contract, backup setting or Moto II protocol changed. The Galaxy A54 signer matched the integration key. The five signed APKs updated in place and Android reported MainActivity resumed. NotificationShade held window focus, so the visible map was not verified. No new ride or physical TPMS check was performed.

### Earlier field results

**MAP-07 · Waze 5.29.5.0, Galaxy A54.** The Compose-only preview did not show the action. The user confirmed the option appeared and copying worked after adding the Views path. The active renderer was inferred from this result. All 382 local checks passed, with partial coverage for all 63 IDs. The final five-APK update succeeded and Android displayed MainActivity. Independent Compose validation, clipboard restrictions and the optional report action remain device checks.

**NAV-10 · Waze 5.29.5.0.** The rider reported that CurrentStreetNameUpdate showed the upcoming street. They confirmed the correction using the matched position, then approved the combined clock and arrival display. The final five-APK update succeeded on the Galaxy A54 and Waze opened in the foreground. Separate checks remain for physical sensor rotation and stale readings, menu priority, reconnects, disabled combinations, diagnostic capture and routes crossing midnight or including a stop.

**NAV-09 · Waze 5.29.5.0.** The update and cold start succeeded on a Galaxy A54. The user tested and approved keeping navigation active at the destination with the Moto II connected. Automatic rerouting by Waze was not reported. The individual edge cases in the inventory remain separate regression checks.

On December 17, 2026, the user reported that all four Moto II workflows below also worked with Waze minimized (CON-06).

| Scenario | Observed result |
|---|---|
| DST-01, DST-02 | Selecting a favorite on the Moto II started navigation to the intended destination. |
| DST-03 through DST-05 | Searching for a fuel station and confirming it added a waypoint and recalculated the route. |
| **DST-06** | Confirming a replacement changed the waypoint and kept the final destination. |
| **DST-07** | Skipping the waypoint continued navigation to the original destination without ending the trip. |

On an earlier road trip, the user also confirmed minimap display, speed camera and police alerts, route recalculation (NAV-06) and stopping navigation (NAV-08).

These observations cover the successful workflows. Screen lock, BLE loss and recovery, inactivity timeouts, physical TPMS readings and alerts, and error handling still need separate checks.

NAV-01 field checks (2026-12-18): switching between home and navigation produced matching screen events. Repeating the same request produced no matching event within six seconds. Silence can also mean a missed command.

With retries enabled and a route active, two [Moto II restarts](moto2-protocol.md#restart-the-moto-ii-android--moto-ii) triggered automatic reconnection. The first navigation request produced `04 03 05 06` after 22 ms and 43 ms respectively. A later failure showed home 172 ms after navigation and 2 ms before the firmware reply. No home request was sent.

The replacement assumes the firmware reply indicates readiness. In three active-route captures (manual restart, `05 00`, then `05 00` followed by manual power cycling), the firmware reply preceded a single `0D 05 06`. Navigation events followed the request by 31, 35 and 39 ms respectively. The mixed test cannot isolate restart behavior. On hardware, repeat manual power cycles to check that navigation stays visible. Also verify cancellation on route end or BLE loss and manual control when firmware does not reply.

## Dependency map

The [dependency catalog](../moto2/dependencies.json) links each integration group to inventory IDs and review instructions. Its stable keys identify roles across obfuscation changes. The migration report uses these keys for edit sites and changed methods. The following observations explain how to check the meaning of a match.

The [patch catalog](../moto2/smali-patches/edits.json) contains 23 edits across 16 files. Check the 14 [added classes](../moto2/smali-patches/added/), [reflection contracts](../moto2/tests/compatibility.py) and native dependencies as well. Locate equivalent behavior before updating obfuscated names.

| Inventory scenarios | Integration points in Waze 5.30.0.0 |
|---|---|
| CON, ALT, TPM, DBG | MainActivity attach/detach, Moto2RadarQuery setup, receivers and lifecycle. |
| NAV-02, NAV-03, ALT-01 | `navigate/cg` receives the current and next instructions. The current instruction is `cf`. Before the fix, a phone reported `ROUNDABOUT_RIGHT` at 139 m with a null exit and both JNI exit callbacks returned -1. After the fix, the rider confirmed left, right and straight icons on the Moto II. The U icon (0x23) passed protocol tests but remains unverified on hardware because no suitable route was available. This ride did not separately confirm exit variants or numbered roundabouts. The catalog icons assume counterclockwise circulation. Method `a` provides the distance through `ct.b()`, `b` provides the `dd` enum and `e` provides the exit number. |
| NAV-04 through NAV-06, GPS-02 | Waze split the previous navigation manager. `NavigationSessionEtaNativeManager` receives minutes in `c`, meters in `d` and waypoint position in `g`. Register `v2` holds the result of `getCurrentDurationMinutes()`. `ActiveNavigationRouteNativeManager` receives the route in `j` and geometry in `m`. |
| NAV-01, NAV-08 | State comes from `NavigationSessionEtaNativeManagerBase.onNavigationStateChangedJNI`. To end navigation, post to `WazeNativeLooperDispatcher` and invoke `ActiveNavigationRouteNativeManager.stopNavigationNTV`. |
| GPS-01, VIA-01, NAV-07 | `location/br.r` extracts the Android location. `LocationSensorNativeManagerBase.updateSpeedometerJNI` retains the speed limit parameters. |
| UI-01, UI-03, TPM-01 | `settings/gf.K` produces the main page list. `settings/cv.x` handles the header. Pages use `settings/cx` as context and `bj` as the enum.  |
| UI-02, DST-01, DST-02 | Resolve services through `g.a.c.bh`. Follow `favorites/j.a` to Favorites. The wrapper `main_screen/os_share/e` provides the address in `g()` and the name in `h()`. |
| **DST-04** | `search/bd.h` receives category `bb/c/e` through `map/h/r`. The result of `search/bc.a` exposes places through `bb/c/l.d`. In `bb/d/n`, the venue name remains in field `g`, now read by `D()`. `C()` still exists and reads a different field. |
| DST-05, DST-06 | Waze queries `navigate/du.P().d()` during waypoint validation in `modules/navigation/y`. Other flows have the same signature. Verify the caller before selecting a getter. The integration reads it to detect an existing waypoint. |
| MAP-05, MAP-06 | The resolver implements `map/s`. `map/z.i` forwards to `findNearestLineNTV` and the `MapLine` decoder. Internal map cache types still require runtime validation. |
| `ALT-06` | The route list supplies personal safety reports through Moto2RadarQuery. Check the enum value, coordinates and report ID on upgrade. |
| ALT-02 through ALT-05 | The popup moved to `RtAlertsPopupNativeManager.a`, which receives an already decoded item. Revalidate event types and compare alerts against the live map. |

### Native contracts and packaging

The [ARM64 comparison](upgrade-waze.md#compare-arm64-splits-independently) checks the original library independently of the Java and smali suites. The historical 5.28.5.0 to 5.29.5.0 replay located all eight retained patch dependencies and detected both removed JNI exports. The supported split matches all 13 current offsets. These are static checks. The existing field observations and remaining hardware checks below still apply.

- **DST-06 and DST-07.** [Moto2RemoveWaypoint](../moto2/smali-patches/added/smali_classes7/com/waze/navigate/Moto2RemoveWaypoint.smali) schedules recalculation on the native queue. [Moto2WaypointRequest](../moto2/Moto2WaypointRequest.java) allows one consumption on the same thread. The [ARM64 patch](../moto2/tools/patch-waypoint-native.js) advances only if the native routine detects a waypoint and `consumeMoto2WaypointJNI` confirms the request. The original recalculation runs on every path. Verify that ordinary rerouting retains the waypoint and skipping preserves the final destination. Repeat with replacement and no active waypoint.
- **CON-06 and GPS-01.** Check `NativeManagerBase`, `WazeAppService` and `isMoto2ConnectedJNI`. Reschedule the inactivity timer while connected or while the service is active. Otherwise retain Waze behavior. Test screen lock, BLE loss, reconnection and explicit disconnection. Local branch checks do not execute ARM64 code on a device.
- **MAP-05 and MAP-06.** Check Moto2RoadProbeBridge, segment keys and sections 8, 29 and 43. The native query reads `data,timestamp` from `tiles_table` by ID. Tests use synthetic WZDF blocks. Verify filtering with real private roads and parking lots.
- **APK-01.** Check the [manifest patch](../moto2/tools/patch-manifest.py), connectedDevice/location service permission and unexported service. Verify rebuilt DEX 4–7, integration DEX 11, class completeness, alignment and signatures.
- **APK-02.** The original switch from the official app used a one-time authorized removal and a temporary restore variant. A restart and SHA-256 comparison confirmed restoration of three preference groups. The normal build contains neither personal recovery data nor temporary commands. Future updates require the existing key and all five APKs. Follow the [installation instructions](../README.md#4-install-and-open-waze).
- **APK-03.** The permanent ADB commands use the existing DUMP-protected receiver after activity attachment. The desktop reader validated the December legacy ZIP offline. This is separate from the earlier on-device test of the temporary variant. Recheck receiver registration, live mileage and TPMS refresh when upgrading.

## Reference limitations

- Commit `c007fcc` removed the Beeline map button and Home shortcut. Commit `c9e83c4` removed pressure history. Their absence is expected.
- The protocol also records observations from the official app. The current integration selects the connection mode based on whether it waits for the device and sends variable speed in packet `12`. For byte-level tests, follow the active path in Moto2Gatt and Moto2Route.
- The middle four-byte field of statistics packet `14` remains zero. Its meaning is unconfirmed. Compare the transmitted value without assigning a function to the field.
- NAV-03 destination icon (Waze 5.29.5.0). Update and foreground launch verified on Galaxy A54. The first ride showed no icon. Available TX logs contained clear commands and no destination icon. The rider confirmed the icon on the Moto II and validated the final version limited to APPROACHING_DESTINATION. Check the exact countdown to zero and alert suppression separately.
- Verify arrow persistence in NAV-03 and the summary after reconnection on the device. A queued message or method call alone cannot confirm the display result.
