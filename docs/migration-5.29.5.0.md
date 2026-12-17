# Waze 5.28.5.0 → 5.29.5.0

**Candidate installed on the Samsung phone for testing on December 16, 2026.** The [5.29.5.0 build](../moto2/ports/5.29.5.0/build.py) uses a fresh directory under `moto2/build/`. The default build still targets 5.28.5.0.

In the first session after enabling Bluetooth, the service started and the log showed one automatic connection attempt, 10 writes and 3 incoming packets. Writes included four favorites fragments and the December command. Confirm CON-04, BLE-06 and DST-01 on the display. This session did not verify active route navigation or physical sensor readings.

## Manual validation

On December 17, 2026, the user reported that all four Moto II workflows below also worked with Waze minimized (CON-06).

| Scenario | Observed result |
|---|---|
| DST-01, DST-02 | Selecting a favorite on the Moto II started navigation to the intended destination. |
| DST-03 through DST-05 | Searching for a fuel station and confirming it added a waypoint and recalculated the route. |
| DST-06 | Confirming a replacement changed the waypoint and kept the final destination. |
| DST-07 | Skipping the waypoint continued navigation to the original destination without ending the trip. |

On an earlier road trip, the user also confirmed minimap display, speed camera and police alerts, route recalculation (NAV-06) and stopping navigation (NAV-08).

These observations cover the successful workflows. Screen lock, BLE loss and recovery, inactivity timeouts, physical TPMS readings and alerts, and error handling still need separate checks.

## Changes

| [Inventory](features.md) scenarios | Evidence in the candidate code |
|---|---|
| NAV-02, NAV-03, ALT-01 | `navigate/ch` receives the current and next instructions. The current instruction is `cg`. Method `a` provides the distance through `cv.b()`, `b` provides the `df` enum and `e` provides the exit number. |
| NAV-04 through NAV-06, GPS-02 | Waze split the previous navigation manager. `NavigationSessionEtaNativeManager` receives minutes in `c`, meters in `d` and waypoint position in `g`. Register `v2` holds the result of `getCurrentDurationMinutes()`. `ActiveNavigationRouteNativeManager` receives the route in `h` and geometry in `l`. |
| NAV-01, NAV-08 | State comes from `NavigationSessionEtaNativeManagerBase.onNavigationStateChangedJNI`. To end navigation, `NativeManagerBase.cG` schedules the operation that calls `StopFollowNTV` and `cv` calls `stopNavigationNTV`. |
| GPS-01, VIA-01, NAV-07 | `location/bp.q` extracts the Android location. `LocationSensorNativeManagerBase.updateSpeedometerJNI` retains the speed limit parameters. |
| UI-01, UI-03, TPM-01 | `settings/gf.G` produces the main page list. `settings/ct.x` handles the header. Pages use `settings/cv` as context and `bi` as the enum. The port drops the old blank-line deletion. |
| UI-02, DST-01, DST-02 | The resolver is `d.c.a.d.e`. Favorites lookup follows `favorites/k.a → o.e → Favorites`. Alternative `k.d` scored equally but follows a different path. `favorites/d.d` returns the address and `d.e` the name. |
| DST-04 | `search/bd.h` receives category `ba/c/e`. The result of `search/bc.n` exposes places through `ba/c/l.d`. In `ba/d/n`, the venue name remains in field `g`, now read by `D()`. The old `C()` still exists and reads a different field. |
| DST-05, DST-06 | Waze queries `navigate/dw.P().d()` during waypoint validation in `modules/navigation/y`. Implementation `navigate/cx.g` updates this state from the received position. The candidate reads it to detect an existing waypoint. |
| MAP-05, MAP-06 | The resolver implements `map/s`. `map/z.i` forwards to `findNearestLineNTV` and the `MapLine` decoder. Internal map cache types still require runtime validation. |
| ALT-02 through ALT-05 | The popup moved to `RtAlertsPopupNativeManager.a`, which receives an already decoded item. Revalidate event types and compare alerts against the live map. |

## Native changes and validation

- **DST-06 and DST-07.** The new version no longer exposes `isNavigatingToWaypointNTV` or `resumeNavigationNTV`. The [bridge](../moto2/ports/5.29.5.0/Moto2RemoveWaypoint.smali) runs recalculation on the native queue. [Moto2WaypointRequest](../moto2/ports/5.29.5.0/Moto2WaypointRequest.java) limits each request to one execution on the same thread. The [ARM64 patch](../moto2/ports/5.29.5.0/patch-waypoint-native.js) requests advancement only when the native routine reports a waypoint and the Java call confirms the request. The original recalculation runs on every path. On a route with a waypoint, first confirm that a normal recalculation keeps it. Then verify that skipping removes only the waypoint, preserves the destination and keeps the trip active. Repeat with a confirmed replacement and with no active waypoint.
- **CON-06.** The timer queries `isMoto2ConnectedJNI`. With a connected device or active service, it should reschedule activity. Otherwise it should follow the original logic. Test screen lock, BLE loss, reconnection and explicit disconnection. Structural comparison identified the native routines. Local tests check the file and branches without executing ARM64 routines with live GPS.
- **MAP-06.** The native query still reads `data,timestamp` from `tiles_table` by ID. Tests use synthetic WZDF blocks. Confirm section layout and filtering on private roads and in parking lots with real candidate data.
- **APK-01.** The new build recompiles DEX files 4, 5, 6 and 7 and includes the integration in DEX 11. Initial installation checks covered signatures, alignment, missing or duplicate classes, the manifest, file integrity and SHA-256 digests of all five installed APKs. The service permission is present and the service is unexported.
- **APK-02.** The user explicitly authorized removal of the official app for this switch to the candidate. A temporary variant restored three preference groups from backup. SHA-256 checks confirmed the restoration after restart. An update signed with the same key removed the temporary commands. The regular build contains no personal recovery data. Preserve `moto2/moto2-test.p12`. For future updates with matching signatures, install the base and all splits together using `adb install-multiple -r`. If signatures differ, stop and locate the original key.

## Reproducing the build

Keep the five original 5.29.5.0 APKs in `waze-apks/5.29.5.0/` and the decoded 5.28.5.0 reference in `moto2/build/compat-original/`. Use Apktool 3.0.3 with `d -r --no-assets`, JDK 17+, Android SDK with Build Tools 36.0.0, Node.js, Python and the [JVM prerequisites](../moto2/README.md#run-the-jvm-tests). Set `ANDROID_HOME`, `JAVA_HOME` and `APKTOOL_JAR`.

To generate signed APKs in a fresh directory, run from the project root

```sh
python moto2/ports/5.29.5.0/build.py
```

The final directory is `signed` under the staging directory printed in the terminal. The build neither installs nor uninstalls apps. To reuse an untouched candidate decode, append `--candidate moto2/build/original-5.29.5.0`. The reused directory must match the original APK because only edited input files receive individual hash checks.

For a quick review using both local decodes and the analyzer tests, run

```sh
python moto2/ports/5.29.5.0/prepare.py --verify
python -m unittest discover -s moto2/tests -v
```

The first command writes `review.json`, assembles the affected subset of classes and runs the candidate Java tests. The second includes regression tests that skip when the corresponding local files are missing. The port contains 18 edits across 12 files, 13 added smali classes and eight reflection groups. The previous version had 19 edits across 11 files.
