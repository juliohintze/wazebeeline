import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.le.ScanCallback;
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
import android.widget.ArrayAdapter;
import java.util.ArrayList;
import java.util.Optional;

/** Entry points for the Waze 5.28.5.0 patch. */
public final class Moto2Waze {
    static final int PERMISSION_REQUEST = 0x4d32;
    private static final long RETRY_DELAY_MS = 5_000;
    private static final String BLINK_LED_ACTION = "com.waze.moto2.BLINK_LED";
    private static final String TEST_POLICE_LED_ACTION = "com.waze.moto2.TEST_POLICE_LED";
    private static final String TEST_MAP_ICONS_ACTION = "com.waze.moto2.TEST_MAP_ICONS";
    private static final BroadcastReceiver blinkLedReceiver = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            boolean queued = controls != null && switch (intent.getAction()) {
                case TEST_MAP_ICONS_ACTION -> controls.testMapIcons();
                case TEST_POLICE_LED_ACTION -> controls.testPoliceLed();
                default -> controls.blinkLed();
            };
            setResult(queued ? Activity.RESULT_OK : Activity.RESULT_CANCELED,
                    queued ? "queued" : "Moto II disconnected", null);
        }
    };
    private static Activity owner;
    private static Moto2Button shortcut;
    private static Moto2Menu controls;
    private static BluetoothDevice selectedDevice;
    private static int attempts;
    private static boolean connecting;
    private static boolean automaticAttempt;
    private static boolean autoConnectPaused;
    private static final java.util.WeakHashMap<Runnable, Boolean> beelineObservers = new java.util.WeakHashMap<>();
    private static boolean scanning;
    private static final Runnable retry = Moto2Waze::attemptConnection;
    private static final Runnable autoRetry = Moto2Waze::attemptAutoConnection;
    private static final BroadcastReceiver bluetoothReceiver = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            scheduleAutoConnection();
        }
    };
    private static AlertDialog deviceDialog;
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
    private static final Moto2Branches branches = new Moto2Branches();
    private static Moto2MinimapPosition minimapPosition = new Moto2MinimapPosition();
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
            scheduleAutoConnection();
            return;
        }
        if (owner != null) {
            detach(owner);
        }
        owner = activity;
        IntentFilter ledActions = new IntentFilter(BLINK_LED_ACTION);
        ledActions.addAction(TEST_POLICE_LED_ACTION);
        ledActions.addAction(TEST_MAP_ICONS_ACTION);
        activity.registerReceiver(blinkLedReceiver, ledActions,
                Manifest.permission.DUMP, null, Context.RECEIVER_EXPORTED);
        var bluetoothActions = new IntentFilter(BluetoothAdapter.ACTION_STATE_CHANGED);
        bluetoothActions.addAction(BluetoothDevice.ACTION_BOND_STATE_CHANGED);
        activity.registerReceiver(bluetoothReceiver, bluetoothActions, Context.RECEIVER_EXPORTED);
        Moto2RoadProbe.attach(activity);
        scheduleAutoConnection();
    }

    public static android.view.View createMapButton(Context context) {
        return new Moto2Button(context);
    }

    static void mapButtonAttached(Moto2Button button) {
        shortcut = button;
        button.setOnClickListener(view -> {
            if (owner != null) {
                onShortcut(owner);
            }
        });
        updateShortcut();
    }

    static void mapButtonDetached(Moto2Button button) {
        if (shortcut == button) {
            shortcut = null;
        }
        button.setConnectionState(false, false);
    }

    private static void onShortcut(Activity activity) {
        if (connecting || bondReceiver != null || deviceDialog != null) {
            return;
        }
        if (controls != null && controls.isReady()) {
            closeControls();
            updateShortcut();
            scheduleAutoConnection();
            return;
        }
        var devices = pairedDevices(activity);
        if (devices.isEmpty()) {
            discoverDevices(activity);
        } else if (devices.contains(selectedDevice)) {
            connect(activity, selectedDevice);
        } else if (devices.size() == 1) {
            connect(activity, devices.get(0));
        } else {
            chooseDevice(activity, devices);
        }
    }

    public static android.view.View createPairingList(Context context) {
        return new Moto2PairingList(context, owner);
    }

    static void selectPairingDevice(Activity activity, BluetoothDevice device, Runnable onPaired) {
        if (owner != activity || connecting || bondReceiver != null || deviceDialog != null) {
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
            if (owner == null || connecting || scanning || bondReceiver != null || deviceDialog != null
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
        try {
            String name = device.getName();
            return name == null ? "Conectar Moto II" : "Conectar " + name;
        } catch (SecurityException ignored) {
            return "Conectar Moto II";
        }
    }

    public static void observeBeeline(Runnable observer) {
        beelineObservers.put(observer, Boolean.TRUE);
        observer.run();
    }

    static void beelineChanged() {
        for (Runnable observer : new ArrayList<>(beelineObservers.keySet())) {
            if (observer != null) {
                observer.run();
            }
        }
    }

    public static boolean isBeelineConnected() {
        return controls != null && controls.isReady();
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
            updateShortcut();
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

    private static void discoverDevices(Activity activity) {
        if (!hasPermission(activity, Manifest.permission.BLUETOOTH_CONNECT)
                || !hasPermission(activity, Manifest.permission.BLUETOOTH_SCAN)) {
            activity.requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT,
                    Manifest.permission.BLUETOOTH_SCAN}, PERMISSION_REQUEST);
            Toast.makeText(activity, "Autorize o Bluetooth e toque novamente.", Toast.LENGTH_LONG).show();
            return;
        }
        var manager = activity.getSystemService(BluetoothManager.class);
        var adapter = manager == null ? null : manager.getAdapter();
        var scanner = adapter == null ? null : adapter.getBluetoothLeScanner();
        if (scanner == null) {
            Toast.makeText(activity, "Ative o Bluetooth.", Toast.LENGTH_SHORT).show();
            return;
        }
        var devices = new ArrayList<BluetoothDevice>();
        var labels = new ArrayAdapter<String>(activity, android.R.layout.simple_list_item_1);
        var dialog = new AlertDialog.Builder(activity).setTitle("Procurando Moto II…")
                .setAdapter(labels, (clicked, index) -> pairAndConnect(activity, devices.get(index), null))
                .setNegativeButton("Fechar", null).create();
        var callback = new ScanCallback() {
            @Override public void onScanResult(int type, ScanResult result) {
                if (!dialog.isShowing() || !scanning) {
                    return;
                }
                try {
                    var device = result.getDevice();
                    String name = scanName(result);
                    if (isMoto2(name) && device.getBondState() == BluetoothDevice.BOND_NONE
                            && !devices.contains(device)) {
                        devices.add(device);
                        labels.add(name + " " + device.getAddress());
                    }
                } catch (SecurityException error) {
                    dialog.dismiss();
                }
            }

            @Override public void onScanFailed(int errorCode) {
                if (dialog.isShowing()) {
                    dialog.setTitle("Não foi possível procurar dispositivos");
                    scanning = false;
                    updateShortcut();
                }
            }
        };
        Runnable stopScan = () -> {
            try {
                scanner.stopScan(callback);
            } catch (SecurityException ignored) {
                // Android can revoke Bluetooth access while the dialog is open.
            }
        };
        Runnable finishScan = () -> {
            if (!scanning) {
                return;
            }
            stopScan.run();
            scanning = false;
            updateShortcut();
            dialog.setTitle(devices.isEmpty() ? "Nenhum Moto II encontrado" : "Selecione o Moto II");
        };
        showDeviceDialog(dialog, () -> {
            main.removeCallbacks(finishScan);
            stopScan.run();
            scanning = false;
            updateShortcut();
        });
        try {
            scanner.startScan(callback);
            scanning = true;
            updateShortcut();
            main.postDelayed(finishScan, 12_000);
        } catch (SecurityException error) {
            dialog.dismiss();
            Toast.makeText(activity, "Autorize o Bluetooth para procurar aparelhos.", Toast.LENGTH_LONG).show();
        }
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
                    Toast.makeText(activity, "Autorize o Bluetooth para conectar.", Toast.LENGTH_LONG).show();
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
                updateShortcut();
            } else {
                clearBondReceiver();
                Toast.makeText(activity, "O Android não iniciou o pareamento.", Toast.LENGTH_LONG).show();
            }
        } catch (SecurityException error) {
            clearBondReceiver();
            Toast.makeText(activity, "Autorize o Bluetooth para parear.", Toast.LENGTH_LONG).show();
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
        updateShortcut();
        scheduleAutoConnection();
    }

    private static void chooseDevice(Activity activity, ArrayList<BluetoothDevice> devices) {
        String[] labels = devices.stream().map(device -> device.getName() + " " + device.getAddress())
                .toArray(String[]::new);
        var dialog = new AlertDialog.Builder(activity).setTitle("Selecione o Moto II")
                .setItems(labels, (clicked, index) -> connect(activity, devices.get(index))).create();
        showDeviceDialog(dialog, () -> {});
    }

    private static void showDeviceDialog(AlertDialog dialog, Runnable onDismiss) {
        deviceDialog = dialog;
        dialog.setOnDismissListener(dismissed -> {
            if (deviceDialog == dialog) {
                deviceDialog = null;
            }
            onDismiss.run();
            scheduleAutoConnection();
        });
        dialog.show();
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
            scheduleAutoConnection();
        });
    }

    private static ArrayList<BluetoothDevice> autoConnectDevices() {
        if (owner == null || autoConnectPaused || connecting || scanning || deviceDialog != null || bondReceiver != null
                || (controls != null && controls.isReady())
                || !Moto2Settings.read(owner, Moto2Settings.AUTO_CONNECT)) {
            return new ArrayList<>();
        }
        var devices = pairedDevices(owner);
        devices.sort(java.util.Comparator.comparing(BluetoothDevice::getAddress));
        return devices;
    }

    private static void scheduleAutoConnection() {
        if (autoConnectDevices().isEmpty()) {
            main.removeCallbacks(autoRetry);
        } else if (!main.hasCallbacks(autoRetry)) {
            main.postDelayed(autoRetry, RETRY_DELAY_MS);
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
        updateShortcut();
        attemptConnection();
    }

    private static void attemptConnection() {
        closeControls();
        attempts--;
        controls = new Moto2Menu(owner, selectedDevice, !automaticAttempt, Moto2Waze::connectionChanged);
        applyNavigationState();
        try {
            controls.connect();
        } catch (SecurityException error) {
            attempts = 0;
            connecting = false;
            closeControls();
            updateShortcut();
            if (!automaticAttempt) {
                Toast.makeText(owner, "Autorize o Bluetooth para conectar.", Toast.LENGTH_LONG).show();
            }
            scheduleAutoConnection();
        }
    }

    private static void connectionChanged() {
        if (controls == null || controls.isConnecting()) {
            return;
        }
        if (controls.isReady()) {
            attempts = 0;
        } else if (attempts > 0) {
            main.removeCallbacks(retry);
            long delay = Moto2Settings.read(owner, Moto2Settings.AUTO_CONNECT) ? RETRY_DELAY_MS : 1_000;
            main.postDelayed(retry, delay);
            return;
        } else {
            if (connecting && !automaticAttempt) {
                Toast.makeText(owner, "Não foi possível conectar ao Moto II.", Toast.LENGTH_LONG).show();
            }
            closeControls();
        }
        connecting = false;
        updateShortcut();
        scheduleAutoConnection();
    }

    private static void closeControls() {
        var previous = controls;
        controls = null;
        if (previous != null) {
            previous.close();
        }
    }

    private static void updateShortcut() {
        if (shortcut != null) {
            shortcut.setConnectionState(controls != null && controls.isReady(),
                    scanning || bondReceiver != null || connecting);
        }
        beelineChanged();
    }

    public static void detach(Activity activity) {
        if (activity != owner) {
            return;
        }
        activity.unregisterReceiver(blinkLedReceiver);
        activity.unregisterReceiver(bluetoothReceiver);
        Moto2RoadProbe.detach(activity);
        main.removeCallbacks(retry);
        attempts = 0;
        connecting = false;
        scanning = false;
        clearBondReceiver();
        if (deviceDialog != null) {
            deviceDialog.dismiss();
            deviceDialog = null;
        }
        closeControls();
        if (shortcut != null) {
            shortcut.setConnectionState(false, false);
            shortcut = null;
        }
        selectedDevice = null;
        owner = null;
        autoConnectPaused = false;
        beelineChanged();
        main.removeCallbacks(autoRetry);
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

    static void navigateHome(Runnable onMissingHome) {
        try {
            Class.forName("com.waze.navigate.Moto2NavigateHome")
                    .getMethod("request", Runnable.class).invoke(null, onMissingHome);
        } catch (ReflectiveOperationException error) {
            android.util.Log.e("Moto2Ble", "Failed to request navigation home", error);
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
            routeFix = null;
            minimapPosition = new Moto2MinimapPosition();
            if (controls != null) {
                controls.finishTrip(tripMeters, durationMillis);
            }
        }
        applyNavigationState();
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
        long fixMillis = fix.getElapsedRealtimeNanos() / 1_000_000;
        float speed = fix.hasSpeed() ? fix.getSpeed() : Float.NaN;
        Location position = new Location(fix);
        main.post(() -> {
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
            routeFix = position;
            minimapPosition.update(position, SystemClock.elapsedRealtime(), route);
            routeProgressEstimate.update(route, position);
        });
    }

    public static void onRouteGeometry(int[] points) {
        main.post(() -> updateRouteGeometry(points));
    }

    private static void updateRouteGeometry(int[] points) {
        if (!java.util.Arrays.equals(route, points)) {
            routeProgressEstimate.reset();
        }
        route = points;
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
            var visibleBranches = branches.update(owner, route, latitude, longitude, now);
            long speedCmPerSecond = Math.min(0xffff_ffffL, Math.round(speedMetersPerSecond * 100.0));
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
                    });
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


