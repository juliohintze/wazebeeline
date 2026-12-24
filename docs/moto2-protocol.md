# Beeline Moto II BLE protocol

Hex values represent GATT characteristic payloads unless marked as ATT. [UNCONFIRMED] identifies interpretations or behaviors that have yet to be verified.

The final arrival guard (NAV-09) reads the existing GATT ready state after successful notification subscription. It adds no BLE commands. Manual stop remains available. On Waze 5.30.0.0, the integration posts the stop request to WazeNativeLooperDispatcher and calls ActiveNavigationRouteNativeManager.stopNavigationNTV. Verify intermediate stops separately from final arrival. The BLE payloads are unchanged.

## GATT roles and characteristics

| Server | UUID | Function |
| --- | --- | --- |
| Moto II | `c5d70001-c45d-4f12-8693-7ef838e96446` | Proprietary navigation service. |
| Moto II | `c5d70002-c45d-4f12-8693-7ef838e96446` | Android → Moto II write. `WRITE_TYPE_NO_RESPONSE`, ATT Write Command `0x52`. |
| Moto II | `c5d70003-c45d-4f12-8693-7ef838e96446` | Moto II → Android notification, ATT `0x1B`. |
| Moto II | `00002902-0000-1000-8000-00805f9b34fb` | Notification CCCD. Android writes `01 00`. |
| Android | `00001805-0000-1000-8000-00805f9b34fb` | Local Current Time Service. The Moto II acts as the client. |
| Android | `00002a2b-0000-1000-8000-00805f9b34fb` | Current Time, read and notify. |
| Android | `00002a0f-0000-1000-8000-00805f9b34fb` | Local Time Information, read. |
| Android | `00002902-0000-1000-8000-00805f9b34fb` | Current Time CCCD. Accepts notification subscriptions. |

Identify characteristics by UUID. ATT handles are specific to the session's GATT table. In one clock trace, `0x00A6` was the Current Time handle. Resolve handles during discovery.

## Connection and handshake

1. **Pair the Moto II.** Discover the device over BLE. Android manages bonding with `BluetoothDevice.createBond()` when needed.
2. **Connect.** Expose the local Current Time Service before calling `connectGatt` over LE. Manual connections use `autoConnect=false`. Automatic connections use `true` when the reconnect service is active and the target is the last connected device or the only paired Moto II.
3. On `STATE_CONNECTED`, call `discoverServices()`. Look up the service, write and notification characteristics, and CCCD. Enable notifications locally and write the descriptor.
4. Once the CCCD write succeeds, the client can send navigation commands. The probe is optional. A manual probe writes `04` and waits for a notification beginning with `05`.
5. **Start a ride.** On an established connection, send `28 00 → 0D 05 06 → 16 00 00 00 00 → 24 00`, followed by the frames. When connecting during an active ride, defer only `0D 05 06` until the current session receives the firmware reply to `01` (at least five bytes starting with `01`). Ride initialization and frames may precede the screen request. Firmware readiness is a working hypothesis.
6. Send one write at a time. `onCharacteristicWrite` releases the queue even with Write Without Response and confirms local processing only. Fragment minimap records longer than 20 bytes.

The official app was observed sending `01 → 01 04 03 03 E4` and `04 → 05 4D 00 0F A5`, followed by `03` and `02`, responses `02 00 09 06 02` and `03 63 C1 42 2E`, and writes `0D 01 01`, `07 07 00`, and `28 00`. [UNCONFIRMED] The meaning of the official app's sequence and of the bytes after `05`.

## Restart the Moto II (Android → Moto II)

Send `05 00` once to restart the device. This interrupts BLE communication. No immediate acknowledgement was observed. With Waze connected and automatic reconnection enabled, run `adb shell am broadcast -a com.waze.moto2.SEND_BLE -p com.waze --es hex 0500`. A result of `queued` means Waze accepted the request.

## Home screen decoration

Once the connection is ready, Waze checks the phone's local month. In December it sends `07 0A 01` to put the home screen rider on a sleigh. In other months it sends `07 0A 00` to restore the motorcycle. Reconnect to apply a change of month.

## Clock

- `2A2B` is ten bytes. The year is a little-endian uint16, followed by month, day, hour, minute, second, day of the week (Monday = 1), fractional seconds in units of 1/256 s, and the adjustment reason. Android provides the phone's local time.
- `2A0F` is two bytes. It contains the standard time zone offset in quarter-hour units (int8) and the daylight saving time code. `0x80` indicates an unknown time zone, and `0xFF` an unknown daylight saving adjustment.
- In an illustrative example, the Moto II reads `2A2B` and receives `D0 07 01 01 0C 00 00 06 00 00`, which represents noon on Saturday, January 1, 2000.

## Navigation messages (Android → Moto II)

| Payload | Use |
| --- | --- |
| `28 00` | Wakes the display. Sent on start, resume, and reconnection, and every 120 s while connected during a route. |
| `0D 05 06` | Opens navigation once. If the firmware reply is already available, send immediately. When waiting for firmware, cancel on route end or disconnect. No retries or timeout fallback. |
| `16 00 00 00 00` | Initializes the ride. The reconnect message was observed when this initialization was sent. |
| `24 00` / `24 02` | Running / paused. Pause with `24 02` alone after the statistics snapshot. Resume with `24 00 → 1D 05 0A` after the snapshot. No extra wake is needed. |
| `1B 02` / `1B 00` | Shows / clears **Recalculating route**. |
| `08 DD DD DD DD` | Distance in meters to the current target, as a big-endian uint32. |
| `0C XX` | Sets the phone battery level shown on the Moto II. `XX` is a one-byte percentage (`0x00` through `0x64`). For example, `0C 4B` indicates 75%. Verified on the Moto II. |
| `12 HH HH 00 01 SS SS SS SS` | Big-endian heading in degrees, with 0 = north and 90 = east. The Waze integration writes GPS speed in cm/s as an unsigned big-endian 32-bit value. Earlier captures showed `00 00 02 2C` while moving and zero while stopped. [UNCONFIRMED] The meaning of the fixed bytes between the fields. |
| `13 SS NN` | Zero-based current stage and total stage count, including the destination. Use `13 00 01` for routes with no stops. Enables the Moto II to skip the current stop when the route has intermediate stages. |
| `1A PP PP QQ QQ` | Progress on a `0000..0FFF` scale, as two big-endian integers. The test Waze build sends the same fraction in both fields once a second. For example, `1A 08 00 08 00` represents 50%. `1A FF FF FF FF` clears the value when data is unavailable. The Moto II display was checked for progress updates. [UNCONFIRMED] The distinction between PP and QQ when they differ in the official app. |
| `1C 10 0B 00` / `1C 10 0C 00` | Left / right arrow. `1C 00 00 00` clears it. `1C 01 01 NN` shows roundabout exit NN. |
| `1C 10 00 00` | NAV-03 destination arrow with a dot only for APPROACHING_DESTINATION (08 carries instruction meters), confirmed on the Moto II. CONTINUE_STRAIGHT with no turn left sends `1C 00 00 00` and remaining route meters. |
| `1C 10 XX 00` | Directional roundabout without a valid number, including exit variants. XX is hex 21 left, 22 right, 23 U, 27 straight. Ordinary left U-turns still use 28. |
| `1C 10 07 00 [text:15]` | Shows up to 15 ASCII characters on the navigation screen, one per byte. `1C 10 07 00` alone clears the text. The official app uses this to announce highways. |
| `1C 01 00 01 41 31` / `1C 01 00 02 41 31` | The official app sends a navigation indication with the ASCII text **A1** and repeats the command with each frame, about once a second. [UNCONFIRMED] The meaning of the fourth byte in these variants. |
| `14 [D:4] [X:4] [V:4]` | Navigation update (13 bytes). `D` is distance traveled in meters and `V` is average speed in cm/s, both big-endian uint32 values. The official app sends this about once a second. |
| `14 [D:4] [X:4] [V:4] [T:4]` | Pause, resume and final snapshot (17 bytes). Adds `T`, the duration in seconds, as a big-endian uint32. |
| `16 FF FF FF FF` | Opens the summary after `14`. |
| `23 02 C8 C8` | ALT-06. Two 2 s tones separated by 2 s. The rider confirmed this timing on the Moto II. |
| `26 05 FF 80 00 01 00` | One smooth orange pulse. Send immediately after the tone command and repeat at 2, 4 and 6 s. Mode 03 flashes instead. |
| `23 05 0A 05` and `26 07 FF 00 00 01 00` | Five beeps and one red flash when approaching a speed camera. Send as separate writes. |
| `23 01 0A 0A` and `26 03 FF FF FF 01 00` | Short turn alert. The second alert level uses a count of 2 in both commands. [UNCONFIRMED] Whether the observed 10 ms tone timing applies to all values and what the last LED byte controls. |
| `15 [D:4] [X:4]` | Total distance traveled. The first field is a big-endian uint32 in meters. The second field is unknown (zeros). Shows on the Moto II home screen. |
| `1D 0F 0A` / `1D 00 00` | Shows the dog icon / clears the alert. |
| `1E [D:4] [X:4]` | Remaining route distance in meters, as a big-endian uint32. [UNCONFIRMED] The meaning of `X`. |
| `22 [H:1] [M:1]` | Remaining time in hours and minutes. `22 00 07` indicates 7 min. The official app uses `22 00 FF` to clear the value. The displayed arrival time is the current time plus the remaining time. |
| `25 [V:4]` | Road speed limit in cm/s, as a big-endian uint32. `25 00 00 03 41` indicates 30 km/h, `25 00 00 04 57` indicates 40 km/h, and `25 00 00 06 83` indicates 60 km/h. |

Remaining distance, remaining time, and speed limit were verified on the Moto II. The official app repeated `25` about once a second, even when the speed limit stayed the same.

The Waze integration starts repeated TPMS beeps and red LED pulses only for confirmed very low pressure. High readings never start this sequence. Acknowledging the emergency in Waze stops it.

One observed frame from the official app was `14 00 00 01 67 00 00 00 00 00 00 02 18`, showing 359 m traveled and an average speed of 536 cm/s (19.3 km/h). [UNCONFIRMED] The meaning of `X` in both versions of `14`. Both zero and nonzero values have been observed in this field.

### Navigation information line

Moto2Navigation appends up to 15 printable ASCII bytes to the current `1C` indicator and parameter. Clearing text preserves the maneuver. Outside the stop menu, right (`04 05 05 06 02`) and left (`04 05 05 06 08`) cycle through clock with ETA, matched street and one page per saved sensor in code order. The phone formats `~Rear: 40psi / 43C / 3.00v` using configured units. The leading `~` indicates a sample over five minutes old or a future timestamp. The rider confirmed the Moto II rendered `~` in a raw text probe but did not render `+` or the earlier asterisk marker. Battery replacement dialogs are phone-only. A new street restarts the window. Hold the first and last windows for two seconds each and advance one character every 500 ms in between. On an open navigation display each changed window queues a fresh `1C` with the current maneuver, independently of the periodic navigation frame. BLE queue latency and device rendering can affect the visible timing. The handset formats the text. No additional BLE opcode is needed.

Fuel and parking results use the same `1C` window for the entire label, for example `10 3km Posto Central`. Labels up to 15 characters stay still. Longer labels follow the street timing above. Selecting another result restarts at its number. The idle timeout is the greater of 10 seconds and one full cycle. For E excess characters (E ≥ 1), the cycle takes 4000 + (E − 1) × 500 ms.

### Ride pause (NAV-11)

The phone shows Pause and Resume in English or Pausar and Despausar in Portuguese. These labels stay on the phone. The phone button and device requests share a single trip state. The official app sent a 17-byte `14` snapshot before each transition. The integration freezes elapsed time and both distance counters, skips periodic 13-byte statistics during pause and resumes speed integration from the first new GPS fix. Other navigation updates continue. On reconnect the paused display is restored without a resume icon. Repeated requests have no effect.

The official trace paired `1D 06 0A` and `1D 05 0A` with replies `04 09 06 00` and `04 09 05 00` respectively. The integration omits the redundant pause alert and keeps the brief resume icon. These replies do not request state changes. During pause, pending and new route alert writes (`23` and `26`) are suppressed. Pressure emergency packets stay eligible even when their payload matches a police alert.

## Minimap (protobuf-encoded fields)

- `1F 00 18 0A` opens a frame and `1F 20 08 01` applies it. Between them, `1F 10` introduces a record. In `08 <type> 12 <len> <data>`, `08` is the tag for field 1 (varint) and `12` the tag for field 2 (length-delimited). In `18 0A`, `18` is the tag for field 3 (varint), with value 10. [UNCONFIRMED] The name and meaning of that field and the full .proto schema.
- The type is a varint and may take more than one byte. Identified types include `01` for the route ahead, `02` for the traveled route, `03` for side roads, `65..6D` for stops 1–9, `C9 FF FF FF FF FF FF FF FF 01` for the flag, `CA FF FF FF FF FF FF FF FF 01` for a turn, and `D0 FF FF FF FF FF FF FF FF 01` for a speed camera.
- The data consists of X/Y pairs in meters relative to the cursor (positive X = east, positive Y = north). Each record starts with the previous position set to the origin (0,0). Encode each delta using ZigZag `(d << 1) xor (d >> 31)` and a base-128 varint. The byte length precedes the pairs.
- In the observed record `1F 10 08 01 12 08 A7 04 E9 01 0C 0C 19 1A`, the type is 1 and the data is 8 bytes. The deltas are (-276,-117), (+6,+6), and (-13,+13), giving cumulative positions of (-276,-117), (-270,-111), and (-283,-98).
- For records longer than 20 bytes, remove the `1F 10` prefix and split the remainder into chunks of up to 18 bytes. Prefix the first chunk with `1F 11`, intermediate chunks with `1F 12`, and the last chunk with `1F 13`. Close the frame after sending the records.

## Notifications (Moto II → Android)

Interpret the payload according to its direction. A standalone `04` is the Android → Moto II probe. The messages starting with `04` in this table are Moto II → Android notifications. ATT opcodes (`0x52`, `0x12`, `0x1B`) are separate from the first payload byte.

| Payload | Use |
| --- | --- |
| `05 4D 00 0F A5` | Example response to probe `04`. |
| `04 04 00` | End the ride. |
| `04 08 00` / `04 07 00` | Pause / resume. |
| `04 0A 01` | Skip the current stop. |
| `04 05 05 06 02` | Right button event during navigation. |
| `04 05 05 06 08` | Left button event during navigation. |
| `04 03 05 06`, `04 03 01 01` | Observed after switching to navigation and home respectively. Treat as screen change events. Repeating a request on the same screen can produce no event. Silence does not establish the current screen. |
| `04 05 01 01 08`, `04 09 06 00` | Captured interaction examples. [UNCONFIRMED] Their full meaning. |
| `0B 02` / `0B 03` | Coincided with the circular heading icon appearing / disappearing. [UNCONFIRMED] The exact cause, including whether inertial sensors are involved. |
| `0B 01`, `0B 04`, `09 01 …` | Observed. [UNCONFIRMED] The fields and triggering conditions. |

Rotating the Moto II physically changes the minimap orientation. [UNCONFIRMED] The complete catalog of arrows and icons, the meaning of `28 01`, `24 01`, and marker `C8…`, and the full set of official app opcodes.
