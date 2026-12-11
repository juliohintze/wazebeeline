import android.Manifest;
import android.app.Activity;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.le.ScanResult;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.location.Location;
import android.os.Build;
import android.os.SystemClock;
import android.widget.Toast;
import com.waze.moto2.Moto2ConnectionService;
import java.util.ArrayList;
import java.util.Optional;

/** Entry points for the Waze 5.28.5.0 patch. */
public final class Moto2Waze {
    static final int PERMISSION_REQUEST = 0x4d32;
    private static final long RETRY_DELAY_MS = 5_000;
    private static final long MAX_RECONNECT_DELAY_MS = 60_000;
    private static final String SEND_BLE_ACTION = "com.waze.moto2.SEND_BLE";
    private static final String START_SAVED_ROUTE_ACTION = "com.waze.moto2.START_SAVED_ROUTE";
    private static final int DIAGNOSTIC_DESTINATION_INDEX = 2;
    private static final int MAX_DIAGNOSTIC_ROUTE_DELAY_MS = 60_000;
    private static final BroadcastReceiver diagnosticReceiver = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            if (START_SAVED_ROUTE_ACTION.equals(intent.getAction())) {
                int delayMs = intent.getIntExtra("delay_ms", 0);
                if (delayMs < 0 || delayMs > MAX_DIAGNOSTIC_ROUTE_DELAY_MS) {
                    setResult(Activity.RESULT_CANCELED, "delay_ms must be between 0 and 60000", null);
                    return;
                }
                setResult(Activity.RESULT_OK, "saved route index " + DIAGNOSTIC_DESTINATION_INDEX
                        + " queued with delay_ms=" + delayMs, null);
                // Finish broadcast delivery before entering the navigation flow.
                main.postDelayed(() -> {
                    Moto2StopSearch.loadSavedPlaces(places -> main.post(() ->
                            Moto2StopSearch.startSavedPlaceRoute(places, DIAGNOSTIC_DESTINATION_INDEX)));
                }, delayMs);
                return;
            }
            String hex = intent.getStringExtra("hex");
            if (hex == null || !hex.matches("\\s*(?:[0-9A-Fa-f]{2}\\s*){1,20}")) {
                setResult(Activity.RESULT_CANCELED, "provide 1 to 20 hex bytes in hex", null);
                return;
            }
            String compact = hex.replaceAll("\\s+", "");
            byte[] payload = new byte[compact.length() / 2];
            for (int i = 0; i < payload.length; i++) {
                payload[i] = (byte) Integer.parseInt(compact.substring(i * 2, i * 2 + 2), 16);
            }
            boolean queued = controls != null && controls.sendRawBle(payload);
            setResult(queued ? Activity.RESULT_OK : Activity.RESULT_CANCELED,
                    queued ? "queued" : "Moto II disconnected", null);
        }
    };
    private static Activity owner;
    private static Context application;
    private static volatile Moto2Menu controls;
    private static BluetoothDevice selectedDevice;
    private static int attempts;
    private static boolean connecting;
    private static BluetoothDevice lastConnectedDevice;
    private static boolean automaticAttempt;
    private static boolean autoConnectPaused;
    private static long reconnectDelayMs = RETRY_DELAY_MS;
    private static final java.util.WeakHashMap<Runnable, Boolean> beelineObservers = new java.util.WeakHashMap<>();
    private static final Runnable retry = Moto2Waze::attemptConnection;
    private static final Runnable autoRetry = Moto2Waze::attemptAutoConnection;
    private static final BroadcastReceiver bluetoothReceiver = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            if (BluetoothAdapter.ACTION_STATE_CHANGED.equals(intent.getAction())) {
                int state = intent.getIntExtra(BluetoothAdapter.EXTRA_STATE, BluetoothAdapter.ERROR);
                if (state == BluetoothAdapter.STATE_TURNING_OFF || state == BluetoothAdapter.STATE_OFF) {
                    closeControls();
                    main.removeCallbacks(retry);
                    connecting = false;
                    updateDisconnectedService();
                    beelineChanged();
                } else if (state == BluetoothAdapter.STATE_ON) {
                    reconnectDelayMs = RETRY_DELAY_MS;
                    startConnectionService();
                }
            } else if (BluetoothDevice.ACTION_BOND_STATE_CHANGED.equals(intent.getAction())
                    && selectedDevice != null && selectedDevice.equals(
                            intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE, BluetoothDevice.class))
                    && intent.getIntExtra(BluetoothDevice.EXTRA_BOND_STATE, BluetoothDevice.ERROR)
                            == BluetoothDevice.BOND_NONE) {
                main.removeCallbacks(retry);
                closeControls();
                selectedDevice = null;
                connecting = false;
                stopConnectionService();
                beelineChanged();
            }
            scheduleAutoConnection();
        }
    };
    private static BroadcastReceiver bondReceiver;
    private static final Runnable bondTimeout = Moto2Waze::clearBondReceiver;
    private static Optional<Moto2Navigation.Instruction> instruction = Optional.empty();
    private static boolean continueStraight;
    private static Moto2Navigation.Instruction lastAlertInstruction;
    private static Moto2Route.Maneuver alertManeuver;
    private static int maneuverAlertLevel;
    private static final java.util.List<Moto2Route.Camera> alertedCameras = new ArrayList<>();
    private static int speedLimitCmPerSecond;
    private static int remainingMinutes = -1;
    private static long tripStartMillis = -1;
    private static long lastFixMillis = -1;
    private static float lastSpeed;
    private static double tripMeters;
    private static final String TOTAL_DISTANCE_KEY = "total_distance_meters_bits";
    private static android.content.SharedPreferences mileagePreferences;
    private static double totalMeters;
    private static double savedTotalMeters;
    private static long nextMileageSave;
    private static int[] route;
    private static Moto2Route.Markers routeMarkers;
    private static String routeId = "";
    private static long routeLengthMeters;
    private static int routeDistanceRemaining = -1;
    private static final Moto2RouteProgress routeProgressEstimate = new Moto2RouteProgress();
    private static int remainingMeters = -1;
    private static Moto2Route.Camera cameraAlert;
    private static long cameraAlertExpires;
    private static long lastRadarFrameCount = -1;
    private static Runnable radarQuery;
    private static long nextRadarQuery;
    private static int lastRadarSnapshotCount = -1;
    private static int lastRadarSnapshotTotal = -1;
    private static final java.util.Set<String> radarItemDiagnostics = new java.util.HashSet<>();
    private static java.util.List<Moto2Route.Camera> camerasOnRoute = java.util.List.of();
    private static java.util.List<Moto2Route.Police> policeOnRoute = java.util.List.of();
    private static final java.util.Set<Moto2Route.Police> alertedPolice = new java.util.HashSet<>();
    private static Location routeFix;
    private static long lastWazeFixMillis = -1;
    private static final Moto2Branches branches = new Moto2Branches();
    private static final Moto2MinimapPosition minimapPosition = new Moto2MinimapPosition();
    private static final android.os.Handler main =
            new android.os.Handler(android.os.Looper.getMainLooper());

    public static void attach(Activity activity) {
        if (Build.VERSION.SDK_INT < 33) {
            return;
        }
        if (mileagePreferences == null) {
            mileagePreferences = activity.getSharedPreferences("moto2_mileage", Context.MODE_PRIVATE);
            savedTotalMeters = Double.longBitsToDouble(mileagePreferences.getLong(TOTAL_DISTANCE_KEY, 0));
            totalMeters += savedTotalMeters;
        }
        if (owner == activity) {
            Moto2TpmsAlerts.activityResumed(activity);
            startConnectionService();
            scheduleAutoConnection();
            return;
        }
        if (owner != null) {
            detach(owner);
        }
        owner = activity;
        if (application == null) {
            application = activity.getApplicationContext();
            Moto2TpmsAlerts.register(activity.getApplication());
            var diagnosticActions = new IntentFilter(SEND_BLE_ACTION);
            diagnosticActions.addAction(START_SAVED_ROUTE_ACTION);
            application.registerReceiver(diagnosticReceiver, diagnosticActions,
                    Manifest.permission.DUMP, null, Context.RECEIVER_EXPORTED);
            var bluetoothActions = new IntentFilter(BluetoothAdapter.ACTION_STATE_CHANGED);
            bluetoothActions.addAction(BluetoothDevice.ACTION_BOND_STATE_CHANGED);
            application.registerReceiver(bluetoothReceiver, bluetoothActions, Context.RECEIVER_EXPORTED);
        }
        Moto2TpmsAlerts.activityResumed(activity);
        startConnectionService();
        scheduleAutoConnection();
    }

    public static android.view.View createPairingList(Context context) {
        return new Moto2PairingList(context, owner);
    }

    public static android.view.View createTpmsContent(Context context, String code, Runnable refresh,
                                                      Moto2Tpms.Rows rows) {
        Context current = context;
        while (current instanceof android.content.ContextWrapper wrapper) {
            if (current instanceof Activity activity) {
                return Moto2Tpms.content(context, activity, code, refresh, rows);
            }
            current = wrapper.getBaseContext();
        }
        return Moto2Tpms.content(context, owner, code, refresh, rows);
    }

    static void selectPairingDevice(Activity activity, BluetoothDevice device, Runnable onPaired) {
        if (owner != activity || connecting || bondReceiver != null) {
            return;
        }
        if (device.equals(selectedDevice) && controls != null && controls.isReady()) {
            return;
        }
        pairAndConnect(activity, device, onPaired);
    }

    static String scanName(ScanResult result) {
        String name = result.getDevice().getName();
        var record = result.getScanRecord();
        return !isMoto2(name) && record != null ? record.getDeviceName() : name;
    }

    private static boolean hasPermission(Context context, String permission) {
        return context.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    static boolean isMoto2(String name) {
        return name != null && name.startsWith("Moto II");
    }

    public static BluetoothDevice disconnectedPairedDevice(Context context) {
        if (controls != null && controls.isReady()) {
            return null;
        }
        var devices = pairedDevices(context);
        if (devices.isEmpty()) {
            return null;
        }
        devices.sort(java.util.Comparator.comparing(BluetoothDevice::getAddress));
        return devices.contains(selectedDevice) ? selectedDevice : devices.get(0);
    }

    public static void bindPairedDeviceConnection(android.view.View row, BluetoothDevice device) {
        row.setOnClickListener(view -> {
            if (owner == null || connecting || bondReceiver != null
                    || (controls != null && controls.isReady()) || !pairedDevices(owner).contains(device)) {
                return;
            }
            android.util.Log.i("Moto2Ble", "Starting manual Moto II connection from Beeline settings");
            connect(owner, device);
        });
    }

    public static boolean isConnectingPairedDevice(BluetoothDevice device) {
        return connecting && device.equals(selectedDevice);
    }

    public static String pairedDeviceConnectionTitle(BluetoothDevice device) {
        String name = null;
        try {
            name = device.getName();
        } catch (SecurityException ignored) {
            // Use the generic device name when Bluetooth permission is missing.
        }
        return String.format(Moto2Strings.Text.CONNECT_DEVICE.get(), name == null ? "Moto II" : name);
    }

    public static String beelineText(String key) {
        return Moto2Strings.Text.valueOf(key).get();
    }

    public static void observeBeeline(Runnable observer) {
        beelineObservers.put(observer, Boolean.TRUE);
        observer.run();
    }

    static void beelineChanged() {
        updateConnectionGps();
        refreshTpmsMonitoring();
        for (Runnable observer : new ArrayList<>(beelineObservers.keySet())) {
            if (observer != null) {
                observer.run();
            }
        }
    }

    public static boolean isBeelineConnected() {
        Moto2Menu current = controls;
        return current != null && current.isReady();
    }

    static void refreshTpmsMonitoring() {
        Moto2Tpms.updateAlertScan(application, isBeelineConnected() || Moto2TpmsAlerts.isForeground());
    }

    static void sendPressureEmergency(boolean ledOn) {
        Moto2Menu current = controls;
        if (current != null) {
            current.pulsePressureEmergency(ledOn);
        }
    }

    static void clearPressureEmergency() {
        Moto2Menu current = controls;
        if (current != null) {
            current.clearPressureEmergency();
        }
    }

    public static boolean shouldKeepWazeAlive() {
        return isBeelineConnected() || Moto2ConnectionService.isActive();
    }

    public static String connectedBeelineSummary() {
        if (!isBeelineConnected()) {
            return null;
        }
        String name = null;
        try {
            name = selectedDevice.getName();
        } catch (SecurityException ignored) {
            // The connection may outlast the permission.
        }
        if (name == null) {
            name = "Moto II";
        }
        int battery = controls.deviceBattery();
        return battery < 0 ? name : name + " (" + battery + "%)";
    }

    public static String beelineHardwareVersion() {
        return isBeelineConnected() ? controls.hardwareVersion() : null;
    }

    public static String beelineFirmwareVersion() {
        return isBeelineConnected() ? controls.firmwareVersion() : null;
    }

    public static void bindBeelineDisconnect(android.view.View row) {
        row.setOnClickListener(view -> {
            if (owner == null || !isBeelineConnected()) {
                return;
            }
            autoConnectPaused = true;
            main.removeCallbacks(autoRetry);
            closeControls();
            stopConnectionService();
            beelineChanged();
            owner.onBackPressed();
        });
    }

    private static ArrayList<BluetoothDevice> pairedDevices(Context context) {
        var devices = new ArrayList<BluetoothDevice>();
        var manager = context.getSystemService(BluetoothManager.class);
        if (hasPermission(context, Manifest.permission.BLUETOOTH_CONNECT)
                && manager != null && manager.getAdapter() != null && manager.getAdapter().isEnabled()) {
            try {
                for (var device : manager.getAdapter().getBondedDevices()) {
                    if (isMoto2(device.getName())) {
                        devices.add(device);
                    }
                }
            } catch (SecurityException ignored) {
                devices.clear();
            }
        }
        return devices;
    }

    private static void pairAndConnect(Activity activity, BluetoothDevice device, Runnable onPaired) {
        clearBondReceiver();
        var receiver = new BroadcastReceiver() {
            @Override public void onReceive(Context context, Intent intent) {
                if (owner != activity || bondReceiver != this
                        || !device.equals(intent.getParcelableExtra(
                                BluetoothDevice.EXTRA_DEVICE, BluetoothDevice.class))) {
                    return;
                }
                try {
                    int state = device.getBondState();
                    if (state == BluetoothDevice.BOND_BONDED) {
                        finishPairing(activity, device, onPaired);
                    } else if (state == BluetoothDevice.BOND_NONE) {
                        clearBondReceiver();
                    }
                } catch (SecurityException error) {
                    clearBondReceiver();
                    Toast.makeText(activity, Moto2Strings.Text.CONNECT_PERMISSION.get(), Toast.LENGTH_LONG).show();
                }
            }
        };
        try {
            // Bluetooth runs in a separate privileged Android process.
            activity.registerReceiver(receiver, new IntentFilter(BluetoothDevice.ACTION_BOND_STATE_CHANGED),
                    Context.RECEIVER_EXPORTED);
            bondReceiver = receiver;
            if (device.getBondState() == BluetoothDevice.BOND_BONDED) {
                finishPairing(activity, device, onPaired);
            } else if (device.createBond()) {
                main.postDelayed(bondTimeout, 120_000);
                beelineChanged();
            } else {
                clearBondReceiver();
                Toast.makeText(activity, Moto2Strings.Text.PAIRING_NOT_STARTED.get(), Toast.LENGTH_LONG).show();
            }
        } catch (SecurityException error) {
            clearBondReceiver();
            Toast.makeText(activity, Moto2Strings.Text.PAIR_PERMISSION.get(), Toast.LENGTH_LONG).show();
        }
    }

    private static void finishPairing(Activity activity, BluetoothDevice device, Runnable onPaired) {
        clearBondReceiver();
        connect(activity, device);
        if (onPaired != null) {
            onPaired.run();
        }
    }

    private static void clearBondReceiver() {
        main.removeCallbacks(bondTimeout);
        if (bondReceiver != null) {
            owner.unregisterReceiver(bondReceiver);
            bondReceiver = null;
        }
        beelineChanged();
        scheduleAutoConnection();
    }

    private static void connect(Activity activity, BluetoothDevice device) {
        if (owner != activity) {
            return;
        }
        startConnection(device, false);
    }

    static void autoConnectChanged() {
        main.post(() -> {
            autoConnectPaused = false;
            if (!isBeelineConnected() && Moto2ConnectionService.isActive()
                    && !Moto2Settings.read(application, Moto2Settings.AUTO_CONNECT)) {
                closeControls();
                connecting = false;
                stopConnectionService();
                beelineChanged();
            }
            startConnectionService();
            scheduleAutoConnection();
        });
    }

    private static ArrayList<BluetoothDevice> autoConnectDevices() {
        if ((owner == null && !Moto2ConnectionService.isActive()) || autoConnectPaused || connecting || bondReceiver != null
                || (controls != null && controls.isReady())
                || !Moto2Settings.read(application, Moto2Settings.AUTO_CONNECT)) {
            return new ArrayList<>();
        }
        var devices = pairedDevices(application);
        if (Moto2ConnectionService.isActive() && devices.contains(lastConnectedDevice)) {
            devices.removeIf(device -> !lastConnectedDevice.equals(device));
        }
        devices.sort(java.util.Comparator.comparing(BluetoothDevice::getAddress));
        return devices;
    }

    private static void scheduleAutoConnection() {
        if (autoConnectDevices().isEmpty()) {
            main.removeCallbacks(autoRetry);
        } else if (!main.hasCallbacks(autoRetry)) {
            main.postDelayed(autoRetry, Moto2ConnectionService.isActive() ? reconnectDelayMs : RETRY_DELAY_MS);
        }
    }

    private static void attemptAutoConnection() {
        var devices = autoConnectDevices();
        if (!devices.isEmpty()) {
            int next = (devices.indexOf(selectedDevice) + 1) % devices.size();
            android.util.Log.i("Moto2Ble", "Starting automatic Moto II connection");
            startConnection(devices.get(next), true);
        }
    }

    private static void startConnection(BluetoothDevice device, boolean automatic) {
        main.removeCallbacks(autoRetry);
        if (!automatic) {
            autoConnectPaused = false;
        }
        selectedDevice = device;
        automaticAttempt = automatic;
        attempts = automatic ? 1 : 3;
        connecting = true;
        beelineChanged();
        attemptConnection();
    }

    private static void attemptConnection() {
        closeControls();
        attempts--;
        boolean waitForDevice = automaticAttempt && Moto2ConnectionService.isActive()
                && (selectedDevice.equals(lastConnectedDevice) || pairedDevices(application).size() == 1);
        controls = new Moto2Menu(application, selectedDevice, !automaticAttempt, waitForDevice,
                Moto2Waze::connectionChanged);
        applyNavigationState();
        try {
            controls.connect();
        } catch (SecurityException error) {
            attempts = 0;
            connecting = false;
            closeControls();
            updateDisconnectedService();
            beelineChanged();
            if (!automaticAttempt) {
                Toast.makeText(application, Moto2Strings.Text.CONNECT_PERMISSION.get(), Toast.LENGTH_LONG).show();
            }
            scheduleAutoConnection();
        }
    }

    private static void connectionChanged() {
        if (controls == null || controls.isConnecting()) {
            return;
        }
        if (controls.isReady()) {
            lastConnectedDevice = selectedDevice;
            attempts = 0;
            reconnectDelayMs = RETRY_DELAY_MS;
            startConnectionService();
            Moto2ConnectionService.updateNotification(application, Moto2Strings.Text.CONNECTED_DEVICE.get());
        } else if (attempts > 0) {
            main.removeCallbacks(retry);
            long delay = Moto2Settings.read(application, Moto2Settings.AUTO_CONNECT) ? RETRY_DELAY_MS : 1_000;
            main.postDelayed(retry, delay);
            return;
        } else {
            if (connecting && !automaticAttempt) {
                Toast.makeText(application, Moto2Strings.Text.CONNECT_FAILED.get(), Toast.LENGTH_LONG).show();
            }
            closeControls();
            updateDisconnectedService();
        }
        connecting = false;
        beelineChanged();
        scheduleAutoConnection();
    }

    private static void closeControls() {
        var previous = controls;
        controls = null;
        refreshTpmsMonitoring();
        if (previous != null) {
            previous.close();
        }
    }

    private static String connectionServiceStatus() {
        if (isBeelineConnected()) {
            return Moto2Strings.Text.CONNECTED_DEVICE.get();
        }
        if (application != null && !autoConnectPaused
                && Moto2Settings.read(application, Moto2Settings.AUTO_CONNECT)
                && !pairedDevices(application).isEmpty()) {
            return Moto2Strings.Text.WAITING_FOR_MOTO2.get();
        }
        return null;
    }

    private static void startConnectionService() {
        if (owner != null && Moto2ConnectionService.needsStart(owner) && connectionServiceStatus() != null) {
            try {
                Moto2ConnectionService.start(owner, Moto2Waze::connectionServiceStatus,
                        Moto2Waze::connectionServiceStarted, Moto2Waze::connectionServiceStopped);
            } catch (IllegalStateException | SecurityException error) {
                // Android can disallow service starts after the activity has gone into the background.
                android.util.Log.w("Moto2Ble", "Could not start Moto II foreground service", error);
            }
        }
    }

    private static void connectionServiceStarted() {
        updateConnectionGps();
        scheduleAutoConnection();
    }

    private static void updateConnectionGps() {
        Moto2ConnectionService.updateGps(tripStartMillis >= 0 && isBeelineConnected(),
                fix -> submitLocation(fix, true));
    }

    private static void stopConnectionService() {
        if (Moto2ConnectionService.isActive()) {
            application.stopService(new Intent(application, Moto2ConnectionService.class));
        }
    }

    private static void updateDisconnectedService() {
        if (Moto2ConnectionService.isActive()) {
            if (!autoConnectPaused && selectedDevice != null
                    && hasPermission(application, Manifest.permission.BLUETOOTH_CONNECT)
                    && Moto2Settings.read(application, Moto2Settings.AUTO_CONNECT)) {
                Moto2ConnectionService.updateNotification(application, Moto2Strings.Text.WAITING_FOR_MOTO2.get());
                reconnectDelayMs = Math.min(MAX_RECONNECT_DELAY_MS, reconnectDelayMs * 2);
            } else {
                stopConnectionService();
            }
        }
    }

    private static void connectionServiceStopped() {
        if (owner == null) {
            main.removeCallbacks(autoRetry);
            main.removeCallbacks(retry);
            closeControls();
            connecting = false;
            selectedDevice = null;
        }
    }

    public static void detach(Activity activity) {
        if (activity != owner) {
            return;
        }
        clearBondReceiver();
        if (!Moto2ConnectionService.isActive()) {
            main.removeCallbacks(retry);
            attempts = 0;
            connecting = false;
            closeControls();
            selectedDevice = null;
        }
        owner = null;
        beelineChanged();
        scheduleAutoConnection();
    }

    public static void onInstruction(Enum<?> turn, int meters, Integer exit) {
        main.post(() -> {
            String name = turn == null ? "NAV_INSTR_NONE" : turn.name();
            continueStraight = name.equals("CONTINUE_STRAIGHT");
            int exitNumber = exit == null ? 0 : exit;
            instruction = continueStraight || name.equals("NAV_INSTR_NONE") || meters < 0 ? Optional.empty()
                    : Optional.of(new Moto2Navigation.Instruction(arrow(name, exitNumber), meters, exitNumber));
        });
    }

    static Location fuelSearchOrigin() {
        return routeFix == null ? null : new Location(routeFix);
    }

    static void stopNavigation() {
        main.post(() -> {
            waypointSkipDeadline = -1;
            main.removeCallbacks(finishDeferredTrip);
            finishDeferredTrip();
        });
        try {
            Class.forName("com.waze.navigate.Moto2StopNavigation")
                    .getMethod("request").invoke(null);
        } catch (ReflectiveOperationException error) {
            android.util.Log.e("Moto2Ble", "Failed to request navigation stop", error);
        }
    }

    static void removeWaypoint() {
        try {
            Class.forName("com.waze.navigate.Moto2RemoveWaypoint")
                    .getMethod("request").invoke(null);
        } catch (ReflectiveOperationException error) {
            android.util.Log.e("Moto2Ble", "Failed to request waypoint removal", error);
        }
    }

    private static int waypointStage;
    private static int distanceBeforeWaypoint = -1;
    private static final long WAYPOINT_SKIP_TIMEOUT_MILLIS = 10_000;
    private static long waypointSkipDeadline = -1;
    private static long deferredTripEnd = -1;
    private static final Runnable finishDeferredTrip = Moto2Waze::finishDeferredTrip;

    public static void onWaypointSkipStarted() {
        long deadline = SystemClock.elapsedRealtime() + WAYPOINT_SKIP_TIMEOUT_MILLIS;
        main.post(() -> {
            if (tripStartMillis >= 0 && deferredTripEnd < 0) {
                waypointSkipDeadline = deadline;
            }
        });
    }

    private static void finishDeferredTrip() {
        if (deferredTripEnd >= 0) {
            long endedAt = deferredTripEnd;
            deferredTripEnd = -1;
            waypointSkipDeadline = -1;
            applyTripState(false, endedAt);
        }
    }

    public static void onWaypointPositionChanged(boolean pending) {
        main.post(() -> {
            int previousStage = waypointStage;
            if (pending) {
                waypointStage = 1;
                distanceBeforeWaypoint = -1;
            } else if (waypointStage == 1) {
                waypointStage = 2;
                distanceBeforeWaypoint = routeDistanceRemaining;
            }
            if (waypointStage != previousStage) {
                routeProgressEstimate.reset();
            }
        });
    }

    static int routeStageIndex() {
        return waypointStage == 2 ? 1 : 0;
    }

    static int routeStageCount() {
        return waypointStage == 0 ? 1 : 2;
    }

    public static void onNavigationStateChanged(boolean active) {
        long now = SystemClock.elapsedRealtime();
        main.post(() -> {
            if (deferredTripEnd >= 0) {
                if (active) {
                    main.removeCallbacks(finishDeferredTrip);
                    deferredTripEnd = -1;
                    waypointSkipDeadline = -1;
                }
                return;
            }
            if (!active && tripStartMillis >= 0 && now < waypointSkipDeadline) {
                // The native reroute can briefly report inactive while the trip continues.
                deferredTripEnd = now;
                main.postDelayed(finishDeferredTrip,
                        Math.max(0, waypointSkipDeadline - SystemClock.elapsedRealtime()));
                return;
            }
            applyTripState(active, now);
        });
    }

    private static void applyTripState(boolean active, long now) {
        if (active == (tripStartMillis >= 0)) {
            return;
        }
        if (active) {
            tripStartMillis = now;
            Moto2RenderLog.startNavigation();
            tripMeters = 0;
            lastFixMillis = -1;
        } else {
            long durationMillis = Math.max(0, now - tripStartMillis);
            saveMileage(now);
            tripStartMillis = -1;
            waypointSkipDeadline = -1;
            waypointStage = 0;
            distanceBeforeWaypoint = -1;
            instruction = Optional.empty();
            continueStraight = false;
            route = null;
            routeMarkers = null;
            routeId = "";
            routeLengthMeters = 0;
            routeDistanceRemaining = -1;
            routeProgressEstimate.reset();
            remainingMeters = -1;
            remainingMinutes = -1;
            cameraAlert = null;
            lastRadarFrameCount = -1;
            nextRadarQuery = 0;
            lastRadarSnapshotCount = -1;
            lastRadarSnapshotTotal = -1;
            radarItemDiagnostics.clear();
            resetManeuverAlerts();
            alertedCameras.clear();
            camerasOnRoute = java.util.List.of();
            policeOnRoute = java.util.List.of();
            alertedPolice.clear();
            if (controls != null) {
                controls.finishTrip(tripMeters, durationMillis);
            }
        }
        applyNavigationState();
        updateConnectionGps();
    }

    public static void onSpeedLimit(int allowedSpeed, boolean metric) {
        // The Waze speedometer uses km/h in metric mode and mph otherwise.
        int converted = (int) Math.min(0xffff_ffffL,
                Math.round(Math.max(0, allowedSpeed) * (metric ? 100.0 / 3.6 : 44.704)));
        main.post(() -> speedLimitCmPerSecond = converted);
    }

    static int speedLimitCmPerSecond() {
        return speedLimitCmPerSecond;
    }

    static void clearSpeedLimit() {
        if (controls != null && controls.isReady()) {
            controls.clearSpeedLimit();
        }
    }

    static float currentSpeedMetersPerSecond(long now) {
        return lastFixMillis >= 0 && now - lastFixMillis <= 5_000
                && Float.isFinite(lastSpeed) && lastSpeed >= 0 ? lastSpeed : Float.NaN;
    }

    public static void onRemainingMinutes(int minutes) {
        main.post(() -> remainingMinutes = minutes);
    }

    static int remainingMinutes() {
        return remainingMinutes;
    }

    static double tripMeters() {
        return tripMeters;
    }

    static double totalMeters() {
        return totalMeters;
    }

    private static void saveMileage(long now) {
        if (mileagePreferences == null || totalMeters == savedTotalMeters) {
            return;
        }
        mileagePreferences.edit().putLong(TOTAL_DISTANCE_KEY, Double.doubleToLongBits(totalMeters)).apply();
        savedTotalMeters = totalMeters;
        nextMileageSave = now + 5_000;
    }

    static long tripDurationMillis(long now) {
        return tripStartMillis < 0 ? 0 : Math.max(0, now - tripStartMillis);
    }

    public static void onLocation(Location fix) {
        submitLocation(fix, false);
    }

    private static void submitLocation(Location fix, boolean fallback) {
        if (fix == null || !(Math.abs(fix.getLatitude()) <= 90)
                || !(Math.abs(fix.getLongitude()) <= 180)) {
            return;
        }
        long fixMillis = fix.getElapsedRealtimeNanos() / 1_000_000;
        float speed = fix.hasSpeed() ? fix.getSpeed() : Float.NaN;
        Location position = new Location(fix);
        main.post(() -> {
            if (fallback) {
                // Prefer Waze fixes whenever its location listener is delivering them.
                if (tripStartMillis < 0 || fixMillis < tripStartMillis || !isBeelineConnected()
                        || !Moto2ConnectionService.isActive() || fixMillis - lastWazeFixMillis <= 3_000) {
                    return;
                }
            } else {
                lastWazeFixMillis = Math.max(lastWazeFixMillis, fixMillis);
            }
            if (routeFix != null && position.getElapsedRealtimeNanos() <= routeFix.getElapsedRealtimeNanos()) {
                return;
            }
            boolean firstFix = routeFix == null;
            routeFix = position;
            minimapPosition.update(position, SystemClock.elapsedRealtime(), route);
            if (firstFix) {
                prefetchBranches();
            }
            if (tripStartMillis < 0 || fixMillis < tripStartMillis || fixMillis <= lastFixMillis) {
                return;
            }
            long intervalMillis = fixMillis - lastFixMillis;
            // Avoid estimating movement across gaps in GPS reception.
            if (lastFixMillis >= 0 && intervalMillis <= 5_000
                    && Float.isFinite(lastSpeed) && lastSpeed >= 0 && Float.isFinite(speed) && speed >= 0) {
                double meters = ((double) lastSpeed + speed) * intervalMillis / 2_000;
                tripMeters += meters;
                totalMeters += meters;
                if (fixMillis >= nextMileageSave) {
                    saveMileage(fixMillis);
                }
            }
            lastFixMillis = fixMillis;
            lastSpeed = speed;
            routeProgressEstimate.update(route, position);
        });
    }

    public static void onRouteGeometry(int[] points) {
        main.post(() -> updateRouteGeometry(points));
    }

    private static void updateRouteGeometry(int[] points) {
        boolean changed = !java.util.Arrays.equals(route, points);
        if (changed) {
            routeProgressEstimate.reset();
        }
        route = points;
        if (changed) {
            prefetchBranches();
        }
    }

    private static void prefetchBranches() {
        if (route == null || !isBeelineConnected()) {
            return;
        }
        long now = SystemClock.elapsedRealtime();
        var position = minimapPosition.position(now, route);
        if (position != null) {
            var viewport = minimapViewport(position.bearing(), minimapSpeed(currentSpeedMetersPerSecond(now)));
            branches.prefetch(application, route, position.latitude(), position.longitude(), now, viewport);
        }
    }

    public static void onRoute(int[] points, Moto2Route.Markers markers, String id, long lengthMeters) {
        markers.locateTurns(points);
        main.post(() -> {
            if (id.isEmpty() || !id.equals(routeId) || lengthMeters != routeLengthMeters) {
                routeDistanceRemaining = -1;
                routeProgressEstimate.reset();
                distanceBeforeWaypoint = -1;
            }
            if (!id.isEmpty() && !routeId.isEmpty() && !id.equals(routeId)) {
                resetManeuverAlerts();
            }
            routeId = id;
            routeLengthMeters = lengthMeters;
            updateRouteGeometry(points);
            routeMarkers = markers;
            android.util.Log.i("Moto2Radar", "Route cameras with position=" + markers.cameraCount());
        });
    }

    public static void onRouteDistanceRemaining(int meters) {
        main.post(() -> {
            remainingMeters = meters;
            int previousDistance = routeDistanceRemaining;
            routeDistanceRemaining =
                    meters >= 0 && meters <= routeLengthMeters && routeLengthMeters > 0 ? meters : -1;
            if (routeDistanceRemaining >= 0 && routeDistanceRemaining != distanceBeforeWaypoint) {
                distanceBeforeWaypoint = -1;
                if (routeDistanceRemaining != previousDistance) {
                    routeProgressEstimate.anchor(route, routeFix, SystemClock.elapsedRealtime());
                }
            } else if (routeDistanceRemaining < 0) {
                routeProgressEstimate.reset();
            }
        });
    }

    static int remainingMeters() {
        return routeDistanceRemaining < 0 ? remainingMeters
                : routeProgressEstimate.remaining(routeDistanceRemaining);
    }

    static double routeProgress() {
        if (routeDistanceRemaining < 0 || routeLengthMeters <= 0) {
            return -1;
        }
        long remaining = routeProgressEstimate.remaining(routeDistanceRemaining);
        int waypointMeters = routeMarkers == null ? -1 : routeMarkers.firstWaypointMeters();
        if (waypointStage == 1) {
            if (waypointMeters < 0 || waypointMeters >= routeLengthMeters) {
                return -1;
            }
            remaining += routeLengthMeters - waypointMeters;
        } else if (waypointStage == 2 && distanceBeforeWaypoint >= 0) {
            if (waypointMeters < 0 || waypointMeters >= routeLengthMeters) {
                return -1;
            }
            // Until the ETA switches to the destination, report the waypoint's position on the route.
            remaining = Math.max(remaining, routeLengthMeters - waypointMeters);
        }
        return Math.max(0, (routeLengthMeters - remaining) / (double) routeLengthMeters);
    }

    static Optional<Moto2Navigation.Instruction> currentInstruction() {
        if (!continueStraight || routeMarkers == null || routeDistanceRemaining < 0) {
            return instruction;
        }
        long traveledMeters = routeLengthMeters - routeDistanceRemaining;
        Moto2Route.Maneuver next = routeMarkers.nextManeuver(traveledMeters);
        if (next == null || next.offsetMeters() > routeLengthMeters) {
            return Optional.of(new Moto2Navigation.Instruction(
                    Moto2Navigation.Arrow.CLEAR, routeDistanceRemaining, 0));
        }
        return Optional.of(new Moto2Navigation.Instruction(arrow(next.instruction(), next.exit()),
                next.offsetMeters() - traveledMeters, next.exit()));
    }

    public static void onRadarPopup(int type, boolean hasLatitude, boolean hasLongitude, int latitude, int longitude) {
        main.post(() -> {
            boolean active = tripStartMillis >= 0;
            boolean hasPosition = hasLatitude && hasLongitude;
            android.util.Log.i("Moto2Radar", "Waze popup type=" + type + " hasPosition=" + hasPosition
                    + " navigating=" + active);
            if (active && type == 10 && hasPosition) {
                cameraAlert = new Moto2Route.Camera(latitude, longitude);
                cameraAlertExpires = SystemClock.elapsedRealtime() + 60_000;
            }
        });
    }

    public static void setRadarQuery(Runnable query) {
        main.post(() -> radarQuery = query);
    }

    public static boolean isRadarListItem(int type, String icon, String imageId) {
        return type == 10 || (type == 1000 && (Moto2Route.isRadarIcon(icon) || Moto2Route.isRadarIcon(imageId)));
    }

    public static void observeRadarListItem(int type, String icon, String imageId,
            boolean hasLatitude, boolean hasLongitude) {
        main.post(() -> {
            if (tripStartMillis >= 0 && radarItemDiagnostics.size() < 32) {
                String shape = "Native item type=" + type + " icon=" + radarResourceName(icon)
                        + " image=" + radarResourceName(imageId) + " hasLatitude=" + hasLatitude
                        + " hasLongitude=" + hasLongitude;
                if (radarItemDiagnostics.add(shape)) {
                    android.util.Log.i("Moto2Radar", shape);
                }
            }
        });
    }

    private static String radarResourceName(String value) {
        return value.matches("[a-zA-Z_][a-zA-Z0-9_.@-]{0,95}") ? value : "(unavailable)";
    }

    public static void onRadarSnapshot(java.util.List<Moto2Route.Camera> cameras,
            java.util.List<Moto2Route.Police> police, int total) {
        main.post(() -> {
            if (tripStartMillis >= 0) {
                camerasOnRoute = cameras;
                if (!policeOnRoute.equals(police)) {
                    android.util.Log.i("Moto2Police", "Waze route reports=" + police.size());
                }
                policeOnRoute = police;
                if (cameras.size() != lastRadarSnapshotCount || total != lastRadarSnapshotTotal) {
                    lastRadarSnapshotCount = cameras.size();
                    lastRadarSnapshotTotal = total;
                    android.util.Log.i("Moto2Radar", "Native route query entries=" + total + " cameras=" + cameras.size());
                }
            }
        });
    }

    private static void resetManeuverAlerts() {
        lastAlertInstruction = null;
        alertManeuver = null;
        maneuverAlertLevel = 0;
    }

    static int maneuverAlert(Optional<Moto2Navigation.Instruction> current, boolean canAlert) {
        if (current.isEmpty() || current.get().arrow() == Moto2Navigation.Arrow.CLEAR) {
            return 0;
        }
        Moto2Navigation.Instruction next = current.get();
        Moto2Route.Maneuver anchor = null;
        if (routeMarkers != null && routeDistanceRemaining >= 0) {
            long progress = routeLengthMeters - routeDistanceRemaining;
            Moto2Route.Maneuver turn = routeMarkers.nextManeuver(progress);
            if (turn != null && arrow(turn.instruction(), turn.exit()) == next.arrow()
                    && turn.exit() == next.exit()
                    && Math.abs(turn.offsetMeters() - progress - next.meters()) <= 35) {
                anchor = turn;
            }
        }
        if (lastAlertInstruction == null || next.arrow() != lastAlertInstruction.arrow()
                || next.exit() != lastAlertInstruction.exit()
                || (anchor != null && alertManeuver != null && !anchor.equals(alertManeuver))
                || (anchor == null && next.meters() > lastAlertInstruction.meters() + 35)) {
            resetManeuverAlerts();
        }
        if (anchor != null) {
            alertManeuver = anchor;
        }
        lastAlertInstruction = next;
        int level = next.meters() <= 50 ? 2 : next.meters() <= 200 ? 1 : 0;
        if (canAlert && level > maneuverAlertLevel) {
            maneuverAlertLevel = level;
            return level;
        }
        return 0;
    }

    private static long minimapSpeed(float speedMetersPerSecond) {
        return Math.max(0, Math.min(0xffff_ffffL, Math.round(speedMetersPerSecond * 100.0)));
    }

    private static Moto2Route.MapViewport minimapViewport(float bearing, long speedCmPerSecond) {
        return new Moto2Route.MapViewport(Math.floorMod(Math.round(bearing), 360), speedCmPerSecond);
    }

    static java.util.List<byte[]> minimapFrame(java.util.function.BooleanSupplier sendRadarAlert,
            java.util.function.BooleanSupplier sendPoliceAlert, float speedMetersPerSecond) {
        long now = SystemClock.elapsedRealtime();
        if (radarQuery != null && now >= nextRadarQuery) {
            nextRadarQuery = now + 5_000;
            radarQuery.run();
        }
        if (cameraAlert != null && now >= cameraAlertExpires) {
            cameraAlert = null;
        }
        java.util.List<byte[]> frame = java.util.List.of();
        var position = minimapPosition.position(now, route);
        if (position != null) {
            double latitude = position.latitude();
            double longitude = position.longitude();
            float routeBearing = position.bearing();
            boolean moving = position.moving();
            long speedCmPerSecond = minimapSpeed(speedMetersPerSecond);
            var viewport = minimapViewport(routeBearing, speedCmPerSecond);
            var visibleBranches = branches.update(application, route, latitude, longitude, now, viewport);
            frame = Moto2Route.frame(route, routeMarkers, latitude, longitude, routeBearing, speedCmPerSecond,
                    camerasOnRoute, cameraAlert, routeDistanceRemaining, camera -> {
                        if (!minimapPosition.isEstimating()
                                && alertedCameras.stream().noneMatch(previous -> Moto2Route.sameCamera(previous, camera))
                                && sendRadarAlert.getAsBoolean()) {
                            alertedCameras.add(camera);
                        }
                    }, visibleBranches, policeOnRoute, (police, meters) -> {
                        if (!minimapPosition.isEstimating()
                                && !alertedPolice.contains(police) && sendPoliceAlert.getAsBoolean()) {
                            alertedPolice.add(police);
                            android.util.Log.i("Moto2Police", "Alert triggered at " + meters + " m along route");
                        }
                    }, viewport);
            if (owner != null) {
                Moto2RenderLog.record(owner, now, route, routeMarkers, latitude, longitude, routeBearing,
                        moving, routeFix, minimapPosition.isEstimating(), camerasOnRoute, cameraAlert, routeDistanceRemaining,
                        visibleBranches, policeOnRoute, frame);
            }
        }
        long radarCount = frame.stream().filter(Moto2Route::isCameraRecord).count();
        if (radarCount != lastRadarFrameCount) {
            lastRadarFrameCount = radarCount;
            android.util.Log.i("Moto2Radar", "Camera records queued for minimap=" + radarCount);
        }
        return frame;
    }

    private static void applyNavigationState() {
        if (controls != null) {
            controls.setNavigating(tripStartMillis >= 0);
        }
    }

    private static Moto2Navigation.Arrow arrow(String name, int exit) {
        if (name.equals("U_TURN")) {
            return Moto2Navigation.Arrow.U_TURN_LEFT;
        }
        if (name.equals("EXIT_LEFT") || name.equals("KEEP_LEFT")) {
            return Moto2Navigation.Arrow.OFF_RAMP_SLIGHT_LEFT;
        }
        if (name.equals("EXIT_RIGHT") || name.equals("KEEP_RIGHT")) {
            return Moto2Navigation.Arrow.OFF_RAMP_SLIGHT_RIGHT;
        }
        if (name.startsWith("ROUNDABOUT")) {
            return exit > 0 && exit <= 255
                    ? Moto2Navigation.Arrow.ROUNDABOUT : Moto2Navigation.Arrow.CLEAR;
        }
        if (name.endsWith("_LEFT")) {
            return Moto2Navigation.Arrow.LEFT;
        }
        if (name.endsWith("_RIGHT")) {
            return Moto2Navigation.Arrow.RIGHT;
        }
        return Moto2Navigation.Arrow.CLEAR;
    }
}


