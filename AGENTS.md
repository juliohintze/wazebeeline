# Targeted features and bug fixes

Use two stages for small, focused features and bug fixes unless the user explicitly requests a different workflow. For these tasks, the testing, documentation, dependency inventory and release checks below apply only after user validation.

## 1. Prepare for user validation

- Review relevant feature IDs and dependencies without editing the inventory. Change only the code needed for the requested behavior. Defer test changes, test runs, documentation, `moto2/dependencies.json` updates and commits.
- For app changes, build a preview, install it on the authorized phone using the Android update procedure below and launch Waze. Verify it opens. Skip the unit-test invocation in `moto2/build.py` for this preview only, without changing the checked-in build script. Keep compatibility, signing and alignment safeguards intact.
- Report what changed, any blockers and what to check. Stop and wait for the user to explicitly confirm the behavior. A successful build or launch does not count as user validation. If the user reports a problem, repeat this stage.

## 2. Finalize after validation

- Once the user confirms the behavior, proceed without a separate request. Complete the workflow below, including regression tests, documentation, field results, the standard build and final installation. If a fix changes the validated behavior, return to stage 1 for that change.
- After checks pass, commit only the changes belonging to the validated task. Preserve unrelated local edits. Report the commit hash, check results and any remaining hardware checks.

# Required workflow for features and bug fixes

- Always use the existing i18n system for new fixed text shown to users on the phone or Moto II. Reuse a matching translation key or add a new key with translations in every catalog under `moto2/locales/`. Never hardcode user-facing text in Java, smali or other UI code.
- Before implementing a feature, review the existing IDs in `docs/features.md`. Reuse IDs for existing behavior and assign stable new IDs to distinct scenarios. Record expected outcomes, failure cases, assumptions and hardware checks in English.
- Trace new or changed Waze dependencies and update `moto2/dependencies.json` in the same change. Link affected IDs to smali hooks, reflection (including fields and bridge signatures), JNI, native offsets, manifest, packaging and map cache contracts as applicable. Keep patch details in the referenced patch files. For features without new dependencies, check the existing ID mappings.
- Add behavioral regression tests for success and failure paths. Verify that the compatibility and migration tools detect changes to new contracts. Extend the checks when a dependency falls outside their existing coverage. Preserve historical fixtures and review visual changes before updating references.
- For new persistent state, decide and document whether it belongs in backups. For included settings, update Android and desktop validation, preserve older backups with explicit defaults or migration, and test round trips, invalid input and rollback with synthetic data. Keep personal data out of fixtures.
- After completing every feature, build the app and run the regression commands below. Inspect coverage for affected IDs, report remaining device checks and update relevant protocol, setup and upgrade documentation.
- Once the build and regression checks pass, install the newly built APKs on the user's phone and launch Waze whenever possible. Use the Android update procedure below. If the target phone is available and authorized over ADB, proceed without asking for separate confirmation. Verify that Waze opens and report any step that could not be completed and why. Restoring a backup still requires explicit user authorization.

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
