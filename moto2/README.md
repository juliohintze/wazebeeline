# Building the Moto II integration locally

The supported release is **Waze 5.30.0.0**. Use Python 3.9+, Node.js, Apktool 3.0.3, JDK 17+, Android SDK Build Tools 36.0.0 and the [JVM prerequisites](#run-the-jvm-tests). Set `JAVA_HOME`, `ANDROID_HOME` and `APKTOOL_JAR`.

The [dependency catalog](dependencies.json) defines the supported release and its integration contracts. See the [maintenance guide](../docs/upgrade-waze.md#maintain-the-dependency-catalog).

Place the five [original APKs](apks.sha256) in `waze-apks/5.30.0.0/` and reuse `moto2/moto2-test.p12` across checkouts. From the repository root, run `python moto2/build.py`. The build checks all inputs, decodes the base in a fresh directory, validates smali and reflection contracts, runs JVM tests, rebuilds DEX 4–7, adds DEX 11 and patches the manifest and ARM64 library. It prints the final `signed` directory after verifying signatures and alignment. It never installs apps or creates keys.

To experiment with smali, decode the original APK with `apktool d -r --no-assets -o <folder> waze-apks/5.30.0.0/base.apk` and run `python moto2/patch-waze.py <folder>`. The script verifies the SHA-256 digests before and after applying the specified edits. Patch ranges use zero-based line indices with an exclusive end. Within a replacement, a number refers to a line in the original smali generated locally.

The standard build regenerates smali in a temporary directory. To make a change permanent, edit the integration code or the patches. Keep APKs, decompiled smali, local diffs, and the signing key out of the public repository.

## Copy a point from the Waze map

Long-press a point, open the three-dot menu next to the location and tap **Copy latitude and longitude** (Portuguese **Copiar latitude e longitude**). Paste the plain text into a map search, for example `-23.550520, -46.633308`. Android provides clipboard feedback. Both menus, the clipboard label and the copy error follow the Waze language and default to English. This action needs no pairing or additional permissions and adds no settings, backup data or Moto II messages.

## Run all local checks

Run `python moto2/run_tests.py`. See the [coverage guide](../docs/features.md#coverage-by-version) for required artifacts, exit codes and manual checks. Reports are written to `moto2/build/coverage-<version>.{txt,json}`. The runner never contacts the phone.

## Run the JVM tests

From the repository root, run `python moto2/run-unit-tests.py` with Python 3.9+, Node.js, JDK 17+ and `ANDROID_HOME` pointing to an SDK with an installed platform. Set `JAVA_HOME` or put Java and javac on PATH. The runner looks for JUnit 4.13.2 and Hamcrest Core 1.3 in the local Maven and Gradle caches. Alternatively, set `JUNIT_JAR` and `HAMCREST_JAR` to their respective JAR files.

The runner compiles production sources against the Android SDK first. Android test doubles under `tests/stubs` are only loaded on the test JVM. No Waze APKs, signing key, phone or Bluetooth hardware are required.

## Check compatibility before upgrading

To rehearse a complete isolated smali patch set against the supported decode, run `python moto2/tools/upgrade.py stage moto2/build/original-5.30.0.0 --control`. Follow the [staging guide](../docs/upgrade-waze.md#stage-the-smali-port) to inspect pending feature IDs and approve a separate assembly.

Use the [offline reviewer benchmark](../docs/upgrade-waze.md#offline-reviewer-benchmark) to prepare and score historical method choices without running a model.

Before updating the phone, run `python moto2/tools/upgrade.py device-signer` and [check the installed signer](../docs/upgrade-waze.md#check-the-installed-signer). Stop if verification fails or the signing key differs.

Start with the [unified upgrade workflow](../docs/upgrade-waze.md#unified-upgrade-workflow). Run `python moto2/tools/upgrade.py --help` for checkpoint, comparison, [review validation](../docs/upgrade-waze.md#validate-structured-review-responses), [correction rounds](../docs/upgrade-waze.md#retry-invalid-or-missing-responses), verification and build commands. The individual tools remain available for diagnostics.

To compare the current original APKs in `waze-apks/5.30.0.0/` against a second release, run `python moto2/tests/migration.py --candidate waze-apks/candidate`. The [migration guide](../docs/upgrade-waze.md) explains the ranked suggestions, JSON report, and post-patch checks. Keep the reference version and its patches together until the comparison is complete.

From the repository root, run `python moto2/tests/compatibility.py` with Python 3.9+, JDK 17+ and `APKTOOL_JAR` set to Apktool 3.0.3. Use `--apks <folder>` to check a candidate release and `--json` for machine-readable output. The checker continues after a hash mismatch and reports affected [inventory IDs](../docs/features.md#automated-compatibility-checks). It does not sign or install anything.

Run `python -m unittest discover -s moto2/tests -v` to test the checker without APKs.

## Keep an active Moto II connection after closing Waze

Pair the Moto II and enable automatic connection in Waze. Open Waze with Bluetooth on. The Moto II notification indicates that the connected-device service is active even while the Moto II is off. You can switch apps or lock the phone before turning on the Moto II. If Waze is already navigating, the Moto II opens the current route when it connects. The Disconnect action stops the service in addition to disconnecting the Moto II.

## Choose navigation information

Under **Settings → Beeline**, enable any combination of **Show clock**, **Show street name** and **Show tire data**. All default to on. Each trip starts on the first available item. Tap right or left to cycle. Opening the stop menu takes over the line and buttons until it closes. Turn all three off for a blank line and the right-button capture shortcut.

- The clock shows local time and Waze arrival time together, for example `15:30 - 15:50`. If the arrival label cannot be used, the display estimates it from remaining minutes when available. Otherwise only the clock appears.
- The street follows the matched vehicle position. An unnamed street shows `---`. After accent removal and common Portuguese abbreviations, names longer than 15 characters scroll one character every 500 ms with two seconds at each end. Fuel and parking searches use the same timing and show all results with coordinates in Waze order.
- Save sensors in **TPMS** and grant Bluetooth scan permission. Each sensor has a separate scrolling page in sensor code order. Tap to change pages. A page such as `Rear: 40psi / 43C / 3.00v` uses the selected pressure and temperature units. The last reading survives a restart. A leading `~` marks readings older than five minutes or dated in the future. Check the timestamp in TPMS before relying on a cached value. A sensor without a reading shows `---`. Display scanning while connected requires no alert thresholds.

## Configure TPMS alerts

Choose **Battery replacement alert** on each sensor. Enter 0.01–9.99 V or leave blank to disable it. At or below the threshold, Waze shows the sensor name and voltage until you tap OK. The dialog groups sensors and waits for pressure emergencies to be acknowledged. Battery warnings do not trigger vibration or Moto II signals. A reading above the threshold arms the warning again.

Set three increasing limits per sensor. Pressure below the first triggers an emergency. Pressure from the first up to the second triggers a notification. Both require confirmation at least one second later. The third limit controls the high reading label only. High pressure produces no alert. A very-low emergency stays active until acknowledged in Waze.

## Back up and restore Moto II data

The permanent commands require a build containing `Moto2Backup`. Open Waze first on an authorized Android 13+ device with USB debugging. Use a trusted computer. The existing dynamic receiver requires Android's DUMP permission. There are no new storage permissions. The tool never installs, stops or clears Waze.

```sh
python moto2/tools/backup.py save
python moto2/tools/backup.py inspect <backup-file>
python moto2/tools/backup.py restore <backup-file>
python moto2/tools/backup.py restore <backup-file> --apply
```

For multiple devices, put `--serial <serial>` before the subcommand. The default save directory is `moto2/backups/`, ignored by Git. Each save creates a new versioned JSON file and verifies it. The snapshot contains all five Beeline switches, saved TPMS codes, names, units and optional pressure thresholds in kPa and battery thresholds in hundredths of a volt, and total distance in meters at double precision. Snapshots with all display switches on retain the four-field v1 header. Older JSON and ZIP backups therefore enable all three. Otherwise v2 appends three binary flags in clock, street and pressure order. An optional sixth sensor field stores 1–999 hundredths of a volt. Older five-field sensors default to disabled. Restoring clears cached readings. Bluetooth bonds, the selected display page, live readings, pressure alerts, routes, favorites and Waze account data are outside its scope.

`inspect` works offline. Both inspect and restore accept the earlier ZIP with the three preference XML files and `SHA256SUMS.txt`. Backups are **not encrypted**. Checksums detect corruption and do not prove ownership. Keep files private, use only trusted backups and avoid sharing ADB command traces. The encoded snapshot is limited to 16,000 characters.

`restore` previews the saved and current totals and settings. To replace the three groups, finish navigation, resolve pressure emergencies, return to the map and use `--apply`. Restoring can decrease mileage and remove sensors absent from the backup. The tool saves and checks a new `Before-restore-*.json` before writing. The app compares the previous state, commits the preferences and refreshes monitoring. The tool compares another export with the requested snapshot. Reopen settings and check all sensor limits before relying on alerts.

If verification fails, keep both files and inspect the device before retrying. A private rollback journal lets the app recover interrupted writes on the next fresh attachment. If storage is full, free space and restart Waze. The backup does not replace the original signing key. A signature mismatch still requires stopping the update.

## Start a saved route over ADB

Open the patched Waze once to register its diagnostic receiver. You can then send the following command with Waze in the background. It selects index 2 (the third saved place in the order sent to the Moto II) and uses the same navigation request as the device. A Bluetooth connection is optional for this test.

```sh
adb shell am broadcast -a com.waze.moto2.START_SAVED_ROUTE -p com.waze
adb logcat -v time -s Moto2Ble Moto2Radar
```

The broadcast result confirms queuing. The existing `Moto2Ble` and `Moto2Radar` logs show when navigation starts and when a full route arrives.

To run the request after the broadcast receiver has finished, pass an optional delay in milliseconds (0 to 60000). Waze must still be running when the delay elapses.

```sh
adb shell am broadcast -a com.waze.moto2.START_SAVED_ROUTE -p com.waze --ei delay_ms 15000
```

## Translations

The `locales/` directory contains one JSON catalog per language. Use the language code as the filename, such as `pt.json`. Add new keys to `en.json` and every other catalog. The build fails if a catalog is missing an English key or if a display string does not fit in 15 printable ASCII bytes. It emits one warning per extra key. English is also the fallback language.
