# Building the Moto II integration locally

The supported release is **Waze 5.29.5.0**. Use Python 3.9+, Node.js, Apktool 3.0.3, JDK 17+, Android SDK Build Tools 36.0.0 and the [JVM prerequisites](#run-the-jvm-tests). Set `JAVA_HOME`, `ANDROID_HOME` and `APKTOOL_JAR`.

The [dependency catalog](dependencies.json) defines the supported release and its integration contracts. See the [maintenance guide](../docs/upgrade-waze.md#maintain-the-dependency-catalog).

Place the five [original APKs](apks.sha256) in `waze-apks/5.29.5.0/` and reuse `moto2/moto2-test.p12` across checkouts. From the repository root, run `python moto2/build.py`. The build checks all inputs, decodes the base in a fresh directory, validates smali and reflection contracts, runs JVM tests, rebuilds DEX 4–7, adds DEX 11 and patches the manifest and ARM64 library. It prints the final `signed` directory after verifying signatures and alignment. It never installs apps or creates keys.

To experiment with smali, decode the original APK with `apktool d -r --no-assets -o <folder> waze-apks/5.29.5.0/base.apk` and run `python moto2/patch-waze.py <folder>`. The script verifies the SHA-256 digests before and after applying the specified edits. Patch ranges use zero-based line indices with an exclusive end. Within a replacement, a number refers to a line in the original smali generated locally.

The standard build regenerates smali in a temporary directory. To make a change permanent, edit the integration code or the patches. Keep APKs, decompiled smali, local diffs, and the signing key out of the public repository.

## Run all local checks

Run `python moto2/run_tests.py`. See the [coverage guide](../docs/features.md#coverage-by-version) for required artifacts, exit codes and manual checks. Reports are written to `moto2/build/coverage-<version>.{txt,json}`. The runner never contacts the phone.

## Run the JVM tests

From the repository root, run `python moto2/run-unit-tests.py` with Python 3.9+, Node.js, JDK 17+ and `ANDROID_HOME` pointing to an SDK with an installed platform. Set `JAVA_HOME` or put Java and javac on PATH. The runner looks for JUnit 4.13.2 and Hamcrest Core 1.3 in the local Maven and Gradle caches. Alternatively, set `JUNIT_JAR` and `HAMCREST_JAR` to their respective JAR files.

The runner compiles production sources against the Android SDK first. Android test doubles under `tests/stubs` are only loaded on the test JVM. No Waze APKs, signing key, phone or Bluetooth hardware are required.

## Check compatibility before upgrading

Start with the [unified upgrade workflow](../docs/upgrade-waze.md#unified-upgrade-workflow). Run `python moto2/tools/upgrade.py --help` for checkpoint, comparison, [review validation](../docs/upgrade-waze.md#validate-structured-review-responses), [correction rounds](../docs/upgrade-waze.md#retry-invalid-or-missing-responses), verification and build commands. The individual tools remain available for diagnostics.

To compare the current original APKs in `waze-apks/5.29.5.0/` against a second release, run `python moto2/tests/migration.py --candidate waze-apks/candidate`. The [migration guide](../docs/upgrade-waze.md) explains the ranked suggestions, JSON report, and post-patch checks. Keep the reference version and its patches together until the comparison is complete.

From the repository root, run `python moto2/tests/compatibility.py` with Python 3.9+, JDK 17+ and `APKTOOL_JAR` set to Apktool 3.0.3. Use `--apks <folder>` to check a candidate release and `--json` for machine-readable output. The checker continues after a hash mismatch and reports affected [inventory IDs](../docs/features.md#automated-compatibility-checks). It does not sign or install anything.

Run `python -m unittest discover -s moto2/tests -v` to test the checker without APKs.

## Keep an active Moto II connection after closing Waze

Pair the Moto II and enable automatic connection in Waze. Open Waze with Bluetooth on. The Moto II notification indicates that the connected-device service is active even while the Moto II is off. You can switch apps or lock the phone before turning on the Moto II. If Waze is already navigating, the Moto II opens the current route when it connects. The Disconnect action stops the service in addition to disconnecting the Moto II.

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
