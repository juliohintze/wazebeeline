import android.content.Context;
import android.bluetooth.BluetoothDevice;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import java.util.List;
import java.util.function.Consumer;

/** Binds one selected Moto II to the navigation event source. */
public final class Moto2Menu implements AutoCloseable {
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Context context;
    private final Moto2Gatt gatt;
    private final Moto2Navigation navigation;
    private final Moto2TextScroll scroll;
    private boolean navigating;
    private boolean tickScheduled;
    private long nextMapFrame;
    private long nextAlert;
    private long ledPulseUntil;
    private final Runnable safetyPulse = this::pulsePersonalSafety;
    private final SafetyAlert safetyAlert = new SafetyAlert();
    private int ledStep;
    private int displayGeneration;
    private final Runnable policeLedStep = this::advancePoliceLedAlert;
    private final Runnable clearCaptureSaved = this::clearCaptureSaved;
    private final Runnable tick = () -> {
        tickScheduled = false;
        refreshDisplay();
    };

    private final Moto2StopMenu stopMenu = new Moto2StopMenu() {
        @Override boolean active() { return navigating && isReady(); }
        @Override long now() { return SystemClock.elapsedRealtime(); }
        @Override void post(Runnable task) { main.post(task); }
        @Override void delay(Runnable task, long millis) { main.postDelayed(task, millis); }
        @Override void cancel(Runnable task) { main.removeCallbacks(task); }
        @Override void display(String text) {
            main.removeCallbacks(clearCaptureSaved);
            scroll.stop();
            scroll.show(text);
        }
        @Override void clearText() {
            scroll.stop();
            navigation.clearText();
        }
        @Override void pulseLed(boolean green) { Moto2Menu.this.pulseLed(green); }
        @Override void searchNearby(String category, Consumer<List<Moto2StopSearch.Stop>> complete) {
            Moto2StopSearch.searchNearby(category, Moto2Waze.fuelSearchOrigin(), complete);
        }
        @Override void loadSavedPlaces(Consumer<List<Moto2StopSearch.Stop>> complete) {
            Moto2StopSearch.loadSavedPlaces(complete);
        }
        @Override void checkWaypoint(Consumer<Boolean> complete) { Moto2StopSearch.checkWaypoint(complete); }
        @Override boolean canAddWaypoint() { return Moto2StopSearch.canAddWaypoint(); }
        @Override void removeWaypoint() { Moto2Waze.removeWaypoint(); }
        @Override void addWaypoint(Moto2StopSearch.Stop stop, Consumer<Boolean> complete) {
            Moto2StopSearch.addWaypoint(stop, complete);
        }
    };

    public Moto2Menu(Context context, BluetoothDevice device, boolean clearPreviousRideOnConnect, boolean waitForDevice,
            Runnable stateChanged) {
        this.context = context.getApplicationContext();
        gatt = new Moto2Gatt(context, device, waitForDevice, () -> {
            if (!isReady()) {
                main.removeCallbacks(safetyPulse);
                displayGeneration++;
                main.removeCallbacks(clearCaptureSaved);
                stopMenu.close();
            }
            refreshDisplay();
            stateChanged.run();
        }, () -> {
            if (navigating) {
                Moto2Waze.stopNavigation();
            }
        }, () -> {
            if (navigating) {
                Moto2Waze.removeWaypoint();
            }
        }, () -> move(1), () -> move(-1), stopMenu::confirm);
        navigation = new Moto2Navigation(gatt, clearPreviousRideOnConnect);
        scroll = new Moto2TextScroll(main, navigation::showText);
    }

    private final Moto2Info info = new Moto2Info();

    private void move(int direction) {
        if (!navigating) return;
        if (stopMenu.visible()) {
            stopMenu.move(direction);
        } else if (direction == 1 && info.allDisabled(context)) {
            captureMinimap(context);
        } else {
            info.move(context, direction);
            refreshDisplay();
        }
    }

    private void captureMinimap(Context context) {
        int generation = displayGeneration;
        Moto2RenderLog.capture(context, Moto2Gatt.CAPTURE_MINIMAP_HEX, () -> main.post(() -> {
            if (generation == displayGeneration && navigating && gatt.isReady()
                    && !stopMenu.visible()) {
                scroll.show(Moto2Strings.Text.CAPTURE_SAVED.get());
                main.removeCallbacks(clearCaptureSaved);
                main.postDelayed(clearCaptureSaved, 3_000);
                refreshDisplay();
            }
        }));
    }

    private void pulseLed(boolean green) {
        if (!gatt.isReady()) {
            return;
        }
        main.removeCallbacks(policeLedStep);
        ledPulseUntil = SystemClock.elapsedRealtime() + 2_000;
        byte full = (byte) 0xff;
        gatt.enqueue(new byte[]{0x26, 0x05, green ? 0 : full, green ? full : 0,
                0x00, 0x01, 0x00});
    }

    public void connect() {
        gatt.connect();
    }

    public boolean isReady() {
        return gatt.isReady();
    }

    int deviceBattery() { return gatt.deviceBattery(); }
    String hardwareVersion() { return gatt.hardwareVersion(); }
    String firmwareVersion() { return gatt.firmwareVersion(); }

    void clearSpeedLimit() {
        navigation.sendSpeedLimit(0);
    }

    public boolean isConnecting() {
        return gatt.isConnecting();
    }

    boolean sendRawBle(byte[] payload) {
        if (!gatt.isReady()) {
            return false;
        }
        gatt.enqueue(payload);
        return true;
    }

    void pulsePressureEmergency(boolean ledOn) {
        gatt.pulsePressureEmergency(ledOn);
    }

    void clearPressureEmergency() {
        gatt.clearPressureEmergency();
    }

    static final class SafetyAlert {
        static final int INTERVAL_MS = 2_000;
        static final int PULSES = 4;
        private static final byte[] ORANGE = {0x26, 0x05, (byte) 0xff, (byte) 0x80, 0, 1, 0};
        private int remaining;

        static boolean isPulse(byte[] packet) {
            return java.util.Arrays.equals(packet, ORANGE);
        }

        void start(Consumer<byte[]> send) {
            send.accept(new byte[]{0x23, 0x02, (byte) 0xc8, (byte) 0xc8});
            remaining = PULSES;
        }

        boolean pulse(Consumer<byte[]> send) {
            if (remaining == 0) return false;
            send.accept(ORANGE);
            return --remaining > 0;
        }
    }

    private void pulsePersonalSafety() {
        if (!navigating || !gatt.isReady() || Moto2Waze.isTripPaused()) return;
        if (safetyAlert.pulse(gatt::enqueue)) {
            main.postDelayed(safetyPulse, SafetyAlert.INTERVAL_MS);
        }
    }

    private boolean alertPolice() {
        if (!gatt.isReady()) {
            return false;
        }
        main.removeCallbacks(policeLedStep);
        ledStep = 0;
        advancePoliceLedAlert();
        return true;
    }

    private void advancePoliceLedAlert() {
        if (!gatt.isReady()) {
            return;
        }
        if (ledStep == 8) {
            gatt.enqueue(new byte[]{0x26, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00});
            return;
        }
        boolean blue = ledStep % 2 == 0;
        byte redChannel = blue ? 0 : (byte) 0xff;
        byte blueChannel = blue ? (byte) 0xff : 0;
        gatt.enqueue(new byte[]{0x26, 0x01, redChannel, 0x00, blueChannel, 0x01, 0x00});
        if (blue) {
            gatt.enqueue(new byte[]{0x23, 0x01, 0x14, 0x05});
        }
        ledStep++;
        main.postDelayed(policeLedStep, 500);
    }

    /** Called on the main thread when the navigation session starts or ends. */
    public void setNavigating(boolean active) {
        if (active == navigating) {
            return;
        }
        navigating = active;
        info.reset();
        displayGeneration++;
        if (!active) {
            main.removeCallbacks(safetyPulse);
            gatt.cancelRouteAlerts();
            nextAlert = 0;
            main.removeCallbacks(clearCaptureSaved);
            stopMenu.close();
            navigation.clearText();
        }
        nextMapFrame = 0;
        navigation.setNavigating(active);
        refreshDisplay();
    }

    private void clearCaptureSaved() {
        scroll.stop();
        navigation.clearText();
    }

    public void finishTrip(double meters, long durationMillis) {
        setNavigating(false);
        navigation.sendTripSummary(meters, durationMillis);
    }

    void refreshTripState() {
        if (Moto2Waze.isTripPaused()) {
            main.removeCallbacks(safetyPulse);
            main.removeCallbacks(policeLedStep);
            gatt.cancelRouteAlerts();
            nextAlert = 0;
        }
        if (navigating) refreshDisplay();
    }

    private void refreshDisplay() {
        long now = SystemClock.elapsedRealtime();
        boolean sendMap = navigating && now >= nextMapFrame && gatt.canQueueMinimap();
        var instruction = Moto2Waze.currentInstruction();
        double totalMeters = Moto2Waze.totalMeters();
        if (navigating && gatt.isReady() && !stopMenu.visible() && !main.hasCallbacks(clearCaptureSaved)) {
            String text = info.text(context, now);
            if (text.isEmpty()) {
                scroll.stop();
                navigation.clearText();
            } else {
                scroll.show(text);
            }
        } else if (!navigating || !gatt.isReady()) {
            scroll.stop();
        }
        boolean paused = Moto2Waze.isTripPaused();
        navigation.setPaused(paused);
        navigation.update(now, instruction, Moto2Settings.read(context, Moto2Settings.SHOW_SPEED_LIMIT),
                Moto2Waze.speedLimitCmPerSecond(),
                totalMeters, Moto2Waze.tripMeters(), Moto2Waze.tripDurationMillis(now), Moto2Waze.remainingMinutes(),
                Moto2Waze.remainingMeters(), Moto2Waze.routeProgress(),
                Moto2Waze.routeStageIndex(), Moto2Waze.routeStageCount());
        if (sendMap) {
            var frame = Moto2Waze.minimapFrame(() -> {
                if (paused || now < nextAlert) {
                    return false;
                }
                navigation.alertRadar();
                nextAlert = now + 1_000;
                return true;
            }, report -> {
                if (paused || now < nextAlert || now < ledPulseUntil || !gatt.isReady()) {
                    return false;
                }
                if (report.personalSafety()) {
                    safetyAlert.start(gatt::enqueue);
                    pulsePersonalSafety();
                    nextAlert = now + SafetyAlert.PULSES * SafetyAlert.INTERVAL_MS;
                    return true;
                } else if (!alertPolice()) {
                    return false;
                }
                nextAlert = now + 4_500;
                return true;
            }, Moto2Waze.currentSpeedMetersPerSecond(now));
            for (byte[] packet : frame) {
                gatt.enqueue(packet);
            }
            if (!frame.isEmpty()) {
                navigation.sendTotalDistance(totalMeters);
            }
            nextMapFrame = now + 1_000;
        }
        if (navigating && gatt.isReady()) {
            int alert = paused ? 0 : Moto2Waze.maneuverAlert(instruction, now >= nextAlert);
            if (alert > 0) {
                navigation.alertManeuver(alert);
                nextAlert = now + 1_000;
            }
            if (!tickScheduled) {
                tickScheduled = main.postDelayed(tick, 1_000);
            }
        } else {
            main.removeCallbacks(tick);
            tickScheduled = false;
        }
    }

    @Override public void close() {
        main.removeCallbacks(policeLedStep);
        setNavigating(false);
        gatt.disconnect();
    }
}


