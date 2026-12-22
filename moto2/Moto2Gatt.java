import android.annotation.SuppressLint;
import android.bluetooth.*;
import android.content.Context;
import android.os.BatteryManager;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import java.time.Month;
import java.time.ZonedDateTime;
import java.util.ArrayDeque;
import java.util.Arrays;
import java.util.UUID;

/** Single-session GATT transport. Public methods must run on the main thread. */
@SuppressLint("MissingPermission")
public final class Moto2Gatt extends BluetoothGattCallback implements Moto2Navigation.Transport {
    private static final String COMMAND_LOG = "Moto2Ble";
    private static final String HEX = "0123456789ABCDEF";
    private static final UUID SERVICE = uuid("0001");
    private static final UUID WRITE = uuid("0002");
    private static final UUID NOTIFY = uuid("0003");
    private static final UUID CCCD = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");
    private static final byte[] PRESSURE_BEEP = {0x23, 0x01, 0x14, 0x05};
    private static final byte[] PRESSURE_FLASH = {0x26, 0x01, (byte) 0xff, 0x00, 0x00, 0x01, 0x00};
    private static final byte[] CLEAR_PRESSURE_FLASH = {0x26, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00};
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayDeque<byte[]> queue = new ArrayDeque<>();
    // Identity distinguishes a pending automatic open from diagnostic writes.
    private static final byte[] OPEN_NAVIGATION = {0x0d, 5, 6};
    private boolean waitingForFirmware;
    private final Context context;
    private final BluetoothDevice device;
    private final boolean waitForDevice;
    private final Runnable stateChanged;
    private final Runnable stopNavigation;
    private final Runnable removeWaypoint;
    private final Runnable nextSearchItem;
    private final Runnable previousSearchItem;
    private final Runnable confirmSearchItem;
    static final String CAPTURE_MINIMAP_HEX = "0405050602";
    private static final byte[] NEXT_SEARCH_ITEM = {0x04, 0x05, 0x05, 0x06, 0x02};
    private static final byte[] PREVIOUS_SEARCH_ITEM = {0x04, 0x05, 0x05, 0x06, 0x08};
    private static final byte[] CONFIRM_SEARCH_ITEM = {0x04, 0x06, 0x05, 0x06, 0x08};
    private static final UUID CLOCK = standardUuid("1805");
    private static final UUID CURRENT_TIME = standardUuid("2a2b");
    private static final UUID LOCAL_TIME = standardUuid("2a0f");
    private static final UUID BATTERY_SERVICE = standardUuid("180f");
    private static final UUID BATTERY_LEVEL = standardUuid("2a19");
    private static final long DEVICE_BATTERY_INTERVAL_MS = 5 * 60_000L;
    private static final long SAVED_PLACES_REFRESH_MS = 2_000L;
    private BluetoothGattServer clockServer;
    private boolean clockSubscribed;
    private BluetoothGatt session;
    private BluetoothGattCharacteristic writer;
    private BluetoothGattCharacteristic batteryLevel;
    private volatile boolean ready;
    private boolean writing;
    private boolean batteryReadPending;
    private boolean readingBattery;
    private int deviceBattery = -1;
    private String hardwareVersion;
    private String firmwareVersion;
    private Moto2Destinations.Sync destinations = new Moto2Destinations.Sync();
    private final Runnable timeout = this::disconnect;
    private final Runnable batteryUpdate = this::sendPhoneBattery;
    private final Runnable deviceBatteryUpdate = this::requestDeviceBattery;
    private final Runnable savedPlacesUpdate = this::syncSavedPlaces;

    int deviceBattery() { return deviceBattery; }
    String hardwareVersion() { return hardwareVersion; }
    String firmwareVersion() { return firmwareVersion; }

    public Moto2Gatt(Context context, BluetoothDevice device, boolean waitForDevice, Runnable stateChanged,
            Runnable stopNavigation, Runnable removeWaypoint, Runnable nextSearchItem,
            Runnable previousSearchItem, Runnable confirmSearchItem) {
        this.context = context.getApplicationContext();
        this.device = device;
        this.waitForDevice = waitForDevice;
        this.stateChanged = stateChanged;
        this.stopNavigation = stopNavigation;
        this.removeWaypoint = removeWaypoint;
        this.nextSearchItem = nextSearchItem;
        this.previousSearchItem = previousSearchItem;
        this.confirmSearchItem = confirmSearchItem;
    }

    private static UUID uuid(String suffix) {
        return UUID.fromString("c5d7" + suffix + "-c45d-4f12-8693-7ef838e96446");
    }

    private static UUID standardUuid(String timeId) {
        return UUID.fromString("0000" + timeId + "-0000-1000-8000-00805f9b34fb");
    }

    @Override public boolean isReady() {
        return ready;
    }

    @Override public boolean isConnecting() {
        return clockServer != null && !ready;
    }

    @Override public void connect() {
        if (clockServer != null) {
            return;
        }
        BluetoothManager manager = context.getSystemService(BluetoothManager.class);
        clockServer = manager.openGattServer(context, clockCallback);
        if (clockServer != null) {
            BluetoothGattService clock = new BluetoothGattService(CLOCK, BluetoothGattService.SERVICE_TYPE_PRIMARY);
            int read = BluetoothGattCharacteristic.PROPERTY_READ;
            int permission = BluetoothGattCharacteristic.PERMISSION_READ;
            BluetoothGattCharacteristic time = new BluetoothGattCharacteristic(CURRENT_TIME,
                    read | BluetoothGattCharacteristic.PROPERTY_NOTIFY, permission);
            time.addDescriptor(new BluetoothGattDescriptor(CCCD,
                    BluetoothGattDescriptor.PERMISSION_READ | BluetoothGattDescriptor.PERMISSION_WRITE));
            clock.addCharacteristic(time);
            clock.addCharacteristic(new BluetoothGattCharacteristic(LOCAL_TIME, read, permission));
            if (clockServer.addService(clock)) {
                main.postDelayed(timeout, 20_000);
            } else {
                disconnect();
                return;
            }
        }
        stateChanged.run();
    }

    private final BluetoothGattServerCallback clockCallback = new BluetoothGattServerCallback() {
        @Override public void onServiceAdded(int status, BluetoothGattService service) {
            main.post(() -> {
                if (clockServer == null || session != null || !CLOCK.equals(service.getUuid())) {
                    return;
                }
                if (status == BluetoothGatt.GATT_SUCCESS) {
                    try {
                        session = device.connectGatt(context, waitForDevice, Moto2Gatt.this, BluetoothDevice.TRANSPORT_LE);
                        if (session != null && waitForDevice) {
                            // Android waits for the bonded device. Time out only once GATT connects.
                            main.removeCallbacks(timeout);
                        }
                    } catch (SecurityException ignored) {
                        // Bluetooth permission can change after the clock service was opened.
                    }
                }
                if (session == null) {
                    disconnect();
                }
            });
        }

        @Override public void onCharacteristicReadRequest(BluetoothDevice peer, int requestId, int offset,
                BluetoothGattCharacteristic characteristic) {
            main.post(() -> {
                if (clockServer == null || !device.equals(peer)) {
                    return;
                }
                ZonedDateTime now = ZonedDateTime.now();
                boolean currentTime = CURRENT_TIME.equals(characteristic.getUuid());
                byte[] value = currentTime
                        ? currentTimeValue(now)
                        : localTimeValue(now);
                int status = offset <= value.length ? BluetoothGatt.GATT_SUCCESS : BluetoothGatt.GATT_INVALID_OFFSET;
                boolean submitted = clockServer.sendResponse(peer, requestId, status, offset,
                        offset <= value.length ? Arrays.copyOfRange(value, offset, value.length) : null);
                if (currentTime && offset == 0) {
                    logCommand("CLOCK READ", value, " submitted=" + submitted);
                }
            });
        }

        @Override public void onDescriptorWriteRequest(BluetoothDevice peer, int id,
                BluetoothGattDescriptor descriptor, boolean prepared, boolean responseNeeded,
                int offset, byte[] value) {
            main.post(() -> {
                if (clockServer == null || !device.equals(peer) || !CCCD.equals(descriptor.getUuid())
                        || !CURRENT_TIME.equals(descriptor.getCharacteristic().getUuid())) {
                    return;
                }
                boolean enable = Arrays.equals(value, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);
                boolean disable = Arrays.equals(value, BluetoothGattDescriptor.DISABLE_NOTIFICATION_VALUE);
                boolean valid = !prepared && offset == 0 && (enable || disable);
                if (responseNeeded) {
                    clockServer.sendResponse(peer, id, valid ? BluetoothGatt.GATT_SUCCESS
                            : BluetoothGatt.GATT_FAILURE, offset, null);
                }
                if (valid && enable != clockSubscribed) {
                    clockSubscribed = enable;
                    notifyCurrentTime();
                }
            });
        }
    };
    static byte[] localTimeValue(ZonedDateTime now) {
        int seconds = now.getZone().getRules().getStandardOffset(now.toInstant()).getTotalSeconds();
        return new byte[]{(byte) (seconds / 900), (byte) 0xff};
    }

    static byte[] currentTimeValue(ZonedDateTime now) {
        int year = now.getYear();
        int fraction = (int) (now.getNano() * 256L / 1_000_000_000);
        return new byte[]{(byte) year, (byte) (year >>> 8), (byte) now.getMonthValue(),
                (byte) now.getDayOfMonth(), (byte) now.getHour(), (byte) now.getMinute(),
                (byte) now.getSecond(), (byte) now.getDayOfWeek().getValue(), (byte) fraction, 0};
    }

    private void notifyCurrentTime() {
        if (!ready || !clockSubscribed || clockServer == null) {
            return;
        }
        BluetoothGattCharacteristic time = clockServer.getService(CLOCK).getCharacteristic(CURRENT_TIME);
        byte[] value = currentTimeValue(ZonedDateTime.now());
        try {
            int result = clockServer.notifyCharacteristicChanged(device, time, false, value);
            logCommand("CLOCK NOTIFY", value, " submit=" + result);
        } catch (SecurityException error) {
            Log.w(COMMAND_LOG, "Bluetooth permission lost while sending the clock");
        }
    }

    @Override public void disconnect() {
        BluetoothGatt previous = session;
        session = null;
        ready = false;
        cancelNavigationOpen();
        clockSubscribed = false;
        writer = null;
        writing = false;
        batteryLevel = null;
        batteryReadPending = false;
        readingBattery = false;
        deviceBattery = -1;
        hardwareVersion = null;
        firmwareVersion = null;
        destinations = new Moto2Destinations.Sync();
        queue.clear();
        main.removeCallbacks(timeout);
        main.removeCallbacks(batteryUpdate);
        main.removeCallbacks(deviceBatteryUpdate);
        main.removeCallbacks(savedPlacesUpdate);
        if (previous != null) {
            previous.close();
        }
        if (clockServer != null) {
            clockServer.close();
            clockServer = null;
        }
        stateChanged.run();
    }

    @Override public void onConnectionStateChange(BluetoothGatt gatt, int status, int state) {
        main.post(() -> {
            if (session != gatt) {
                return;
            }
            if (status != BluetoothGatt.GATT_SUCCESS || state == BluetoothProfile.STATE_DISCONNECTED) {
                disconnect();
            } else if (state == BluetoothProfile.STATE_CONNECTED) {
                main.removeCallbacks(timeout);
                main.postDelayed(timeout, 20_000);
                if (!gatt.discoverServices()) {
                    disconnect();
                }
            }
        });
    }

    @Override public void onServicesDiscovered(BluetoothGatt gatt, int status) {
        main.post(() -> {
            if (session != gatt) {
                return;
            }
            BluetoothGattService service = gatt.getService(SERVICE);
            if (status != BluetoothGatt.GATT_SUCCESS || service == null) {
                disconnect();
                return;
            }
            writer = service.getCharacteristic(WRITE);
            BluetoothGattService batteryService = gatt.getService(BATTERY_SERVICE);
            batteryLevel = batteryService == null ? null : batteryService.getCharacteristic(BATTERY_LEVEL);
            BluetoothGattCharacteristic notifier = service.getCharacteristic(NOTIFY);
            BluetoothGattDescriptor descriptor = notifier == null ? null : notifier.getDescriptor(CCCD);
            if (writer == null || descriptor == null || !gatt.setCharacteristicNotification(notifier, true)
                    || gatt.writeDescriptor(descriptor, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE)
                        != BluetoothStatusCodes.SUCCESS) {
                disconnect();
            }
        });
    }

    @Override public void onDescriptorWrite(BluetoothGatt gatt, BluetoothGattDescriptor descriptor, int status) {
        main.post(() -> {
            if (session != gatt || ready || !CCCD.equals(descriptor.getUuid())) {
                return;
            }
            if (status != BluetoothGatt.GATT_SUCCESS) {
                disconnect();
                return;
            }
            main.removeCallbacks(timeout);
            ready = true;
            notifyCurrentTime();
            enqueue(new byte[]{0x01});
            enqueue(new byte[]{0x02});
            requestDeviceBattery();
            if (!ready) {
                return;
            }
            stateChanged.run();
            sendPhoneBattery();
            enqueue(vehicle(ZonedDateTime.now().getMonth()));
        });
    }

    static byte[] vehicle(Month month) {
        return new byte[]{0x07, 0x0a, (byte) (month == Month.DECEMBER ? 1 : 0)};
    }

    private void sendPhoneBattery() {
        if (!ready) {
            return;
        }
        BatteryManager battery = context.getSystemService(BatteryManager.class);
        if (battery != null) {
            int percentage = battery.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY);
            if (percentage >= 0 && percentage <= 100) {
                enqueue(new byte[]{0x0c, (byte) percentage});
            }
        }
        if (ready) {
            main.postDelayed(batteryUpdate, 60_000);
        }
    }

    private void syncSavedPlaces() {
        BluetoothGatt connection = session;
        if (!ready || connection == null) {
            return;
        }
        Moto2StopSearch.loadSavedPlaces(places -> main.post(() -> {
            if (!ready || session != connection) {
                return;
            }
            var packets = destinations.update(places);
            if (!packets.isEmpty()) {
                queue.addAll(packets);
                sendNext();
            }
            if (ready && session == connection) {
                main.postDelayed(savedPlacesUpdate, SAVED_PLACES_REFRESH_MS);
            }
        }));
    }

    private void requestDeviceBattery() {
        if (!ready || batteryLevel == null) {
            return;
        }
        batteryReadPending = true;
        sendNext();
        if (ready) {
            main.postDelayed(deviceBatteryUpdate, DEVICE_BATTERY_INTERVAL_MS);
        }
    }

    @Override public void onCharacteristicRead(BluetoothGatt gatt, BluetoothGattCharacteristic characteristic,
            byte[] value, int status) {
        main.post(() -> {
            if (session != gatt || !readingBattery || characteristic != batteryLevel) {
                return;
            }
            main.removeCallbacks(timeout);
            readingBattery = false;
            if (status == BluetoothGatt.GATT_SUCCESS && value.length == 1 && (value[0] & 0xff) <= 100) {
                int percentage = value[0] & 0xff;
                Log.i(COMMAND_LOG, "Moto II battery " + percentage + "%");
                if (deviceBattery != percentage) {
                    deviceBattery = percentage;
                    Moto2Waze.beelineChanged();
                }
            }
            sendNext();
        });
    }

    boolean canQueueMinimap() {
        return ready && !writing && !readingBattery && !batteryReadPending && queue.isEmpty();
    }

    @Override public void openNavigationOnConnect() {
        if (!ready) return;
        waitingForFirmware = true;
        openIfFirmwareKnown();
    }

    private void openIfFirmwareKnown() {
        if (!waitingForFirmware || firmwareVersion == null) return;
        waitingForFirmware = false;
        queue.add(OPEN_NAVIGATION);
        sendNext();
    }

    @Override public void cancelNavigationOpen() {
        waitingForFirmware = false;
        queue.remove(OPEN_NAVIGATION);
    }

    @Override public void enqueue(byte[] payload) {
        if (ready) {
            queue.add(payload.clone());
            sendNext();
        }
    }

    void cancelRouteAlerts() {
        queue.removeIf(Moto2Menu.SafetyAlert::isPulse);
        // TPMS writes use dedicated instances, even when the bytes match police alerts.
        queue.removeIf(p -> p != PRESSURE_BEEP && p != PRESSURE_FLASH && p != CLEAR_PRESSURE_FLASH
                && p.length > 1 && (p[0] == 0x23 || (p[0] == 0x26
                && (p[1] == 1 || p[1] == 3 || p[1] == 7))));
    }

    void pulsePressureEmergency(boolean ledOn) {
        if (!ready) {
            return;
        }
        queue.remove(PRESSURE_FLASH);
        queue.remove(CLEAR_PRESSURE_FLASH);
        queue.addLast(ledOn ? PRESSURE_FLASH : CLEAR_PRESSURE_FLASH);
        if (ledOn && !queue.contains(PRESSURE_BEEP)) {
            queue.addLast(PRESSURE_BEEP);
        }
        sendNext();
    }

    void clearPressureEmergency() {
        queue.remove(PRESSURE_BEEP);
        queue.remove(PRESSURE_FLASH);
        queue.remove(CLEAR_PRESSURE_FLASH);
        if (ready) {
            queue.addFirst(CLEAR_PRESSURE_FLASH);
            sendNext();
        }
    }

    private void sendNext() {
        if (!ready || writing || readingBattery) {
            return;
        }
        if (batteryReadPending) {
            batteryReadPending = false;
            try {
                readingBattery = session.readCharacteristic(batteryLevel);
            } catch (SecurityException error) {
                Log.w(COMMAND_LOG, "Bluetooth permission lost while reading Moto II battery");
            }
            if (readingBattery) {
                main.postDelayed(timeout, 5_000);
                return;
            }
        }
        if (queue.isEmpty()) {
            return;
        }
        writing = true;
        byte[] payload = queue.remove();
        int result = session.writeCharacteristic(writer, payload,
                BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE);
        logCommand("TX", payload, " submit=" + result);
        if (result == BluetoothStatusCodes.SUCCESS) {
            destinations.accepted(payload);
            main.postDelayed(timeout, 5_000);
        } else {
            disconnect();
        }
    }

    @Override public void onCharacteristicWrite(BluetoothGatt gatt, BluetoothGattCharacteristic characteristic,
            int status) {
        main.post(() -> {
            if (session != gatt || !writing || !WRITE.equals(characteristic.getUuid())) {
                return;
            }
            main.removeCallbacks(timeout);
            writing = false;
            if (status == BluetoothGatt.GATT_SUCCESS) {
                sendNext();
            } else {
                Log.w(COMMAND_LOG, "TX callback status=" + status);
                disconnect();
            }
        });
    }

    @Override public void onCharacteristicChanged(BluetoothGatt gatt,
            BluetoothGattCharacteristic characteristic, byte[] value) {
        if (NOTIFY.equals(characteristic.getUuid())) {
            main.post(() -> {
                if (session == gatt) {
                    logCommand("RX", value, "");
                    if (!ready) {
                        return;
                    }
                    if (value.length >= 5 && value[0] == 0x01) {
                        boolean firstFirmwareReply = firmwareVersion == null;
                        int major = value[1] & 0xff;
                        int minor = value[2] & 0xff;
                        int patch = ((value[3] & 0xff) << 8) | (value[4] & 0xff);
                        firmwareVersion = major + "." + minor + "." + patch;
                        openIfFirmwareKnown();
                        if (!ready) return;
                        if (firstFirmwareReply && Moto2Destinations.supportsSync(major, minor)) {
                            syncSavedPlaces();
                        }
                        Moto2Waze.beelineChanged();
                    } else if (value.length >= 5 && value[0] == 0x02) {
                        hardwareVersion = (value[3] & 0xff) + "." + (value[4] & 0xff);
                        Moto2Waze.beelineChanged();
                    } else if (Arrays.equals(value, NEXT_SEARCH_ITEM)) {
                        nextSearchItem.run();
                    } else if (Arrays.equals(value, PREVIOUS_SEARCH_ITEM)) {
                        previousSearchItem.run();
                    } else if (Arrays.equals(value, CONFIRM_SEARCH_ITEM)) {
                        confirmSearchItem.run();
                    } else if (value.length == 5 && value[0] == 0x04
                            && value[1] == 0x0b && value[2] == 0x02) {
                        int index = ((value[3] & 0xff) << 8) | (value[4] & 0xff);
                        Moto2StopSearch.startSavedPlaceRoute(destinations.available(), index);
                    } else if (value.length == 3 && value[0] == 0x04) {
                        if ((value[1] == 0x08 || value[1] == 0x07) && value[2] == 0x00) {
                            Moto2Waze.setTripPaused(value[1] == 0x08);
                        } else if (value[1] == 0x04 && value[2] == 0x00) {
                            stopNavigation.run();
                        } else if (value[1] == 0x0a && value[2] == 0x01) {
                            removeWaypoint.run();
                        }
                    }
                }
            });
        }
    }

    private static void logCommand(String direction, byte[] payload, String status) {
        StringBuilder entry = new StringBuilder(direction).append(" len=")
                .append(payload.length).append(status).append(" data=");
        for (byte value : payload) {
            entry.append(HEX.charAt((value & 0xff) >>> 4)).append(HEX.charAt(value & 0x0f)).append(' ');
        }
        Log.i(COMMAND_LOG, entry.toString());
    }
}

