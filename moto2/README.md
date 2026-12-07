# Building the Moto II integration locally

Use Bash, Python 3, Node.js, Apktool 3.0.3, JDK 17 or later, and the Android SDK with an installed platform and Build Tools. On Windows, use Git Bash. Set `JAVA_HOME` and `ANDROID_HOME`, and add Python and Node.js to your `PATH`. If needed, set `PYTHON` to your interpreter path and `APKTOOL_JAR` to the Apktool JAR path.

Place the original Waze 5.28.5.0 base APK at `waze-apks/waze.apk` or `waze-apks/base.apk`, alongside the splits from the same release. The base APK must have SHA-256 digest `1f750512e91edc28e0eccd9ee939068369aa9e397298296c7bc05687856ac094`.

From the repository root, run `bash moto2/build-test-apks.sh`. The signed APKs go to `moto2/test-apks/`. Keep the local key at `moto2/build/moto2-test.p12` if you want to reuse the same signature.

To experiment with smali, decode the original APK with `apktool d -r --no-assets -o <folder> waze-apks/waze.apk` and run `python moto2/patch-waze.py <folder>`. The script verifies the SHA-256 digests before and after applying the specified edits. Patch ranges use zero-based line indices with an exclusive end. Within a replacement, a number refers to a line in the original smali generated locally.

The standard build regenerates smali in a temporary directory. To make a change permanent, edit the integration code or the patches. Keep APKs, decompiled smali, local diffs, and the signing key out of the public repository.

## Translations

The `locales/` directory contains one JSON catalog per language. Use the language code as the filename, such as `pt.json`. Add new keys to `en.json` and every other catalog. The build fails if a catalog is missing an English key or if a display string does not fit in 15 printable ASCII bytes. It emits one warning per extra key. English is also the fallback language.
