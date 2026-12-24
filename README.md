# Waze with Beeline Moto II

This project integrates the **Beeline Moto II** with Waze for Android over Bluetooth Low Energy (BLE). Supply the original Waze APK, apply the patches on your computer, and install the modified version on your phone. The integration runs inside Waze and sends navigation instructions, a minimap, alerts, and saved places to the Moto II.

This is an independent, experimental project with no affiliation with Waze or Beeline. **ChatGPT was used extensively to write the code**, including much of the Java integration, the smali patches, and the build scripts.

## Features

See the [feature inventory and upgrade checks](docs/features.md) for implementation details and regression scenarios.

| Area | Integration |
| --- | --- |
| Bluetooth and settings | A **Beeline** page in Waze settings lets you pair, connect, and disconnect the device. It offers automatic connection, speed limit, clock, street name and tire data options. It also shows the Moto II battery level and hardware and firmware versions when available. |
| Navigation | Turn arrows, numbered roundabout exits or directional roundabout icons when the number is unavailable, distance to the next maneuver, remaining time and distance, route progress, and speed limits. The display stays active during navigation and returns to the route after reconnection. |
| Minimap | Traveled and remaining route segments, heading-up orientation, side roads, and markers for turns, stops, arrival, speed cameras, and police reports. The renderer can estimate your position along the route between GPS readings. |
| Alerts | Beeps and LED signals when approaching turns and speed cameras. Personal safety reports within 300 m ahead trigger four orange pulses at 2 s intervals and two 2 s tones with a 2 s gap. Look for a sad face over a destination pin during active guidance. Waze police reports appear as minimap icons and can trigger beeps and a red and blue LED sequence. |
| Pause | During navigation, open the ETA panel and tap **Pausar** or pause on the Moto II. Tap **Despausar** or resume on the device. Waze keeps routing. The integration freezes ride time, distance, average speed and mileage, and silences maneuver, speed camera and police alerts. Tire pressure emergencies remain active. |
| Ride | Distance traveled and average speed during the route. The final summary also shows the duration. The integration sends cumulative distance to the Moto II home screen. |
| Arrival | While the Moto II is connected and ready, passing the final destination keeps guidance active. End the trip from Waze or the device. Any rerouting is up to Waze. |
| Moto II controls | End Waze navigation, skip the current stop, and choose destinations or stops from the device menus. |
| Clock and battery | Syncs Android's local time and sends the phone's battery level to the display. Reads the Moto II battery level when the device exposes the corresponding BLE service. |
| Diagnostics | BLE packet logging in Logcat, minimap render history in JSON, manual capture using a Moto II button, and raw BLE writes over ADB. |
| Spedal TPMS | Register tire pressure sensors, view the latest readings, configure pressure thresholds, and receive alerts on Android and emergency signals on a connected Moto II. |

### Search and saved places

During navigation, **tap right** to cycle through the current time and arrival estimate, the current street and one page per TPMS sensor. **Tap left** to go back. Choose which items appear in **Settings → Beeline**. All three start enabled. Tire data requires at least one saved sensor. [Display behavior and setup](moto2/README.md#choose-navigation-information).

During navigation, **hold the left button** on the Moto II to open the **search menu**. It offers **Fuel stations**, **Parking**, and **Saved places**. Use the left and right buttons to move between categories or results. Hold the left button to confirm a result and add it as a stop. If the route already has a stop, the display asks you to confirm the replacement. Hold the left button again to confirm.

Fuel stations and parking lots appear in Waze order, for example `10 3km Posto Central`. The number is the position in the list. Distance is rounded in a straight line and `?km` means the starting location was unavailable. You can browse all results with coordinates that Waze returns.

To leave the menu, wait 10 seconds without pressing a button. Labels longer than 15 characters scroll like the current street, with a two-second pause at each end and a half-second per step. The menu stays open long enough to show the whole label.

The Moto II also has a **built-in saved places screen**. The integration syncs the Waze list to the device when it detects firmware version **4.3** or later. Selecting a destination on that screen asks Waze to start the route.

## Build and installation

### 1. Set up your environment

- Download or clone this repository and open a terminal at its root.
- Install **Python 3.9+**, **Node.js**, **JDK 17 or later**, and the **Apktool 3.0.3** JAR.
- Install the **Android SDK** with a platform containing `android.jar`, **Build Tools 36.0.0** (the version used for validation), and **Platform Tools** for `adb`.
- Set `JAVA_HOME` and `ANDROID_HOME` to your JDK and SDK locations. Add Python, Node.js, and ADB to your `PATH`. If the script cannot find Apktool, set `APKTOOL_JAR` to the JAR path. Install the [JVM test dependencies](moto2/README.md#run-the-jvm-tests).
- Use an **ARM64** phone running **Android 13 or later** and a **Beeline Moto II**.

### 2. Supply the original APKs

Create `waze-apks/5.30.0.0/` at the repository root and add the files from the same **Waze 5.30.0.0** release. This project provides the patches and integration code. Supply the APKs locally.

```text
waze-apks/5.30.0.0/
├── base.apk
├── split_config.arm64_v8a.apk
├── split_config.en.apk
├── split_config.pt.apk
└── split_config.xxhdpi.apk
```

The compatible base APK has SHA-256 digest `4064336d10e4a9b4aafdb77421ae44310aa9a2ec1e0ab05bfc1cc1510fe13435`. The build checks [all five digests](moto2/apks.sha256), and the native patch also verifies the library in the ARM64 split. The patches depend on this specific Waze version.

### 3. Build the signed APKs

```bash
python moto2/build.py
```

The script decodes the APK, applies the patches, compiles the Java code, reassembles the DEX files, patches the ARM64 split, and aligns and signs the APKs. The last line prints the new `signed` directory under `moto2/build/`. The build requires the existing key and verifies the signing certificate. Keep the original signing key at `moto2/moto2-test.p12` outside the build directory and reuse it across checkouts.

### 4. Install and open Waze

Enable USB debugging, connect your phone, and authorize the computer. From the printed `signed` directory, check the connection and install the splits together.

```bash
adb devices
adb install-multiple -r \
  base.apk \
  split_config.arm64_v8a.apk \
  split_config.en.apk \
  split_config.pt.apk \
  split_config.xxhdpi.apk
```

The modified build uses the official app's `com.waze` package ID and a local signing key. If Android reports a signature mismatch, stop and locate the key that signed the installed version. Uninstalling or clearing app data can erase local data. For updates signed with the same key, the command above preserves app data.

Open Waze and go to **Settings → Beeline → Pair device**. Grant Bluetooth access, put the Moto II in pairing mode, and select it. If the device is already paired, tap it on the **Beeline** page to connect. Start a route to see instructions on the display.

To check settings after a restart, dismiss Waze from Recents during guidance while parked. Reopen Waze, expand the arrival time panel and tap the gear. Settings should open and Back should return to the active route.

## Diagnostics

Use Logcat to monitor Bluetooth packets sent and received by the app.

```bash
adb logcat -v threadtime Moto2Ble:I Moto2Render:I Moto2Radar:I Moto2Police:I '*:S'
```

- **Automatic history.** During navigation with the Moto II connected and a GPS position available, the app keeps up to 50 recent minimap frames in `moto2-render`.
- **Manual capture.** Disable all three navigation information options in Beeline settings. During navigation with the search menu closed, **press the right button once** (BLE event `04 05 05 06 02`). The app saves up to 20 recent route frames in `moto2-debug` and shows **Capture saved** on the display when the write finishes.
- **Raw BLE writes over ADB.** With Waze open and the Moto II connected, pass 1 to 20 bytes in the `hex` parameter. The app sends the bytes in the supplied order in a single BLE write. The example below sends `26 03 00 FF 00 03 00` to flash the green LED three times.

```bash
adb shell am broadcast --receiver-foreground -a com.waze.moto2.SEND_BLE -p com.waze --es hex 260300FF000300
```

`queued` means the app accepted the packet. Check the corresponding `TX` line in Logcat to see the bytes sent.

Use fresh local destination directories each time you copy the logs.

```bash
adb pull /sdcard/Android/data/com.waze/files/moto2-render ./moto2-render-coleta
adb pull /sdcard/Android/data/com.waze/files/moto2-debug ./moto2-debug-coleta
```

The JSON files may include coordinates, route geometry, timestamps, and BLE packets. Review them before sharing. Keep APKs, decompiled smali, captures, and the signing key out of Git.

For more details, see the [BLE protocol](docs/moto2-protocol.md) and the [build and smali editing notes](moto2/README.md).
