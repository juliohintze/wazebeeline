# Required workflow for new features

- Before implementing a feature, review the existing IDs in `docs/features.md`. Reuse IDs for existing behavior and assign stable new IDs to distinct scenarios. Record expected outcomes, failure cases, assumptions and hardware checks in English.
- Trace new or changed Waze dependencies and update `moto2/dependencies.json` in the same change. Link affected IDs to smali hooks, reflection (including fields and bridge signatures), JNI, native offsets, manifest, packaging and map cache contracts as applicable. Keep patch details in the referenced patch files. For features without new dependencies, check the existing ID mappings.
- Add behavioral regression tests for success and failure paths. Verify that the compatibility and migration tools detect changes to new contracts. Extend the checks when a dependency falls outside their existing coverage. Preserve historical fixtures and review visual changes before updating references.
- For new persistent state, decide and document whether it belongs in backups. For included settings, update Android and desktop validation, preserve older backups with explicit defaults or migration, and test round trips, invalid input and rollback with synthetic data. Keep personal data out of fixtures.
- Run the build and regression commands below, inspect coverage for affected IDs and report remaining device checks. Update relevant protocol, setup and upgrade documentation. A feature change alone does not authorize installation or restoration on a device.

# Feature inventory and regression tests

- When changing integration behavior, update `docs/features.md` in the same change. Keep existing IDs and document observable outcomes, integration points, and failure conditions. Identify assumptions and removed features.
- Add or update regression tests for affected IDs. If testing requires hardware or infrastructure is missing, document how to reproduce the scenario, the expected outcome, and what remains unverified. Report which checks you ran.
- During upgrades, also verify reflection and JNI contracts, the Android manifest, and the map cache. Use the inventory to assess the impact even when patches apply cleanly.

# Updating Waze on Android

- Preserve the key used to sign the installed version. Store it at `moto2/moto2-test.p12`, outside the build directory. Git ignores `*.p12` files. Reuse the same key in other checkouts.
- To update `com.waze` while preserving local data, sign every APK with the same key used for the installed version and run `adb install-multiple -r` with the base APK and all split APKs.
- If Android reports a signature mismatch (for example, `INSTALL_FAILED_UPDATE_INCOMPATIBLE`), stop the installation, notify the user, and look for the original key. Generating a new key will not resolve the mismatch.
- Never run `adb uninstall com.waze`, `adb shell pm clear com.waze`, or any equivalent operation without explicit user authorization to delete local data. A request to build, install, or update the app does not authorize data deletion.

# Release maintenance

- Support one Waze release at a time. Commit and tag the working state before replacing it. Use Git history for earlier implementations.
- Keep original APK sets in separate `waze-apks/<version>/` directories outside Git. Never overwrite earlier originals. Compare the current and target releases directly using `docs/upgrade-waze.md`.
- Run `python moto2/build.py` and `python moto2/run_tests.py`. Record field results and remaining hardware checks in `docs/features.md`. Keep personal backups and captures out of Git.
