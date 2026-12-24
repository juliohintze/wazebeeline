# Upgrading Waze

Maintain one supported version at a time. Commit and tag the working state before migrating. Compare the current release directly with the target, even across skipped releases. Keep originals in separate version directories outside Git.

The [analyzer](../moto2/tests/migration.py) compares integration points in the supported release and the candidate. It leaves APKs and patches unchanged and installs nothing. Run the commands from the repository root with Python 3.9+, JDK 17+ and Apktool 3.0.3. Set `APKTOOL_JAR` or pass `--apktool path/to/apktool.jar`.

## Review notes for the 5.30.0.0 baseline

For NAV-11, run the APK resource checks for both variants of `eta_control_panel_layout`. Confirm that `btnStopNav` contains `lblStopNav` and directly precedes the weighted `btnGo` in a horizontal LinearLayout. Inspect OvalButton.q(I)V for fill and t(I)V for shadow tint. A name match cannot verify paint behavior. Check both colors, shadow, press effect and text fit in portrait and landscape. Trace the navigation state and location callbacks for VIA-01 and VIA-02. Exercise both remote requests and verify TPMS still alerts during pause.

For DST-04, check the case-sensitive category IDs `GAS_STATION` and `PARKING_LOT`. Trace the latter through the category membership check in `com/waze/search/v2/fl`. The compatibility and migration checks flag missing strings in the classes listed under `search.nearby.requiredStrings`. Verify the query still takes a category ID and compare the Moto II list with Waze in an area with stations and parking lots. Check selection beyond item nine and verify that scrolling preserves the current maneuver. A matching string alone cannot verify server behavior.

For UI-04, follow the previous child fragment manager read in `app_nav/a/s.onCreate` before the new manager is published. Confirm that `bv.aL()Z` reads the field printed as `mDestroyed`. Review the branch target and coordinator assignment manually. A signature match cannot establish the meaning of the flag. Repeat the active guidance reopen check in the feature inventory.

Use tag `pre-upgrade-5.29.5.0-0029f4b43d4e` for the previous integration and its historical adaptation examples. Keep the older fixtures separate. On 5.30.0.0, verify all 23 edits and 13 native offsets. The original final arrival B.LT jumps to continued guidance. Arrival falls through to the next instruction. Check both edges independently of the intermediate stop branch. Check the timer callback and its callers together.

For waypoint state follow `modules/navigation/y` to `du.P().d()`. A same-type getter such as `du.D()` can pass descriptor checks while reading a different flow. Check category inheritance, the favorite address and display name, and the new native dispatch queue separately. Compare the original and installed signing certificates before planning any installation.

## Personal safety reports (ALT-06)

Check the native route list during guidance. Confirm that `RtAlertItem$Type.PERSONAL_SAFETY_VALUE` still equals 24 and that `getTypeValue()` returns it for a personal safety report. The compatibility and migration checks read the enum field from the original DEX. If it changes, review the branch in `Moto2RadarQuery.smali` and the catalog together. Keep `DANGER_ZONE` separate. Verify both coordinate flags, E6 units and report IDs. Compare the overlay with the Waze map and check the sound and LED timing in the protocol guide.

## Map popup actions (MAP-07)

Check that both menu variants resolve `COPY_COORDINATES` through `Moto2Waze.beelineText(String)`. Switch Waze between Portuguese, English and an unsupported language. Check the menu, clipboard label, copy failure and both pause states (NAV-11). If all remain in English, verify the settings resolver and `getLanguagesLocaleNTV()` (UI-02).

Trace both usages of MAP_POPUP_MENU_SET_PARKED together with MAP_POPUP_MENU_PREVIEW. Check the Views list and dispatch by action ID as well as the Compose DetailsOverflowSheet row and callback. Confirm the copy drawable with `aapt2 dump resources base.apk`, check that action 3 is free and verify the selected AddressItem still uses signed microdegrees. Paste two different points in another map. Verify dismissal, the original actions and optional reporting on each renderer. A successful build alone cannot identify the active renderer.

## Synthetic migration checks

Run the deterministic probes before changing a resolver. They use small synthetic smali methods, temporary class trees and in-memory ARM64 and ELF data. No historical answer key is used to generate candidates.

```bash
python -m unittest discover -s moto2/tests -p test_mutations.py -v
python -m unittest discover -s moto2/tests -p test_adaptation.py -v
```

The first round added 60 probes and five plan tests. The second command also runs seven older tests. Each test counts once, including tests that exercise multiple inputs. Against `be7f198`, 42 of the 65 new tests passed. All 65 passed after the fixes.

| Expected outcome | Cases | What the assertion verifies |
|---|---:|---|
| Match | 17 | Target, operand order, getter, insertion index or native offset |
| Adapt | 1 | Exact TPMS instructions after class and join renaming |
| Review | 27 | Insufficient evidence, ambiguity or visible layout or export drift |
| Reject | 15 | Invalid getter, callback, branch or ELF input raises an error |
| Plan safeguards | 5 | Changed catalog, changed helper dependency, duplicate target, scalar swap and insertion before a result |

The baseline produced 15 false positives at the resolver level (three getter, ten data flow and two native probes), four missed incompatibilities at plan level and four unnecessary abstentions (three builder layouts and one TPMS join). No discrepancies remain in this sample. A resolver match is evidence for review. These probes do not assemble synthetic DEX files or measure runtime correctness. Record assembly separately using the historical overlay. The historical benchmark and the feature inventory have different denominators.

Repeat analysis after changing the catalog or patch set. The plan hashes the loaded catalog, edits file, selected inputs, generated helpers and resolved candidate files read while validating geometry and helper references. A class found under its expected path in multiple DEX roots blocks approval. This check does not scan unrelated files for misnamed declarations. An approval does not cover the entire APK or guarantee that old review packets describe all current candidates.

### Combined mutations and synthetic DEX assembly

Run the second round with the local Apktool jar and JDK. The route suite includes five earlier tests.

```bash
python -m unittest discover -s moto2/tests -p test_combined.py -v
python -m unittest discover -s moto2/tests -p test_route_edits.py -v
```

Against `dd5af95`, four of nine new tests passed. Five tests exposed 13 missed rejection cases across three groups. All nine now pass.

- Three changed duration getters exposed a unit mismatch or missing evidence even with a single integer. Rebinding to `onRemainingMinutes` requires `getMinutes()I` or `getCurrentDurationMinutes()I`. Check actual units independently.
- Five loop variants changed a forwarded argument on a path back to the callback. The check follows conditional jumps and gotos, including writes to the upper word of a pair. Writes confined to an exit path are allowed. Switches and exception handlers may require manual placement.
- Five route mutations changed the length getter, its return type, the wide result or the argument pair. The overlay requires the known contiguous sequence from `getTotalLengthMeters()J` through the callback. Review alternate layouts manually.

The assembly test generates two adapted classes and deliberately adds a third class passing seconds as minutes. All three assemble in one temporary DEX. This demonstrates why review must check units before assembly. No synthetic class is installed or executed. The branch analysis does not prove getter meaning, object identity or general control flow equivalence. The instruction resolver still expects a direct labeled StringBuilder sequence. A different string construction strategy, transformed getter or missing label needs investigation.

### Reviewing multiple site proposals together

Run `python -m unittest discover -s moto2/tests -p test_batch.py -v` to exercise multi-file plans. Ten tests cover eight rejection cases, response order independence and assembly of two synthetic DEX files. Against `8eb2a7d`, all eight invalid batches passed unchecked. The order control passed and the assembly test stopped before invoking Java because the old plan lacked review records. All ten pass with the new checks.

For a comparison plan, inspect the `review` entries by dependency and source index. Each records the task ID, packet digest and digest of the validated decision including its reason. Reordering responses preserves the approval. Regenerating tasks or changing the reason requires a new preview. The packet and index must agree on the reference, candidate and feature IDs. Keep the original review files for inspection.

Select each source edit once. If independent proposals converge on one method, review their combined control flow and register use manually. The supported TPMS spacing pair still requires both sites in order with a shared join. A new void callback to Moto2Waze may appear only once across selected edits and must be absent from the selected input classes. The two boolean keep-alive queries remain valid. This check covers direct static calls in the selected classes only. It cannot detect equivalent wrappers, indirect calls or duplicate effects elsewhere in the application.

## Unified upgrade workflow

Use [upgrade.py](../moto2/tools/upgrade.py) for the normal workflow. Keep the currently supported originals and the target originals in separate directories. Commit the working integration before changing releases.

```sh
python moto2/tools/upgrade.py checkpoint
python moto2/tools/upgrade.py analyze waze-apks/candidate --json
```

`checkpoint` creates a local `pre-upgrade-<version>-<short-commit>` tag at a clean HEAD. Repeating the command reuses the same tag. It never stages changes, replaces a tag or pushes. Analysis is read-only with respect to the Git history, code and APKs and can be repeated without creating a tag.

`analyze` reads the reference from the catalog. Supply the candidate base and ARM64 split for the full comparison. It records SHA-256 digests of all supplied candidate APKs. These are observations, not approved build inputs. Use `--native-only` to compare just ARM64 or pass decoded directories with `--reference` and the positional candidate for smali alone. Check `mode` and `packages` before interpreting a clean result.

Each analysis creates a fresh ignored directory under `moto2/build/upgrade-*`. With `--json`, stdout contains the report paths, scope and affected IDs. Open `index.json` to select a task by dependency or scenario. Each task points to a small JSON file for one edit site, changed method, failed check or native comparison. The index includes unchanged sites for reference. Use `report.json` for the complete comparison. No model is invoked. Keep these files local because they can contain excerpts from decoded APKs.

When the candidate directory name contains a four-part version, the output directory includes both versions. The target label is a filename hint. Verify the APK version separately. In JSON, `exit_code: 1` and `status: review_required` indicate pending review. Read `causes` for counts and individual findings, `native_states` for routine counts and `impact` for the affected IDs. Structural errors and ambiguous or unresolved sites take precedence over changed method dependencies, then hash-only changes. A shared dependency can affect many IDs. A site marked `review` still needs human confirmation.

For DST-05 and DST-06 inspect `caller_evidence` for the flow getter, the read on its returned register and the null check on the next result. Verify the caller actually validates a waypoint. Review the favorite address and name together, and confirm that the category inherits from the search parameter type. For MAP-07 use a full APK comparison to resolve the names in `popup_resources`. Check both menu strings, the Compose marker and the old and new drawable IDs. For NAV-10 inspect the provider parameter and the placement after validation and before conversion.

Inspect `native.arrival_review` for GE/LT inversion and both successors. Check ADR references and BL targets under `calls`. Interior matches can point into an extracted helper. These hints leave the original routine status and strict arrival checks intact. Review the control flow manually before changing any offset.

### Check the installed signer

Run `python moto2/tools/upgrade.py device-signer` before updating. Add `--serial <adb-serial>` when needed. This command reads the installed base APK into a temporary directory through ADB and runs apksigner. Exit 0 indicates the integrated key. Exit 1 indicates the original store signer or an unknown signer. Stop the update on mismatch. Exit 2 means verification could not complete. Check the device connection, SDK and original APK. The command never removes Waze, clears data or restores a backup.

Review the suggested locations and evidence. [Stage the smali port](#stage-the-smali-port) before integrating reviewed changes. Resolve remaining contracts and update the original APK digests separately. Then run

```sh
python moto2/tools/upgrade.py build
python moto2/tools/upgrade.py verify
```

`build` runs the supported build and immediately verifies its own decoded tree and signed APKs. A separate `verify` is useful after further edits. It checks all five original hashes, ARM64 contracts and the local regression suites using the standard runner's existing artifacts. Use `--signed <directory>` and `--decoded <directory>` to select specific artifacts. Rebuild after source changes to verify freshly compiled code.

Exit code 0 means success within the selected scope. Code 1 means differences requiring review or a failing test. Code 2 means incomplete execution, invalid inputs or skipped local checks. No command installs APKs or replaces the signing key. Complete the device checks before treating a release as validated.

### Validate structured review responses

Generate a new analysis with `upgrade.py analyze` to obtain versioned tasks. Earlier indexes lack the required task IDs and digests. Each task contains a `response` contract. Keep the original index and packets locally. A reviewer or local model can return one JSON file per task. No model is required or invoked by these commands.

```json
{
  "format": "moto2.review.v1",
  "task_id": "copy-the-task-id-from-response",
  "decision": "propose",
  "choice": "site-1",
  "reason": "The hook follows the duration getter and its result is still in v2."
}
```

Copy the actual `task_id` from the packet. For `propose`, choose one exact string from `response.options`. Numbers start at one in the order shown in the packet. Method tasks offer `candidate-N` and, where available, `current`. Edit tasks offer `site-N`. Each ARM64 routine has its own task with `<routine>-N` choices. Use `"decision": "manual"` with `"choice": null` for unresolved cases and failed checks. Explain the evidence or remaining question in 1–2000 characters. Keep each response under 64 KiB and use exactly the five fields above.

```sh
python moto2/tools/upgrade.py validate <analysis-directory>/index.json answer-1.json answer-2.json
python moto2/tools/upgrade.py validate <analysis-directory>/index.json answer-1.json answer-2.json --complete
```

Partial batches are allowed by default. With `--complete`, every indexed task must have one valid response, including unchanged sites. A manual decision counts as a response and still needs attention. The validator reads the selected targets from the original packets. It checks packet hashes against the local index, rejects duplicate JSON keys and repeated task IDs, and reports invalid choices and missing responses. Keep the index trusted. Hash checks detect accidental changes and do not authenticate an index from another source.

Exit code 0 means the supplied responses satisfy the contract. Code 1 returns validation errors for correction. Code 2 means the input files or analysis could not be loaded. The JSON output is for review only. Validation cannot confirm the reasoning, resolve ambiguities or authorize edits. No response text is executed and no patch is applied.

### Retry invalid or missing responses

Use `retry` to prepare the next batch for a reviewer or a local model. Keep each answer in a separate JSON file with the original task filename, such as `site-001.json`. Store each round in a new directory under `moto2/build/`, separate from the analysis and its task files. Leave previous answer directories unchanged.

```sh
python moto2/tools/upgrade.py retry <analysis-directory>/index.json <round-1>
python moto2/tools/upgrade.py retry <analysis-directory>/index.json <round-1> <round-2>
```

Pass all rounds in chronological order. Each invocation revalidates the original packets and replays the supplied answers. The command returns a JSON summary with two local paths.

- `queue` contains only outstanding packets, retaining the original task IDs and allowed choices. Each packet adds `feedback` with the next attempt number, limit and validation error. Return answers for those filenames only. Using an empty first directory exports all tasks without consuming attempts.
- `report` records attempts, accepted decisions, manual requests and exhausted tasks. A valid decision closes its task. The command rejects repeated directories, unexpected JSON filenames and answers for closed tasks.

The default limit is three submitted answers per task. Override it with `--max-attempts N` and use the same limit throughout the replay. Missing files do not count. After the limit, unresolved tasks move to `exhausted` for human review. A valid `manual` decision goes directly to `manual`. Neither appears in the next queue.

Exit code 0 means every task has a structurally valid proposal. Code 1 means pending work or human review remains. Check the queue count before requesting more answers. Code 2 indicates an invalid input or failed replay. The `complete` flag counts valid manual responses, so it can be true with exit code 1. The command never invokes a model, applies a decision or modifies the original packets.

### Preview and assemble selected insertions

Run a fresh `analyze` to bind site packets to the current edit, method and decoded file. Keep the local index and packets trusted. Supply a clean candidate decode and only the selected site response files. A partial selection does not close outstanding review tasks.

```sh
python moto2/tools/upgrade.py adapt <decoded> <index.json> <response.json> [more-responses...]
python moto2/tools/upgrade.py adapt <decoded> <index.json> <response.json> [more-responses...] --approve <plan-sha256>
```

The first command creates `plan.json` and `changes.diff` in a fresh ignored `moto2/build/adapt-*` folder. Read the diff, verify each register's type and lifetime, receiver, control flow and the Java callback contract. Use the returned `approval` hash only after reviewing those exact changes. The second command recomputes the plan and checks its digest before creating a separate overlay. It assembles only the affected classes into partial DEX files. Exit code 2 indicates an error. Discard incomplete output without an `assembled.sha256` marker.

Each selected site must have a single unambiguous suggestion. The tool uses the local patch catalog and trusted analysis packets. Responses supply choices only. A method may change its name or owner. The default rule accepts a single static void call into Moto2Waze. Changed static dispatch, arbitrary line copies, replacements, duplicate locations and manual decisions require separate review.

The following insertion patterns have dedicated checks.

- The alert popup can move from a static forwarding lambda to an instance bridge. Require the decoded alert item in `p1`, the integer argument in `p2` and an interface call forwarding both. Reject the ping overload. Check delivery and duplicate suppression on hardware.
- For the instruction constructor, review the four getters and dependency hashes in the plan. The resolver follows the field labels in `toString()`, distinguishes the current and next instruction stores and checks the maneuver enum, integer meters and boxed roundabout exit. Missing labels or competing getters require manual review. Verify the ten roundabout names in `navigation.instructions` against both the live enum and route instruction cases. Replay a directional turn without a number and a numbered exit. Check APPROACHING_DESTINATION and CONTINUE_STRAIGHT in the live enum. After the last turn, verify CONTINUE_STRAIGHT clears the arrow and only APPROACHING_DESTINATION produces the NAV-03 destination icon through 0 m.
- A getter on the sole object parameter may feed a boolean or integer hook at entry. The method must allocate a local register and already contain the same getter call. Confirm the getter is safe to run before the original code.
- The ETA hook requires an explicit `getCurrentDurationMinutes()I` result in v2 and a safe v3 scratch register. Reject other units.
- The settings page hook follows an array-to-list factory and writes the updated list to the factory result register. Inspect the old and new factory names, the register and the surrounding array construction. When the array register changes, verify that the result reaches the list slot of the `settings_main` constructor without reassignment.
- The activity attachment and radar installation calls remain together after the superclass resume call in MainActivity.
- Submit the TPMS header spacing branch and its destination together. Both must belong to the same original and target methods, in order, with the same join label. The analyzer fingerprints the surrounding block while allowing short obfuscated settings class names to change. Regenerate old analysis packets before reviewing these sites. Inspect the new field owner and the registers used after the jump.
- The service keep-alive check in WazeAppService.onDestroy follows the existing boolean guard. The plan records the candidate NativeManager call and reuses the candidate's join label. Confirm that the guarded method still shuts down Waze. The instruction shape alone cannot establish its purpose.

For settings, radar and TPMS insertions, the tool follows smali class descriptors through the local added classes. It checks the static helper entry points, rejects collisions and checks outgoing references with the compatibility checker. Review the helper hashes and additions in the diff. The overlay includes those helpers. Java classes, unrelated patches and dynamic dependencies still require full integration checks. Regenerate the preview after a helper changes.

Submit the route update, geometry update and private helper append together. Generate fresh analysis packets so the append carries both caller identities. A shared destination requires two unambiguous callbacks in the same file. The overlay rewrites references to the new owner, checks the copied result instructions, verifies smali references and includes Moto2RouteMarkers. Expanding the route callback from two to five locals is restricted to the known register layout. Explicit aliases of parameter registers, range instructions, duplicate signatures and existing helper methods require manual investigation. Review both callbacks even if the DEX assembles.

For NAV-09, trace the final distance comparison to the arrival handler and the ordinary guidance path. Verify the waypoint branch remains separate, the live registers survive JNI and a missing manager preserves arrival. Check that the guard uses GATT readiness even while the reconnect service is running. Observe native rerouting on hardware without requesting it.

For the managed JNI append, use a fresh analysis packet with the target file hash. Inspect the inheritance chain from NativeManager to NativeManagerBase and the three protected boolean methods. The validator rejects existing predicates, a changed waypoint or arrival guard and a missing or cyclic superclass chain. The overlay validates only smali. The plan flags native review even after assembly. Check the actual ARM64 call sites separately before integrating any changes.

An instance method that forwarded its parameters in order can now receive an object whose getters supply the same ordered types to an interface call. For a single narrow primitive argument at method entry, inspect the plan's `binding` record. It identifies the old parameter, getter, new local register and both methods. The insertion must immediately follow the matching result. The check rejects conflicting interface calls, repeated getters and visible overwrites. It cannot establish the meaning of two values of the same type or track every register alias. Verify the getter's units, call paths and side effects before approval.

Keep the generated files local. Assembly checks syntax and encoding. It cannot prove semantic equivalence, resolve all dependencies or replace a full build. Never package these partial DEX files. No source, original APK, signing key or installed application is changed.

### Historical replay with the 5.29.5.0 catalog only

Use a separate checkout of `pre-upgrade-5.29.5.0-0029f4b43d4e` with both clean decodes. The 5.30.0.0 catalog rejects this historical mode. The old tree defaults to `moto2/build/compat-original`. Pass `--old <directory>` if it is elsewhere.

```sh
python moto2/tools/upgrade.py adapt moto2/build/original-5.29.5.0 --historical
python moto2/tools/upgrade.py adapt moto2/build/original-5.29.5.0 --historical --approve <plan-sha256>
```

This replay uses the verified locations from `history-sites.json` and checks the generated replacements against the supported patch. Seventeen edits match the supported implementation in full. Four kept their original calls. The remaining minutes hook moved from `p3` to `v2` after `getCurrentDurationMinutes()I`. Nine other insertions cover the alert popup, maneuver instructions, distance, waypoint position, activity resume, settings, the TPMS spacing pair and service shutdown. The three geometry edits derive their boundaries from the supplied target class before comparing them with the fixture. Ten local helper classes accompany these edits.

The remaining two of the 19 original edits comprise one obsolete whitespace deletion under `skipped` and one partially reproduced JNI append under `partial`. The historical overlay includes the old keep-alive method only. The old patch lacks `consumeMoto2WaypointJNI()Z` and `isMoto2ReadyJNI()Z`. A separate same-release control exercises all three methods using the current catalog. The CLI reports only complete edits in `insertions`. Check `partial` even when assembly succeeds. Use the separate historical analyzer benchmark to measure discovery.

### Stage the smali port

Use `adapt` for selected insertions and the historical benchmark. Use `stage` for a complete draft of the supported smali patch set. Both commands use a clean decode and leave the input and working tree unchanged. A stage approval is specific to the stage plan.

Inspect the file, method and insertion index in each rejected class. A register conflict includes the expected and actual context. Correct the whole group for paired TPMS edits or the three route edits. The draft reconstructs copied route instructions as line indices in the new original and checks that the resulting smali stays identical. Preserve the clean decode for the next migration.

First rehearse against the supported release from the repository root.

```sh
python moto2/tools/upgrade.py stage moto2/build/original-5.30.0.0 --control
python moto2/tools/upgrade.py stage moto2/build/original-5.30.0.0 --control --approve <stage-sha256>
```

For a candidate, run the comparison first. Supply the comparison index and proposed site responses for every edit in each changed source class. Omit the responses for classes carried over intact. Keep manual, method and native decisions out of this command.

```sh
python moto2/tools/upgrade.py stage <decoded> <index.json> <site-answer.json> [more-answers...]
python moto2/tools/upgrade.py stage <decoded> <index.json> <site-answer.json> [more-answers...] --approve <stage-sha256>
```

1. Open the new ignored `moto2/build/stage-*/plan.json`. Check `mapping`, `review`, `issues`, `pending` and `pending_by_id`. Exit 1 means blocking findings. Exit 2 indicates invalid input, an approval mismatch or a tool failure. Exit 0 covers the requested smali step only.
2. Inspect `changes.diff` and `draft/`. The draft contains a private patcher, all added smali classes, `dependencies.json` and `smali-patches/edits.json`. The tool preserves unchanged patches only if both hashes match. For reviewed moves it projects class stems, enclosing method names and DEX membership, recomputes both hashes and keeps callback identities. Split or merged owners, incomplete classes and ambiguous hooks require manual work. A local register context may differ in an instance field read on p0 if only the enclosing owner changed and the destination is outside the hook arguments.
3. Resolve blocking findings before approval. The checker uses the draft catalog for smali, bridge and reflection checks. The migration analyzer must rediscover each draft boundary at the exact file and line. The preview binds the comparison, decisions, baseline, draft files and resolved inputs. Approval recomputes the plan in a fresh folder and replays the generated patcher into `subset/`. Check `assembled.sha256` and the partial DEX files there. Discard an incomplete assembly.
4. The baseline version, original APK hashes, Java code, reflection definitions, manifest, native offsets and map cache contracts still require separate review. Package checks remain listed even on a clean control. A pending feature ID indicates work outside this step or a blocking finding, not necessarily a broken feature. Never package the subset DEX files or replace the working catalog automatically. Review and integrate the diff, run a full build and verify on hardware when authorized.

Run `python -m unittest discover -s moto2/tests -p test_staging.py -v` for the staging regressions. The earlier control reproduced 18 edits in 12 classes, 13 added classes, 33 structural checks and four partial DEX files with an empty catalog and edits diff. A separate rehearsal renamed the location owner and method, shifted the insertion and moved the class from DEX 6 to 8 in a reduced copy. All 18 sites were recovered, the other 17 edits remained identical and five partial DEX files assembled. This is a controlled mutation of 5.29.5.0. It does not establish compatibility with another release.

### Offline reviewer benchmark

Run `python moto2/tools/upgrade.py benchmark --seed 1` to generate a local exercise from the historical migration. This requires the Git history and clean decoded trees described in [the regression benchmark](#regression-benchmark-for-analyzer-changes). Pass `--old` and `--new` to select other paths to those same versions. No model, network service, phone or signing key is used.

The command prints the path to a new ignored index. The 50 tasks cover missing signatures, including two removed methods and one redesigned workflow. Each packet contains bounded instruction excerpts, flags and up to three alternatives. The generator retains analyzer suggestions, fills open slots with same-package alternatives of compatible shape, and orders choices by a seeded hash. It omits ranks, scores, current catalog hints and expected answers. Even the only listed candidate can be wrong. Use manual review if no option fits. Keep these packets local.

Use the [response format](#validate-structured-review-responses) and [round naming rules](#retry-invalid-or-missing-responses). Use the same index for every reviewer in a comparison, with separate answer directories. A new index has fresh task IDs even with the same seed. The scorer loads the answer key after validating responses.

```sh
python moto2/tools/upgrade.py score <analysis-directory>/index.json <round-1> <round-2>
```

The JSON summary separates correct and wrong selections, necessary manual decisions (`manual_required`), declined available matches (`abstained`) and missing valid decisions (`unanswered`). Compare `correct` with the 47 direct mappings, the recoverable subset (`available`) and the first-choice control (`first_option_correct`). Treat a manual decision as distinct from a successful mapping. Exit code 0 requires every available match and correct deferral of every other case. Code 1 indicates a remaining error, abstention or unanswered task. Code 2 indicates an input failure. The exercise measures selection among supplied alternatives on a known migration. It cannot measure independent discovery or predict performance on a future release.

## Maintain the dependency catalog

Edit [dependencies.json](../moto2/dependencies.json) in place for the single supported release. Keep group keys stable when Waze renames a class. Each group has space-separated inventory `ids` and a `review` hint for locating or validating the dependency. Record field evidence and assumptions in the [dependency map](features.md#dependency-map).

- Keep the five digests in the file named by `apkHashes`. The certificate identifies the existing integration key and must survive upgrades.
- Match `dex` to the rebuilt directories and reserve `integrationDex` for Java. Keep original hashes, insertion indices and replacements in [edits.json](../moto2/smali-patches/edits.json). Each edited or added class needs a unique `stem` in `smali`. For edits, `hooks` maps enclosing method names to expected calls or labels after patching. The analyzer derives full signatures from the clean decode and bridge sources.
- In each reflection group’s `contracts` array, use one class per line followed by method or field descriptors. Prefix static members with `+`. Check Java call sites and verify returned values even when descriptors match.
- Review the manifest service, native library digests, hexadecimal offsets, JNI predicates and cache SQL. Cache sections are ordered by geometry, base type and extended type. Compare them with the Java decoder and validate road types on hardware. Keep independent regression expectations for ARM64 branch destinations and register use.

## 1. Compare releases before editing patches

Keep the supported originals in `waze-apks/5.30.0.0/`. Put the next release in a separate directory such as `waze-apks/candidate/`. Each directory must contain `waze.apk` or `base.apk` and a matching `split_config.arm64_v8a.apk`. If both base names exist, the tool uses `waze.apk`.

```sh
python moto2/tests/migration.py --candidate waze-apks/candidate
```

Use `--reference other/directory` to select another reference. The analyzer decodes both base APKs in temporary directories and checks the 12 reference files against the input hashes in `edits.json`. Run the comparison with the old release's source and patch catalog. Save the report before migrating either.

To save the report in a local directory ignored by Git, run

```sh
python moto2/tests/migration.py --candidate waze-apks/candidate --json > waze-apks/migration.json
```

If you already decoded both original base APKs with `apktool d -r --no-assets`, reuse the results.

```sh
python moto2/tests/migration.py --reference moto2/build/original --candidate moto2/build/candidate
```

The analyzer treats a directory containing `smali*` directories as decoded output. A decoded candidate limits analysis to smali. Pass the candidate APK directory to include the APK, manifest, DEX and ARM64 checks and the native comparison. If the reference is a decoded directory, the native comparison reads the original supported ARM64 split from the catalog's APK directory.

### Compare ARM64 splits independently

Run these commands from the repository root. The first needs only the original ARM64 splits in the supported and candidate directories. The second replays the historical port using the original splits in `waze-apks/5.28.5.0` and `waze-apks/5.29.5.0` and Git commits `425f1bc` and `9605a2b`.

```sh
python moto2/tests/migration.py --native-only --candidate waze-apks/candidate --json
python moto2/tests/history_check.py --native-only --json
```

The reference library must match the supported SHA-256. Any candidate digest change requires review even if all routines match. The comparison checks the ELF64 machine and section layout, executable segment mapping, padding, named JNI exports and the tile query independently. Offsets in the report are hexadecimal **file offsets**. Inspect the available gap, segment sizes and virtual addresses before revisiting the layout assumptions in the native patch. A zero-filled gap alone does not establish usable space.

For each catalog offset, the analyzer searches aligned positions in the candidate's executable `.text` section. It compares 16 instruction words, ignoring selected PC-relative displacements and immediate offsets of nearby page-based loads, stores and additions. When the first return has no detected conditional branch over it within the window, the prefix through that return must independently identify a unique candidate. This prevents neighboring code from breaking a tie. The prefix needs at least five words and three fully fixed words. The branch check is a heuristic. The report retains up to three matches. `exact_words` counts identical words before masking. A unique match is a review lead and does not establish identical behavior, argument conventions or branch destinations.

The historical replay checks eight retained locations, two removed JNI exports and the replacement reroute entry. Seven retained locations match full windows. The manager bridge uses a five-word prefix. Recheck the native queue, timer, ordinary rerouting, explicit waypoint removal and map classifications on hardware. The analyzer never writes an offset or changes a library.

## 2. Interpret the results

| JSON field | Interpretation |
|---|---|
| `checks` | Structural checks and hashes. A new APK usually changes the hash even when many methods remain unchanged. |
| `native` | ELF layout, JNI export offsets and sizes, tile query count, and routine candidates. Missing when only smali is provided or the ELF comparison cannot run. |
| `sites` | Each edit in `edits.json`, its catalog `dependency`, reference context and suggested candidate boundaries. The `line` field gives the one-based method declaration line. |
| `methods` and `changes` | Total methods compared and differences in signatures, implementations, modifiers or locations. Includes patched methods, calls from smali bridges and the reflection catalog. Each change lists all contributing group keys in `dependencies`. Field changes may also appear in `checks`. |
| `candidates` | Up to three possible matches per method with file, line, signature and reasons for the match. |
| `review_ids` | Combined list of [inventory](features.md) IDs to investigate. Potential impact may extend to the entire modified file. |

Exit code **0** means the checks performed flagged no differences. **1** requires review. **2** indicates a usage error or incomplete analysis, such as an incompatible reference.

### Review a single edit

Use the `dependency` and original `index` from the full report to request a small JSON context for manual or local model review. For example, inspect the remaining-minutes hook with

```sh
python moto2/tests/migration.py --candidate moto2/build/candidate --site navigation.progress:395
```

The selector filters output after analysis. Exit status still covers the entire comparison. The tool invokes no model. Keep reports containing smali excerpts in an ignored local directory.

Each suggestion uses zero-based `[index, end)` coordinates in its candidate file. Equal values indicate an insertion. Compare the reference and suggested instruction windows, review the hook preview and check all registers against the actual method. The `copied` map resolves numeric replacement entries against the original file. Those indices cannot be reused blindly in a candidate. The preview omits later fragments and the nearby registers do not establish liveness.

The locator checks method entry, local declarations, instruction neighbors and same-class file appends. It can follow a callback argument to a getter result when the method starts accepting an object. It ignores debug lines when comparing context and rejects boundaries immediately before a result or exception move. `review` means one proposed location, `ambiguous` means competing methods or boundaries, and `unresolved` requests manual investigation. Up to three locations are shown. No edits or hashes are rewritten. Review the actual file before changing the patch.

If only the file hash changed, look for shifted indices or changes outside the tracked methods. If the name stayed the same but the body changed, compare parameter sources, units and control flow. If a signature disappeared, inspect the highest-ranked candidates first.

The first pass searches the **same package** across DEX files. The general similarity rule requires compatible static or instance status, constructor status, primitive types, argument shapes and return shape. It generalizes object names. The score combines consecutive instruction pairs (40 points), exact and normalized references (40) and constants (20). Missing categories have their weights redistributed. This rule requires at least two matching signals and 70 points. A gap of ten points or less between the top two candidates triggers an ambiguity warning.

Missing methods also receive local structural checks. The report lists the evidence for the strongest applicable rule. These include preserved JNI descriptors and modifiers, ordered calls on parameter types, forwarding signatures, register and constant agreement, and abstract contracts supported by similar surrounding class methods. Two specific signature changes are eligible for review.

- A static wrapper can lose its explicit receiver when the new instance method forwards the same arguments.
- Multiple callback arguments can move into a single object. The analyzer tracks direct getter results before branching and checks the registers and types passed to a later interface call. Inspect the reported registers at the actual hook. This linear scan does not prove control flow, aliasing or wide-register safety.

When a missing method has no local suggestions and enough evidence, a second pass searches other packages across all DEX files. This can take several minutes on a cold filesystem. It scans candidate smali once for requested strings and member references, keeping only anchors found in at most 12 files. A candidate must share a rare member reference in its body or at least two rare string literals in its class. The signature shape and similarity checks still apply.

Direct field getters use a separate rule in this second pass. The class must share two rare strings, and the getter must load the same field name and type from the receiver and return the loaded register directly. This earns 70 points. Up to 30 more points reflect the Dice similarity of the two sets of class string literals (at least four characters). Verify the meaning of the field in the constructor and callers before porting. A field can change meaning, and a renamed field may be missed.

After both searches, unambiguous suggestions can supply type links for two rounds of getter and interface matching. Conflicting destinations prevent reuse of a type link. The report marks `possible_split` when methods from one class point to multiple classes and `possible_merge` for the reverse. These hints use only unambiguous first suggestions for missing methods. Check the callers and responsibilities of each class before updating the catalog.

The score measures structural similarity. It does not estimate the probability of equivalence. A plausible local candidate can hide a package move. Native code, short methods and major signature changes may require manual searches. Always verify data semantics and callers. The tool never applies suggestions automatically.

### Regression benchmark for analyzer changes

Run `python moto2/tests/history_check.py` from the repository root. For machine-readable results add `--json`. This optional benchmark needs Git commit `425f1bc` and two clean Apktool 3.0.3 decodes. Generate them with `apktool d -r --no-assets` from the original 5.28.5.0 `waze.apk` and 5.29.5.0 `base.apk`. Pass their directories as `--old` and `--new` or use the defaults `moto2/build/compat-original` and `moto2/build/original-5.29.5.0`. The normal build and test runner remain independent of the old release.

The benchmark reads the old patches and literal contracts from Git in memory. The current analyzer ranks candidates before the benchmark loads [expected mappings](../moto2/tests/history-5.28-5.29.json). These descriptors represent the integration roles used in the two implementations. Some replacements change the API or require new register handling. A match alone cannot establish equivalent behavior.

The baseline covers 124 methods, including 60 unchanged, 10 changed bodies, four DEX moves and 50 missing signatures. Of the missing signatures, two JNI methods disappeared and waypoint detection required a different workflow. The other 47 have direct role mappings. The original analyzer ranked 16 first (15 without ambiguity), found 17 in the top three and missed 30. Of the misses, 26 had no suggestions. Tied favorites and the venue name getter illustrate why names and rank alone are insufficient.

With the cross-package pass, 10 of 11 moved-package targets rank first. The remaining category constructor changed from a group ID to a category ID and lacks sufficient supporting evidence. Across all 47 mappings, 26 rank first (24 without ambiguity), 27 appear in the top three and 16 receive no suggestion. Check `cross_package` and `cross_package_first` in the JSON summary separately from DEX moves.

With structural checks and type links, 45 of 47 expected targets rank first, including six ambiguous results. Two cases still require manual investigation, the StopFollow wrapper and the category constructor. The navigation manager split is visible in the replay. Merge detection has synthetic coverage only. These numbers measure one known migration used during development and cannot predict accuracy on a new release.

The [site expectations](../moto2/tests/history-sites.json) pair the old class stem and index with the verified target file, start, exclusive end and required-match flag from the 5.29.5.0 port. The benchmark loads these only after generating suggestions. One obsolete whitespace deletion is marked `null`. Of 18 retained edits, 13 have an exact location and five differ only by blank lines or `.line` directives. All 18 locations are unique in this replay. For the two route callbacks, passing the parameter directly to the protobuf API requires an exact descriptor. That constraint removes two incompatible geometry alternatives without changing the general method ranking. The two callbacks identify the shared owner for the private helper append. Only the popup bridge that forwards the decoded item and integer qualifies for the popup hook. Location checks cannot establish correctness of replacement code.

Exit code 1 flags a changed detection set, missing target, worse rank than a recorded `maxRank`, loss of a previously clear match or a wrong unambiguous first suggestion. Review each failure against the source and the [dependency map](features.md#dependency-map). Raise expectations only after independently verifying improvements. Keep the answers out of candidate generation and scoring.

### Navigation information (NAV-10)

Trace LocationNativeManager.d through ProviderPosition.getMatcherInfo and MatchedPositionProto.getStreetName. Verify the street before and after a turn. CurrentStreetNameUpdate can anticipate the next road. In NavigationSessionEtaNativeManager.c verify that the duration and arrival string belong to the same EtaUpdate and the temporary register is free. Check the three switches, menu priority and the 15-byte display limit. Check alert thresholds separately from display-only scanning. For TPM-03 and TPM-09 verify that each sensor scrolls independently, cached values survive restart and the battery dialog waits for any pressure emergency. Check legacy sensor records and optional battery limits with the desktop and Android backup readers.

## 3. Validate the port

Recheck TPM-04 through TPM-08 after activity or settings changes. Verify that the upper threshold still controls the high label and that only confirmed very low pressure starts an emergency. Resume Waze to check acknowledgment.

1. Review flagged sites and update the affected patches and reflection contracts. Check DEX destinations and native contracts before updating [APK hashes](../moto2/apks.sha256), the native input and output digests, and `version` and `dex` in the dependency catalog. Update the integration in place and retain prior implementations in Git.
2. Run the [compatibility checks](features.md#automated-compatibility-checks) with the new APKs and the adapted configuration.
3. Decode another clean copy of the base APK in a private working directory. The first command below **modifies that copy**. The second reads the patched files.

```sh
python moto2/patch-waze.py moto2/build/candidate-work
python moto2/tests/migration.py --post-patch moto2/build/candidate-work
```

Post-patch mode checks the 12 edited files against their output hashes and the 13 added classes against their expected sources. It also checks smali references and reflection contracts. Validation runs before DEX assembly and does not execute Java, JNI, BLE or Waze navigation.

4. Run the local suites and the build documented in [moto2/README.md](../moto2/README.md).

```sh
python moto2/build.py
python moto2/run_tests.py
```

5. Validate flagged IDs on the phone and Moto II. Record the version and evidence for each outstanding scenario. Keep the original key outside the build directory. If signatures differ, stop the installation and locate the key used for the installed version.
